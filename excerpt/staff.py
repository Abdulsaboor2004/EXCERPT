"""Corroborate non-CEO roles on employer rosters and linked biography pages."""

import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException
from typing import Literal
from urllib.parse import unquote, urlsplit

from lxml import etree, html

from .biographies import roster_labels
from .contracts import normalize
from .discovery import encoded
from .languages import PROFILE_PREFIX, TITLE_PREFIX, translation
from .leadership import (
    HISTORY,
    NEGATIVE,
    PROFILE_LABELS,
    clean,
    identity,
    labeled_card,
    marked,
    name_ok,
    role_ok,
    section_excluded,
    target,
)
from .navigation import destination
from .sources import Denied, PublicSite, StructuredData

LinkReason = Literal[
    "embedded_only",
    "conflicting_roles",
    "executive_route",
    "invalid_destination",
    "no_attributed_link",
    "multiple_destinations",
    "shared_destination",
    "eligible",
]

EXECUTIVE = re.compile(
    r"\b(?:ceos?|chief executive|acting|interim|advisory|board member)\b", re.IGNORECASE
)
ALIASES = {
    "chief financial officer": "cfo",
    "chief technology officer": "cto",
    "chief marketing officer": "cmo",
    "chief operating officer": "coo",
    "chief information officer": "cio",
    "chief revenue officer": "cro",
    "chief human resources officer": "chro",
    "chief information security officer": "ciso",
}


def title_key(text):
    value = identity(text).replace("&", "and").strip(" .")
    for title, short in ALIASES.items():
        if value in (title, title + " (" + short + ")"):
            return short
    return translation(value) or value


def visible(page):
    doc = html.document_fromstring(
        page.encode(), parser=html.HTMLParser(no_network=True, encoding="utf-8")
    )
    for n in doc.xpath(
        "//script|//style|//template|//svg|//noscript|//form|//*[@aria-hidden='true' or @hidden]"
    ):
        if n.getparent() is not None:
            n.drop_tree()
    return doc


def action_name(value):
    """A profile action can include the name, including in an accessible label."""
    possessive = re.fullmatch(
        r"(?:read|view) (.+?)['’]s? (?:full )?(?:bio(?:graphy)?|profile)",
        value,
        re.IGNORECASE,
    )
    if possessive:
        return possessive[1]
    return re.sub(
        r"^(?:read|view) (?:the )?(?:full )?(?:bio(?:graphy)?|profile)(?: (?:of|for) |\s*[:–—-]\s*)",
        "",
        PROFILE_PREFIX.sub("", value),
        flags=re.IGNORECASE,
    )


def _single_destination(owner, destinations):
    # Contact actions do not compete with a profile. Keep invalid links
    # distinct for diagnostics, but never follow them.
    links = {
        destinations.get(a) or a.get("href")
        for a in owner.xpath(".//a[@href]")
        if not a.get("href").lower().startswith(("mailto:", "tel:"))
    }
    return len(links) == 1


