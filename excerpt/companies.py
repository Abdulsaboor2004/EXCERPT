"""Stream regional Geofabrik extracts into a separate ODbL candidate directory."""

import argparse
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from excerpt.snapshot import Snapshot

from .contracts import PRIMARY
from .discovery import AGENT, DAY, host

PUBLISHER = "download.geofabrik.de"
ATTRIBUTION = "© OpenStreetMap contributors · https://www.openstreetmap.org/copyright · ODbL 1.0 · Extracts by Geofabrik"
OFFICES = {
    "company",
    "it",
    "consulting",
    "financial",
    "insurance",
    "accountant",
    "architect",
    "lawyer",
    "advertising_agency",
    "engineer",
    "construction_company",
    "logistics",
    "research",
    "software",
    "telecommunication",
    "employment_agency",
    "estate_agent",
    "tax_advisor",
    "graphic_design",
    "surveyor",
    "management_consultancy",
}
SOCIAL = {
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "twitter.com",
    "youtube.com",
    "x.com",
    "linktr.ee",
    "google.com",
    "business.site",
    "wixsite.com",
    "wordpress.com",
}
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")
REGION = re.compile(r"[a-z0-9-]+(?:/[a-z0-9-]+){1,5}")


class SamePublisher(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://" + PUBLISHER + "/") or not newurl.endswith(
            ".osm.pbf"
        ):
            raise ValueError("Unexpected bulk redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(region, root, limit, *, meter=None):
    if not REGION.fullmatch(region):
        raise ValueError("Use a Geofabrik region path")
    path = root / (region.replace("/", "_") + ".osm.pbf")
    if path.exists() and 0 <= time.time() - path.stat().st_mtime < DAY:
        if path.stat().st_size > limit:
            raise ValueError("Cached file exceeds byte budget")
        return path
    url = f"https://{PUBLISHER}/{region}-latest.osm.pbf"
    request = Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "identity"})
    with build_opener(SamePublisher).open(request, timeout=60) as response:
        size = int(response.headers["Content-Length"] or 0)
        if size > limit or response.status != 200:
            raise ValueError("Check bulk size or response")
        with tempfile.NamedTemporaryFile(dir=root, delete=False) as tmp:
            try:
                while chunk := response.read(min(1024 * 1024, limit - tmp.tell() + 1)):
                    if meter:
                        meter(len(chunk))
                    if tmp.tell() + len(chunk) > limit:
                        raise ValueError("Bulk size limit")
                    tmp.write(chunk)
                if not tmp.tell() or (size and size != tmp.tell()):
                    raise ValueError("Incomplete file")
                tmp.seek(0)
                if b"OSMHeader" not in tmp.read(256):
                    raise ValueError("Expected OSM PBF")
            except BaseException:
                tmp.close()
                Path(tmp.name).unlink(missing_ok=True)
                raise
    os.replace(tmp.name, path)
    return path


NON_COMMERCIAL = re.compile(
    r"\b(?:university|college|school|academy|hospital|campus|foundation|association|institute|"
    r"charity|nonprofit|non-profit|government|ministry|embassy|consulate|administration de|"
    r"université|école|stiftung|verein|fondation|asbl)\b",
    re.IGNORECASE,
)


def business(tags):
    sector = tags.get("office")
    if (
        sector not in OFFICES
        or tags.get("disused") == "yes"
        or tags.get("access") == "abandoned"
        or tags.get("operator:type")
        in {"government", "public", "ngo", "non_profit", "religious", "community"}
        or tags.get("government")
        or tags.get("amenity")
        in {"school", "college", "university", "hospital", "townhall"}
    ):
        return None
    name = " ".join((tags.get("name") or "").split())
    address = tags.get("website") or tags.get("contact:website") or ""
    if (
        not 2 <= len(name) <= 200
        or NON_COMMERCIAL.search(name)
        or not address
        or ";" in address
        or re.search(r"[\s\\]", address)
    ):
        return None
    if "://" not in address:
        address = "https://" + address
    domain = host(address)
    if domain.endswith(
        (".org", ".edu", ".gov", ".mil", ".int", ".ac.uk", ".org.uk")
    ) or re.search(r"\.(?:gov|gouv|edu|gob|ac)\.[a-z]{2}$", domain):
        return None
    if not DOMAIN.fullmatch(domain) or any(
        domain == s or domain.endswith("." + s) for s in SOCIAL
    ):
        return None
    if urlsplit(address).netloc.count(":") or not domain.isascii():
        return None
    return domain, name, sector


