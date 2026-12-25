"""Bounded cloud-vendor and technology executive discovery, with private evidence review."""

import argparse
import hashlib
import json
import os
import re
import tempfile
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import yaml

from .contracts import PRIMARY, Settings, parse

LANDSCAPE = "https://raw.githubusercontent.com/cncf/landscape/master/landscape.yml"
WDQS = "https://query.wikidata.org/sparql"
AGENT = "ExcerptDiscovery/0.2 (https://github.com/Abdulsaboor2004/EXCERPT)"
COMPANIES = """SELECT DISTINCT ?company ?site ?industry WHERE { VALUES ?industry { wd:Q880371 wd:Q1540863 wd:Q2986369 wd:Q638608 wd:Q11661 wd:Q483639 wd:Q21157865 } ?company wdt:P452 ?industry; wdt:P169 ?ceo; wdt:P856 ?site . } LIMIT 8000"""
POSITIONS = """SELECT DISTINCT ?company ?companyLabel ?person ?personLabel ?country ?statement ?start ?precision ?rank ?ref WHERE {
 VALUES ?company { COMPANIES }
 ?company p:P169 ?statement; wdt:P17/wdt:P297 ?country; rdfs:label ?companyLabel.
 ?statement a wikibase:BestRank; ps:P169 ?person; wikibase:rank ?rank.
 ?person wdt:P31 wd:Q5; rdfs:label ?personLabel.
 FILTER (LANG(?companyLabel)="en" && LANG(?personLabel)="en")
 FILTER NOT EXISTS {?statement pq:P582 ?ended}
 FILTER NOT EXISTS {?company wdt:P576 ?closed}
 FILTER NOT EXISTS {?person wdt:P570 ?death}
 OPTIONAL {?statement pqv:P580 ?time. ?time wikibase:timeValue ?start; wikibase:timePrecision ?precision}
 BIND(EXISTS {?statement prov:wasDerivedFrom ?citation} AS ?ref)
} ORDER BY ?company ?person LIMIT 1000"""
DAY = 86400
MAX_BYTES = 6_000_000
QID = re.compile(r"Q[1-9][0-9]*")
INDUSTRY = {
    "Q880371": "Software",
    "Q1540863": "IT consulting",
    "Q2986369": "Semiconductors",
    "Q638608": "Software development",
    "Q11661": "Information technology",
    "Q483639": "Cloud computing",
    "Q21157865": "Technology",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def save(path, content):
    """Replace private outputs only after the entire response is parsed."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(content)
    os.replace(f.name, path)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode() + b"\n"


def host(url):
    try:
        parts = urlsplit(url)
        if (
            parts.scheme in ("https", "http")
            and parts.hostname
            and parts.username is None
        ):
            return parts.hostname.lower().removeprefix("www.").rstrip(".")
    except ValueError:
        pass
    return ""


def short(uri):
    return uri.rsplit("/", 1)[-1]


def unpack(raw, limit):
    bindings = json.loads(raw)["results"]["bindings"]
    if not bindings or len(bindings) >= limit:
        raise ValueError(
            "Empty or possibly truncated Wikidata result. Keep previous snapshot."
        )
    return [{k: v["value"] for k, v in row.items()} for row in bindings]


def sites(raw):
    # Ignore all other fields, especially links to third-party metadata providers.
    parsed = yaml.load(raw, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    return {
        host(item["homepage_url"])
        for section in parsed["landscape"]
        for category in section["subcategories"]
        if category["name"]
        not in ("Academic", "Nonprofit", "End User Supporter and Contributor")
        for item in category.get("items") or []
        if host(item.get("homepage_url", ""))
    }


def match_companies(seeds, catalog, domains):
    targets = catalog | set(domains)
    choices = defaultdict(set)
    for item in seeds:
        domain = host(item["site"])
        ident = short(item["company"])
        sector = short(item["industry"])
        if domain in targets and QID.fullmatch(ident) and sector in INDUSTRY:
            choices[ident].add((domain, sector))
    return {
        qid: min(
            matches,
            key=lambda x: (x[0] not in catalog, list(INDUSTRY).index(x[1]), x[0]),
        )
        for qid, matches in sorted(choices.items())
    }


def query_url(query):
    return WDQS + "?" + urlencode({"format": "json", "query": query})


def acquire(root, url):
    backoff = root / "retry-at"
    if backoff.exists() and float(backoff.read_text()) > time.time():
        raise TimeoutError("Publisher requested a delay")
    req = Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
    try:
        with build_opener(NoRedirect).open(req, timeout=50) as response:
            raw = response.read(MAX_BYTES + 1)
            if len(raw) > MAX_BYTES:
                raise ValueError("Response too large")
            return raw
    except HTTPError as exc:
        wait = exc.headers.get("Retry-After", "")
        until = time.time() + (DAY if exc.code in {401, 403} else 600)
        if wait:
            try:
                until = max(until, time.time() + float(wait))
            except ValueError:
                until = max(until, parsedate_to_datetime(wait).timestamp())
        save(backoff, str(until).encode())
        raise


def snapshot(root, domains, offline=False):
    cache = root / "snapshot.json"
    if cache.exists() and (offline or time.time() - cache.stat().st_mtime < DAY):
        data = json.loads(cache.read_bytes())
        if domains == data["domains"]:
            return data
    if offline:
        raise ValueError("Matching local snapshot missing")
    raw = acquire(root, LANDSCAPE)
    catalog = sites(raw)
    if not catalog:
        raise ValueError("Empty catalog")
    seeds = unpack(acquire(root, query_url(COMPANIES)), 8000)
    matched = match_companies(seeds, catalog, domains)
    if not 1 <= len(matched) <= 200:
        raise ValueError("Check company shard size")
    ids = " ".join("wd:" + x for x in matched)
    time.sleep(2)
    rows = unpack(acquire(root, query_url(POSITIONS.replace("COMPANIES", ids))), 1000)
    data = {
        "domains": domains,
        "catalog_hash": hashlib.sha256(raw).hexdigest(),
        "catalog_domains": len(catalog),
        "sector_companies": len({x["company"] for x in seeds}),
        "matched": matched,
        "cloud": sorted(k for k, (d, _) in matched.items() if d in catalog),
        "retrieved": datetime.now(UTC).isoformat(),
        "rows": rows,
    }
    save(cache, encoded(data))
    return data


def candidates(data, countries):
    people = defaultdict(list)
    for item in data["rows"]:
        company = short(item["company"])
        person = short(item["person"])
        if company not in data["matched"] or not QID.fullmatch(person):
            continue
        people[company, person].append(item)
    result = []
    for (company, person), items in sorted(people.items()):
        markets = sorted({i["country"] for i in items} & countries)
        if not markets:
            continue
        row = items[0]
        domain, sector = data["matched"][company]
        result.append(
            {
                "company": "wd:" + company,
                "person": "wd:" + person,
                "company_name": row["companyLabel"],
                "name": row["personLabel"],
                "markets": markets,
                "domain": domain,
                "industry": INDUSTRY[sector],
                "title": "Chief executive officer",
                "catalog": company in data["cloud"],
                "referenced": any(i["ref"] == "true" for i in items),
                "wikidata": "https://www.wikidata.org/wiki/" + company + "#P169",
                "statements": sorted({i["statement"] for i in items}),
            }
        )
    return result


def reviews(root):
    file = root / "reviews.jsonl"
    results = {}
    if file.exists():
        for line in file.read_text(encoding="utf8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            k = (row["company"], row["person"])
            if k in results:
                raise ValueError("Duplicate review")
            results[k] = row
    return results


def decide(item, review, now):
    if not review:
        return "pending", None
    if review["decision"] == "reject":
        return "conflict", None
    if review["decision"] != "confirm":
        raise ValueError("Unknown review decision")
    checked = datetime.fromisoformat(review["checked"])
    if not checked.tzinfo or not 0 <= (now - checked).total_seconds() <= 30 * DAY:
        return "expired", None
    domain = item["domain"]
    link = review["url"]
    if not (
        link.startswith("https://")
        and (host(link) == domain or host(link).endswith("." + domain))
    ):
        return "domain_mismatch", None
    if (
        review["country"] not in item["markets"]
        or review["name"] != item["name"]
        or review["company_name"] != item["company_name"]
    ):
        return "changed", None
    # Do not infer the role's start from a founding year, a page date, or an imprecise statement.
    profile = {
        k: item[k]
        for k in ("company", "person", "company_name", "name", "domain", "industry")
    }
    profile.update(
        kind="profile",
        title="Co-Chief Executive Officer" if review.get("co_ceo") else item["title"],
        seniority="c-suite",
        sector="business",
        country=review["country"],
        url=link,
        observed=checked.isoformat(),
    )
    profile["url"] = str(parse(profile).url)
    return "confirmed", profile


def review_role(source, pair, decision, country, url, co_ceo=False):
    """Record an operator decision against the exact pair in the local snapshot."""
    root = Path(source.path)
    if not url or not url.startswith("https://") or not host(url):
        raise ValueError("An HTTPS publisher page is required")
    data = snapshot(root, source.organization["domains"], offline=True)
    pool = candidates(data, set(source.organization.get("markets", PRIMARY)))
    item = next((x for x in pool if (x["company"], x["person"]) == tuple(pair)), None)
    if item is None:
        raise ValueError("No such company and person in the latest snapshot")
    now = datetime.now(UTC)
    row = {k: item[k] for k in ("person", "company", "company_name", "name")}
    row.update(
        checked=now.isoformat(),
        decision=decision,
        url=url,
        co_ceo=co_ceo,
        country=country,
    )
    status, _ = decide(item, row, now)
    if status not in {"confirmed", "conflict"}:
        raise ValueError("Review failed: " + status)
    results = reviews(root)
    results[tuple(pair)] = row
    save(root / "reviews.jsonl", b"".join(map(encoded, results.values())))


def prepare(source, offline=False, countries=None):
    root = Path(source.path)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    data = snapshot(root, source.organization["domains"], offline)
    approvals = reviews(root)
    if countries is None:
        countries = set(source.organization.get("markets", PRIMARY))
    queue = candidates(data, countries)
    if not queue:
        raise ValueError(
            "No matching roles in these markets. Inspect the input before replacing outputs."
        )
    from .leadership import reconcile, resolve

    team, automatic = reconcile(source, queue, data["retrieved"], offline)
    now = datetime.now(UTC)
    accepted = []
    for item in queue:
        review = approvals.get((item["company"], item["person"]))
        disposition, profile = resolve(item, review, now)
        item["review"] = disposition
        if review:
            item["review_url"] = review["url"]
        if profile:
            accepted.append(profile)
    counts = {
        k: data[k]
        for k in ("sector_companies", "catalog_domains", "catalog_hash", "retrieved")
    }
    counts.update(
        matched_companies=len(data["matched"]),
        cloud_matches=len(data["cloud"]),
        source_rows=len(data["rows"]),
        candidate_roles=len(queue),
        unique_candidates=len({x["person"] for x in queue}),
        decisions=dict(Counter(i["review"] for i in queue)),
        confirmed_people=len({p["person"] for p in accepted}),
        countries=dict(Counter(x["country"] for x in accepted)),
    )
    if automatic:
        counts["leadership"] = automatic
        save(root / "team.jsonl", b"".join(map(encoded, team)))
    save(root / "candidates.jsonl", b"".join(map(encoded, queue)))

    save(root / "summary.json", encoded(counts))
    return accepted, counts


def active_reviews(source):
    """Check current evidence at export time. Never perform network I/O here."""
    root = Path(source.path)
    path = root / "snapshot.json"
    if not path.exists():
        return set()
    snapshot_data = json.loads(path.read_bytes())
    if source.organization["domains"] != snapshot_data["domains"]:
        return set()
    valid = set()
    decisions = reviews(root)
    now = datetime.now(UTC)
    from .leadership import reconcile, resolve

    queue = candidates(snapshot_data, set(source.organization.get("markets", PRIMARY)))
    reconcile(source, queue, snapshot_data["retrieved"], offline=True)
    for item in queue:
        k = (item["company"], item["person"])
        _, profile = resolve(item, decisions.get(k), now)
        if profile:
            valid.add(
                (
                    *k,
                    profile["country"],
                    profile["title"],
                    profile["url"],
                    int(datetime.fromisoformat(profile["observed"]).timestamp()),
                )
            )
    return valid


class Discovery:
    def __init__(self, source):
        self.profiles, self.summary = prepare(source)
        self.fingerprint = hashlib.sha256(encoded(self.profiles)).hexdigest()

    def rows(self, start):
        yield from enumerate(self.profiles[start:], start + 1)


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--config", default="examples/discovery.toml")
    arg.add_argument("--offline", action="store_true")
    mode = arg.add_mutually_exclusive_group()
    mode.add_argument("--confirm", nargs=2, metavar=("COMPANY", "PERSON"))
    mode.add_argument("--reject", nargs=2, metavar=("COMPANY", "PERSON"))
    arg.add_argument("--country")
    arg.add_argument("--url")
    arg.add_argument("--co-ceo", action="store_true")
    args = arg.parse_args()
    config = Settings.read(args.config)
    source = next(s for s in config.sources if s.driver == "discovery")
    if args.confirm or args.reject:
        try:
            review_role(
                source,
                args.confirm or args.reject,
                "confirm" if args.confirm else "reject",
                args.country,
                args.url,
                args.co_ceo,
            )
        except (ValueError, FileNotFoundError) as error:
            arg.error(str(error))
        args.offline = True
    print(json.dumps(prepare(source, args.offline, config.countries)[1], indent=2))
