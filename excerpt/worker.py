"""A recoverable source queue with leased claims and atomic batch checkpoints."""

import os
import time
from importlib.metadata import entry_points
from itertools import islice
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import case, delete, exists, func, select, update

from .backlog import Backlog
from .contracts import Profile, parse
from .pipeline import Pipeline, lock
from .resolution import apply_staff
from .scheduling import priorities
from .schema import (
    CompanyChannel,
    Job,
    Need,
    RosterDigest,
    SourcePerson,
    SourceRun,
    StaffIdentity,
    StaffProof,
)
from .sources import DRIVERS, Denied, count_requests
from .staff import Staff
from .trials import finish_trial, start_trial

BATCH = {"low": 20, "balanced": 100, "high": 400}
LEASE = 300


def capacity(power):
    """Use the configured power as a ceiling, rechecking pressure between batches."""
    try:
        load = os.getloadavg()[0] / (os.cpu_count() or 1)
    except (AttributeError, OSError):
        load = 0
    try:
        free = next(
            int(line.split()[1])
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemAvailable:")
        )
    except (OSError, ValueError, StopIteration):
        free = float("inf")
    if load >= 1 or free < 512 * 1024:
        return 20, 0.5
    if load >= 0.75 or free < 1024 * 1024:
        return min(100, BATCH[power]), 0.15
    return BATCH[power], 0.05 if power == "low" else 0


def replace_roster(db, s, driver, now):
    # The staff driver caps biographies at 12, below the minimum atomic batch.
    db.execute(delete(CompanyChannel).where(CompanyChannel.source == s.id))
    aliases = dict(
        db.execute(
            select(StaffIdentity.local_id, StaffIdentity.person).filter_by(source=s.id)
        ).all()
    )
    deferred = {
        aliases.get(local_id, local_id): detail
        for local_id, detail in driver.deferred.items()
    }
    for proof in db.scalars(select(StaffProof).where(StaffProof.source == s.id)):
        if (
            proof.roster != s.path
            or proof.observed <= now - 7 * 86400
            or deferred.get(proof.person) != (proof.title, proof.bio)
        ):
            db.delete(proof)
    db.flush()
    for kind, value in driver.channels:
        db.add(
            CompanyChannel(
                source=s.id,
                kind=kind,
                value=value,
                company=s.organization["id"],
                country=s.organization["country"],
                url=s.path,
                observed=now,
            )
        )


