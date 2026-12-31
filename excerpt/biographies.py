"""Extract compact candidates from explicit, same-document employer biographies."""

import re
from collections import Counter, defaultdict
from itertools import islice

from lxml import html

from .leadership import (
    HISTORY,
    NEGATIVE,
    PROFILE_LABELS,
    clean,
    extract,
    identity,
    name_ok,
    role_ok,
    section_excluded,
)

HIDDEN = '@hidden or @aria-hidden="true" or @inert'
TARGETS = {"aria-controls", "popovertarget", "data-target", "data-bs-target", "href"}
INLINE = re.compile(
    r"""<h[234]\b|<details\b|aria-controls|popovertarget|data-(?:bs-)?target|href\s*=\s*['"]?#""",
    re.IGNORECASE,
)


def _pair(root, exclude=None):
    # A trigger may open a panel within its own card. Read the two pairs
    # independently so a repeated heading cannot supply a missing owner.
    def fields(xpath):
        return [
            el
            for el in root.xpath(xpath)
            if exclude is None or exclude not in el.iterancestors()
        ]

    names = fields('.//*[@itemprop="name" or @data-member-name]')
    titles = fields('.//*[@itemprop="jobTitle" or @data-job-title]')
    if not names and not titles:
        names = fields(".//h2|.//h3|.//h4|.//strong")
        if not names and root.tag == "summary" and len(root) == 2:
            names = root.xpath("./span[1]")
        if len(names) == 1:
            title = names[0].getnext()
            if (
                title is not None
                and title is not exclude
                and title.tag in ("p", "span", "small", "div", "em")
                and not (names[0].tail or "").strip()
            ):
                titles = [title]
    if len(names) != 1 or len(titles) != 1:
        return
    name, title = (clean(" ".join(el.itertext())) for el in (names[0], titles[0]))
    if name_ok(name) and role_ok(title) and not HISTORY.search(title):
        return name, title


def _current(node):
    if node.xpath(
        'descendant-or-self::*[@itemprop="endDate" or @itemprop="worksFor" or @data-end-date or (@data-status and @data-status!="active" and @data-status!="current")]'
    ):
        return False
    text = " ".join(node.itertext())
    return not (HISTORY.search(text) or NEGATIVE.search(text))


def _target(trigger):
    keys = set()
    for attr in TARGETS.intersection(trigger.attrib):
        value = trigger.get(attr)
        if attr in ("href", "data-target", "data-bs-target"):
            if not value.startswith("#"):
                return
            value = value[1:]
        if not re.fullmatch(r"[A-Za-z][\w.-]{0,99}", value):
            return
        keys.add(value)
    if len(keys) == 1:
        return keys.pop()


def _candidate(trigger, ids):
    if trigger.tag == "details":
        summaries = trigger.xpath("./summary")
        if len(summaries) != 1 or trigger.xpath(".//details"):
            return
        owner = summaries[0]
        panel = trigger
        if identity(owner.text_content()) in PROFILE_LABELS:
            # "Read bio" has no identity of its own. Allow only a direct
            # card with a single adjacent name and title outside the disclosure.
            owner = trigger.getparent()
            if (
                owner.tag not in ("article", "li", "div", "section")
                or panel.xpath(
                    ".//h2|.//h3|.//h4|.//*[@itemprop='name' or @data-member-name]"
                )
                or len(owner.xpath(".//details")) != 1
            ):
                return
        method = "disclosure"
    else:
        key = _target(trigger)
        if not key or len(ids[key]) != 1:
            return
        panel = ids[key][0]
        if (
            panel.tag not in ("dialog", "div", "section", "aside")
            or panel.xpath(f"ancestor::*[{HIDDEN}]")
            or panel in trigger.iterancestors()
        ):
            return
        owner = next(
            (
                p
                for p in islice(trigger.iterancestors(), 5)
                if p.tag in ("article", "li", "div", "section")
                and p.xpath(
                    ".//h2|.//h3|.//h4|.//*[@itemprop='name' or @data-member-name]"
                )
            ),
            None,
        )
        if owner is None:
            return
        method = "dialog"
    if not _current(panel) or not _current(owner):
        return
    if not any(
        8 <= len(p.text_content().split()) <= 250
        for p in panel.xpath(".//p[not(ancestor::summary)]")
    ):
        return
    pair = _pair(owner, panel)
    if not pair:
        return
    if method == "dialog":
        repeated = _pair(panel)
        if not repeated or tuple(map(identity, repeated)) != tuple(map(identity, pair)):
            return
    return pair, method


