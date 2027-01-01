"""On-demand organization research. No professional records or signal writes."""

import asyncio
import gzip
import json
import re
import sqlite3
import time
import unicodedata
import zlib
from contextlib import closing
from datetime import datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from lxml import etree

from . import qualify, sources
from .companies import DOMAIN
from .coverage import directory_kind
from .languages import ABOUT, TEAM, fold
from .navigation import destination

GAZETTE = "https://www.thegazette.co.uk"
INDEX = "https://index.commoncrawl.org/collinfo.json"
ATOM = "{http://www.w3.org/2005/Atom}"
PORTALS = {
    "stretto": "cases.stretto.com/public/",
    "kroll": "restructuring.ra.kroll.com",
    "verita": "www.veritaglobal.net",
    "epiq": "dm.epiq11.com",
    "gazette": "www.thegazette.co.uk/notice/",
    "gleif": "search.gleif.org",
    "courtlistener": "www.courtlistener.com/docket/",
    "opencorporates": "opencorporates.com/companies/",
    "ror": "ror.org",
    "brreg": "virksomhet.brreg.no",
    "sirene": "annuaire-entreprises.data.gouv.fr",
    "yc": "www.ycombinator.com/companies/",
    "hub71": "www.hub71.com",
    "company_releases": "www.prnewswire.com/news-releases/",
}
MAX_INDEX_BYTES = 128 * 1024**2


def company_name(value):
    value = unicodedata.normalize("NFKC", value).strip()
    if not (
        re.fullmatch(r"[\w .,&’'()+-]{2,120}", value)
        and any(c.isalpha() for c in value)
    ):
        raise ValueError("Supply a company name without search operators")
    return " ".join(value.split())


def domain_name(value):
    domain = value.lower().removeprefix("www.")
    if (
        len(domain) > 249
        or not DOMAIN.fullmatch(domain)
        or domain.endswith((".localhost", ".local", ".internal", ".onion"))
    ):
        raise ValueError("Expected a public company domain")
    return domain


def manual_search(company, domain=None):
    queries = {key: f'site:{scope} "{company}"' for key, scope in PORTALS.items()}
    if domain:
        queries["leadership"] = f'site:{domain} "{company}" "leadership"'
        queries["company_news"] = f'site:{domain} "{company}" "press release"'
    return {
        k: "https://www.google.com/search?" + urlencode({"q": v})
        for k, v in queries.items()
    }


def directory(path, company, domain):
    """Read just the directory snapshot. Keep its attribution with each observation."""
    with closing(
        sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    ) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        source = directory_kind(db)
        db.row_factory = sqlite3.Row
        db.create_function("casefold", 1, str.casefold)
        rows = db.execute(
            """
            SELECT o.name,o.domain,o.country,o.region,o.url,i.attribution
            FROM observations o JOIN imports i USING(region)
            WHERE instr(casefold(o.name),?)>0 AND (? IS NULL OR o.domain=?)
            ORDER BY casefold(o.name)=? DESC, length(o.name), o.domain,o.region
            LIMIT 10""",
            (company.casefold(), domain, domain, company.casefold()),
        )
        return {"source": source, "candidates": [dict(row) for row in rows]}


def notices(body, company):
    """Only retain exact corporate titles, notice references, dates and type codes."""
    raw = body.encode()
    if len(raw) > sources.MAX_PAGE or b"<!DOCTYPE" in raw or b"\0" in raw:
        raise ValueError("Invalid feed")
    root = etree.fromstring(
        raw,
        parser=etree.XMLParser(
            encoding="utf-8", resolve_entities=False, no_network=True
        ),
    )
    if root.tag != ATOM + "feed":
        raise ValueError("Unexpected feed")
    found = {}
    entries = root.findall(ATOM + "entry")
    for entry in entries[:10]:
        code = entry.findtext("{*}notice-code", "")
        title = entry.findtext(ATOM + "title", "")
        published = entry.findtext(ATOM + "published", "")
        if (
            not re.fullmatch(r"24[0-9]{2}", code)
            or " ".join(title.split()).casefold() != company.casefold()
        ):
            continue
        try:
            date = datetime.fromisoformat(published).date().isoformat()
        except ValueError:
            continue
        for link in entry.findall(ATOM + "link"):
            url = link.get("href", "")
            if re.fullmatch(re.escape(GAZETTE) + r"/notice/[0-9]{1,12}", url):
                found[url] = {
                    "url": url,
                    "code": code,
                    "published": date,
                }
                break
    return {"reviewed": min(10, len(entries)), "references": list(found.values())}


