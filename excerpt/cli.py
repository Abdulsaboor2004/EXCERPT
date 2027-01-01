"""Operations CLI. No customer-facing web server or automatic outreach."""

import argparse
import json
import multiprocessing
import os
import re
import time
from pathlib import Path

import duckdb
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from . import mongo, research, trials
from .contracts import Settings
from .pipeline import Pipeline, fresh_proof, suppress
from .schema import (
    Block,
    Company,
    CompanyChannel,
    Contact,
    Employment,
    Evidence,
    Job,
    Need,
    Person,
    RenderObservation,
    RoleNeed,
    Signal,
    SourcePerson,
    SourceRun,
    Store,
)
from .worker import Worker


def emit(data):
    print(json.dumps(data, ensure_ascii=False, sort_keys=True), flush=True)


def report(db, cls, filter):
    return [
        {c.name: getattr(row, c.name) for c in cls.__table__.columns}
        for row in db.scalars(select(cls).where(filter))
    ]


def search(db, query, limit):
    # A constrained grammar translates only the supported predicates. No generated SQL.
    parsed = re.fullmatch(
        r"(?:find )?([\w &-]+?) in ([a-z]{2})( with email)?", query, re.IGNORECASE
    )
    if not parsed:
        raise ValueError("Expected 'find <title> in <CC> [with email]'")
    role, country, email = parsed.groups()
    latest = (
        select(
            Employment.id,
            func.row_number()
            .over(
                partition_by=Employment.person,
                order_by=(
                    Employment.started.desc(),
                    Employment.authority.desc(),
                    Employment.observed.desc(),
                    Employment.id,
                ),
            )
            .label("rank"),
        )
        .where(
            Employment.ended.is_(None),
            ~Employment.person.startswith("bio:") | fresh_proof(int(time.time())),
        )
        .subquery()
    )
    stmt = (
        select(Employment.person)
        .join(latest, latest.c.id == Employment.id)
        .where(
            latest.c.rank == 1,
            Employment.country == country.upper(),
            Employment.title.icontains(role, autoescape=True),
        )
    )
    if email:
        stmt = stmt.join(Contact, Contact.employment == Employment.id).where(
            Contact.kind == "email"
        )
    return db.scalars(stmt.order_by(Employment.person).limit(limit))


def metrics(db):
    renders = {
        row.source: json.loads(row.summary)
        for row in db.scalars(
            select(RenderObservation)
            .where(RenderObservation.observed > int(time.time()) - 86400)
            .order_by(RenderObservation.observed)
        )
    }
    totals = dict(
        db.execute(
            select(SourcePerson.source, func.count()).group_by(SourcePerson.source)
        ).all()
    )
    for name, runs, failures, seconds, usd, batch in db.execute(
        select(
            SourceRun.source,
            func.count(),
            func.count().filter(SourceRun.status != "complete"),
            func.sum(SourceRun.elapsed_seconds),
            func.sum(SourceRun.api_usd),
            func.min(SourceRun.min_batch),
        )
        .group_by(SourceRun.source)
        .order_by(SourceRun.source)
    ):
        n = totals.get(name, 0)
        yield {
            "source": name,
            "attempts": runs,
            **({"last_render": renders[name]} if name in renders else {}),
            "failed_or_lost": failures,
            "unique_accepted_professionals": n,
            "worker_seconds": round(seconds, 4),
            "estimated_api_usd": round(usd, 6),
            "min_batch": batch,
            "unique_per_worker_hour": round(n * 3600 / seconds, 2) if seconds else None,
        }


def consume_child(url, cfg, mode):
    return consume(Store(url), cfg, mode)


def consume(store, cfg, mode):
    worker = Worker(store, cfg)
    failed = False
    try:
        while True:
            result = worker.run_one()
            if result:
                emit(result)
                failed |= result["status"] != "complete"
            elif mode == "run":
                return int(failed)
            else:
                time.sleep(5)
    except KeyboardInterrupt:
        return 130


def database_url(cfg):
    override = os.environ.get("EXCERPT_DATABASE_URL")
    if override:
        return override
    drivers = {source.driver for source in cfg.sources}
    if "staff" in drivers:
        return "postgresql:///excerpt_staff"
    if "discovery" in drivers:
        return "postgresql:///excerpt_discovery"
    return "postgresql:///excerpt"


