import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from excerpt.cli import search
from excerpt.contracts import Settings, normalize, parse
from excerpt.pipeline import DAY, Pipeline, suppress
from excerpt.schema import (
    Block,
    Branch,
    Company,
    Contact,
    Employment,
    Evidence,
    Need,
    Person,
    Signal,
    Store,
)
from excerpt.sources import DRIVERS, Denied, fetch
from excerpt.worker import LEASE, Worker

ROOT = Path(__file__).parents[1]
NOW = int(datetime(2026, 3, 1, tzinfo=UTC).timestamp())
PROFILE = json.loads((ROOT / "examples/profiles.jsonl").read_text().splitlines()[0])


@pytest.fixture
def cfg():
    return Settings.read(ROOT / "examples/demo.toml")


@pytest.fixture
def store(tmp_path, monkeypatch):
    # PG tests use a unique schema and never clear the caller's database.
    url = os.environ.get("EXCERPT_TEST_POSTGRES")
    if not url:
        obj = Store("sqlite:///" + str(tmp_path / "test.sqlite"))
        yield obj
        obj.engine.dispose()
        return
    import psycopg

    schema = "pilot_" + uuid4().hex
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("CREATE SCHEMA " + schema)
        try:
            monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema}")
            obj = Store(url)
            yield obj
            obj.engine.dispose()
        finally:
            conn.execute("DROP SCHEMA " + schema + " CASCADE")


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def drain(worker):
    while result := worker.run_one():
        assert result["status"] == "complete", result


def test_demo_resume_and_suppress(store, cfg):
    worker = Worker(store, cfg, lambda: NOW)
    drain(worker)
    assert worker.run_one() is None
    worker.clock = lambda: NOW + DAY
    drain(worker)
    with store.transaction() as db:
        assert [
            count(db, t)
            for t in (Person, Company, Branch, Employment, Contact, Signal, Need)
        ] == [2, 2, 3, 3, 2, 2, 1]
        assert list(search(db, "find founder in US with email", 10)) == ["demo:1"]
        assert list(search(db, "Engineer in GB with email", 10)) == []
        view = worker.pipeline.describe(db, "demo:1", NOW)
        assert view["contacts"]["phone"] == {"value": "+12025550123", "status": "valid"}
        assert view["factors"]["funding"] > 0
        assert db.get(Need, "demo:2").missing == "email,phone"
        suppress(db, "demo:1", NOW)
    worker.clock = lambda: NOW + 2 * DAY
    drain(worker)
    with store.transaction() as db:
        assert [count(db, t) for t in (Person, Contact, Signal, Block)] == [1, 0, 1, 1]
        assert not db.scalar(select(Evidence).where(Evidence.person == "demo:1"))


@pytest.mark.parametrize("reverse", [True, False])
def test_ordering(store, cfg, reverse):
    pipe = Pipeline(cfg)
    rows = [
        dict(
            PROFILE,
            company="another",
            started="2016-01-01",
            ended="2025-12-31",
            email="old@example.com",
        ),
        PROFILE,
    ]
    with store.transaction() as db:
        for raw in rows[::-1] if reverse else rows:
            pipe.apply(db, parse(raw), cfg.sources[1], NOW)
        assert count(db, Signal) == 1
        assert (
            pipe.describe(db, "demo:1", NOW)["contacts"]["email"]["value"]
            == "alex@example.com"
        )
        assert count(db, Employment) == 2
        pipe.apply(
            db,
            parse(dict(PROFILE, title="Stale", observed="2026-01-10T00:00:00Z")),
            cfg.sources[1],
            NOW,
        )
        assert pipe.describe(db, "demo:1", NOW)["title"] == "Founder"


def test_scoring_intent_and_scope(store, cfg):
    pipe = Pipeline(cfg)
    intent = cfg.sources[3].model_copy(update={"scope": "intent"})
    r = parse(
        {
            "kind": "event",
            "signal": "visit",
            "person": "demo:1",
            "observed": "2026-03-01T00:00:00Z",
            "url": "https://site.example.com/",
            "company": "demo:river",
            "event_id": "1",
        }
    )
    with store.transaction() as db:
        pipe.apply(db, parse(PROFILE), cfg.sources[1], NOW)
        assert pipe.apply(db, r, intent, NOW) == "scope"
        cfg.intent_connected = True
        assert (
            pipe.apply(db, r.model_copy(update={"person": None}), intent, NOW)
            == "scope"
        )
        assert pipe.apply(db, r, intent, NOW) == "accepted"
        assert pipe.describe(db, "demo:1", NOW + 14 * DAY)["factors"]["visit"] == 7.5
        cfg.intent_connected = False
        assert "visit" not in pipe.describe(db, "demo:1", NOW)["factors"]


def test_filters(store, cfg):
    p = Pipeline(cfg)
    with store.transaction() as db:
        for values in [
            {"country": "IN"},
            {"sector": "government"},
            {"sector": "nonprofit"},
            {"sector": "education"},
        ]:
            assert (
                p.apply(db, parse(dict(PROFILE, **values)), cfg.sources[1], NOW)
                == "filtered"
            )
        assert count(db, Person) == 0
    assert normalize("phone", "not a number", "US") is None
    assert normalize("email", "foo@", "US") is None
    with pytest.raises(ValidationError):
        parse(dict(PROFILE, started="2099-01-01"))


def test_leases_concurrent_and_recovery(store, cfg):
    cfg.sources = cfg.sources[:1]
    w = Worker(store, cfg, lambda: NOW)
    with ThreadPoolExecutor(max_workers=4) as pool:
        leases = [j for j in pool.map(lambda _: w.claim(), range(4)) if j]
    assert len(leases) == 1
    w.clock = lambda: NOW + LEASE
    assert w.run_one()["status"] == "complete"
    with store.transaction() as db:
        assert w.owned(db, leases[0]) is None


