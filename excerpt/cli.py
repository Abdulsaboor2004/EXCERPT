"""Operations CLI. No customer-facing web server or automatic outreach."""

import argparse
import json
import os
import re
import time
from pathlib import Path

from sqlalchemy import func, select

from .contracts import Settings
from .pipeline import Pipeline, suppress
from .schema import (
    Block,
    Company,
    Contact,
    Employment,
    Evidence,
    Job,
    Need,
    Person,
    Signal,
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
        .where(Employment.ended.is_(None))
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


def main():
    arg = argparse.ArgumentParser(prog="excerpt")
    arg.add_argument("--config", default="examples/demo.toml")
    arg.add_argument("--power", choices=["low", "balanced", "high"])
    sub = arg.add_subparsers(dest="cmd", required=True)
    for cmd in ("run", "watch", "status", "export"):
        sub.add_parser(cmd)
    for cmd in ("inspect", "suppress"):
        sub.add_parser(cmd).add_argument("person")
    find = sub.add_parser("find")
    find.add_argument("query")
    find.add_argument("--limit", type=int, default=25)
    args = arg.parse_args()
    os.umask(0o077)
    cfg = Settings.read(args.config)
    if args.power:
        cfg.power = args.power
    url = os.environ.get("EXCERPT_DATABASE_URL")
    if not url:
        Path("data").mkdir(exist_ok=True)
        if any(s.driver == "discovery" for s in cfg.sources):
            url = "sqlite:///data/discovery.sqlite"
        else:
            url = "sqlite:///data/excerpt.sqlite"
    store = Store(url)
    now = int(time.time())
    pipe = Pipeline(cfg)
    if args.cmd in ("watch", "run"):
        worker = Worker(store, cfg)
        failed = False
        try:
            while True:
                result = worker.run_one()
                if result:
                    emit(result)
                    failed |= result["status"] != "complete"
                elif args.cmd == "run":
                    return int(failed)
                else:
                    time.sleep(5)
        except KeyboardInterrupt:
            return 130

    with store.transaction(write=args.cmd == "suppress") as db:
        if args.cmd == "status":
            counts = {
                c.__tablename__: db.scalar(select(func.count()).select_from(c))
                for c in (Person, Company, Employment, Contact, Signal, Need, Block)
            }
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
            suppress(db, args.person, now)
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
