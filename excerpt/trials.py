"""Opt-in staff trial accounting. No fetches and no raw evidence in reports."""

import os
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal

from sqlalchemy import func, select

from .contracts import Settings, TrialConfig
from .coverage import Review, Trial, compare_trials, directory_sources, read_trials
from .schema import TrialAttempt, TrialPerson, TrialTraffic
from .sources import current_requests


class PlanEntry(Review):
    source: Literal["ror", "overture", "osm"]


def bind_plan(cfg, campaign, path):
    """Join reviewed labels only to existing authorized staff configurations."""
    approved = defaultdict(list)
    for source in cfg.sources:
        if source.driver == "staff":
            approved[source.organization["domain"].removeprefix("www.")].append(source)
    seen = set()
    selected = []
    strata = defaultdict(Counter)
    for row in read_trials(path, PlanEntry):
        if row.domain in seen or len(approved[row.domain]) != 1:
            raise ValueError("Each plan domain needs one unique reviewed staff mapping")
        seen.add(row.domain)
        source = approved[row.domain][0]
        tag = TrialConfig(
            campaign=campaign, source=row.source, region=row.metro, sector=row.sector
        )
        if source.trial and source.trial != tag:
            raise ValueError("Conflicting trial labels")
        budget = source.organization.get("max_bios", 6)
        if type(budget) is not int or not 1 <= budget <= 12:
            raise ValueError("Trial biography budget must be 1 to 12")
        strata[
            row.metro,
            row.sector,
            source.organization["country"],
            budget,
            source.every_seconds,
        ][row.source] += 1
        selected.append(source.model_dump() | {"trial": tag.model_dump()})
    sources = directory_sources(set().union(*strata.values()))
    if any(len({counts[s] for s in sources}) != 1 for counts in strata.values()):
        raise ValueError(
            "Balance all sources by metro, sector, country, biography budget and cadence"
        )
    return Settings.model_validate(
        cfg.model_dump() | {"sources": selected, "adaptive_staff": False}
    )


def attempt_id(token):
    return sha256(("trial:" + token).encode()).hexdigest()


def start_trial(db, job, source, now, token):
    if job.token:
        previous = db.get(TrialAttempt, attempt_id(job.token))
        if previous and previous.status == "running":
            previous.status = "interrupted"
    if source.trial:
        db.add(
            TrialAttempt(
                id=attempt_id(token),
                publisher=source.id,
                domain=source.organization["domain"].removeprefix("www."),
                started=now,
                status="running",
                api_usd=source.estimated_api_usd,
                **source.trial.model_dump(),
            )
        )


def finish_trial(db, token, seconds, driver=None, accepted=None):
    """Called under the job ownership lock, in the same transaction as staff evidence."""
    row = db.get(TrialAttempt, attempt_id(token))
    if not row or row.status != "running":
        return
    requests = current_requests()
    if requests is not None:
        db.add(TrialTraffic(attempt=row.id, http_requests=requests))
    row.seconds = seconds
    row.status = "failed" if driver is None else "complete"
    if driver is None:
        return
    row.labels = driver.outcomes["labels"]
    row.linked = driver.outcomes["linked"]
    row.checked = driver.outcomes["checked"]
    row.corroborated = len(driver.records)
    row.disagreements = driver.outcomes["disagreement"]
    row.denied = driver.outcomes["denied"]
    row.unavailable = driver.outcomes["unavailable"]
    for person, method in accepted.items():
        db.add(TrialPerson(attempt=row.id, person=person, method=method))


def ledger(db, campaign):
    stmt = (
        select(
            TrialAttempt,
            TrialTraffic.http_requests,
            TrialPerson.person,
            TrialPerson.method,
        )
        .outerjoin(TrialTraffic, TrialTraffic.attempt == TrialAttempt.id)
        .outerjoin(TrialPerson, TrialPerson.attempt == TrialAttempt.id)
        .where(TrialAttempt.campaign == campaign, TrialAttempt.status != "running")
        .order_by(TrialAttempt.started, TrialAttempt.id, TrialPerson.person)
        .execution_options(yield_per=500)
    )
    for (row, requests), group in groupby(
        db.execute(stmt), lambda item: (item[0], item[1])
    ):
        members = {
            sha256(f"{campaign}|{person}".encode()).hexdigest(): method
            for _, _, person, method in group
            if person
        }
        yield Trial(
            campaign=campaign,
            attempt_id=row.id,
            domain=row.domain,
            source=row.source,
            region=row.region,
            sector=row.sector,
            seconds=row.seconds,
            http_requests=requests,
            api_usd=row.api_usd,
            failed=row.status != "complete",
            interrupted=row.status == "interrupted",
            candidate_labels=row.labels,
            linked=row.linked,
            checked=row.checked,
            corroborated=row.corroborated,
            disagreements=row.disagreements,
            denied=row.denied,
            unavailable=row.unavailable,
            accepted_ids=sorted(members),
            translated_ids=sorted(k for k, v in members.items() if v == "translated"),
            literal_ids=sorted(k for k, v in members.items() if v == "literal"),
        )


def report(db, campaign):
    running = db.scalar(
        select(func.count())
        .select_from(TrialAttempt)
        .filter_by(campaign=campaign, status="running")
    )
    return {"running": running, **compare_trials(ledger(db, campaign))}


def export_ledger(db, campaign, path):
    # Use the offline reader's limits. Never publish a partial or unreadable ledger.
    count = 0
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staging = Path(tmp.name)
        try:
            for row in ledger(db, campaign):
                data = (row.model_dump_json() + "\n").encode()
                count += 1
                if (
                    count > 100000
                    or len(data) > 65536
                    or tmp.tell() + len(data) > 16 * 1024**2
                ):
                    raise ValueError(
                        "Trial exceeds offline limits, use smaller campaigns"
                    )
                tmp.write(data)
            tmp.close()
            os.link(staging, path)
        finally:
            tmp.close()
            staging.unlink(missing_ok=True)
    return count
