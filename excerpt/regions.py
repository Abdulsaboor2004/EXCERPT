"""Process a bounded slice of a Geofabrik manifest serially."""

import argparse
import json
import os
import shutil
import time
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError

from excerpt.snapshot import Snapshot

from .companies import ATTRIBUTION, PRIMARY, REGION, download, init, osm_rows, refresh

MIB = 1024**2


def manifest(path):
    result = []
    seen = set()
    for line in path.read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        country, region = line.split()
        if (
            country not in PRIMARY
            or not REGION.fullmatch(region)
            or region in seen
            or (country == "US") != region.startswith("north-america/us/")
            or not region.startswith(("europe/", "north-america/us/"))
        ):
            raise ValueError("Invalid or repeated region")
        seen.add(region)
        result.append((country, region))
    return result


def run(root, entries, total, per_file, reserve):
    remaining = total

    def count(amount):
        nonlocal remaining
        remaining -= amount

    db = Snapshot(root / "companies.duckdb")
    try:
        init(db)
        for country, region in entries:
            limit = min(remaining, per_file, shutil.disk_usage(root).free - reserve)
            if limit <= 0:
                yield {"status": "budget_stop"}
                break
            start = time.monotonic()
            before = remaining
            result = {"country": country, "region": region}
            stop = False
            try:
                path = download(region, root, limit, meter=count)
                if shutil.disk_usage(root).free <= reserve:
                    raise ValueError("Disk reserve reached")
                n = refresh(db, region, country, osm_rows(path, country))
                result.update(status="ok", domains=n)
            except HTTPError as err:
                result.update(status="http", code=err.code)
                stop = err.code in {401, 403, 429, 503}
            except (ValueError, RuntimeError, HTTPException, OSError) as err:
                result.update(status=type(err).__name__, reason=str(err)[:120])
            yield {
                **result,
                "download_bytes": before - remaining,
                "seconds": round(time.monotonic() - start, 2),
            }
            if stop:
                break
        yield {
            "status": "summary",
            "unique_country_hosts": db.execute(
                "SELECT count(*) FROM candidates"
            ).fetchone()[0],
            "download_bytes": total - remaining,
            "api_usd": 0,
            "attribution": ATTRIBUTION,
        }
    finally:
        db.close()


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--root", type=Path, default=Path("data/osm"))
    arg.add_argument("--manifest", type=Path, default=Path("examples/regions.tsv"))
    arg.add_argument("--offset", type=int, default=0)
    arg.add_argument("--limit", type=int, default=4)
    arg.add_argument("--total-mib", type=int, default=256)
    arg.add_argument("--file-mib", type=int, default=128)
    arg.add_argument("--reserve-mib", type=int, default=4096)
    args = arg.parse_args()
    if (
        min(args.total_mib, args.file_mib, args.reserve_mib, args.limit) < 1
        or args.offset < 0
    ):
        arg.error("Use positive budgets and a nonnegative offset")
    entries = manifest(args.manifest)[args.offset : args.offset + args.limit]
    if not entries:
        arg.error("Empty manifest slice")
    os.umask(0o077)
    args.root.mkdir(parents=True, exist_ok=True)
    failed = False
    for row in run(
        args.root,
        entries,
        args.total_mib * MIB,
        args.file_mib * MIB,
        args.reserve_mib * MIB,
    ):
        print(json.dumps(row), flush=True)
        failed |= row["status"] not in ("ok", "summary")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
