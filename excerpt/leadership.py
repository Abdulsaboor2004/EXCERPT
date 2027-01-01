"""Collect bounded, employer-published team rosters and reconcile executive claims."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from lxml import etree, html

from .discovery import DAY, encoded, host, save
from .languages import (
    HEADINGS,
    HISTORICAL,
    INACTIVE,
    ROLE_PREFIX,
    TRANSLATIONS,
    translation,
)

ROLE = re.compile(
    "^" + ROLE_PREFIX + "|"
    r"^(?:(?:co[- ]?)?founder|(?:co[- ]?)?chief\b|(?:co[- ]?)?c[a-z]{1,3}o\b|"
    r"(?:executive |senior |group |global |regional )?(?:vice president|president|director|head of|team lead\b|project manager\b|sales director\b|general manager|managing partner|managing director)|"
    r"[se]?vp\b|general counsel|(?:senior |staff |principal )?(?:software |product |engineering |sales |marketing )?(?:engineer|manager|designer)|"
    r"(?:senior |enterprise |strategic )?(?:account (?:executive|manager)|(?:sales|business) development representative|sales representative|solutions engineer)\b|"
    r"(?:lead |senior |staff |principal )?(?:(?:back[- ]?end|front[- ]?end|full[- ]?stack(?: software)?|software|data|platform|devops) (?:engineer|developer)|software engineering manager|tech lead)\b|"
    r"(?:executive )?chair(?:man|woman|person)?\b)",
    re.IGNORECASE,
)
# A regional/divisional CEO, former CEO or assistant to a CEO is not the group's CEO.
CEO = re.compile(
    r"(?:(?:(?:co[- ]?)?founder|president|chair(?:man|woman|person)?)\s*(?:,|&|and)\s*)?"
    r"(?P<shared>co[- ]?)?(?:ceo|chief executive officer(?: \(ceo\))?)"
    r"(?:\s*(?:,|&|and)\s*(?:(?:co[- ]?)?founder|president|chair(?:man|woman|person)?))?\.?",
    re.IGNORECASE,
)
NEGATIVE = re.compile(
    rf"\b(?:{HISTORICAL}|{INACTIVE})\b|"
    r"\b(former|previously|past|retired|incoming|outgoing|elect|interim|acting|until|was|ex|served|prior|emeritus|previous|departed)\b",
    re.IGNORECASE,
)
NON_NAME = re.compile(
    r"\b(team|board|leadership|executives?|meet|about|bio|profile|view|read|more|management|learn|contact|director|chairman|our|careers|investors?|company|founder|chief|president|ceo|officer|officers|sales|product|engineering|marketing|software)\b",
    re.IGNORECASE,
)
HISTORY = re.compile(
    rf"\b(?:{HISTORICAL}|{INACTIVE})\b|"
    r"\b(?:former|alumni|past|previous|advisors?|advisory|investors?|testimonials?|customers?|board of directors|supervisory board|history)\b",
    re.IGNORECASE,
)


def clean(value):
    return " ".join(unicodedata.normalize("NFC", value).split())


def identity(value):
    return clean(value).replace("’", "'").casefold()


def name_ok(name):
    words = name.split()
    return (
        2 <= len(words) <= 6
        and len(name) <= 90
        and not NON_NAME.search(name)
        and identity(name) not in TRANSLATIONS
        and not ROLE.match(name)
        and not NEGATIVE.search(name)
        and all(
            re.fullmatch(r"[^\W\d_][^\W\d_.'’\-]*[.']?|[^\W\d_]+(?:[-'’][^\W\d_]+)+", w)
            for w in words
        )
        and sum(w[0].isupper() for w in words) >= 2
    )


def role_ok(role):
    if len(role) <= 100 and translation(identity(role)) and not NEGATIVE.search(role):
        return True
    return (
        len(role) <= 100
        and ROLE.match(role)
        and not NEGATIVE.search(role)
        and not re.search(
            r"(?:[!?;@]|\. |\b(?:is|has|joined|since|at|of the board)\b)",
            role,
            re.IGNORECASE,
        )
    )


def card(parts, company):
    if (
        len(parts) >= 2
        and re.fullmatch(r"C[A-Z]{1,3}O " + re.escape(company), parts[0], re.IGNORECASE)
        and name_ok(parts[1])
    ):
        return parts[1], parts[0].split()[0]
    if len(parts) < 2 or not name_ok(parts[0]):
        return
    name, role = parts[:2]
    # Some management listings place the current position after academic details.
    dated = re.compile(
        r"^(CEO|Chief Executive Officer) of "
        + re.escape(company)
        + r" since ((?:19|20)\d\d)\.$",
        re.IGNORECASE,
    )
    for line in parts[1:5]:
        match = dated.fullmatch(line)
        if (
            match
            and int(match[2]) <= datetime.now(UTC).year
            and all(
                re.match(r"^(?:Male,|Female,|Born |Master of |Bachelor of |MSc|PhD)", p)
                for p in parts[1 : parts.index(line)]
            )
        ):
            return name, match[1]
    if role_ok(role) and not (
        role.lower().startswith("ceo ") and not CEO.fullmatch(role)
    ):
        return name, role


def embedded_team(doc, company):
    """Read one bounded, employer-bound Next.js roster. Never evaluate scripts."""
    scripts = doc.xpath('//script[@id="__NEXT_DATA__"]')
    if len(scripts) != 1 or not company:
        return
    script = scripts[0]
    text = script.text or ""
    if (
        script.get("type") != "application/json"
        or "src" in script.attrib
        or script.xpath(
            'ancestor-or-self::*[@hidden or @aria-hidden="true" or self::template or self::noscript or self::form or self::footer or self::nav]'
        )
        or len(text.encode()) > 262144
        or any(HISTORY.search(h.text_content()) for h in doc.xpath("//h1|//h2|//h3"))
    ):
        return
    try:
        props = json.loads(text)["props"]["pageProps"]
        employer = props["company"]
        people = props["teamMembers"]
        if not isinstance(employer["name"], str) or identity(
            employer["name"]
        ) != identity(company):
            return
    except (TypeError, KeyError, ValueError, RecursionError):
        return
    if not isinstance(people, list) or len(people) > 200:
        return
    for person in people:
        if (
            isinstance(person, dict)
            and not person.get("endDate")
            and person.get("isCurrent", True) is True
            and person.get("active", True) is True
            and person.get("status", "active") in ("active", "current")
            and not person.get("former")
            and not person.get("hidden")
            and "worksFor" not in person
            and "company" not in person
        ):
            yield person.get("name"), person.get("jobTitle")


PROFILE_LABELS = {
    "view profile",
    "read profile",
    "view full profile",
    "read full profile",
    "view full biography",
    "read full biography",
    "read bio",
    "read full bio",
    "view bio",
    "view full bio",
    "read biography",
    "view biography",
    "biography",
    "zum profil",
    "voir le profil",
    "ver perfil",
    "bekijk profiel",
    "zobacz profil",
    "vedi profilo",
}


def marked(node):
    return node.tag in ("article", "div", "li", "section") and (
        "data-team-member" in node.attrib
        or bool({"team-member", "person-card", "staff-card"}.intersection(node.classes))
    )


def labeled_card(node):
    """Return a pair for explicit fields, False for conflicts and None for ordinary cards."""
    if node.get("data-end-date") or node.get(
        "data-status", "active"
    ).casefold() not in ("active", "current"):
        return False
    names, titles = [], []
    for field in node.iterdescendants():
        if not isinstance(field.tag, str):
            continue
        if marked(field) or field.get("itemprop") in ("worksFor", "endDate"):
            return False
        if "data-member-name" in field.attrib or {
            "member-name",
            "person-name",
            "team-member__name",
        }.intersection(field.classes):
            names.append(field)
        if "data-job-title" in field.attrib or {
            "job-title",
            "person-role",
            "team-member__role",
        }.intersection(field.classes):
            titles.append(field)
    if not names and not titles:
        return None
    # A conventional heading and role paragraph may have only one explicit class.
    if not names:
        names = node.xpath("./h2|./h3|./h4")
    if not titles:
        titles = node.xpath("./p")
    text = " ".join(node.itertext())
    if (
        len(names) != 1
        or len(titles) != 1
        or HISTORY.search(text)
        or NEGATIVE.search(text)
    ):
        return False
    name, title = (clean(" ".join(f.itertext())) for f in (names[0], titles[0]))
    if any(
        name_ok(clean(t))
        and identity(t) not in PROFILE_LABELS
        and identity(t) != identity(name)
        for t in node.itertext()
    ):
        return False
    return (name, title) if name_ok(name) and role_ok(title) else False


def section_excluded(heading, previous):
    """A person's name heading does not reset a historical section."""
    if HISTORY.search(heading):
        return True
    if re.search(
        rf"\b(?:{HEADINGS})\b|"
        r"\b(leadership|executives?|management|our team|meet the team|team members)\b",
        heading,
        re.IGNORECASE,
    ):
        return False
    return previous


