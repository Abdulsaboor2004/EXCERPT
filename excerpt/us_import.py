"""US-only company staging and reviewed directory discovery. Defaults to dry run."""

import argparse
import csv
import json
import os
import re
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from lxml import html
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .companies import ATTRIBUTION, DOMAIN, business, osm_rows
from .navigation import destination
from .pipeline import key
from .sources import Denied, PublicSite


def public_url(raw):
    if not isinstance(raw, str) or not raw.startswith("https://"):
        raise ValueError("Expected an HTTPS source")
    parts = urlsplit(raw)
    if (
        not DOMAIN.fullmatch(parts.hostname or "")
        or parts.port
        or "." not in parts.hostname
    ):
        raise ValueError("Expected a public domain")
    try:
        return destination(raw, raw, {parts.netloc})
    except Denied as exc:
        raise ValueError("Invalid source URL") from exc


def csv_rows(path, fields):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if (
            not reader.fieldnames
            or len(set(reader.fieldnames)) != len(reader.fieldnames)
            or not set(fields) <= set(reader.fieldnames)
        ):
            raise ValueError("Invalid or missing headers")
        for row in reader:
            yield row if None not in row and None not in row.values() else {}


def company(row, now):
    if row.get("country") != "US":
        raise ValueError("Missing US evidence")
    url = public_url(row.get("source_url"))
    website = public_url(row.get("website"))
    name = row.get("company_name", "")
    if re.search(r"[\x00-\x1f@]|^[=+\-]", name.strip()):
        raise ValueError("Invalid company")
    result = business({"name": name, "website": website, "office": "company"})
    if not result:
        raise ValueError("Invalid company")
    domain, name, _ = result
    return {
        "_id": key("US", domain, url),
        "country": "US",
        "domain": domain,
        "company_name": name,
        "source_url": url,
        "imported_at": now,
        "stage": "candidate",
        "attribution": row.get("attribution") or url,
        "enrichment": {"missing": ["employer_match", "team_page"], "due": now},
    }


def catalog(row, now):
    url = public_url(row.get("Directory_URL"))
    return {
        "_id": key("directory", url),
        "source_url": url,
        "imported_at": now,
        "stage": "review_required",
    }


def osm(path):
    if not re.fullmatch(r"north-america_us_[a-z-]+[.]osm[.]pbf", path.name):
        raise ValueError("Expected a US regional Geofabrik extract")
    for domain, name, sector, url, hostname in osm_rows(path, "US"):
        if hostname not in {domain, "www." + domain}:
            continue
        yield {
            "country": "US",
            "company_name": name,
            "website": "https://" + hostname + "/",
            "source_url": url,
            "attribution": ATTRIBUTION,
        }


def portfolio(page, url):
    """Only explicit structured Organization listings with their own US address."""
    doc = html.fromstring(
        page.encode(), parser=html.HTMLParser(encoding="utf-8", no_network=True)
    )
    for raw in doc.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        for group in data if isinstance(data, list) else [data]:
            if not isinstance(group, dict) or group.get("@type") != "ItemList":
                continue
            entries = group.get("itemListElement")
            if not isinstance(entries, list):
                continue
            for entry in entries:
                org = entry.get("item", entry) if isinstance(entry, dict) else None
                if not isinstance(org, dict) or org.get("@type") not in (
                    "Organization",
                    "Corporation",
                ):
                    continue
                address = org.get("address")
                country = (
                    address.get("addressCountry") if isinstance(address, dict) else None
                )
                yield {
                    "company_name": org.get("name")
                    if isinstance(org.get("name"), str)
                    else "",
                    "website": org.get("url"),
                    "country": "US"
                    if country in ("US", "USA", "United States")
                    else None,
                    "source_url": url,
                }


def ingest(rows, *, sources=False, collection=None, now=None):
    now = int(time.time()) if now is None else now
    counts = Counter()
    seen = set()
    for row in rows:
        counts["scanned"] += 1
        try:
            doc = (catalog if sources else company)(row, now)
        except ValueError:
            counts["rejected"] += 1
            continue
        if doc["_id"] in seen:
            counts["duplicate"] += 1
            continue
        seen.add(doc["_id"])
        counts["valid"] += 1
        if collection is not None:
            result = collection.update_one(
                {"_id": doc["_id"]}, {"$setOnInsert": doc}, upsert=True
            )
            counts["inserted"] += int(result.upserted_id is not None)
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["catalog", "companies", "osm", "portfolio"])
    parser.add_argument("input")
    parser.add_argument("--write", action="store_true")
    parser.add_argument(
        "--reviewed", action="store_true", help="Publisher permits this use"
    )
    args = parser.parse_args()
    sources = args.kind == "catalog"
    try:
        if args.kind == "portfolio":
            if not args.reviewed:
                parser.error("Review publisher terms before fetching")
            url = public_url(args.input)
            if urlsplit(url).hostname.removeprefix("www.") == "ycombinator.com":
                parser.error("Restricted directory")
            rows = portfolio(PublicSite(url).read(url), url)
        elif args.kind == "osm":
            rows = osm(Path(args.input))
        else:
            rows = csv_rows(
                Path(args.input),
                ["Directory_URL"]
                if sources
                else ["company_name", "website", "country", "source_url"],
            )
        if args.write:
            with MongoClient(
                os.environ["EXCERPT_MONGODB_URI"], serverSelectionTimeoutMS=5000
            ) as client:
                collection = client.excerpt[
                    "directory_review" if sources else "us_company_candidates"
                ]
                collection.create_index("stage" if sources else "enrichment.due")
                result = ingest(rows, sources=sources, collection=collection)
        else:
            result = ingest(rows, sources=sources)
        print(json.dumps(result))
    except (KeyError, OSError, ValueError, csv.Error, Denied, PyMongoError) as exc:
        parser.error(
            f"Import stopped ({type(exc).__name__}). Check input and MongoDB configuration. Replays are idempotent."
        )


if __name__ == "__main__":
    main()