def main():
    arg = argparse.ArgumentParser(prog="excerpt")
    arg.add_argument("--config", default="examples/demo.toml")
    arg.add_argument("--power", choices=["low", "balanced", "high"])
    arg.add_argument("--workers", type=int, default=1)
    sub = arg.add_subparsers(dest="cmd", required=True)
    for cmd in ("run", "watch", "status", "export", "metrics", "company-contacts"):
        sub.add_parser(cmd)
    sub.add_parser("mongo-sync")
    for cmd in ("inspect", "suppress"):
        sub.add_parser(cmd).add_argument("person")
    for cmd in ("trial-check", "trial-run"):
        trial = sub.add_parser(cmd)
        trial.add_argument("campaign")
        trial.add_argument("plan", type=Path)
    sub.add_parser("trial-report").add_argument("campaign")
    export_trial = sub.add_parser("trial-export")
    export_trial.add_argument("campaign")
    export_trial.add_argument("output", type=Path)
    find = sub.add_parser("find")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=25)
    research.arguments(
        sub.add_parser("research", help="Read-only public company research")
    )
    args = arg.parse_args()
    os.umask(0o077)
    if args.cmd == "research":
        try:
            emit(research.run(args))
        except (ValueError, OSError, duckdb.Error, RuntimeError) as exc:
            arg.error(str(exc))
        return 0
    cfg = Settings.read(args.config)
    if args.cmd in ("trial-check", "trial-run"):
        cfg = trials.bind_plan(cfg, args.campaign, args.plan)
        if args.cmd == "trial-check":
            width = len({source.trial.source for source in cfg.sources})
            metric = "triples" if width == 3 else "pairs"
            emit({"domains": len(cfg.sources), metric: len(cfg.sources) // width})
            return 0
        args.cmd = "run"
    if args.power:
        cfg.power = args.power
    url = database_url(cfg)
    try:
        store = Store(url)
    except (SQLAlchemyError, ValueError):
        arg.error(
            "Database unavailable. Set EXCERPT_DATABASE_URL or start local PostgreSQL. See docs/storage.md."
        )
    now = int(time.time())
    pipe = Pipeline(cfg)
    if args.cmd == "mongo-sync":
        try:
            with MongoClient(
                os.environ["EXCERPT_MONGODB_URI"], serverSelectionTimeoutMS=5000
            ) as client:
                emit(
                    {"published": mongo.sync(store, client.excerpt.us_employment, now)}
                )
        except (KeyError, PyMongoError, ValueError):
            arg.error("Check EXCERPT_MONGODB_URI and private database access")
        return 0
    if args.cmd in ("watch", "run"):
        if args.workers == 1:
            return consume(store, cfg, args.cmd)
        if not 2 <= args.workers <= 32:
            arg.error(
                "Multiple workers require PostgreSQL and a worker count from 2 to 32"
            )
        store.engine.dispose()
        with multiprocessing.get_context("spawn").Pool(args.workers) as pool:
            return max(
                pool.starmap(consume_child, [(url, cfg, args.cmd)] * args.workers)
            )

    with store.transaction(write=args.cmd == "suppress") as db:
        if args.cmd == "trial-report":
            emit(trials.report(db, args.campaign))
        elif args.cmd == "trial-export":
            emit({"exported": trials.export_ledger(db, args.campaign, args.output)})
        elif args.cmd == "metrics":
            for row in metrics(db):
                emit(row)
        elif args.cmd == "company-contacts":
            for row in report(
                db, CompanyChannel, CompanyChannel.observed > now - 7 * 86400
            ):
                emit({**row, "status": "valid"})
        elif args.cmd == "status":
            counts = {
                c.__tablename__: db.scalar(select(func.count()).select_from(c))
                for c in (Person, Company, Employment, Contact, Signal, Need, Block)
            }
            counts["role_queue"] = [
                {"source": source, "reason": reason, "pending": count, "next_due": due}
                for source, reason, count, due in db.execute(
                    select(
                        RoleNeed.source,
                        RoleNeed.reason,
                        func.count(),
                        func.min(RoleNeed.due),
                    ).group_by(RoleNeed.source, RoleNeed.reason)
                )
            ]
            counts["jobs"] = [
                {
                    k: getattr(row, k)
                    for k in (
                        "id",
                        "due",
                        "progress",
                        "failures",
                        "last_error",
                        "last_ok",
                        "accepted",
                        "rejected",
                    )
                }
                for row in db.scalars(select(Job))
            ]
            emit(counts)
        elif args.cmd == "suppress":
            from .pipeline import key
            from .schema import StaffIdentity

            alias = db.get(StaffIdentity, args.person)
            person = alias.person if alias else args.person
            suppress(db, args.person, now)
            db.commit()
            if uri := os.getenv("EXCERPT_MONGODB_URI"):
                try:
                    with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
                        client.excerpt.us_employment.delete_many(
                            {"person_key": key("person", person)}
                        )
                except (PyMongoError, ValueError):
                    arg.error(
                        "Suppressed in PostgreSQL. MongoDB deletion pending. Retry mongo-sync."
                    )
            emit({"status": "suppressed"})
        elif args.cmd == "inspect":
            pid = args.person
            emit(
                {
                    "current": pipe.describe(db, pid, now),
                    "employment_history": report(
                        db, Employment, Employment.person == pid
                    ),
                    "evidence": report(db, Evidence, Evidence.person == pid),
                    "enrichment": report(db, Need, Need.person == pid),
                }
            )
        else:
            if args.cmd == "find":
                if not 1 <= args.limit <= 1000:
                    arg.error("limit must be between 1 and 1000")
                try:
                    ids = search(db, args.query, args.limit)
                except ValueError as err:
                    arg.error(str(err))
            else:
                ids = db.scalars(
                    select(Person.id)
                    .order_by(Person.id)
                    .execution_options(yield_per=200)
                )
            for pid in ids:
                row = pipe.describe(db, pid, now)
                if row:
                    emit(row)