def staff_table(table):
    """Only accept flat rosters with explicit name and position columns."""
    if table.xpath(
        ".//table|.//*[@rowspan or @colspan or @itemscope or @itemprop='endDate' or @itemprop='worksFor']"
    ):
        return
    rows = table.xpath("./tr|./thead/tr|./tbody/tr")
    if not 2 <= len(rows) <= 501:
        return
    caption = clean(" ".join(table.xpath("./caption//text()")))
    if HISTORY.search(caption) or NEGATIVE.search(caption):
        return
    headers = [clean(c.text_content()).casefold() for c in rows[0].xpath("./th")]
    names = [
        i
        for i, h in enumerate(headers)
        if h in {"name", "full name", "employee", "team member"}
    ]
    titles = [
        i
        for i, h in enumerate(headers)
        if h in {"position", "job title", "title", "role"}
    ]
    if (
        len(names) != 1
        or len(titles) != 1
        or len(headers) != len(rows[0])
        or any(HISTORY.search(h) or NEGATIVE.search(h) for h in headers)
    ):
        return
    candidates = []
    counts = {}
    for row in rows[1:]:
        cells = row.xpath("./td|./th")
        if len(cells) != len(headers) or row.xpath(
            "@inert|.//br|.//li|.//article|.//*[@hidden or @inert]"
        ):
            continue
        # Rich-text editors often put a single paragraph inside each cell.
        # Never join separate paragraphs into one name or job.
        if any(
            cell.xpath(".//p")
            and (
                len(cell) != 1
                or cell[0].tag != "p"
                or (cell.text or "").strip()
                or (cell[0].tail or "").strip()
                or cell[0].xpath(".//p")
            )
            for cell in cells
        ):
            continue
        name, title = [
            clean(" ".join(cells[i].itertext())) for i in (names[0], titles[0])
        ]
        key = identity(name)
        counts[key] = counts.get(key, 0) + 1
        text = " ".join(row.itertext())
        if (
            row.get("data-status", "current").casefold() in {"active", "current"}
            and not row.get("data-end-date")
            and not HISTORY.search(text)
            and not NEGATIVE.search(text)
        ):
            candidates.append((name, title))
    for name, title in candidates:
        if counts[identity(name)] == 1:
            yield name, title


