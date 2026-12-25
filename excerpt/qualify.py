"""Qualify a public office website and follow up to two explicit navigation links."""

import argparse
import json
import os
import re
import sqlite3
import time
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from lxml import etree

from .companies import ATTRIBUTION, DOMAIN, NON_COMMERCIAL, init
from .leadership import extract, identity
from .sources import Denied, PublicSite
from .staff import visible

TEAM = re.compile(
    r"(?:meet (?:our |the )?|our |the )?(?:team|people|staff|leadership|management|executives|leadership team|management team|executive team|our team|professionals)|unser team|equipe|notre equipe|equipe dirigeante|mitarbeiter|geschaftsfuhrung|equipo|nuestro equipo|ons team|il nostro team"
)
ABOUT = {
    "about",
    "about us",
    "company",
    "our company",
    "who we are",
    "uber uns",
    "unternehmen",
    "wir uber uns",
    "a propos",
    "qui sommes nous",
    "sobre nosotros",
    "chi siamo",
    "over ons",
}
GENERIC = {
    "the",
    "of",
    "and",
    "company",
    "inc",
    "corporation",
    "llc",
    "ltd",
    "limited",
    "plc",
    "ag",
    "de",
    "sa",
    "sarl",
    "gmbh",
    "group",
    "consulting",
    "services",
    "technologies",
    "software",
    "solutions",
    "international",
    "holding",
    "management",
    "partners",
    "co",
    "global",
    "design",
    "insurance",
}
PARKED = re.compile(
    r"domain (?:is )?for sale|buy this domain|coming soon|domain parking|website suspended|under construction|access denied|sign in to continue|just a moment",
    re.IGNORECASE,
)
CATEGORIES = {
    "sales": r"\b(?:sales|account (?:executive|manager)|business development|vertrieb)\b",
    "managers": r"\b(?:managers?|director|head of|team lead|leiter)\b",
    "engineers": r"\b(?:engineers?|developer|entwickler|ingenieur)\b",
}


def fold(text):
    value = unicodedata.normalize("NFKD", identity(text))
    return " ".join(
        re.findall(
            r"[a-z0-9]+", "".join(ch for ch in value if not unicodedata.combining(ch))
        )
    )


def name_match(doc, name):
    """Require a distinctive employer name in first-party identity labels."""
    labels = doc.xpath(
        "//title/text()|//meta[@property='og:site_name']/@content|//meta[@property='og:title']/@content|//header//img/@alt"
    )
    labels.extend(" ".join(h.itertext()) for h in doc.xpath("//h1")[:3])
    if not labels or PARKED.search(" ".join(labels)) or NON_COMMERCIAL.search(name):
        return False
    words = [w for w in fold(name).split() if w not in GENERIC and len(w) > 1]
    if not words or len("".join(words)) < 3:
        return False
    return any(
        set(words) <= set(fold(label).split()) for label in labels if len(label) < 250
    )


def next_page(doc, base, visited):
    options = []
    for a in doc.xpath("//a[@href]"):
        label = fold(" ".join(a.itertext()).strip() or a.get("aria-label", ""))
        if not TEAM.fullmatch(label) and label not in ABOUT:
            continue
        try:
            link = urljoin(base, a.get("href"))
            dst = urlsplit(link)
            if (
                dst.scheme != "https"
                or dst.netloc != urlsplit(base).netloc
                or dst.query
                or dst.fragment
                or not re.fullmatch(r"/[a-zA-Z0-9_./-]{1,180}", dst.path)
                or ".." in dst.path
                or "//" in dst.path
                or any(link.rstrip("/") == url.rstrip("/") for url in visited)
            ):
                continue
        except ValueError:
            continue
        options.append((label in ABOUT, len(link), link))
    return min(options)[2] if options else None


def role_counts(rows):
    return {
        key: sum(bool(re.search(pattern, fold(row["title"]))) for row in rows)
        for key, pattern in CATEGORIES.items()
    }


