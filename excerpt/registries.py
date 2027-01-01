"""Stream reviewed public corporate snapshots into a separate candidate table."""

import argparse
import csv
import gzip
import json
import os
import re
from io import TextIOWrapper
from itertools import islice
from pathlib import Path
from zipfile import ZipFile

import psycopg

from .companies import business

SOURCES = {
    "brreg": "https://data.brreg.no/enhetsregisteret/api/enheter/lastned",
    "sirene": "https://www.insee.fr/fr/information/3591226",
}


def rows(kind, path):
    if kind == "brreg":
        import ijson

        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rb") as stream:
            if not stream.peek(4096).lstrip().startswith(b"["):
                raise ValueError("Expected an entity array")
            yield from ijson.items(stream, "item")
    else:
        with ZipFile(path) as archive:
            files = [
                p for p in archive.infolist() if p.filename.lower().endswith(".csv")
            ]
            if len(files) != 1 or files[0].file_size > 32 * 1024**3:
                raise ValueError("Expected one StockUniteLegale CSV")
            with (
                archive.open(files[0]) as raw,
                TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream,
            ):
                reader = csv.DictReader(stream)
                if not {
                    "siren",
                    "denominationUniteLegale",
                    "categorieJuridiqueUniteLegale",
                    "etatAdministratifUniteLegale",
                    "statutDiffusionUniteLegale",
                } <= set(reader.fieldnames or []):
                    raise ValueError("Unexpected Sirene columns")
                yield from reader


def candidate(kind, row):
    domain = None
    if kind == "brreg":
        if row.get("organisasjonsform", {}).get("kode") not in {"AS", "ASA"} or any(
            row.get(k)
            for k in (
                "konkurs",
                "underAvvikling",
                "slettedato",
                "underTvangsavviklingEllerTvangsopplosning",
            )
        ):
            return None
        number, name = row.get("organisasjonsnummer"), row.get("navn")
        matched = business(
            {"name": name, "website": row.get("hjemmeside"), "office": "company"}
        )
        if matched:
            domain = matched[0]
    else:
        if (
            row.get("statutDiffusionUniteLegale") != "O"
            or row.get("etatAdministratifUniteLegale") != "A"
            or not re.fullmatch(
                "5[0-9]{3}", row.get("categorieJuridiqueUniteLegale") or ""
            )
        ):
            return None
        number, name = row.get("siren"), row.get("denominationUniteLegale")
    if (
        not isinstance(name, str)
        or not 2 <= len(name.strip()) <= 200
        or name.strip() == "[ND]"
        or not re.fullmatch("[0-9]{9}", number or "")
    ):
        return None
    return (kind, number, name.strip(), domain, SOURCES[kind])


def collect(kind, path, limit):
    for row in rows(kind, path):
        item = candidate(kind, row)
        if item:
            yield item
            limit -= 1
            if not limit:
                return


def persist(db, items, release):
    db.execute("""CREATE TABLE IF NOT EXISTS registry_candidates(
        source text, registration text, company text NOT NULL, domain text, attribution text NOT NULL,
        release date NOT NULL, PRIMARY KEY(source,registration))""")
    count = 0
    with db.cursor() as cur:
        while batch := list(islice(items, 500)):
            cur.executemany(
                """INSERT INTO registry_candidates VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT(source,registration) DO UPDATE SET company=excluded.company,domain=excluded.domain,
            release=excluded.release,attribution=excluded.attribution WHERE registry_candidates.release<=excluded.release""",
                [(*r, release) for r in batch],
            )
            count += cur.rowcount
    return count


if __name__ == "__main__":
    from datetime import date

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=SOURCES)
    p.add_argument("file", type=Path)
    p.add_argument("--limit", type=int, default=1000)
    p.add_argument("--release", type=date.fromisoformat, required=True)
    p.add_argument("--write", action="store_true")
    args = p.parse_args()
    if not 1 <= args.limit <= 100000 or not args.file.is_file():
        p.error("Provide a local file and a limit of 1 to 100000")
    items = collect(args.kind, args.file, args.limit)
    if args.write:
        with psycopg.connect(os.environ["EXCERPT_DATABASE_URL"]) as db:
            print(json.dumps({"written": persist(db, items, args.release)}))
    else:
        print(json.dumps({"candidates": sum(1 for _ in items)}))