def extract(page, company, *, include_embedded=False):
    """Pair short labels only inside one card. Never join a name to page-wide text."""
    doc = html.fromstring(
        page.encode(), parser=html.HTMLParser(encoding="utf-8", no_network=True)
    )
    pairs = {}

    def add(name, title, method):
        if not isinstance(name, str) or not isinstance(title, str):
            return
        name, title = clean(name), clean(title)
        if name_ok(name) and role_ok(title):
            pairs[identity(name), identity(title)] = {
                "name": name,
                "title": title,
                "method": method,
            }

    if doc.tag in {
        "script",
        "style",
        "template",
        "svg",
        "form",
        "noscript",
        "nav",
        "footer",
    }:
        return []
    if include_embedded:
        for name, title in embedded_team(doc, company):
            add(name, title, "embedded_team")
    for text in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            continue
        objects = value.get("@graph", [value]) if isinstance(value, dict) else value
        if not isinstance(objects, list):
            continue
        for obj in objects:
            if not isinstance(obj, dict) or obj.get("endDate"):
                continue
            if obj.get("@type") == "Organization" and obj.get("name") == company:
                employees = obj.get("employee", [])
                for person in employees if isinstance(employees, list) else [employees]:
                    if (
                        isinstance(person, dict)
                        and person.get("@type") == "Person"
                        and not person.get("endDate")
                        and "worksFor" not in person
                    ):
                        add(
                            person.get("name"),
                            person.get("jobTitle"),
                            "organization_employee",
                        )
            if obj.get("@type") != "Person":
                continue
            org = obj.get("worksFor")
            if (
                isinstance(org, dict)
                and org.get("@type") == "Organization"
                and org.get("name") == company
                and not obj.get("endDate")
                and not org.get("endDate")
            ):
                add(obj.get("name"), obj.get("jobTitle"), "jsonld")

    for node in doc.xpath(
        "//script|//style|//template|//svg|//form|//noscript|//nav|//footer|//*[@hidden or @aria-hidden='true']"
    ):
        if node is doc:
            return []
        if node.getparent() is not None:
            node.drop_tree()
    # A publisher may label a compound given name as a first name. It is
    # insufficient identity evidence, even when both words are capitalized.
    for node in doc.xpath(
        '//*[@class="prenom" or @class="first-name" or @class="voornaam"]'
    ):
        if node is doc:
            return []
        if node.getparent() is not None and len(node) == 0:
            node.drop_tree()
    # Only consider the closest block with a plausible title. Do not pair siblings
    # belonging to distinct people, or use a biography paragraph as a title.
    # Never let a generic ancestor or child reassemble a conflicting marked card.
    labeled = {}
    covered = set()
    for node in doc.iter():
        if node not in covered and marked(node):
            pair = labeled_card(node)
            if pair is not None:
                labeled[node] = pair
                covered.update(node.iter())
                covered.update(node.iterancestors())
    excluded = False
    for node in doc.iter():
        if node.tag in ("h1", "h2", "h3"):
            heading = clean(node.text_content())
            excluded = section_excluded(heading, excluded)
        if excluded:
            continue
        if node.tag == "table" and node.xpath(
            "./thead/tr/th|./tr[1]/th[2]|./tbody/tr[1]/th[2]"
        ):
            # Explicit column semantics take precedence over generic two-cell cards.
            if node not in covered and not node.xpath(
                "ancestor::table|ancestor-or-self::*[@inert or @itemscope]"
            ):
                for name, title in staff_table(node):
                    add(name, title, "staff_table")
            covered.update(node.iter())
            continue
        if node in covered:
            if labeled.get(node):
                add(*labeled[node], "labeled_card")
            continue
        if node.tag in ("h2", "h3", "h4") and node.getparent() is not None:
            # A short role label directly under a name may precede a longer biography.
            parent = node.getparent()
            label = node.getnext()
            if (
                parent.tag in ("div", "li", "article")
                and len(parent) >= 3
                and label is not None
                and label.tag == "p"
                and not (node.tail or "").strip()
                and not len(label)
                and len(parent.xpath(".//h2|.//h3|.//h4")) == 1
                and not parent.xpath("ancestor-or-self::*[@itemscope]")
                and not HISTORY.search(label.text_content())
                and not parent.xpath(".//*[@itemprop='endDate']")
            ):
                name = " ".join(node.itertext())
                title = label.text_content()
                if pairs.get((identity(name), identity(title)), {}).get("method") in (
                    None,
                    "embedded_team",
                ):
                    add(name, title, "heading_label")
        if node.tag in ("li", "article"):
            headings = node.xpath(".//h2|.//h3|.//h4")
            if len(headings) == 1 and headings[0].getparent() is node:
                label = headings[0].getprevious()
                if (
                    label is not None
                    and label.tag in ("p", "span", "small")
                    and not len(label)
                    and not (label.tail or "").strip()
                ):
                    title = clean(label.text_content())
                    if role_ok(title) and not HISTORY.search(title):
                        add(" ".join(headings[0].itertext()), title, "role_first")
                        continue
        if node.tag == "dt":
            title = node.getnext()
            if (
                title is not None
                and title.tag == "dd"
                and not (title.getnext() is not None and title.getnext().tag == "dd")
            ):
                add(" ".join(node.itertext()), " ".join(title.itertext()), "definition")
            continue
        if (node.get("itemtype") or "").rstrip("/") in (
            "https://schema.org/Person",
            "http://schema.org/Person",
        ):
            names = node.xpath('.//*[@itemprop="name"]')
            titles = node.xpath('.//*[@itemprop="jobTitle"]')
            if len(names) == len(titles) == 1 and not node.xpath(
                './/*[@itemscope or @itemprop="worksFor" or @itemprop="endDate"]'
            ):
                add(
                    " ".join(names[0].itertext()),
                    " ".join(titles[0].itertext()),
                    "microdata",
                )
            continue
        if node.tag not in {
            "div",
            "li",
            "section",
            "article",
            "button",
            "a",
            "figure",
            "figcaption",
            "tr",
        }:
            continue
        if len(node) < 2 or len(node) > 10:
            continue
        if node.xpath(
            './/*[@itemtype="https://schema.org/Person" or @itemtype="http://schema.org/Person"]'
        ):
            continue
        if (
            len(node) == 2
            and node[0].tag in ("h2", "h3", "h4", "strong", "td", "th")
            and node[1].tag in ("p", "span", "td", "small", "h4")
            and not (node.text or "").strip()
            and not (node[0].tail or "").strip()
            and not (node[1].tail or "").strip()
            and all(
                el.tag in ("span", "strong", "a", "em", "b", "i")
                for kid in node
                for el in kid.iterdescendants()
            )
        ):
            parts = [clean(" ".join(kid.itertext())) for kid in node]
            pair = card(parts, company)
            if pair and not HISTORY.search(parts[1]):
                add(*pair, "card")
                continue
        parts = []
        for text in node.itertext():
            if text.strip():
                parts.append(clean(text))
                if len(parts) > 10:
                    break
        if len(parts) > 10 or len(parts) < 2:
            continue
        # Larger wrappers can contain adjacent staff cards.
        if any(
            name_ok(s)
            for s in parts[2:]
            if len(s) < 90
            and not ROLE.match(s)
            and not s.startswith(("Master of ", "Bachelor of "))
        ):
            continue
        if any(HISTORY.search(s) or NEGATIVE.search(s) for s in parts[:2]):
            continue
        if any(
            child.tag in ("section", "article", "li", "tr", "figure") for child in node
        ):
            continue
        if (
            sum(
                bool(
                    re.search(
                        r"(?:^|[-_ ])(?:card|member|person)(?:$| )",
                        child.get("class", ""),
                        re.IGNORECASE,
                    )
                )
                for child in node
                if isinstance(child.tag, str)
            )
            > 1
        ):
            continue
        pair = card(parts, company)
        if pair:
            add(*pair, "card")
    return sorted(pairs.values(), key=lambda x: (x["name"], x["title"]))