def gazette(company):
    # A fixed API route with encoded parameters. PublicSite.read stays query-free
    # for arbitrary navigation links.
    path = "/all-notices/notice/data.feed?" + urlencode(
        {"categorycode": "24", "text": f'"{company}"', "results-page-size": 10}
    )
    site = sources.PublicSite(GAZETTE + "/")
    if site.delay > 30 or not site.robots.can_fetch(GAZETTE + path, sources.AGENT):
        raise sources.Denied("robots")
    time.sleep(site.delay)
    body = sources.get(site.host, path, site.ip)
    if sources.challenged(body):
        raise sources.Denied("challenge")
    return {"status": "ok", "source": GAZETTE + path, **notices(body, company)}


def collections():
    """Fetch release identifiers directly, without sending the company or domain."""
    raw = sources.PublicSite(INDEX).read(INDEX)
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Invalid index catalog")
    releases = {
        row["id"]
        for row in rows
        if isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and re.fullmatch(r"CC-MAIN-[0-9]{4}-[0-9]{2}", row["id"])
    }
    if not releases:
        raise ValueError("No supported index releases")
    return {
        "source": INDEX,
        "status": "ok",
        "releases": sorted(releases, reverse=True)[:10],
    }


def corporate_url(raw, domain):
    if not isinstance(raw, str) or not raw.startswith("https://"):
        return None
    try:
        url = destination(raw, raw, {domain, "www." + domain})
    except (sources.Denied, ValueError):
        return None
    parts = urlsplit(url).path.strip("/").split("/")
    if len(parts) > 1 and re.fullmatch(
        r"[a-z]{2}(?:-[a-z]{2})?", parts[0], re.IGNORECASE
    ):
        parts = parts[1:]
    if len(parts) == 2 and fold(parts[0]) in ABOUT:
        parts = parts[1:]
    if len(parts) == 1 and (fold(parts[0]) in ABOUT or TEAM.fullmatch(fold(parts[0]))):
        return url
    return None


def common_crawl(path, domain):
    """Stream a bounded local CDXJ or CDX JSON-lines subset. No WARC downloads."""
    if not path.is_file() or path.stat().st_size > MAX_INDEX_BYTES:
        raise ValueError("Expected a local index subset up to 128 MiB")
    opener = gzip.open if path.suffix == ".gz" else open
    try:
        with opener(path, "rb") as stream:
            return scan_index(stream, domain)
    except (EOFError, gzip.BadGzipFile, zlib.error) as exc:
        raise ValueError("Invalid compressed index") from exc


def scan_index(stream, domain):
    latest = {}
    invalid = 0
    scanned = 0
    size = 0
    truncated = False
    while line := stream.readline(65537):
        size += len(line)
        if size > MAX_INDEX_BYTES:
            raise ValueError("Index exceeds 128 MiB uncompressed")
        if len(line) > 65536:
            raise ValueError("Index row exceeds 64 KiB")
        scanned += 1
        try:
            stamp = None
            if not line.lstrip().startswith(b"{"):
                _, stamp, line = line.split(b" ", 2)
                stamp = stamp.decode("ascii")
            row = json.loads(line)
            if not isinstance(row, dict):
                invalid += 1
                continue
            if str(row.get("status")) != "200" or row.get("mime") != "text/html":
                continue
            url = corporate_url(row.get("url"), domain)
            if not url:
                continue
            stamp = stamp or row.get("timestamp")
            if not isinstance(stamp, str) or not re.fullmatch("[0-9]{14}", stamp):
                raise ValueError
            datetime.strptime(stamp, "%Y%m%d%H%M%S")
            if len(latest) < 100 or url in latest:
                latest[url] = max(latest.get(url, ""), stamp)
            else:
                truncated = True
        except (ValueError, RecursionError):
            invalid += 1
    return {
        "scanned": scanned,
        "truncated": truncated,
        "invalid": invalid,
        "historical_pages": [
            {"url": url, "timestamp": latest[url]} for url in sorted(latest)
        ],
    }


