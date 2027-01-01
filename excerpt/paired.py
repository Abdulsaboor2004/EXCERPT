"""One authorized HTTPS response per employer, compared offline. Aggregate counts only."""

import argparse
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from uuid import uuid4

import psycopg
from lxml import etree

from . import sources, tier2
from .biographies import roster_labels
from .compare import compare_pages
from .contracts import Settings
from .leadership import target
from .render import replay
from .staff import linked_roles


def measure(page, company, url, config):
    start = time.monotonic()
    tier2.guard(page, config.max_html_bytes)
    labels, _ = roster_labels(page, company["name"], include_embedded=True)
    links = list(linked_roles(page, company, url, labels=labels))
    results = {
        "html_bytes": len(page.encode()),
        "static": {
            "status": "ok",
            "roles": len(labels),
            "links": len(links),
            "ms": round(1000 * (time.monotonic() - start)),
        },
    }
    for engine in ["blood", "chromium"]:
        start = time.monotonic()
        try:
            if engine == "blood":
                body = tier2.blood(config, page, url, config.timeout_seconds)
            else:
                body = replay(
                    page,
                    url,
                    config.runtime,
                    timeout=config.timeout_seconds,
                    limit=config.max_html_bytes,
                )
            tier2.guard(body, config.max_html_bytes)
            diff = compare_pages(page, body, url, company["name"], engine)
            item = {
                "status": "ok",
                "roles": diff[engine]["roles"],
                "links": diff[engine]["eligible_links"],
                "added": diff[engine + "_only"],
                "lost": diff["static_only"],
            }
        except sources.Denied as exc:
            results[engine] = {"status": str(exc)}
            break
        except (
            OSError,
            OverflowError,
            RuntimeError,
            ValueError,
            subprocess.TimeoutExpired,
            etree.Error,
        ) as exc:
            item = {"status": type(exc).__name__}
        results[engine] = {**item, "ms": round(1000 * (time.monotonic() - start))}
    return results


def check(source, config):
    url = target(source.path, source.organization["domain"])
    with sources.count_requests() as traffic:
        try:
            page = sources.PublicSite(url).read(url)
            result = measure(page, source.organization, url, config)
        except sources.Denied as exc:
            result = {"stop": str(exc)}
        except (HTTPException, OSError, ValueError, etree.Error) as exc:
            result = {"stop": type(exc).__name__}
        return {"source": source.id, "requests": traffic["requests"], **result}


def save(report):
    with psycopg.connect(os.environ["EXCERPT_DATABASE_URL"]) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS excerpt_paired_trials (id uuid PRIMARY KEY, started timestamptz NOT NULL, results jsonb NOT NULL)"
        )
        db.execute(
            "INSERT INTO excerpt_paired_trials VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
            (
                report["id"],
                report["started"],
                psycopg.types.json.Jsonb(report["results"]),
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    cfg = Settings.read(args.config)
    if (
        not cfg.renderer.enabled
        or not cfg.renderer.runtime
        or len(cfg.sources) > 12
        or any(s.driver != "staff" for s in cfg.sources)
    ):
        parser.error(
            "Use 1-12 reviewed staff pages with an enabled renderer and runtime"
        )
    os.umask(0o077)
    with args.output.open("x") as file:
        report = {"id": str(uuid4()), "started": datetime.now(UTC).isoformat()}
        with ThreadPoolExecutor(args.workers) as pool:
            report["results"] = list(
                pool.map(lambda s: check(s, cfg.renderer), cfg.sources)
            )
        json.dump(report, file)
    if os.getenv("EXCERPT_DATABASE_URL"):
        save(report)


if __name__ == "__main__":
    main()