def _visible_pair(heading):
    """Count adjacent, person-specific prose only within one visible card."""
    owner = heading.getparent()
    role = heading.getnext()
    if (
        owner is None
        or owner.tag not in ("article", "div", "li", "section")
        or role is None
        or role.tag not in ("p", "span", "small", "h4", "h5", "strong")
        or (heading.tail or "").strip()
        or (role.tail or "").strip()
        or owner.xpath(
            f"ancestor-or-self::*[{HIDDEN} or self::dialog or self::details or @role='dialog' or @popover]"
        )
    ):
        return
    prose = role.getnext()
    if prose is None:
        return
    if prose.tag == "div" and {"bio", "biography", "member-bio"}.intersection(
        prose.classes
    ):
        if len(prose) != 1 or (prose.text or "").strip():
            return
        prose = prose[0]
    if prose.tag != "p" or prose.xpath(".//a|.//button|.//br|.//img"):
        return
    name, title, narrative = (
        clean(" ".join(el.itertext())) for el in (heading, role, prose)
    )
    if not (8 <= len(narrative.split()) <= 250 and name_ok(name) and role_ok(title)):
        return
    # A generic adjacent paragraph might describe the company or another card.
    # Require a personal introduction or an explicit responsibility statement.
    first = re.escape(name.split()[0])
    if not re.match(
        rf"(?:(?:{re.escape(name)}|{first}|she|he|they)\s+)?"
        r"(?:leads?|manages?|builds?|designs?|develops?|directs?|oversees?|works?|"
        r"heads?|supports?|is responsible for|speciali[sz]es? in|leitet|dirige|lidera)\b",
        narrative,
        re.IGNORECASE,
    ):
        return
    if any(h not in (heading, role) for h in owner.xpath(".//h2|.//h3|.//h4|.//h5")):
        return
    if owner.xpath(
        ".//article|.//details|.//dialog|.//*[@aria-controls]"
    ) or not _current(owner):
        return
    return name, title


def inline_pairs(page):
    """Check visible cards and explicit disclosures. Keep no prose."""
    doc = html.document_fromstring(
        page.encode(), parser=html.HTMLParser(encoding="utf-8", no_network=True)
    )
    for node in doc.xpath(
        "//script|//template|//noscript|//style|//svg|//form|//nav|//footer"
    ):
        node.drop_tree()
    ids = defaultdict(list)
    for node in doc.xpath("//*[@id]"):
        ids[node.get("id")].append(node)
    controls = doc.xpath(
        '//details|//button[@aria-controls or @popovertarget or @data-bs-target or @data-target]|//a[starts-with(@href,"#")]'
    )
    if len(controls) > 500 or len(doc.xpath("//h2|//h3|//h4")) > 1000:
        return
    # Only directly targeted hidden panels can supply evidence. Hidden
    # descendants, including hidden names and paragraphs, remain excluded.
    visible_controls = {
        c for c in controls if not c.xpath(f"ancestor-or-self::*[{HIDDEN}]")
    }
    targets = {key for c in visible_controls if (key := _target(c))}
    for node in doc.xpath(f"//*[{HIDDEN}]"):
        if node.get("id") not in targets:
            if node.getparent() is None:
                return
            node.drop_tree()
    found = []
    excluded = False
    for node in doc.iter():
        if node.tag in ("h1", "h2", "h3") and not node.xpath(
            f"ancestor-or-self::*[{HIDDEN}]"
        ):
            excluded = section_excluded(clean(node.text_content()), excluded)
        if excluded:
            continue
        if node.tag in ("h2", "h3", "h4") and (pair := _visible_pair(node)):
            found.append((pair, "visible_bio"))
        if node in visible_controls:
            candidate = _candidate(node, ids)
            if candidate:
                found.append(candidate)
    counts = Counter(identity(pair[0]) for pair, _ in found)
    for (name, title), method in found:
        if counts[identity(name)] == 1:
            yield {"name": name, "title": title, "method": method}


def roster_labels(page, company, *, include_embedded=False):
    """Keep one label per name and title and count inline evidence separately."""
    rows = extract(page, company, include_embedded=include_embedded)
    if not INLINE.search(page):
        return rows, 0
    index = {(identity(row["name"]), identity(row["title"])): row for row in rows}
    by_name = defaultdict(set)
    for name, title in index:
        by_name[name].add(title)
    inline = 0
    for row in inline_pairs(page):
        key = identity(row["name"]), identity(row["title"])
        if by_name[key[0]] - {key[1]}:
            continue
        inline += 1
        if key not in index or index[key]["method"] == "embedded_team":
            index[key] = row
    return list(index.values()), inline