def osm_rows(path, country):
    import osmium

    stream = osmium.FileProcessor(str(path)).with_filter(
        osmium.filter.TagFilter(*[("office", v) for v in sorted(OFFICES)])
    )
    for obj in stream:
        tagged = obj.tags.get("addr:country")
        if tagged and tagged.upper() != country:
            continue
        found = business(obj.tags)
        if found:
            website = (
                obj.tags.get("website") or obj.tags.get("contact:website")
            ).strip()
            hostname = urlsplit(
                website if "://" in website else "https://" + website
            ).hostname
            yield (
                *found,
                f"https://www.openstreetmap.org/{obj.type_str()}/{obj.id}".replace(
                    "/n/", "/node/"
                )
                .replace("/w/", "/way/")
                .replace("/r/", "/relation/"),
                hostname.lower().rstrip("."),
            )


def refresh(db, region, country, rows):
    """Atomic replacement per region. Preserve earlier evidence if a read fails."""
    if db.execute(
        "SELECT 1 FROM information_schema.tables WHERE table_name='directory_records'"
    ).fetchone():
        raise ValueError("Use separate roots for Geofabrik and other directories")
    if country not in PRIMARY or not REGION.fullmatch(region):
        raise ValueError("Invalid market or region")
    with db:
        db.execute("DELETE FROM observations WHERE region=?", (region,))
        db.execute("DELETE FROM origins WHERE region=?", (region,))
        n = 0
        for domain, name, sector, url, *origin in rows:
            inserted = db.execute(
                "INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?)",
                (region, country, domain, name, sector, url),
            )
            if (
                inserted.fetchone()[0]
                and origin
                and origin[0] in {domain, "www." + domain}
            ):
                db.execute(
                    "INSERT INTO origins VALUES(?,?,?)", (region, domain, origin[0])
                )
            n += 1
        if not n:
            raise ValueError("No matching offices, prior region retained")
        count = db.execute(
            "SELECT count(*) FROM observations WHERE region=?", (region,)
        ).fetchone()[0]
        db.execute(
            "INSERT OR REPLACE INTO imports VALUES(?,?,?,?)",
            (region, int(time.time()), n, ATTRIBUTION),
        )
    return count


def init(db):
    db.execute("""
    CREATE TABLE IF NOT EXISTS observations(
      region TEXT,country TEXT,domain TEXT,name TEXT,sector TEXT,url TEXT,
      PRIMARY KEY(region,country,domain));
    CREATE INDEX IF NOT EXISTS markets ON observations(country,domain);
    CREATE TABLE IF NOT EXISTS origins(region TEXT,domain TEXT,hostname TEXT,PRIMARY KEY(region,domain));
    CREATE TABLE IF NOT EXISTS imports(region TEXT PRIMARY KEY,processed INTEGER,matched INTEGER,attribution TEXT);
    CREATE VIEW IF NOT EXISTS candidates AS SELECT country,domain,name,sector,url,region
      FROM (SELECT *,row_number() OVER(PARTITION BY country,domain ORDER BY region) AS seq FROM observations)
      WHERE seq=1;
    """)


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument(
        "--export",
        action="store_true",
        help="Read cached candidates as attributed JSON Lines",
    )
    arg.add_argument("--region", help="Geofabrik path, e.g. europe/luxembourg")
    arg.add_argument("--country", choices=sorted(PRIMARY))
    arg.add_argument(
        "--pbf", type=Path, help="Process an existing regional OSM file offline"
    )
    arg.add_argument("--root", type=Path, default=Path("data/osm"))
    arg.add_argument("--max-mib", type=int, default=128)
    args = arg.parse_args()
    os.umask(0o077)
    args.root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.export:
        if args.region or args.pbf or args.country:
            arg.error("Use --export separately from imports")
        path = args.root / "companies.duckdb"
        with Snapshot(path.resolve(), read_only=True) as db:
            db.named = True
            for row in db.execute(
                "SELECT candidates.*,processed,attribution FROM candidates JOIN imports USING(region) ORDER BY country,domain"
            ):
                print(json.dumps(dict(row), ensure_ascii=False))
        return
    if not args.region or not args.country or args.max_mib < 1:
        arg.error("Provide region, country and a positive download limit")
    start = time.monotonic()
    path = args.pbf or download(args.region, args.root, args.max_mib * 1024**2)
    db = Snapshot(args.root / "companies.duckdb")
    try:
        init(db)
        n = refresh(db, args.region, args.country, osm_rows(path, args.country))
        print(
            json.dumps(
                {
                    "region": args.region,
                    "regional_domains": n,
                    "total": db.execute("SELECT count(*) FROM candidates").fetchone()[
                        0
                    ],
                    "seconds": round(time.monotonic() - start, 3),
                    "api_usd": 0,
                    "attribution": ATTRIBUTION,
                }
            )
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