def profile_label(anchor, references, pairs, destinations, claims):
    """Resolve visible and accessible profile labels without guessing a URL."""
    parts = [clean(t) for t in anchor.itertext() if t.strip()]
    text = " ".join(parts)
    labels = [anchor.get("aria-label", ""), *anchor.xpath(".//img/@alt")]
    if "aria-labelledby" in anchor.attrib:
        ids = anchor.get("aria-labelledby").split()
        if not 1 <= len(ids) <= 2 or len(set(ids)) != len(ids):
            return
        if any(len(references[key]) != 1 for key in ids):
            return
        parts_by_id = [clean(" ".join(references[key][0].itertext())) for key in ids]
        if (
            len(ids) == 2
            and sum(identity(t) in PROFILE_LABELS for t in parts_by_id) != 1
        ):
            return
        labels.extend(parts_by_id)
    # A visible full name may precede a role, a decorative icon or an action.
    # An accessible name can corroborate it, but never replace a conflicting name.
    generic = identity(text) in PROFILE_LABELS
    explicit_name = action_name(text)
    if text and not generic and not name_ok(explicit_name):
        if not name_ok(parts[0]) or any(
            name_ok(t)
            and identity(t) not in PROFILE_LABELS
            and identity(t) != identity(parts[0])
            for t in parts[1:]
        ):
            return
        explicit_name = parts[0]
    indirect = not text or generic
    names = claims
    if not indirect:
        names.add(identity(explicit_name))
    for value in labels:
        value = clean(value)
        if not value:
            continue
        if identity(value) in PROFILE_LABELS:
            generic = True
            continue
        label = action_name(value)
        label = re.sub(
            r"^(?:headshot|photograph|photo|portrait|picture) of +",
            "",
            label,
            flags=re.IGNORECASE,
        )
        if name_ok(label):
            names.add(identity(label))
        elif indirect or NEGATIVE.search(label):
            return
    if len(names) > 1 or not (names or generic):
        return
    for depth, owner in enumerate(anchor.iterancestors()):
        if depth >= 5 or owner.tag in ("main", "body"):
            break
        if owner.tag not in ("article", "li", "div", "section"):
            continue
        explicit = marked(owner)
        headings = owner.xpath(".//h2|.//h3|.//h4")
        if not headings and not explicit and owner.tag == "div":
            continue
        if len(headings) > 1 and indirect:
            return
        heading = clean(" ".join(headings[0].itertext())) if len(headings) == 1 else ""
        if names and name_ok(heading) and identity(heading) not in names:
            return
        if names and not indirect:
            return next(iter(names))
        if not _single_destination(owner, destinations):
            return
        pair = labeled_card(owner) if explicit else None
        if pair is None and heading and headings[0].getparent() is owner:
            title = headings[0].getnext()
            if (
                title is not None
                and title.tag in ("p", "span", "small")
                and not len(title)
                and not owner.xpath(".//*[@itemprop='endDate' or @itemprop='worksFor']")
                and not NEGATIVE.search(" ".join(owner.itertext()))
                and not HISTORY.search(" ".join(owner.itertext()))
                and not any(
                    name_ok(clean(t))
                    and identity(t) not in PROFILE_LABELS
                    and identity(t) != identity(heading)
                    for t in owner.itertext()
                )
            ):
                pair = (heading, title.text_content())
        if pair and (identity(pair[0]), identity(pair[1])) in pairs:
            key = identity(pair[0])
            if not names or key in names:
                return key
        return
    if names and not indirect:
        return next(iter(names))


def biography_destination(url, raw, host, domain):
    """Discard only inert URL decorations before applying the usual host/path checks."""
    raw = raw.strip(" ")
    if raw.startswith("./") and not raw.startswith(".//"):
        raw = raw[2:]
    base, sep, query = raw.partition("?")
    if (
        sep
        and base
        and len(query) <= 200
        and all(
            re.fullmatch(r"utm_(source|medium|campaign)=[a-zA-Z0-9_-]{1,48}", item)
            for item in query.split("&")
        )
    ):
        raw = base
    if raw.startswith(f"https://{host}:443/"):
        raw = f"https://{host}/" + raw.split(":443/", 1)[1]
    return target(destination(url, raw, {host}), domain)


def linked_roles(page, org, url, *, labels=None, diagnostics=None, unlinked=None):
    """Only accept an unambiguous link inside the same card or name heading."""
    doc = visible(page)
    for node in doc.xpath("//nav|//footer|//*[@inert]"):
        if node.getparent() is not None:
            node.drop_tree()
    rows = labels if labels is not None else roster_labels(page, org["name"])[0]
    pairs = {
        (identity(r["name"]), identity(r["title"]))
        for r in rows
        if r.get("method") != "embedded_team"
    }
    references = defaultdict(list)
    for node in doc.xpath("//*[@id]"):
        references[node.get("id")].append(node)
    anchors = defaultdict(set)
    rejected = set()
    owners = defaultdict(set)
    counts = diagnostics if diagnostics is not None else Counter()
    destinations = {}
    host = urlsplit(url).netloc
    excluded = False
    for anchor in doc.xpath("//h1|//h2|//h3|//a[@href]"):
        if anchor.tag != "a":
            excluded = section_excluded(clean(anchor.text_content()), excluded)
            continue
        if excluded:
            continue
        destinations[anchor] = None
        try:
            link = biography_destination(url, anchor.get("href"), host, org["domain"])
        except (ValueError, Denied):
            continue
        path = urlsplit(link).path
        if link.rstrip("/") != url.rstrip("/") and path != "/" and ".." not in path:
            destinations[anchor] = link

    for anchor, link in destinations.items():
        # A second, conflicting label still makes a shared URL ambiguous
        # even when that label failed the card's own name check.
        claims = set()
        name = profile_label(anchor, references, pairs, destinations, claims)
        if link is None:
            if name:
                rejected.add(name)
            rejected.update(claims)
            continue
        owners[link].update(claims)
        if name:
            anchors[name].add(link)
            owners[link].add(name)
    by_name = Counter(identity(i["name"]) for i in rows)
    for row in rows:
        name = identity(row["name"])
        if row.get("method") == "embedded_team":
            reason = "embedded_only"
        elif by_name[name] != 1:
            reason = "conflicting_roles"
        elif EXECUTIVE.search(row["title"]):
            reason = "executive_route"
        elif not anchors[name]:
            reason = "invalid_destination" if name in rejected else "no_attributed_link"
        elif len(anchors[name]) != 1:
            reason = "multiple_destinations"
        elif len(owners[next(iter(anchors[name]))]) != 1:
            reason = "shared_destination"
        else:
            reason = "eligible"
        counts[reason] = counts.get(reason, 0) + 1
        if reason == "no_attributed_link" and unlinked is not None:
            unlinked.append(row)
        if reason == "eligible":
            yield row, next(iter(anchors[name]))


