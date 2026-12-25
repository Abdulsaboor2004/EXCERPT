"""A recoverable source queue with leased claims and atomic batch checkpoints."""

import time
from importlib.metadata import entry_points
from itertools import islice
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import case, exists, select, update

from .contracts import parse
from .pipeline import Pipeline, lock
from .schema import Job, Need
from .sources import DRIVERS, Denied

BATCH = {"low": 20, "balanced": 100, "high": 400}
LEASE = 300


class Worker:
    def __init__(self, store, config, clock=time.time):
        self.store = store
        self.config = config
        self.pipeline = Pipeline(config)
        self.clock = clock
        self.sources = {s.id: s for s in config.sources}
        self.drivers = DRIVERS.copy()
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
            job = db.scalar(
                select(Job)
                .where(Job.id.in_(eligible), Job.due <= now)
                .order_by(Job.due, case(self.order, value=Job.id))
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if not job:
                return None
            job.token = uuid4().hex
            job.due = now + LEASE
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
            driver = self.drivers[s.driver](s)
            cursor = job.progress if driver.fingerprint == job.fingerprint else 0
            stream = driver.rows(cursor)
            size = BATCH[self.config.power]
            while True:
                rows = list(islice(stream, size))
                now = int(self.clock())
                with self.store.transaction() as db:
                    active = self.owned(db, job)
                    if not active:
                        return {"source": s.id, "status": "lease_lost"}
                    if cursor == 0:
                        active.accepted = active.rejected = 0
                    for cursor, raw in rows:
                        try:
                            parsed = parse(raw)
                        except ValidationError:
                            result = "malformed"
                        else:
                            result = self.pipeline.apply(db, parsed, s, now)
                        if result == "accepted":
                            active.accepted += 1
                        else:
                            active.rejected += 1
                    active.progress = cursor
                    active.fingerprint = driver.fingerprint
                    active.due = now + LEASE
                    if len(rows) < size:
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
                        }
                if self.config.power == "low":
                    time.sleep(0.05)
        except Exception as error:  # noqa: BLE001 - isolate failures across untrusted source adapters
            # No raw input, database DSN, tokens or URLs in worker errors.
            with self.store.transaction() as db:
                active = self.owned(db, job)
                if active:
                    active.failures += 1
                    active.token = None
                    active.last_error = type(error).__name__
                    delay = (
                        max(86400, s.every_seconds)
                        if isinstance(error, Denied)
                        else min(86400, 60 * 2 ** min(10, active.failures - 1))
                    )
                    active.due = int(self.clock()) + delay
            return {"source": s.id, "status": "failed", "error": type(error).__name__}