def target(url, domain):
    """Only explicit, operator-selected public HTML pages on the employer domain."""
    p = urlsplit(url)
    if (
        not domain
        or not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", domain)
        or not (host(url) == domain or host(url).endswith("." + domain))
        or p.scheme != "https"
        or p.port not in (443, None)
        or p.fragment
        or p.query
        or "\\" in url
        or not url.isascii()
        or re.search(r"[\x00-\x20]", url)
    ):
        raise ValueError("Invalid employer page for " + domain)
    return url


def team_link(page, home):
    """Follow at most one clear navigation link. Never probe guessed paths."""
    doc = html.fromstring(
        page.encode(), parser=html.HTMLParser(encoding="utf-8", no_network=True)
    )
    options = []
    for anchor in doc.xpath("//a[@href]"):
        label = identity(anchor.text_content())
        if not re.fullmatch(
            r"(?:(?:meet|about) )?(?:(?:our|the) )?(?:management|leadership|executives?|executive team|management team|leadership team|team|about us|about|company)",
            label,
        ):
            continue
        try:
            link = urljoin(home, anchor.get("href"))
            dest = urlsplit(link)
            if (
                dest.scheme != "https"
                or dest.netloc != urlsplit(home).netloc
                or dest.fragment
                or dest.query
            ):
                continue
            if not re.fullmatch(
                r"/(?:[a-zA-Z0-9_-]+/){0,4}(?:about(?:-us)?|company|(?:our-)?team|(?:executive-)?leadership|(?:management|leadership|executive)-team|management|executives)(?:\.html)?/?",
                dest.path,
            ):
                continue
        except ValueError:
            continue
        options.append((label in {"about us", "about", "company"}, len(link), link))
    return min(options)[2] if options else None


