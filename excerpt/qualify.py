"""Qualify an office website through navigation links and declared XML sitemaps."""

import argparse
import json
import os
import re
import socket
import sqlite3
import subprocess
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path

from lxml import etree

from .biographies import roster_labels
from .companies import DOMAIN, NON_COMMERCIAL, init
from .languages import CATEGORIES, TEAM, fold
from .navigation import Navigator
from .scoring import links, page_score
from .selection import candidates, distinctive
from .sitemaps import InvalidSitemap, discover
from .sources import Denied, PublicSite, count_requests, dns_error
from .staff import linked_roles, visible

PARKED = re.compile(
    r"domain (?:is )?for sale|buy this domain|coming soon|domain parking|website suspended|under construction|access denied|sign in to continue|just a moment",
    re.IGNORECASE,
)


def name_match(doc, name):
    """Require a distinctive employer name in first-party identity labels."""
    labels = doc.xpath(
        "//title/text()|//meta[@property='og:site_name']/@content|//meta[@property='og:title']/@content|//header//img/@alt"
    )
    labels.extend(" ".join(h.itertext()) for h in doc.xpath("//h1")[:3])
    if not labels or PARKED.search(" ".join(labels)) or NON_COMMERCIAL.search(name):
        return False
    words = distinctive(name)
    if not words or len("".join(words)) < 3:
        return False
    return any(
        set(words) <= set(fold(label).split()) for label in labels if len(label) < 250
    )


def next_page(doc, base, visited):
    return next(iter(links(doc, base, visited)), None)


def role_counts(rows):
    return {
        key: sum(bool(re.search(pattern, fold(row["title"]))) for row in rows)
        for key, pattern in CATEGORIES.items()
    }


def employer_name(item):
    name = item["name"]
    country = item.get("country")
    suffix = {"DE": " (Germany)", "US": " (United States)"}.get(country)
    if suffix and item.get("region") == "ror/" + country.lower():
        return name.removesuffix(suffix)
    return name


def check(item, *, runtime=None):
    hostname = item["hostname"]
    home = f"https://{hostname}/"
    out = {
        "status": "unchecked",
        "qualified": False,
        "pages": 0,
        "team": None,
        "roles": 0,
        "categories": {},
        "score": 0,
        "factors": {},
        "redirects": 0,
        "sitemap_reads": 0,
        "sitemap_parsed": 0,
        "sitemap_outcome": "not_reached",
        "route": "homepage",
        "selection": {
            key: item[key]
            for key in (
                "priority",
                "sector_points",
                "brand_points",
                "history_points",
                "previous_points",
                "link_points",
            )
            if key in item
        },
    }
    if not DOMAIN.fullmatch(hostname) or hostname not in (
        item["domain"],
        "www." + item["domain"],
    ):
        return {**out, "status": "invalid_host"}
    try:
        site = Navigator(item["domain"], PublicSite)
        url = home
        visited = set()
        # Up to two navigation links plus one sitemap-only candidate.
        for depth in range(4):
            page, url = site.read(url)
            out["redirects"] = site.hops
            out["robots_redirects"] = site.policy_hops
            visited.update(site.visited)
            visited.add(url)
            out["pages"] += 1
            doc = visible(page)
            if not depth:
                if not name_match(doc, employer_name(item)):
                    return {**out, "status": "unconfirmed_name"}
                out["qualified"] = True
            if depth or any(
                TEAM.fullmatch(fold(h.text_content()))
                for h in doc.xpath("//h1|//h2|//h3")
            ):
                rows, inline = roster_labels(
                    page, employer_name(item), include_embedded=True
                )
                if runtime and "replay" not in out:
                    from . import render

                    try:
                        review = render.evaluate(
                            page, url, employer_name(item), runtime
                        )
                        if review["status"] == "compared":
                            out["replay"] = review
                    except (
                        RuntimeError,
                        OSError,
                        subprocess.TimeoutExpired,
                        ValueError,
                        etree.Error,
                        Denied,
                    ):
                        out["replay"] = {"status": "unavailable"}
                if rows:
                    embedded = sum(row["method"] == "embedded_team" for row in rows)
                    if embedded == len(rows) and depth < 2:
                        # Hydration state can be shared by every page on a site.
                        # Prefer a more specific roster when explicitly linked.
                        link = next_page(doc, url, visited)
                        if link and TEAM.fullmatch(
                            fold(link.rstrip("/").rsplit("/", 1)[-1])
                        ):
                            url = link
                            out["route"] = "navigation"
                            continue
                    reasons = Counter()
                    eligible = sum(
                        1
                        for _ in linked_roles(
                            page, item, url, labels=rows, diagnostics=reasons
                        )
                    )
                    counts = role_counts(rows)
                    score, factors = page_score(doc, url, rows, counts)
                    return {
                        **out,
                        "score": score,
                        "factors": factors,
                        "sitemap_outcome": "roster_found"
                        if out["route"] == "sitemap"
                        else "navigation_success",
                        "status": "team",
                        "team": url,
                        "roles": len(rows),
                        "embedded_roles": embedded,
                        "inline_bios": inline,
                        "eligible_links": eligible,
                        "link_reasons": dict(reasons),
                        "categories": counts,
                    }
            if out["route"] == "sitemap":
                out["sitemap_outcome"] = "empty_candidate"
                break
            link = next_page(doc, url, visited) if depth < 2 else None
            if link:
                url = link
                out["route"] = "navigation"
                continue
            url = discover(site, url, out)
            if not url:
                break
            out["route"] = "sitemap"
        out["status"] = "no_roster"
    except Denied as exc:
        out["denied"] = True
        out["status"] = str(exc)
        if out["sitemap_reads"]:
            out["sitemap_outcome"] = (
                "invalid_xml" if isinstance(exc, InvalidSitemap) else "denied"
            )
    except (
        ValueError,
        HTTPException,
        etree.Error,
        OSError,
        OverflowError,
        RecursionError,
    ) as exc:
        out["status"] = type(exc).__name__
        if isinstance(exc, socket.gaierror):
            out["dns_error"] = dns_error(exc)
        if out["sitemap_reads"]:
            out["sitemap_outcome"] = (
                "parse_error"
                if isinstance(
                    exc, (etree.Error, ValueError, RecursionError, OverflowError)
                )
                else "transport_failure"
            )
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


