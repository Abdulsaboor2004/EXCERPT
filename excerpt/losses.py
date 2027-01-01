"""Measure qualification loss for fixed ROR, Overture and optional OSM plans. Offline by default."""

import argparse
import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field, PositiveInt, TypeAdapter, model_validator

from . import qualify
from .contracts import TrialLabel
from .coverage import Host, check_directory, directory_sources, read_trials
from .staff import LinkReason
from .trials import PlanEntry

WEEK = 7 * 86400
SKIPPED = {"missing", "cooldown"}


class Outcome(Host):
    status: Literal[
        "missing", "cooldown", "denied", "failed", "unconfirmed", "no_roster", "roster"
    ]
    qualified: bool = False
    labels: int = Field(default=0, ge=0)
    http_requests: int | None = Field(default=None, ge=0)
    inline_bios: int | None = Field(default=None, ge=0)
    link_reasons: dict[LinkReason, PositiveInt] | None = None
    seconds: float = Field(default=0, ge=0, le=86400)
    eligible_links: int | None = Field(default=None, ge=0)
    dns_error: Literal["temporary", "no_address", "other"] | None = None
    reason: Literal["challenge", "robots", "http", "dns", "other"] | None = None

    @model_validator(mode="after")
    def check(self):
        if self.dns_error is not None and (
            self.reason != "dns" or self.status != "failed"
        ):
            raise ValueError("DNS detail requires a failed lookup")
        if self.link_reasons is not None and (
            sum(self.link_reasons.values()) != self.labels
            or self.link_reasons.get("eligible", 0) != self.eligible_links
        ):
            raise ValueError(
                "Link outcomes must account for every label and eligible link"
            )
        if self.inline_bios is not None and self.inline_bios > self.labels:
            raise ValueError("More inline biographies than labels")
        if self.eligible_links is not None and self.eligible_links > self.labels:
            raise ValueError("More links than candidate labels")
        if (self.status == "roster") != bool(self.labels):
            raise ValueError("Only rosters have labels")
        if self.status in {"roster", "no_roster"} and not self.qualified:
            raise ValueError("Roster review requires a match")
        if self.status in SKIPPED | {"unconfirmed"} and self.qualified:
            raise ValueError("Unattempted or unconfirmed employer")
        return self


def fingerprint(plan, campaign):
    TypeAdapter(TrialLabel).validate_python(campaign)
    if not plan or len({r.domain for r in plan}) != len(plan):
        raise ValueError("Expected a nonempty plan with unique domains")
    groups = Counter((r.metro, r.sector, r.source) for r in plan)
    sources = directory_sources({r.source for r in plan})
    if any(len({groups[m, s, k] for k in sources}) != 1 for m, s, _ in groups):
        raise ValueError("Unbalanced plan")
    return sha256(
        json.dumps([campaign, sorted(r.model_dump_json() for r in plan)]).encode()
    ).hexdigest()


def _measure(item):
    if item is None or (
        item["checked"] is not None and item["checked"] > time.time() - WEEK
    ):
        return None
    return qualify.measure(item)


def classify(domain, result, seconds):
    raw = result["status"]
    status = {
        "unconfirmed_name": "unconfirmed",
        "team": "roster",
        "no_roster": "no_roster",
    }.get(raw)
    reason = None
    if not status:
        status = "denied" if result.get("denied") else "failed"
        if raw.startswith("HTTP "):
            reason = "http"
            if raw not in {"HTTP 401", "HTTP 403", "HTTP 429"}:
                status = "failed"
        elif raw == "gaierror":
            reason = "dns"
        elif raw in {"robots", "challenge"}:
            reason = raw
        else:
            reason = "other"
    return Outcome(
        domain=domain,
        status=status,
        eligible_links=result.get("eligible_links"),
        http_requests=result.get("http_requests"),
        inline_bios=result.get("inline_bios"),
        link_reasons=result.get("link_reasons"),
        reason=reason,
        dns_error=result.get("dns_error"),
        qualified=result["qualified"],
        labels=result["roles"],
        seconds=seconds,
    )