def _profile_article(article, headings):
    """Drupal may repeat the page title outside a single staff article."""
    main = article.xpath("./header/h1")
    if len(main) != 1 or not 1 <= len(headings) <= 3:
        return
    heading = main[0]
    header = heading.getparent()
    if (
        len(article.xpath("./header")) != 1
        or len(article.xpath(".//h1")) != 1
        or HISTORY.search(header.text_content())
        or NEGATIVE.search(header.text_content())
        or article.xpath(
            'descendant-or-self::*[@data-end-date or @itemprop="endDate" or @itemprop="worksFor" or (@data-status and @data-status!="active" and @data-status!="current")]'
        )
    ):
        return
    for copy in headings:
        if copy is heading:
            continue
        if identity(copy.text_content()) != identity(heading.text_content()) or not any(
            token == "page-title" or token.endswith("-page-title")
            for token in copy.getparent().classes
        ):
            return
    fields = [
        node
        for node in article.iterdescendants()
        if isinstance(node.tag, str)
        and (
            node.get("itemprop") == "jobTitle"
            or {
                "field--name-field-profile-title",
                "field-name-field-profile-title",
            }.intersection(node.classes)
        )
    ]
    if len(fields) != 1:
        return
    field = fields[0]
    if field.xpath(
        "ancestor::aside|ancestor::footer|ancestor::nav|.//br|.//a"
    ) or field.xpath("ancestor::article[1]") != [article]:
        return
    # A title field below a different heading or a prior role is ambiguous.
    seen_heading = False
    for element in article.iter():
        if element is field:
            break
        if element is heading:
            seen_heading = True
        elif seen_heading and isinstance(element.tag, str):
            text = clean(element.text or "")
            if element.tag in ("h2", "h3", "h4", "h5", "h6") or (
                text
                and (role_ok(text) or HISTORY.search(text) or NEGATIVE.search(text))
            ):
                return
    if not seen_heading or (header.tail or "").strip():
        return
    # Multiple value wrappers may indicate simultaneous or past roles.
    if any(len(n) > 1 for n in field.iter()):
        return
    return heading, field


def _adjacent_title(h):
    title = h.getnext()
    wrapper = h.getparent()
    if (
        wrapper is not None
        and wrapper.tag in ("div", "header")
        and wrapper[0] is h
        and not (wrapper.text or "").strip()
        and not (h.tail or "").strip()
        and (
            len(wrapper) == 1
            or (
                len(wrapper) == 2
                and wrapper[1].tag == "ul"
                and all(
                    re.fullmatch("[A-Z]{2,3}", clean(item.text_content()))
                    for item in wrapper[1]
                )
            )
        )
    ):
        if (wrapper.tail or "").strip():
            return None
        title = wrapper.getnext()
    return title


