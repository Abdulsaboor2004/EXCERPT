"""Isolated PostgreSQL storage benchmark, without network or production database access."""

import argparse
import json
import os
import random
import shutil
import statistics
import time
from pathlib import Path

from .schema import Store


def benchmark(root, count):
    if not 1 <= count <= 1_000_000:
        raise ValueError("Choose 1 to 1000000 records")
    if shutil.disk_usage(root).free < 2 * 1024**3 + count * 1500:
        raise ValueError("Not enough space for benchmark and reserve")
    from uuid import uuid4

    import psycopg

    url = os.environ["EXCERPT_TEST_POSTGRES"]
    schema = "bench_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as admin:
        admin.execute("CREATE SCHEMA " + schema)
        try:
            from sqlalchemy.engine import make_url

            target = make_url(url).update_query_dict(
                {"options": "-csearch_path=" + schema}
            )
            store = Store(target.render_as_string(hide_password=False))
            with store.engine.connect() as connection:
                driver = connection.connection.driver_connection
                db = driver.cursor()
                employers = (count + 99) // 100
                now = int(time.time())
                start = time.monotonic()
                with driver.transaction():
                    db.executemany(
                        "INSERT INTO companies VALUES(%s,%s,%s,%s,%s)",
                        (
                            (
                                f"c{i}",
                                f"Example {i}",
                                f"company{i}.example",
                                "Software",
                                now,
                            )
                            for i in range(employers)
                        ),
                    )
                    db.executemany(
                        "INSERT INTO company_countries VALUES(%s,%s)",
                        ((f"c{i}", "US") for i in range(employers)),
                    )
                for offset in range(0, count, 5000):
                    if shutil.disk_usage(root).free < 2 * 1024**3:
                        raise ValueError("Stopping at disk reserve")
                    batch = range(offset, min(offset + 5000, count))
                    with driver.transaction():
                        db.executemany(
                            "INSERT INTO people VALUES(%s,%s,%s,%s)",
                            (
                                (f"synthetic:{i}", f"Sample Person {i}", None, now)
                                for i in batch
                            ),
                        )
                        db.executemany(
                            "INSERT INTO employments VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                            (
                                (
                                    f"job{i}",
                                    f"synthetic:{i}",
                                    f"c{i // 100}",
                                    "US",
                                    "Software Engineer",
                                    None,
                                    "",
                                    None,
                                    now,
                                    50,
                                )
                                for i in batch
                            ),
                        )
                        db.executemany(
                            "INSERT INTO evidence VALUES(%s,%s,%s,%s,%s,%s)",
                            (
                                (
                                    f"synthetic:{i}",
                                    f"job{i}:role",
                                    f"https://company{i // 100}.example/team",
                                    "synthetic",
                                    now,
                                    50,
                                )
                                for i in batch
                            ),
                        )
                driver.commit()
                elapsed = time.monotonic() - start
                read = []
                rng = random.Random(42)
                for _ in range(1000):
                    pid = f"synthetic:{rng.randrange(count)}"
                    tick = time.perf_counter()
                    row = db.execute(
                        """SELECT p.name,c.name,e.title,v.url FROM people p JOIN employments e ON e.person=p.id
                        JOIN companies c ON c.id=e.company JOIN evidence v ON v.person=p.id AND v.attribute=e.id||':role'
                        WHERE p.id=%s""",
                        (pid,),
                    ).fetchone()
                    read.append(1000 * (time.perf_counter() - tick))
                    if not row:
                        raise RuntimeError("Missing linked evidence")
                for table in ("people", "employments", "evidence"):
                    if (
                        db.execute("SELECT count(*) FROM " + table).fetchone()[0]
                        != count
                    ):
                        raise RuntimeError("Incomplete benchmark")
                return {
                    "profiles": count,
                    "companies": employers,
                    "elapsed_seconds": round(elapsed, 3),
                    "profiles_per_second": round(count / elapsed, 2),
                    "lookup_median_ms": round(statistics.median(read), 4),
                    "lookup_p95_ms": round(sorted(read)[949], 4),
                    "lookups": len(read),
                }
            store.engine.dispose()
        finally:
            admin.execute("DROP SCHEMA " + schema + " CASCADE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=10_000)
    args = parser.parse_args()
    os.umask(0o077)
    root = Path("data")
    root.mkdir(exist_ok=True)
    print(json.dumps(benchmark(root, args.rows)))