def measure(item):
    start = time.monotonic()
    with count_requests() as counts:
        result = check(item)
    result["http_requests"] = counts["requests"]
    return item, result, round(time.monotonic() - start, 3)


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


def link_counts(totals):
    """Report only observed links. Legacy rosters cannot establish zero coverage."""
    measured = totals["linked"] + totals["empty"]
    return {
        "eligible_links": totals["links"]
        if measured or not totals["unknown"]
        else None,
        "teams_with_links": totals["linked"],
        "teams_without_links": totals["empty"],
        "teams_unknown_links": totals["unknown"],
    }


def count_links(totals, row):
    if row.get("status") == "team":
        count = row.get("eligible_links")
        if count is None:
            totals["unknown"] += 1
        else:
            totals["linked" if count else "empty"] += 1
            totals["links"] += count


def summary(db, since=0):
    link_totals = Counter()
    statuses = Counter()
    categories = Counter()
    sitemap_outcomes = Counter()
    sitemap_parsed = 0
    checked = qualified = roles = sitemap_reads = sitemap_teams = 0
    seconds = 0
    for row in db.execute("SELECT * FROM qualification WHERE checked>=?", (since,)):
        checked += 1
        qualified += row["qualified"]
        roles += row["roles"]
        seconds += row["seconds"]
        statuses[row["status"]] += 1
        details = json.loads(row["details"])
        count_links(link_totals, {**details, "status": row["status"]})
        categories.update(details["categories"])
        sitemap_reads += details.get("sitemap_reads", 0)
        sitemap_parsed += details.get("sitemap_parsed", 0)
        sitemap_outcomes[details.get("sitemap_outcome", "legacy_unknown")] += 1
        sitemap_teams += int(
            details.get("route") == "sitemap" and row["status"] == "team"
        )
    return {
        "checked": checked,
        "qualified": qualified,
        "team_pages": statuses["team"],
        "candidate_roles": roles,
        **link_counts(link_totals),
        "sitemap_reads": sitemap_reads,
        "sitemap_parsed": sitemap_parsed,
        "sitemap_outcomes": dict(sitemap_outcomes),
        "sitemap_teams": sitemap_teams,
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
    parser.add_argument("action", choices=("plan", "run", "status", "teams"))
    args = parser.parse_args()
    if not 1 <= args.limit <= 100 or not (args.root / "companies.sqlite").is_file():
        parser.error("Import a directory first and use a limit from 1 to 100")
    os.umask(0o077)
    db = connect(args.root)
    try:
        if args.action == "plan":
            for job in candidates(db, args.limit, int(time.time())):
                credit = db.execute(
                    "SELECT attribution FROM imports WHERE region=?", (job["region"],)
                ).fetchone()[0]
                print(json.dumps({**job, "attribution": credit}))
            return
        if args.action == "teams":
            for r in db.execute(
                """SELECT q.*,i.attribution FROM qualification q JOIN candidates c USING(domain,country,name,region) JOIN imports i USING(region)
                    WHERE q.team IS NOT NULL AND q.checked>? ORDER BY
                    CASE WHEN json_extract(q.details,'$.eligible_links')>0 THEN 0
                         WHEN json_extract(q.details,'$.eligible_links') IS NULL THEN 1 ELSE 2 END,
                    coalesce(json_extract(q.details,'$.score'),0) DESC,q.domain""",
                (time.time() - 7 * 86400,),
            ):
                print(
                    json.dumps(
                        {
                            **dict(r),
                            "details": json.loads(r["details"]),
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