def agreement(page, row):
    doc = visible(page)
    headings = doc.xpath("//h1")
    articles = [
        a
        for a in doc.xpath("//article")
        if {"node--profile", "node-profile"}.intersection(a.classes)
    ]
    if articles:
        if len(articles) != 1:
            return False
        pair = _profile_article(articles[0], headings)
        if not pair:
            return False
        h, title = pair
    else:
        if len(headings) != 1:
            return False
        h = headings[0]
        title = _adjacent_title(h)
    name = PROFILE_PREFIX.sub("", clean(" ".join(h.itertext())))
    if identity(name) != identity(row["name"]):
        return False
    prior = h.xpath("preceding::*[self::h2 or self::h3][1]")
    if (h.tail or "").strip() or (prior and HISTORY.search(prior[0].text_content())):
        return False
    if title is None or title.tag not in (
        "p",
        "div",
        "span",
        "h2",
        "h3",
        "h4",
        "strong",
    ):
        return False
    value = clean(title.text_content())
    if title.xpath(".//br"):
        # Never drop a second line that could qualify tenure or business scope.
        if (
            len(title) != 1
            or title[0].tag != "br"
            or not title.text
            or not re.fullmatch(
                r"Born in (?:19|20)[0-9]{2}", clean(title[0].tail or "")
            )
        ):
            return False
        value = clean(title.text)
    value = TITLE_PREFIX.sub("", value)
    if not (
        role_ok(row["title"])
        and not HISTORY.search(row["title"])
        and role_ok(value)
        and not NEGATIVE.search(value)
        and not HISTORY.search(value)
        and title_key(row["title"]) == title_key(value)
    ):
        return False
    left, right = identity(row["title"]), identity(value)
    if left == right:
        return "literal"
    if any(translation(key.strip(" .")) for key in (left, right)):
        return "translated"
    return "alias"


def agrees(page, row):
    return bool(agreement(page, row))


def bio_reference(page, role, org, link):
    """Read only employer-supplied sameAs evidence. Never request an external profile."""
    data = StructuredData()
    data.feed(page)
    people = [
        o
        for o in data.objects
        if o.get("@type") == "Person"
        and isinstance(o.get("name"), str)
        and identity(o["name"]) == identity(role["name"])
    ]
    if not people:
        return True, None
    if len(people) != 1:
        return False, None
    obj = people[0]
    employer = obj.get("worksFor")
    if (
        obj.get("endDate")
        or (
            obj.get("jobTitle")
            and (
                not isinstance(obj["jobTitle"], str)
                or title_key(obj["jobTitle"]) != title_key(role["title"])
            )
        )
        or (
            employer
            and (
                not isinstance(employer, dict)
                or employer.get("name") != org["name"]
                or employer.get("endDate")
            )
        )
    ):
        return False, None
    if (
        not employer
        or not obj.get("jobTitle")
        or obj.get("url") != link
        or employer.get("@type") != "Organization"
    ):
        return True, None
    refs = obj.get("sameAs", [])
    refs = refs if isinstance(refs, list) else [refs]
    keys = set()
    for url in refs:
        if not isinstance(url, str):
            continue
        match = re.fullmatch(
            r"https://(?:www\.)?linkedin\.com/in/([a-zA-Z0-9][-a-zA-Z0-9]{2,99})/?",
            url,
            re.IGNORECASE,
        )
        if match:
            keys.add(sha256(("linkedin:in:" + match[1].lower()).encode()).hexdigest())
    return len(keys) <= 1, next(iter(keys), None)


def published(page, org):
    """Published organization-level channels only. Never infer an employee's contact."""
    found = set()
    for a in visible(page).xpath("//a[@href]"):
        scheme, _, path = a.get("href").partition(":")
        if scheme.lower() not in {"mailto", "tel"}:
            continue
        value = unquote(path.partition("?")[0]).strip()
        if scheme.lower() == "mailto":
            if not re.fullmatch(
                r"(?:sales|info|business|contact|hello|partnerships|enquiries|inquiries|press)@"
                + re.escape(org["domain"]),
                value,
                re.IGNORECASE,
            ):
                continue
            kind = "email"
        else:
            context = (
                clean(a.getparent().text_content())[:220]
                if a.getparent() is not None
                else ""
            )
            if not re.search(
                r"\b(sales|call us|contact us|switchboard|main office|general inquiries|reception)\b",
                context,
                re.IGNORECASE,
            ):
                continue
            kind = "phone"
        norm = normalize(kind, value, org["country"])
        if norm:
            found.add((kind, norm))
    return sorted(found)


def staff_id(org, role, link):
    value = "|".join((org["id"], identity(role["name"]), link.rstrip("/")))
    return "bio:" + sha256(value.encode()).hexdigest()


def roster_digest(roles):
    labels = sorted(
        {(identity(row["name"]), title_key(row["title"])) for row, _ in roles}
    )
    return sha256(encoded(labels)).hexdigest() if len(labels) >= 5 else None


