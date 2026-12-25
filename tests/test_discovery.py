import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError

import pytest
from sqlalchemy import func, select

from excerpt import discovery as d
from excerpt.contracts import Settings
from excerpt.pipeline import Pipeline, suppress
from excerpt.schema import Contact, Evidence, Need, Person, Store
from excerpt.worker import Worker

ROOT = Path(__file__).parents[1]
CATALOG = b"""
landscape:
- subcategories:
  - name: Cloud
    items:
      - homepage_url: https://www.example.com/product
        crunchbase: https://unrelated.example.net
  - name: Nonprofit
    items:
      - homepage_url: https://another.example.com/
"""


def result(*rows):
    return json.dumps(
        {
            "results": {
                "bindings": [{k: {"value": v} for k, v in row.items()} for row in rows]
            }
        }
    ).encode()


@pytest.fixture
def discovery(tmp_path, monkeypatch):
    config = Settings.read(ROOT / "examples/discovery.toml")
    source = config.sources[0]
    source.path = str(tmp_path)
    seed = result(
        {
            "company": "org/Q100",
            "industry": "wd/Q880371",
            "site": "https://example.com/",
        }
    )
    item = {
        "company": "org/Q100",
        "person": "person/Q101",
        "personLabel": "Test Example",
        "companyLabel": "Example Group",
        "country": "US",
        "statement": "source:1",
        "ref": "true",
    }
    responses = iter([CATALOG, seed, result(item, item, dict(item, country="GB"))])
    monkeypatch.setattr(d, "acquire", lambda *_: next(responses))
    monkeypatch.setattr(d.time, "sleep", lambda _: None)
    profiles, summary = d.prepare(source)
    assert (
        not profiles and summary["candidate_roles"] == 1 and summary["source_rows"] == 3
    )
    return config


def review(source, **updates):
    row = {
        "company": "wd:Q100",
        "person": "wd:Q101",
        "name": "Test Example",
        "company_name": "Example Group",
        "decision": "confirm",
        "country": "US",
        "url": "https://ir.example.com/team",
        "checked": datetime.now(UTC).isoformat(),
    }
    row.update(updates)
    Path(source.path, "reviews.jsonl").write_bytes(d.encoded(row))
    return row


def test_domain_boundary_and_sources():
    assert d.sites(CATALOG) == {"example.com"}
    assert not d.match_companies(
        [
            {
                "site": "https://example.com.fakesite.org",
                "industry": "wd/Q880371",
                "company": "wd/Q123",
            }
        ],
        {"example.com"},
        [],
    )
    assert not d.match_companies(
        [
            {
                "site": "https://example.com",
                "industry": "wd/Q880371",
                "company": "wd/Q123>",
            }
        ],
        {"example.com"},
        [],
    )


@pytest.mark.parametrize(
    ("change", "outcome"),
    [
        ({"decision": "reject"}, "conflict"),
        ({"name": "Wrong Person"}, "changed"),
        ({"country": "FR"}, "changed"),
        ({"url": "https://example.com.fake.org"}, "domain_mismatch"),
        ({"url": "https://attacker.example@example.com"}, "domain_mismatch"),
        ({"checked": (datetime.now(UTC) - timedelta(days=31)).isoformat()}, "expired"),
        ({"checked": (datetime.now(UTC) + timedelta(days=1)).isoformat()}, "expired"),
    ],
)
def test_hold_unconfirmed(discovery, change, outcome):
    source = discovery.sources[0]
    review(source, **change)
    rows, stats = d.prepare(source, offline=True)
    assert not rows and stats["decisions"] == {outcome: 1}


def test_review_replay_deletion(discovery, tmp_path):
    source = discovery.sources[0]
    review(source)
    store = Store("sqlite:///" + str(tmp_path / "test.sqlite"))
    now = int(datetime.now(UTC).timestamp())
    worker = Worker(store, discovery, lambda: now)
    assert worker.run_one()["accepted"] == 1
    worker.clock = lambda: now + d.DAY
    assert worker.run_one()["accepted"] == 1
    with store.transaction() as db:
        assert [
            db.scalar(select(func.count()).select_from(x))
            for x in (Person, Contact, Need, Evidence)
        ] == [1, 0, 1, 2]
        assert Pipeline(discovery).describe(db, "wd:Q101", now)["contacts"] == {}
        review(source, decision="reject")
        assert Pipeline(discovery).describe(db, "wd:Q101", now) is None
        suppress(db, "wd:Q101", now)
    review(source)
    worker.clock = lambda: now + 2 * d.DAY
    assert worker.run_one()["accepted"] == 0
    with store.transaction() as db:
        assert db.get(Person, "wd:Q101") is None


def test_empty_and_truncated_fail():
    for raw in [result(), result({"company": "Q1"})]:
        with pytest.raises(ValueError):
            d.unpack(raw, 1)


def test_retry_after(tmp_path, monkeypatch):
    class RateLimited:
        def open(self, *a, **kw):
            raise HTTPError(d.WDQS, 429, "wait", {"Retry-After": "1200"}, None)

    monkeypatch.setattr(d, "build_opener", lambda _: RateLimited())
    with pytest.raises(HTTPError):
        d.acquire(tmp_path, d.WDQS)
    assert float((tmp_path / "retry-at").read_text()) >= d.time.time() + 1190
    with pytest.raises(TimeoutError):
        d.acquire(tmp_path, d.WDQS)


def test_no_network_when_offline(tmp_path):
    with pytest.raises(ValueError):
        d.snapshot(tmp_path, [], offline=True)


def test_review_file_duplicate(discovery):
    source = discovery.sources[0]
    r = review(source)
    with Path(source.path, "reviews.jsonl").open("ab") as f:
        f.write(d.encoded(r))
    with pytest.raises(ValueError, match="Duplicate"):
        d.prepare(source, offline=True)


def test_review_action(discovery):
    source = discovery.sources[0]
    pair = ["wd:Q100", "wd:Q101"]
    d.review_role(source, pair, "confirm", "GB", "https://example.com/executives", True)
    profiles, summary = d.prepare(source, offline=True)
    assert summary["confirmed_people"] == 1
    assert profiles[0]["title"] == "Co-Chief Executive Officer"
    with pytest.raises(ValueError, match="domain_mismatch"):
        d.review_role(source, pair, "confirm", "GB", "https://publisher.invalid/team")
    assert d.prepare(source, offline=True)[0] == profiles
    d.review_role(source, pair, "reject", None, "https://example.com/change")
    assert not d.prepare(source, offline=True)[0]


def test_unselected_market(discovery):
    source = discovery.sources[0]
    source.organization["markets"] = ["US"]
    with pytest.raises(ValueError, match="changed"):
        d.review_role(
            source,
            ["wd:Q100", "wd:Q101"],
            "confirm",
            "GB",
            "https://example.com/executives",
        )
