"""Import one offline EXCERPT lead-store snapshot into an empty PostgreSQL store."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from .schema import Base, Store


def copy_snapshot(path, store):
    if store.local:
        raise ValueError("PostgreSQL target required")
    tables = Base.metadata.sorted_tables
    counts = {}
    with (
        closing(
            sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
        ) as source,
        store.transaction() as db,
    ):
        source.execute("PRAGMA trusted_schema=OFF")
        source.execute("PRAGMA query_only=ON")
        source.execute("BEGIN")
        names = {
            r[0]
            for r in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        if names - {"render_observations"} != set(Base.metadata.tables) - {
            "render_observations"
        }:
            raise ValueError("Unexpected source schema")
        if source.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken references in source")
        if source.execute(
            "SELECT 1 FROM source_jobs WHERE token IS NOT NULL LIMIT 1"
        ).fetchone():
            raise ValueError("Snapshot contains leased jobs")
        # All table names come from the installed models. Prevent concurrent writers.
        db.connection().exec_driver_sql(
            "LOCK TABLE "
            + ", ".join(t.name for t in tables)
            + " IN SHARE ROW EXCLUSIVE MODE NOWAIT"
        )
        if any(db.execute(select(1).select_from(t).limit(1)).first() for t in tables):
            raise ValueError("Destination must be empty")
        for table in tables:
            if table.name not in names:
                continue
            rows = source.execute(f'SELECT * FROM "{table.name}"')
            cols = [d[0] for d in rows.description]
            if set(cols) != set(table.c.keys()):
                raise ValueError("Incompatible source columns")
            count = 0
            while batch := rows.fetchmany(500):
                db.execute(
                    table.insert(), [dict(zip(cols, row, strict=True)) for row in batch]
                )
                count += len(batch)
            if db.scalar(select(func.count()).select_from(table)) != count:
                raise ValueError("Row count mismatch")
            counts[table.name] = count
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    url = os.environ.get("EXCERPT_DATABASE_URL", "")
    if not url.startswith(("postgresql://", "postgresql+psycopg://")):
        parser.error("Set EXCERPT_DATABASE_URL to a new PostgreSQL database")
    try:
        counts = copy_snapshot(args.snapshot, Store(url))
    except (OSError, sqlite3.Error, SQLAlchemyError, ValueError) as exc:
        parser.error(
            "Import failed ("
            + type(exc).__name__
            + "). Check snapshot, schema and empty destination."
        )
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    main()