def collect(plan, roots, journal, campaign, *, workers=1):
    if workers not in (1, 2, 3):
        raise ValueError("Choose 1 to 3 parallel hosts")
    digest = fingerprint(plan, campaign)
    sources = directory_sources({r.source for r in plan})
    if set(roots) != set(sources):
        raise ValueError("Directory roots must match the plan")
    if len(plan) > 100:
        raise ValueError("Use at most 100 reviewed hosts per run")
    with ExitStack() as stack:
        databases = {}
        for source, root in roots.items():
            if not (root / "companies.duckdb").is_file():
                raise ValueError("Missing directory snapshot")
            db = stack.enter_context(closing(qualify.connect(root)))
            check_directory(db, source)
            databases[source] = db
        jobs = []
        countries = Counter()
        for row in plan:
            db = databases[row.source]
            if any(
                other.execute(
                    "SELECT 1 FROM observations WHERE domain=?", (row.domain,)
                ).fetchone()
                for key, other in databases.items()
                if key != row.source
            ):
                raise ValueError("Shared or misassigned host")
            found = db.execute(
                """SELECT c.*,o.hostname,q.checked FROM observations c
                JOIN origins o USING(region,domain)
                LEFT JOIN qualification q ON q.domain=c.domain WHERE c.domain=?""",
                (row.domain,),
            ).fetchall()
            if len(found) > 1:
                raise ValueError("Ambiguous host")
            if found:
                countries[row.metro, row.sector, found[0]["country"], row.source] += 1
            jobs.append((row, db, dict(found[0]) if found else None))
        missing_groups = {
            (row.metro, row.sector) for row, _, item in jobs if item is None
        }
        if any(
            len({countries[m, s, c, k] for k in sources}) != 1
            for m, s, c, _ in countries
            if (m, s) not in missing_groups
        ):
            raise ValueError("Mismatched countries")
        fd = os.open(journal, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            print(digest, file=output, flush=True)
            # Only independent domains run together. Keep database writes and
            # journal order on the caller thread and bound work in flight.
            pool = (
                stack.enter_context(ThreadPoolExecutor(max_workers=workers))
                if workers > 1
                else None
            )
            for start in range(0, len(jobs), workers):
                batch = jobs[start : start + workers]
                items = [job[2] for job in batch]
                results = pool.map(_measure, items) if pool else map(_measure, items)
                for (row, db, item), measured in zip(batch, results, strict=True):
                    if measured is None:
                        result = Outcome(
                            domain=row.domain, status="cooldown" if item else "missing"
                        )
                    else:
                        _, raw, seconds = measured
                        qualify.record(db, item, raw, seconds)
                        result = classify(row.domain, raw, seconds)
                    print(result.model_dump_json(), file=output, flush=True)


def load(path, plan, campaign):
    with path.open("rb") as stream:
        if stream.readline(66).strip() != fingerprint(plan, campaign).encode():
            raise ValueError("Plan or campaign changed")
        records = []
        while line := stream.readline(4097):
            if len(line) > 4096 or len(records) >= len(plan):
                raise ValueError("Invalid qualification journal")
            records.append(Outcome.model_validate_json(line))
    return records


def summarize(plan, records, trials, campaign):
    digest = fingerprint(plan, campaign)
    sources = directory_sources({r.source for r in plan})
    planned = {row.domain: row for row in plan}
    observations = {}
    for record in records:
        if record.domain not in planned or record.domain in observations:
            raise ValueError("Unexpected or duplicate qualification")
        observations[record.domain] = record
    attempts = defaultdict(list)
    ids = set()
    for trial in trials:
        row = planned.get(trial.domain)
        if (
            not row
            or trial.campaign != campaign
            or trial.source != row.source
            or trial.region != row.metro
            or trial.sector != row.sector
            or not trial.attempt_id
            or trial.attempt_id in ids
            or trial.domain not in observations
            or observations[trial.domain].status != "roster"
        ):
            raise ValueError("Verification does not match the qualification plan")
        ids.add(trial.attempt_id)
        attempts[trial.domain].append(trial)

    def counts(rows):
        observed = [observations[r.domain] for r in rows if r.domain in observations]
        checks = [t for r in rows for t in attempts[r.domain]]
        outcomes = Counter(r.status for r in observed)
        matched = sum(r.qualified for r in observed)
        attempted = sum(r.status not in SKIPPED for r in observed)
        rosters = [r for r in observed if r.status == "roster"]
        eligible = [r.eligible_links for r in rosters]
        inline = [r.inline_bios for r in rosters]
        reasons = Counter()
        for roster in rosters:
            if roster.link_reasons is None:
                reasons = None
                break
            reasons.update(roster.link_reasons)

        def sum_known(field):
            values = [getattr(t, field) for t in checks]
            return sum(values) if values and None not in values else None

        measured = [r.http_requests for r in observed if r.status not in SKIPPED]
        qualification_requests = (
            sum(measured) if measured and None not in measured else None
        )
        staff_requests = (
            sum_known("http_requests")
            if not any(t.interrupted for t in checks)
            else None
        )
        people = len({key for t in checks for key in t.accepted_ids})
        combined = None
        if (
            attempted == len(rows)
            and qualification_requests is not None
            and staff_requests is not None
            and len({t.domain for t in checks}) == outcomes["roster"]
        ):
            combined = qualification_requests + staff_requests
        return {
            "planned": len(rows),
            "qualification_requests": qualification_requests,
            "attempts_without_http": measured.count(0)
            if qualification_requests is not None
            else None,
            "qualification_decisions": sum(
                outcomes[key] for key in ("roster", "no_roster", "unconfirmed")
            ),
            "staff_requests": staff_requests,
            "links_per_1000_qualification_requests": round(
                1000 * sum(eligible) / qualification_requests, 4
            )
            if qualification_requests and None not in eligible
            else None,
            "accepted_per_1000_requests": round(1000 * people / combined, 4)
            if combined
            else None,
            "not_recorded": len(rows) - len(observed),
            "qualification_attempted": attempted,
            "matched_per_attempt": round(matched / attempted, 4) if attempted else None,
            "rosters_per_match": round(outcomes["roster"] / matched, 4)
            if matched
            else None,
            "dns_errors": dict(
                Counter(r.dns_error or "unknown" for r in observed if r.reason == "dns")
            ),
            "stop_reasons": dict(Counter(r.reason for r in observed if r.reason)),
            "inline_bios": sum(inline) if None not in inline else None,
            "link_reasons": dict(reasons) if reasons is not None else None,
            "eligible_links": sum(eligible) if None not in eligible else None,
            "links_per_attempt": round(sum(eligible) / attempted, 4)
            if attempted and None not in eligible
            else None,
            "rosters_without_links": eligible.count(0),
            "unknown_link_coverage": eligible.count(None),
            "linked_observations": sum_known("linked"),
            "biography_attempts": sum_known("checked"),
            "corroborated_observations": sum_known("corroborated"),
            "staff_seconds": round(sum(t.seconds for t in checks), 3)
            if not any(t.interrupted for t in checks)
            else None,
            "staff_api_usd": round(sum(t.api_usd for t in checks), 8),
            "qualification_seconds": round(sum(r.seconds for r in observed), 3),
            "outcomes": dict(sorted(outcomes.items())),
            "matched": matched,
            "rosters": outcomes["roster"],
            "labels": sum(r.labels for r in observed),
            "rosters_without_attempt": outcomes["roster"]
            - len({t.domain for t in checks}),
            "staff_attempted": len({t.domain for t in checks}),
            "staff_attempts": len(checks),
            "staff_completed": len({t.domain for t in checks if not t.failed}),
            "accepted": people,
        }

    groups = defaultdict(lambda: defaultdict(list))
    for row in plan:
        groups[row.metro + "/" + row.sector][row.source].append(row)
    total = counts(plan)
    strata = {
        k: {source: counts(rows) for source, rows in sorted(group.items())}
        for k, group in sorted(groups.items())
    }
    return {
        "plan_digest": digest,
        "overall": total,
        "sources": {
            source: counts([r for r in plan if r.source == source])
            for source in sources
        },
        "strata": strata,
        "qualification_complete": total["qualification_attempted"] == len(plan),
        "staff_complete": bool(total["rosters"])
        and total["staff_completed"] == total["rosters"],
        "paired_staff_coverage": all(
            len({v[k]["staff_completed"] for k in sources}) == 1
            and v[sources[0]]["staff_completed"] > 0
            for v in strata.values()
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("collect", "report"))
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--campaign", required=True)
    for option in ("ror", "overture", "osm", "trials"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args()
    plan = list(read_trials(args.plan, PlanEntry))
    if args.action == "collect":
        roots = {
            key: root
            for key in ("ror", "overture", "osm")
            if (root := getattr(args, key))
        }
        if len(roots) < 2 or args.trials:
            parser.error("Collect requires at least two directory roots and no trials")
        collect(plan, roots, args.journal, args.campaign, workers=args.workers)
    records = load(args.journal, plan, args.campaign)
    trials = read_trials(args.trials) if args.trials else []
    print(json.dumps(summarize(plan, records, trials, args.campaign), indent=2))


if __name__ == "__main__":
    main()