def collect(job):
    from .sources import Denied, fetch

    domain, url, company = job
    record = {"domain": domain, "url": url, "company_name": company, "roles": []}
    try:
        if not urlsplit(url).path.strip("/"):

            def follow(homepage):
                link = team_link(homepage, url)
                if link:
                    record["url"] = link
                return link

            page = fetch(url, follow)
        else:
            page = fetch(url)
        record["digest"] = sha256(page.encode()).hexdigest()
        record["roles"] = extract(page, company)
        record["status"] = "ok" if record["roles"] else "no_cards"
    except Denied as error:
        record["status"] = str(error)
    except (OSError, ValueError, HTTPException, etree.Error) as error:
        record["status"] = type(error).__name__
    record["seed"] = url
    record["checked"] = datetime.now(UTC).isoformat()
    return record


def age(now, value):
    return (now - datetime.fromisoformat(value)).total_seconds()


def rosters(source, queue, offline):
    pages = source.organization.get("leadership", {})
    if not pages:
        return {}
    if len({urlsplit(url).hostname for url in pages.values()}) != len(pages):
        raise ValueError("Only one roster per host")
    if len(pages) > 32:
        raise ValueError("Limit leadership shards to 32 employer domains")
    path = Path(source.path) / "leadership.json"
    previous = json.loads(path.read_bytes()) if path.exists() else {}
    employers = defaultdict(set)
    for item in queue:
        employers[item["domain"]].add((item["company"], item["company_name"]))
    jobs = []
    now = datetime.now(UTC)
    results = {}
    for domain, url in pages.items():
        target(url, domain)
        if len(employers[domain]) != 1:
            continue
        _, company = next(iter(employers[domain]))
        prior = previous.get(domain)
        if (
            prior
            and prior["seed"] == url
            and prior["domain"] == domain
            and (
                prior["url"] == url
                or (
                    not urlsplit(url).path.strip("/")
                    and urlsplit(prior["url"]).netloc == urlsplit(url).netloc
                )
            )
            and prior["company_name"] == company
            and 0 <= age(now, prior["checked"]) < (7 * DAY if offline else DAY)
        ):
            results[domain] = prior
        elif not offline:
            jobs.append((domain, url, company))
    if jobs:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for record in pool.map(collect, jobs):
                results[record["domain"]] = record
        save(path, encoded(results))
    return results