def test_worker_resumes_only_committed_batches(store, cfg, monkeypatch):
    positions = []

    class Broken:
        def __init__(self, s):
            self.fingerprint = "constant"

        def rows(self, pos):
            positions.append(pos)
            for i in range(pos, 24):
                if i == 22 and pos == 0:
                    raise OSError("secret details")
                yield i + 1, dict(PROFILE, person="pid" + str(i))

    monkeypatch.setitem(DRIVERS, "broken", Broken)
    cfg.sources = cfg.sources[:1]
    cfg.sources[0].driver = "broken"
    w = Worker(store, cfg, lambda: NOW)
    res = w.run_one()
    assert res["error"] == "OSError" and "secret" not in str(res)
    assert w.run_one() is None
    with store.transaction() as db:
        assert count(db, Person) == 20
    w.clock = lambda: NOW + 60
    drain(w)
    assert positions == [0, 20]
    with store.transaction() as db:
        assert count(db, Person) == 24


def test_fetch_blocks_private_and_disallowed():
    with pytest.raises(Denied):
        fetch("https://127.0.0.1/test")
    with patch("excerpt.sources.get", return_value="User-agent: *\nDisallow: /") as get:
        with pytest.raises(Denied):
            fetch("https://8.8.8.8/test")
        get.assert_called_once()


def test_malformed_row_does_not_stop_source(store, cfg, tmp_path):
    path = tmp_path / "profiles.jsonl"
    path.write_text("bad json\n" + json.dumps(PROFILE) + "\n")
    cfg.sources = cfg.sources[1:2]
    cfg.sources[0].path = str(path)
    result = Worker(store, cfg, lambda: NOW).run_one()
    assert result["status"] == "complete"
    with store.transaction() as db:
        assert count(db, Person) == 1


def test_verified_then_bounced(store, cfg):
    pipe = Pipeline(cfg)
    source = cfg.sources[1].model_copy(update={"scope": "verification"})
    report = {
        "person": "demo:1",
        "kind": "verification",
        "channel": "email",
        "company": "demo:river",
        "value": "alex@example.com",
        "result": "verified",
        "observed": "2026-02-10T00:00:00Z",
        "url": "https://crm.example.com/report",
    }
    with store.transaction() as db:
        pipe.apply(db, parse(PROFILE), cfg.sources[1], NOW)
        assert pipe.apply(db, parse(report), cfg.sources[1], NOW) == "scope"
        assert pipe.apply(db, parse(report), source, NOW) == "accepted"
        assert (
            pipe.describe(db, "demo:1", NOW)["contacts"]["email"]["status"]
            == "verified"
        )
        assert (
            pipe.describe(db, "demo:1", NOW + 91 * DAY)["contacts"]["email"]["status"]
            == "valid"
        )
        pipe.apply(
            db,
            parse(dict(report, result="bounced", observed="2026-02-25T00:00:00Z")),
            source,
            NOW,
        )
        pipe.apply(db, parse(PROFILE), cfg.sources[1], NOW)
        assert pipe.describe(db, "demo:1", NOW)["contacts"] == {}
        assert db.get(Need, "demo:1").missing == "email,phone"


def test_enrich_missing_start_date(store, cfg):
    pipe = Pipeline(cfg)
    with store.transaction() as db:
        pipe.apply(db, parse(dict(PROFILE, started=None)), cfg.sources[1], NOW)
        assert pipe.describe(db, "demo:1", NOW)["started"] is None
        pipe.apply(db, parse(PROFILE), cfg.sources[1], NOW)
        pipe.apply(db, parse(PROFILE), cfg.sources[1], NOW)
        assert pipe.describe(db, "demo:1", NOW)["started"] == "2026-01-01"
        assert count(db, Employment) == 1


def test_dependency_barrier(store, cfg):
    w = Worker(store, cfg, lambda: NOW)
    assert {w.claim().id, w.claim().id} == {"team", "roster"}
    assert w.claim() is None


def test_wikidata_requires_explicit_org(tmp_path, cfg):
    from excerpt.wikidata import WikidataRoles

    s = Settings.read(ROOT / "examples/wikidata.toml").sources[0]
    path = tmp_path / "entity.json"
    s.path = str(path)
    role = {
        "mainsnak": {"datavalue": {"value": {"id": "Q484876"}}},
        "rank": "normal",
        "qualifiers": {
            "P580": [
                {
                    "datavalue": {
                        "value": {
                            "precision": 11,
                            "calendarmodel": "https://www.wikidata.org/entity/Q1985727",
                            "time": "+2020-03-01T00:00:00Z",
                        }
                    }
                }
            ],
            "P2389": [{"datavalue": {"value": {"id": "Q2283"}}}],
        },
    }
    item = {
        "labels": {"en": {"value": "Test Example"}},
        "claims": {"P39": [role]},
        "modified": "2025-01-05T00:00:00Z",
        "lastrevid": 55,
    }
    snapshot = {"entities": {"Q123": item}}
    path.write_text(json.dumps(snapshot))
    [(pos, row)] = list(WikidataRoles(s).rows(0))
    assert pos == 1 and parse(row).company == "wd:Q2283"
    del role["qualifiers"]["P2389"]
    path.write_text(json.dumps(snapshot))
    assert list(WikidataRoles(s).rows(0)) == []


def test_https_blocks_redirects():
    from excerpt.sources import get

    with patch("excerpt.sources.HTTPSConnection") as client:
        client.return_value.getresponse.return_value.status = 302
        with pytest.raises(Denied):
            get("publisher.example.com", "/", "8.8.8.8")
        assert client.return_value.request.call_count == 1