def measure(action):
    with sources.count_requests() as counts:
        try:
            result = action()
        except sources.Denied as exc:
            result = {"status": str(exc)}
        except (HTTPException, OSError, ValueError, etree.Error) as exc:
            result = {"status": type(exc).__name__}
        return {**result, "requests": counts["requests"]}


async def scheduled(jobs):
    """Crawlee owns the bounded queue only. EXCERPT owns every HTTP request."""
    from crawlee import ConcurrencySettings
    from crawlee.crawlers import BasicCrawler
    from crawlee.storage_clients import MemoryStorageClient

    results = {}

    async def handle(context):
        name, action = jobs[context.request.url]
        results[name] = await asyncio.to_thread(measure, action)

    crawler = BasicCrawler(
        request_handler=handle,
        storage_client=MemoryStorageClient(),
        concurrency_settings=ConcurrencySettings(
            max_concurrency=1, desired_concurrency=1
        ),
        max_requests_per_crawl=len(jobs),
        max_request_retries=0,
        request_handler_timeout=timedelta(minutes=12),
        use_session_pool=False,
        retry_on_blocked=False,
        configure_logging=False,
        abort_on_error=True,
    )
    await crawler.run(list(jobs))
    if len(results) != len(jobs):
        raise RuntimeError("Incomplete research queue")
    return results


def arguments(parser):
    parser.add_argument("company", type=company_name)
    parser.add_argument("--domain", type=domain_name)
    parser.add_argument("--directory", action="append", type=Path, default=[])
    parser.add_argument(
        "--source-pdf",
        type=Path,
        help="Review a permitted local PDF for source domains",
    )
    parser.add_argument(
        "--crawl-indexes", action="store_true", help="List recent Common Crawl releases"
    )
    parser.add_argument(
        "--common-crawl", type=Path, help="Local CDXJ or JSONL index subset"
    )
    parser.add_argument(
        "--gazette", action="store_true", help="Query the UK corporate notices feed"
    )
    parser.add_argument(
        "--website", action="store_true", help="Check a permitted company website"
    )
    parser.add_argument(
        "--playwright", type=Path, help="Trusted offline replay runtime directory"
    )
    parser.add_argument(
        "--crawlee", action="store_true", help="Use the optional in-memory queue"
    )


def run(args):
    company, domain = args.company, args.domain
    if (args.website or args.common_crawl) and not domain:
        raise ValueError("--website and --common-crawl require --domain")
    if args.playwright and not args.website:
        raise ValueError("--playwright requires --website")
    result = {"company": company, "manual_search": manual_search(company, domain)}
    if args.source_pdf:
        from .pdf_sources import domains

        result["pdf_domains_for_review"] = domains(args.source_pdf)
    if args.directory:
        result["directories"] = [
            directory(path, company, domain) for path in args.directory
        ]
    if args.common_crawl:
        result["common_crawl"] = common_crawl(args.common_crawl, domain)
    jobs = {}
    if args.crawl_indexes:
        jobs[INDEX] = ("crawl_indexes", collections)
    if args.gazette:
        jobs[GAZETTE + "/"] = ("gazette", lambda: gazette(company))
    if args.website:
        if domain in {
            scope.split("/")[0].removeprefix("www.") for scope in PORTALS.values()
        } or domain.endswith("commoncrawl.org"):
            raise ValueError("Use a company website, not a research portal")
        item = {"domain": domain, "hostname": domain, "name": company}
        jobs["https://" + domain + "/"] = (
            "website",
            lambda: qualify.check(item, runtime=args.playwright),
        )
    if args.crawlee:
        if not jobs:
            raise ValueError("--crawlee needs --website, --gazette or --crawl-indexes")
        try:
            result.update(asyncio.run(scheduled(jobs)))
        except ImportError as exc:
            raise ValueError("Install requirements-research.txt for Crawlee") from exc
    else:
        result.update({name: measure(action) for name, action in jobs.values()})
    return result