def sitemap_roles(site, org, url, rows, labels, outcomes):
    """The slug locates a possible page. Only the normal biography check can prove a role."""
    from .languages import fold
    from .sitemaps import choose, parse

    addr = choose(site.robots.sitemaps, url, {url}, xml=True)
    if not addr:
        return
    outcomes["profile_map_reads"] += 1
    index, values = parse(site.read(addr))
    if index:
        return
    counts = Counter(fold(label["name"]) for label in labels)
    links = defaultdict(set)
    for raw in values:
        if not raw.startswith("https://"):
            continue
        try:
            link = biography_destination(url, raw, urlsplit(url).netloc, org["domain"])
        except (Denied, ValueError):
            continue
        match = re.fullmatch(
            r"/(?:people|staff|team|leadership|bios?)/([a-zA-Z-]+)(?:[.]html)?/?",
            urlsplit(link).path,
        )
        if match and link.rstrip("/") != url.rstrip("/"):
            links[fold(match[1])].add(link)
    for row in rows:
        name = fold(row["name"])
        if counts[name] == 1 and len(links[name]) == 1:
            yield row, next(iter(links[name]))


class Staff:
    def __init__(self, source, cycle=0, backlog=None, *, renderer=None):
        org = source.organization
        url = target(source.path, org["domain"])
        budget = org.get("max_bios", 6)
        if not isinstance(budget, int) or not 0 <= budget <= 12:
            raise ValueError("Use a biography budget between 0 and 12")
        site = PublicSite(url)
        page = site.read(url)
        if renderer and renderer.enabled:
            from .tier2 import guard

            guard(page, renderer.max_html_bytes)
        self.channels = published(page, org)
        self.records = []
        self.references = {}
        self.outcomes = Counter()
        self.methods = {}
        labels, inline = roster_labels(page, org["name"])
        if renderer and renderer.enabled and not labels:
            from .tier2 import enhance

            enhanced = enhance(renderer, page, url, org, backlog)
            if enhanced is not None:
                page, summary = enhanced
                self.outcomes.update(summary)
                labels, inline = roster_labels(page, org["name"])
        self.outcomes["inline_bios"] = inline
        self.outcomes["labels"] = len(labels)
        self.link_reasons = Counter()
        unlinked = []
        roles = list(
            linked_roles(
                page,
                org,
                url,
                labels=labels,
                diagnostics=self.link_reasons,
                unlinked=unlinked,
            )
        )
        if (
            org.get("profile_sitemap") is True
            and unlinked
            and not roles
            and budget >= 2
        ):
            roles.extend(sitemap_roles(site, org, url, unlinked, labels, self.outcomes))
            budget -= self.outcomes["profile_map_reads"]
            self.outcomes["profile_map_matches"] = len(roles)
        self.digest = roster_digest(roles)
        self.outcomes["linked"] = len(roles)
        offset = cycle * budget % max(len(roles), 1)
        roles = roles[offset:] + roles[:offset]
        by_id = {staff_id(org, role, link): (role, link) for role, link in roles}
        planned = backlog.plan(list(by_id), budget) if backlog else list(by_id)[:budget]
        self.pending = dict.fromkeys(by_id, "deferred")
        self.deferred = {
            pid: (role["title"], link) for pid, (role, link) in by_id.items()
        }
        self.outcomes["deferred"] = len(by_id) - len(planned)
        for pid in planned:
            role, link = by_id[pid]
            self.deferred.pop(pid)
            try:
                self.outcomes["checked"] += 1
                bio = site.read(link)
                consistent, reference = bio_reference(bio, role, org, link)
                method = consistent and agreement(bio, role)
                if not method:
                    self.outcomes["disagreement"] += 1
                    self.pending[pid] = "disagreement"
                    continue
            except Denied as exc:
                self.outcomes["denied"] += 1
                self.pending[pid] = "denied"
                if str(exc) not in {"HTTP 404", "HTTP 301", "HTTP 302", "robots"}:
                    break
                continue
            except (OSError, ValueError, etree.Error, HTTPException):
                self.outcomes["unavailable"] += 1
                self.pending[pid] = "unavailable"
                break
            stamp = datetime.now(UTC).isoformat()
            self.methods[pid] = method
            self.pending.pop(pid)
            if reference:
                self.references[pid] = reference
            self.records.append(
                {
                    "kind": "profile",
                    "name": role["name"],
                    "title": role["title"],
                    "observed": stamp,
                    "url": link,
                    "company": org["id"],
                    "person": pid,
                    "country": org["country"],
                    "company_name": org["name"],
                    "sector": "business",
                    "domain": org["domain"],
                    "industry": org.get("industry"),
                }
            )
        self.fingerprint = sha256(encoded(self.records)).hexdigest()

    def rows(self, start):
        yield from enumerate(self.records[start:], start + 1)