def check(item):
    hostname = item["hostname"]
    home = f"https://{hostname}/"
    out = {
        "status": "unchecked",
        "qualified": False,
        "pages": 0,
        "team": None,
        "roles": 0,
        "categories": {},
    }
    if not DOMAIN.fullmatch(hostname) or hostname not in (
        item["domain"],
        "www." + item["domain"],
    ):
        return {**out, "status": "invalid_host"}
    try:
        site = PublicSite(home)
        url = home
        visited = set()
        for depth in range(3):
            page = site.read(url)
            visited.add(url)
            out["pages"] += 1
            doc = visible(page)
            if not depth:
                if not name_match(doc, item["name"]):
                    return {**out, "status": "unconfirmed_name"}
                out["qualified"] = True
            if depth or any(
                TEAM.fullmatch(fold(h.text_content()))
                for h in doc.xpath("//h1|//h2|//h3")
            ):
                rows = extract(page, item["name"])
                if rows:
                    return {
                        **out,
                        "status": "team",
                        "team": url,
                        "roles": len(rows),
                        "categories": role_counts(rows),
                    }
            url = next_page(doc, url, visited)
            if not url:
                break
        out["status"] = "no_roster"
    except Denied as exc:
        out["status"] = str(exc)
    except (
        ValueError,
        HTTPException,
        etree.Error,
        OSError,
        OverflowError,
        RecursionError,
    ) as exc:
        out["status"] = type(exc).__name__
    return out


def connect(root):
    db = sqlite3.connect(root / "companies.sqlite", timeout=30)
    db.row_factory = sqlite3.Row
    init(db)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS qualification(domain TEXT PRIMARY KEY,country TEXT,name TEXT,hostname TEXT,
        region TEXT,url TEXT,checked INTEGER,seconds REAL,status TEXT,qualified INTEGER,team TEXT,roles INTEGER,details TEXT);
        CREATE INDEX IF NOT EXISTS qualification_time ON qualification(checked);
        """)
    return db


def candidates(db, limit, now):
    # One homepage per domain even if the company has offices in multiple countries.
    return [
        dict(r)
        for r in db.execute(
            """
      WITH queue AS (SELECT c.*,o.hostname,
        row_number() OVER(PARTITION BY c.domain ORDER BY c.region) AS first_host,
        CASE WHEN sector IN ('software','it','engineer') THEN 0
        WHEN sector IN ('consulting','advertising_agency','telecommunication') THEN 1 ELSE 2 END AS priority
        FROM candidates c JOIN origins o USING(domain,region)
        LEFT JOIN qualification q ON c.domain=q.domain
        WHERE q.checked IS NULL OR q.checked<=?),
      ranked AS (SELECT *,row_number() OVER(PARTITION BY region ORDER BY priority,domain) AS within_region
        FROM queue WHERE first_host=1)
      SELECT * FROM ranked ORDER BY within_region,priority,region LIMIT ?""",
            (now - 7 * 86400, limit),
        )
    ]


def measure(item):
    start = time.monotonic()
    return item, check(item), round(time.monotonic() - start, 3)


def record(db, item, result, seconds):
    with db:
        db.execute(
            "INSERT OR REPLACE INTO qualification VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                item["domain"],
                item["country"],
                item["name"],
                item["hostname"],
                item["region"],
                item["url"],
                int(time.time()),
                seconds,
                result["status"],
                result["qualified"],
                result["team"],
                result["roles"],
                json.dumps(result),
            ),
        )


def summary(db, since=0):
    statuses = Counter()
    categories = Counter()
    checked = qualified = roles = 0
    seconds = 0
    for row in db.execute("SELECT * FROM qualification WHERE checked>=?", (since,)):
        checked += 1
        qualified += row["qualified"]
        roles += row["roles"]
        seconds += row["seconds"]
        statuses[row["status"]] += 1
        categories.update(json.loads(row["details"])["categories"])
    return {
        "checked": checked,
        "qualified": qualified,
        "team_pages": statuses["team"],
        "candidate_roles": roles,
        "categories": dict(categories),
        "statuses": dict(statuses),
        "worker_seconds": round(seconds, 3),
        "api_usd": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/osm"))
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--workers", type=int, choices=range(1, 4), default=1)
    parser.add_argument("action", choices=("run", "status", "teams"))
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or not (args.root / "companies.sqlite").is_file():
        parser.error("Import a directory first and use a limit from 1 to 100")
    os.umask(0o077)
    db = connect(args.root)
    try:
        if args.action == "teams":
            for r in db.execute(
                """SELECT q.* FROM qualification q JOIN candidates c USING(domain,country,name,region)
                    WHERE q.team IS NOT NULL AND q.checked>? ORDER BY q.domain""",
                (time.time() - 7 * 86400,),
            ):
                print(
                    json.dumps(
                        {
                            **dict(r),
                            "details": json.loads(r["details"]),
                            "attribution": ATTRIBUTION,
                        }
                    )
                )
            return
        if args.action == "run":
            jobs = candidates(db, args.limit, int(time.time()))
            with ThreadPoolExecutor(args.workers) as pool:
                for item, result, seconds in pool.map(measure, jobs):
                    record(db, item, result, seconds)
        print(json.dumps(summary(db)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