class Worker:
    def __init__(self, store, config, clock=time.time):
        self.store = store
        self.config = config
        self.pipeline = Pipeline(config)
        self.clock = clock
        self.sources = {s.id: s for s in config.sources}
        self.drivers = {**DRIVERS, "staff": Staff}
        for plugin in entry_points(group="excerpt.sources"):
            if plugin.name not in self.drivers and any(
                s.driver == plugin.name for s in config.sources
            ):
                self.drivers[plugin.name] = plugin.load()
        self.order = {
            s.id: n
            for n, s in enumerate(
                sorted(
                    config.sources,
                    key=lambda s: {
                        "profiles": 0,
                        "enrichment": 1,
                        "signals": 2,
                        "intent": 3,
                        "verification": 4,
                    }[s.scope],
                )
            )
        }
        with store.transaction() as db:
            lock(db, "setup")
            for s in config.sources:
                if s.driver not in self.drivers:
                    raise ValueError("unknown driver")
                if not db.get(Job, s.id):
                    db.add(Job(id=s.id, due=self.order[s.id]))

    def claim(self):
        now = int(self.clock())
        with self.store.transaction() as db:
            # Keep dependent feeds behind any due or running profile shards.
            profiles = [s.id for s in self.sources.values() if s.scope == "profiles"]
            pending = db.scalar(
                select(
                    exists().where(
                        Job.id.in_(profiles),
                        (Job.due <= now) | (Job.token.is_not(None)),
                    )
                )
            )
            eligible = profiles if pending else self.sources
            due = select(Job).where(Job.id.in_(eligible), Job.due <= now)
            ordering = [Job.due, case(self.order, value=Job.id)]
            if pending and self.config.adaptive_staff:
                # Do not lock the entire window. The final claim rechecks eligibility.
                window = db.execute(
                    due.with_only_columns(Job.id, Job.token, Job.due, Job.last_ok)
                    .order_by(*ordering)
                    .limit(64)
                ).all()
                rank = priorities(db, window, self.sources, now)
                if rank:
                    ordering.insert(0, case(rank, value=Job.id, else_=len(rank)))
            job = db.scalar(
                due.order_by(*ordering).limit(1).with_for_update(skip_locked=True)
            )
            if not job:
                return None
            token = uuid4().hex
            start_trial(db, job, self.sources[job.id], now, token)
            job.token = token
            job.due = now + (900 if self.sources[job.id].driver == "staff" else LEASE)
            return job

    def owned(self, db, job):
        return db.scalar(
            select(Job)
            .where(Job.id == job.id, Job.token == job.token)
            .with_for_update()
        )

    def run_one(self):
        job = self.claim()
        if not job:
            return None
        s = self.sources[job.id]
        started = int(self.clock())
        tick = time.monotonic()
        self.min_batch = BATCH[self.config.power]
        with count_requests():
            result = self.process(job, s)
        if not result.get("skipped"):
            with self.store.transaction() as db:
                db.add(
                    SourceRun(
                        id=job.token,
                        source=s.id,
                        started=started,
                        status=result["status"],
                        elapsed_seconds=time.monotonic() - tick,
                        api_usd=s.estimated_api_usd,
                        min_batch=self.min_batch,
                    )
                )
        return result

    def process(self, job, s):
        started = time.monotonic()
        accepted = {}
        try:
            if s.scope == "enrichment":
                with self.store.transaction() as db:
                    if not db.scalar(
                        select(exists().where(Need.due <= int(self.clock())))
                    ):
                        active = self.owned(db, job)
                        if active:
                            active.due = int(self.clock()) + min(300, s.every_seconds)
                            active.token = None
                        return {
                            "source": s.id,
                            "status": "complete",
                            "skipped": "no_due_contacts",
                        }
            if s.driver == "staff":
                with self.store.transaction(write=False) as db:
                    cycle = db.scalar(
                        select(func.count())
                        .select_from(SourceRun)
                        .filter_by(source=s.id, status="complete")
                    )
                backlog = Backlog(self.store, s, int(self.clock()))
                options = {}
                if self.config.renderer.enabled:
                    options["renderer"] = self.config.renderer
                driver = self.drivers[s.driver](s, cycle, backlog, **options)
            else:
                driver = self.drivers[s.driver](s)
            cursor = job.progress if driver.fingerprint == job.fingerprint else 0
            stream = driver.rows(cursor)
            while True:
                size, pause = capacity(self.config.power)
                self.min_batch = min(size, self.min_batch)
                rows = list(islice(stream, size))
                now = int(self.clock())
                with self.store.transaction() as db:
                    active = self.owned(db, job)
                    if not active:
                        return {"source": s.id, "status": "lease_lost"}
                    if cursor == 0:
                        active.accepted = active.rejected = 0
                    if s.driver == "staff":
                        if driver.digest and rows:
                            lock(db, "roster:" + driver.digest)
                            mirror = db.scalar(
                                select(RosterDigest).where(
                                    RosterDigest.digest == driver.digest,
                                    RosterDigest.source != s.id,
                                    RosterDigest.observed > now - 7 * 86400,
                                )
                            )
                            if mirror:
                                driver.outcomes["mirrored_roster"] = len(rows)
                                driver.channels = []
                                driver.deferred = {}
                                driver.pending = {}
                                active.rejected = len(rows)
                                rows = []
                        replace_roster(db, s, driver, now)
                    for cursor, raw in rows:
                        try:
                            parsed = parse(raw)
                        except ValidationError:
                            result = "malformed"
                        else:
                            if s.driver == "staff":
                                local = parsed.person
                                result = apply_staff(
                                    db,
                                    self.pipeline,
                                    parsed,
                                    s,
                                    now,
                                    driver.references.get(local),
                                )
                                if result == "identity_conflict":
                                    driver.outcomes[result] += 1
                                    driver.pending[local] = result
                                if result == "accepted" and parsed.person != local:
                                    driver.outcomes["resolved_alias"] += 1
                            else:
                                result = self.pipeline.apply(db, parsed, s, now)
                        if result == "accepted":
                            active.accepted += 1
                            if isinstance(parsed, Profile):
                                if not db.get(SourcePerson, (s.id, parsed.person)):
                                    db.add(
                                        SourcePerson(source=s.id, person=parsed.person)
                                    )
                                if s.driver == "staff":
                                    if s.trial:
                                        accepted[parsed.person] = driver.methods[local]
                                    db.add(
                                        StaffProof(
                                            source=s.id,
                                            person=parsed.person,
                                            company=parsed.company,
                                            title=parsed.title,
                                            observed=int(parsed.observed.timestamp()),
                                            roster=s.path,
                                            bio=str(parsed.url),
                                        )
                                    )
                        else:
                            active.rejected += 1
                    if s.driver == "staff":
                        driver.outcomes["pending"] = backlog.replace(db, driver, now)
                    if s.driver == "staff" and active.accepted and driver.digest:
                        db.merge(
                            RosterDigest(
                                source=s.id, digest=driver.digest, observed=now
                            )
                        )
                    active.progress = cursor
                    active.fingerprint = driver.fingerprint
                    active.due = now + LEASE
                    if len(rows) < size:
                        if s.trial:
                            finish_trial(
                                db,
                                job.token,
                                time.monotonic() - started,
                                driver,
                                accepted,
                            )
                        active.token = active.last_error = None
                        active.failures = active.progress = 0
                        active.last_ok = now
                        active.due = now + s.every_seconds
                        if (
                            s.scope == "enrichment"
                            and s.id
                            == [
                                x.id
                                for x in self.config.sources
                                if x.scope == "enrichment"
                            ][-1]
                        ):
                            db.execute(
                                update(Need)
                                .where(Need.due <= now)
                                .values(
                                    attempts=Need.attempts + 1,
                                    due=now
                                    + min(
                                        x.every_seconds
                                        for x in self.config.sources
                                        if x.scope == "enrichment"
                                    ),
                                )
                            )
                        return {
                            "source": s.id,
                            "status": "complete",
                            "accepted": active.accepted,
                            "skipped_or_partial": active.rejected,
                            **(
                                {
                                    "bios": dict(driver.outcomes),
                                    "company_contacts": len(driver.channels),
                                }
                                if s.driver == "staff"
                                else {}
                            ),
                        }
                if pause:
                    time.sleep(pause)
        except Exception as error:  # noqa: BLE001 - isolate failures across untrusted source adapters
            # No raw input, database DSN, tokens or URLs in worker errors.
            with self.store.transaction() as db:
                active = self.owned(db, job)
                if active:
                    if s.trial:
                        finish_trial(db, job.token, time.monotonic() - started)
                    active.failures += 1
                    active.token = None
                    active.last_error = type(error).__name__
                    delay = (
                        max(86400, s.every_seconds)
                        if isinstance(error, Denied)
                        else min(86400, 60 * 2 ** min(10, active.failures - 1))
                    )
                    active.due = int(self.clock()) + delay
            result = {"source": s.id, "status": "failed", "error": type(error).__name__}
            if isinstance(error, Denied) and str(error) in {
                "challenge",
                "blocked",
                "robots",
                "size limit",
                "cleanup_failed",
                "render_cached",
                "render_failed",
                "render_timeout",
                "render_empty",
            }:
                result["reason"] = str(error)
            return result
