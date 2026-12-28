"""Time-bounded, single-worker qualification benchmark with a private progress file."""

import argparse
import json
import math
import os
import statistics
import time
from collections import Counter
from pathlib import Path

from .discovery import encoded, save
from .qualify import candidates, connect, count_links, link_counts, measure, record

DURATION = 24 * 3600
INTERVAL = 300


def report(state, now):
    rows = state["samples"]
    statuses = Counter(s["status"] for s in rows)
    categories = Counter()
    link_totals = Counter()
    for s in rows:
        count_links(link_totals, s)
        categories.update(s["categories"])
    times = sorted(s["seconds"] for s in rows)
    start = state["start"]
    timeline = Counter((s["at"] - start) // 3600 for s in rows)
    return {
        "state": state["state"],
        "start": start,
        "end": state["end"],
        "last_update": state["last_update"],
        "elapsed_seconds": max(0, min(now, state["end"]) - start),
        "planned": state["planned"],
        "attempted": len(rows),
        "qualified": sum(s["qualified"] for s in rows),
        "team_pages": statuses["team"],
        "candidate_roles": sum(s["roles"] for s in rows),
        **link_counts(link_totals),
        "categories": dict(categories),
        "statuses": dict(statuses),
        "median_seconds": round(statistics.median(times), 3) if rows else None,
        "p95_seconds": times[math.ceil(len(rows) * 0.95) - 1] if rows else None,
        "worker_seconds": round(sum(times), 3),
        "hours_with_samples": len(timeline),
        "missed": max(
            0,
            min(state["planned"], (min(state["end"], now) - start) // state["interval"])
            - len(rows),
        ),
        "api_usd": 0,
    }


def run(
    db, path, duration=DURATION, interval=INTERVAL, clock=time.time, sleep=time.sleep
):
    start = int(clock())
    finish = start + duration
    planned = duration // interval
    queue = candidates(db, planned, start)
    if not queue:
        raise ValueError("No eligible untested websites")
    state = {
        "state": "running",
        "start": start,
        "end": finish,
        "interval": interval,
        "last_update": start,
        "planned": planned,
        "samples": [],
    }
    # Exclusive creation prevents accidental parallel runs or overwritten results.
    with path.open("xb") as f:
        f.write(encoded(state))
    try:
        slot = 0
        for item in queue:
            now = int(clock())
            if now < start + slot * interval:
                sleep(start + slot * interval - now)
                now = int(clock())
            if now >= finish:
                break
            # Never replay a backlog after suspension or a slow host.
            slot = max(slot, (now - start) // interval)
            _, result, seconds = measure(item)
            record(db, item, result, seconds)
            state["samples"].append(
                {
                    k: result[k]
                    for k in ("status", "qualified", "roles", "categories", "pages")
                }
                | {
                    "seconds": seconds,
                    "at": now,
                    "eligible_links": result.get("eligible_links"),
                }
            )
            state["last_update"] = int(clock())
            save(path, encoded(state))
            slot += 1
            if slot >= planned:
                break
        if len(queue) < planned and int(clock()) < finish:
            state["state"] = "exhausted"
        else:
            sleep(max(0, finish - clock()))
            state["state"] = (
                "complete" if len(state["samples"]) == planned else "incomplete"
            )
    finally:
        if state["state"] == "running":
            state["state"] = "interrupted"
        state["last_update"] = int(clock())
        save(path, encoded(state))
    return report(state, int(clock()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["run", "status"])
    parser.add_argument("--root", type=Path, default=Path("data/osm"))
    parser.add_argument("--name", default="benchmark")
    args = parser.parse_args()
    if not args.name.replace("-", "").isalnum() or len(args.name) > 50:
        parser.error("Use a short alphanumeric benchmark name")
    os.umask(0o077)
    path = args.root / (args.name + ".json")
    if args.action == "status":
        state = json.loads(path.read_bytes())
        now = int(time.time())
        if (
            state["state"] == "running"
            and now > state["last_update"] + 2 * state["interval"]
        ):
            state["state"] = "stale"
        print(json.dumps(report(state, now)))
        return
    if path.exists() or not (args.root / "companies.sqlite").exists():
        parser.error("Use an unused benchmark name and an existing directory")
    db = connect(args.root)
    try:
        print(json.dumps(run(db, path)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
