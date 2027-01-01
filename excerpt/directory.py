"""Build a fresh, private directory from ROR v2 or one Overture Places shard."""

import argparse
import json
import os
import re
import tempfile
import time
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from excerpt.snapshot import Snapshot

from .companies import business, init
from .contracts import PRIMARY


@dataclass(frozen=True)
class Listing:
    url: str
    name: str
    sector: str
    websites: list
    country: str
    lon: float
    lat: float
    credits: tuple[str, ...]


def organization(row):
    if row["status"] != "active" or row["types"] != ["company"]:
        return None
    names = [n["value"] for n in row["names"] if "ror_display" in n["types"]]
    if len(names) != 1 or len(row["locations"]) != 1:
        return None
    location = row["locations"][0]["geonames_details"]
    if not re.fullmatch(r"https://ror\.org/0[a-z0-9]{6}[0-9]{2}", row["id"]):
        raise ValueError("Invalid ROR identifier")
    return Listing(
        row["id"],
        names[0],
        "company",
        [link["value"] for link in row["links"] if link["type"] == "website"],
        location["country_code"],
        float(location["lng"]),
        float(location["lat"]),
        (
            "Research Organization Registry CC0-1.0 https://ror.readme.io/docs/data-dump",
        ),
    )


def ror(path):
    import ijson

    with ZipFile(path) as archive:
        files = [
            entry for entry in archive.infolist() if entry.filename.endswith(".json")
        ]
        if len(files) != 1 or files[0].file_size > 512 * 1024**2:
            raise ValueError("Expected a single ROR JSON file up to 512 MiB")
        with archive.open(files[0]) as stream:
            if not stream.peek(4096).lstrip().startswith(b"["):
                raise ValueError("Expected an array of ROR records")
            for row in ijson.items(stream, "item"):
                try:
                    yield organization(row)
                except (KeyError, TypeError) as err:
                    raise ValueError("Expected ROR v2 schema") from err


def build(root, source, release, rows, bounds):
    if source not in {"ror", "overture"} or not re.fullmatch(r"[0-9.-]{1,24}", release):
        raise ValueError("Invalid directory source or release")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = root / "companies.duckdb"
    if target.exists():
        raise FileExistsError("Choose a fresh directory per snapshot")
    start = time.monotonic()
    counts = Counter()
    credits = defaultdict(set)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staging = Path(tmp) / target.name
        with closing(Snapshot(staging)) as db, db:
            init(db)
            db.execute("""
            CREATE TABLE directory_records(
                url TEXT PRIMARY KEY,region TEXT,country TEXT,domain TEXT,hostname TEXT,
                name TEXT,sector TEXT,lon REAL,lat REAL,credits TEXT);
            CREATE INDEX by_domain ON directory_records(domain);
            CREATE TABLE snapshot(source TEXT,release TEXT,bounds TEXT);
            """)
            db.execute(
                "INSERT INTO snapshot VALUES(?,?,?)",
                (source, release, json.dumps(bounds)),
            )
            for row in rows:
                counts["scanned"] += 1
                if row is None or row.country not in PRIMARY:
                    counts["outside_scope"] += 1
                    continue
                if not (-180 <= row.lon <= 180 and -90 <= row.lat <= 90):
                    raise ValueError("Invalid coordinates")
                if bounds and not (
                    bounds[0] <= row.lon <= bounds[2]
                    and bounds[1] <= row.lat <= bounds[3]
                ):
                    counts["outside_box"] += 1
                    continue
                sites = row.websites
                if (
                    not sites
                    or len(sites) != 1
                    or not sites[0]
                    or not sites[0].startswith("https://")
                ):
                    counts["website_excluded"] += 1
                    continue
                result = business(
                    {"name": row.name, "office": row.sector, "website": sites[0]}
                )
                if not result:
                    counts["business_excluded"] += 1
                    continue
                domain, name, sector = result
                hostname = urlsplit(sites[0]).hostname.lower().rstrip(".")
                region = source + "/" + row.country.lower()
                credits[region].update(row.credits)
                db.execute(
                    "INSERT INTO directory_records VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        row.url,
                        region,
                        row.country,
                        domain,
                        hostname,
                        name,
                        sector,
                        row.lon,
                        row.lat,
                        json.dumps(row.credits),
                    ),
                )
                counts["eligible"] += 1
            db.execute("""INSERT INTO observations
                SELECT region,country,domain,name,sector,url FROM directory_records
                WHERE domain IN (SELECT domain FROM directory_records GROUP BY domain HAVING count(*)=1)""")
            db.execute("""INSERT INTO origins SELECT r.region,r.domain,r.hostname
                FROM directory_records r JOIN observations o USING(region,domain)""")
            counts["ambiguous_hosts"] = db.execute(
                "SELECT count(*) FROM (SELECT domain FROM directory_records GROUP BY domain HAVING count(*)>1)"
            ).fetchone()[0]
            counts["candidates"] = db.execute(
                "SELECT count(*) FROM observations"
            ).fetchone()[0]
            if not counts["candidates"]:
                raise ValueError("No unambiguous candidates, no directory published")
            for region, total in db.execute(
                "SELECT region,count(*) FROM observations GROUP BY region"
            ).fetchall():
                attribution = f"{source} {release} · " + " · ".join(
                    sorted(credits[region])
                )
                db.execute(
                    "INSERT INTO imports VALUES(?,?,?,?)",
                    (region, int(time.time()), total, attribution),
                )
        # Atomic no-clobber publication even when two jobs finish simultaneously.
        os.link(staging, target)
    return {
        "source": source,
        "release": release,
        "bounds": bounds,
        **counts,
        "seconds": round(time.monotonic() - start, 3),
        "api_usd": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="source", required=True)
    r = commands.add_parser("ror")
    r.add_argument("archive", type=Path)
    o = commands.add_parser("overture")
    shard = o.add_mutually_exclusive_group(required=True)
    shard.add_argument("--parquet", type=Path)
    shard.add_argument("--item", help="Five-digit STAC item number for a public shard")
    for cmd in (r, o):
        cmd.add_argument("--release", required=True)
        cmd.add_argument("--root", type=Path, required=True)
        cmd.add_argument(
            "--bounds",
            type=float,
            nargs=4,
            metavar=("WEST", "SOUTH", "EAST", "NORTH"),
            required=cmd is o,
        )
    args = parser.parse_args()
    os.umask(0o077)
    if args.bounds:
        w, s, e, n = args.bounds
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            parser.error("Invalid bounds")
    usage = {}
    if args.source == "ror":
        rows = ror(args.archive)
    else:
        from .overture import places

        rows = places(args.parquet, args.item, args.release, args.bounds, usage)
    with closing(rows):
        report = build(args.root, args.source, args.release, rows, args.bounds)
    print(json.dumps({**report, **usage}))


if __name__ == "__main__":
    main()