def reconcile(source, queue, retrieved, offline):
    """Build the same evidence for ingestion and export without modifying reviews."""
    if not source.organization.get("leadership"):
        return [], {}
    pages = rosters(source, queue, offline)
    now = datetime.now(UTC)
    team = []
    by_domain = defaultdict(list)
    for item in queue:
        by_domain[item["domain"]].append(item)
    for domain, record in sorted(pages.items()):
        pool = by_domain[domain]
        executives = [r for r in record["roles"] if CEO.fullmatch(r["title"])]
        for item in pool:
            item["automation"] = "unresolved"
            if not 0 <= age(now, retrieved) < 7 * DAY:
                item["automation"] = "stale_snapshot"
            elif len(executives) > 1 or len(item["markets"]) != 1:
                item["automation"] = "ambiguous"
            elif len(executives) == 1:
                role = executives[0]
                matching = [
                    i for i in pool if identity(i["name"]) == identity(role["name"])
                ]
                if item not in matching:
                    item["automation"] = "conflict"
                elif (
                    len(matching) != 1
                    or sum(
                        identity(r["name"]) == identity(item["name"])
                        for r in record["roles"]
                    )
                    != 1
                ):
                    item["automation"] = "ambiguous"
                else:
                    item["automation"] = "corroborated"
                    item["employer_evidence"] = {
                        "url": record["url"],
                        "checked": record["checked"],
                        "title": role["title"],
                        "co_ceo": bool(CEO.fullmatch(role["title"])["shared"]),
                    }
        for role in record["roles"]:
            matches = [i for i in pool if identity(i["name"]) == identity(role["name"])]
            row = dict(
                role,
                company=pool[0]["company"],
                company_name=record["company_name"],
                domain=domain,
                url=record["url"],
                observed=record["checked"],
                status="employer_only",
            )
            if len(matches) == 1:
                row["status"] = matches[0]["automation"]
                if row["status"] == "corroborated":
                    row.update(
                        person=matches[0]["person"], wikidata=matches[0]["wikidata"]
                    )
            team.append(row)
    return team, {
        "pages": len(pages),
        "page_results": dict(Counter(p["status"] for p in pages.values())),
        "team_roles": len(team),
        "checks": dict(Counter(i["automation"] for i in queue if "automation" in i)),
    }


def resolve(item, review, now):
    from .discovery import decide

    status, profile = decide(item, review, now)
    check = item.get("automation")
    if status == "conflict" or check == "conflict":
        return "conflict", None
    if check != "corroborated" or status not in ("pending", "expired"):
        return status, profile
    evidence = item["employer_evidence"]
    auto = dict(
        evidence,
        decision="confirm",
        country=item["markets"][0],
        name=item["name"],
        company_name=item["company_name"],
    )
    return decide(item, auto, now)
