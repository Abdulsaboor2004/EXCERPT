import json
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import func, select

from excerpt import benchmark, qualify, regions
from excerpt.companies import refresh
from excerpt.contracts import Settings
from excerpt.pipeline import Pipeline, suppress
from excerpt.schema import Employment, Person, StaffIdentity, StaffProof
from excerpt.sources import Denied
from excerpt.staff import agrees, bio_reference
from excerpt.worker import Worker


def test_manifest(tmp_path):
    rows = regions.manifest(Path("examples/regions.tsv"))
    assert len(rows) == 100
    assert sum(c == "US" for c, _ in rows) == 51
    for data in (
        "US europe/germany",
        "DE north-america/us/vermont",
        "XX europe/xx",
        "DE europe/../us",
        "DE europe/berlin\nDE europe/berlin",
    ):
        p = tmp_path / "invalid"
        p.write_text(data)
        with pytest.raises(ValueError):
            regions.manifest(p)


def test_batch_budget(tmp_path, monkeypatch):
    entries = [("US", "north-america/us/" + i) for i in ("texas", "hawaii", "alaska")]

    def fake_download(region, root, limit, meter):
        meter(limit)
        return region

    monkeypatch.setattr(regions, "download", fake_download)
    monkeypatch.setattr(
        regions,
        "osm_rows",
        lambda *args: [
            ("example.com", "Example", "it", "https://example.com/", "www.example.com")
        ],
    )
    result = list(regions.run(tmp_path, entries, 15, 10, 1))
    assert [r["status"] for r in result] == ["ok", "ok", "budget_stop", "summary"]
    assert result[-1]["download_bytes"] == 15
    assert result[-1]["unique_country_hosts"] == 1


ITEM = {"hostname": "www.example.com", "domain": "example.com", "name": "Example Inc"}
HOME = '<title>Example – home</title><a href="https://other.com/team">Our Team</a><a href="/about">About</a>'
ROSTER = '<main><h2>Our Team</h2><article><h3><a href="/person">Jane Doe</a></h3><p>Senior Platform Engineer</p></article></main>'


def test_qualified_navigation():
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.side_effect = [
            HOME,
            '<a href="/equipe">Notre équipe</a>',
            ROSTER,
        ]
        outcome = qualify.check(ITEM)
        assert outcome["team"] == "https://www.example.com/equipe"
        assert outcome["roles"] == 1 and outcome["categories"]["engineers"] == 1
        assert outcome["pages"] == 3
        assert all(
            call.args[0].startswith("https://www.example.com/")
            for call in site.return_value.read.call_args_list
        )


@pytest.mark.parametrize(
    "page",
    [
        "<title>Example domain for sale</title>",
        "<title>Different</title>",
        "<title>Exampleton</title>",
    ],
)
def test_name_mismatch(page):
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = page + '<a href="/team">Team</a>'
        assert not qualify.check(ITEM)["qualified"]
        assert site.return_value.read.call_count == 1


def test_robots_and_host():
    with patch("excerpt.qualify.PublicSite") as site:
        assert (
            qualify.check(ITEM | {"hostname": "127.0.0.1"})["status"] == "invalid_host"
        )
        site.assert_not_called()
        site.return_value.read.side_effect = Denied("robots")
        assert qualify.check(ITEM)["status"] == "robots"


def fixture_directory(tmp_path):
    db = qualify.connect(tmp_path)
    for region, country in [("europe/berlin", "DE"), ("us/texas", "US")]:
        refresh(
            db,
            region,
            country,
            [
                (
                    f"example{i}.com",
                    "Example",
                    "it",
                    "https://example.com",
                    f"www.example{i}.com",
                )
                for i in range(6)
            ],
        )
    return db


def test_sharing_hosts_and_cooldown(tmp_path):
    db = fixture_directory(tmp_path)
    now = int(time.time())
    jobs = qualify.candidates(db, 20, now)
    assert len(jobs) == 6
    with patch("excerpt.qualify.PublicSite", side_effect=Denied("robots")):
        qualify.record(db, jobs[0], qualify.check(jobs[0]), 0.2)
    assert len(qualify.candidates(db, 20, now)) == 5
    assert len(qualify.candidates(db, 20, now + 8 * 86400)) == 6
    db.close()


@pytest.mark.parametrize("delay", [0, 22])
def test_benchmark_wall_clock(tmp_path, monkeypatch, delay):
    db = fixture_directory(tmp_path)
    now = [int(time.time())]

    def step(dt):
        now[0] += dt

    def measure(item):
        step(delay)
        return (
            item,
            {
                "status": "no_roster",
                "qualified": True,
                "team": None,
                "pages": 1,
                "roles": 0,
                "categories": {},
            },
            delay,
        )

    monkeypatch.setattr(benchmark, "measure", measure)
    p = tmp_path / "ledger.json"
    status = benchmark.run(db, p, 60, 10, lambda: now[0], step)
    assert status["elapsed_seconds"] == 60
    assert status["attempted"] == (6 if not delay else 3)
    assert status["state"] == ("incomplete" if delay else "complete")
    assert "example" not in p.read_text()
    assert json.loads(p.read_text())["last_update"] >= status["end"]
    db.close()


def sources():
    return Settings(
        sources=[
            {
                "id": org,
                "path": f"https://{org}.com/team",
                "driver": "staff",
                "authority": 85,
                "scope": "profiles",
                "organization": {
                    "name": org,
                    "id": org,
                    "domain": org + ".com",
                    "country": "US",
                },
                "permission": "synthetic roster",
            }
            for org in ("one", "two")
        ]
    )


def bio(source, name="Jane Doe", slug="jane-doe", title="Senior Platform Engineer"):
    person = {
        "@type": "Person",
        "name": name,
        "jobTitle": title,
        "url": f"https://{source.id}.com/person",
        "worksFor": {"@type": "Organization", "name": source.id},
        "sameAs": ["https://www.linkedin.com/in/" + slug] if slug else [],
    }
    return (
        '<script type="application/ld+json">'
        + json.dumps(person)
        + "</script><div><div><h1>"
        + name
        + "</h1><ul><li>EN</li></ul></div><p>Senior Platform Engineer</p></div>"
    )


def test_reference_ambiguity():
    s = sources().sources[0]
    row = {"name": "Jane Doe", "title": "Senior Platform Engineer"}
    page = bio(s)
    assert agrees(page, row)
    for invalid in [bio(s, title="Account Executive"), page + page]:
        assert bio_reference(
            invalid, row, s.organization, "https://one.com/person"
        ) == (False, None)
    assert bio_reference(page, row, s.organization, "https://one.com/someone-else") == (
        True,
        None,
    )


@pytest.mark.parametrize(
    ("name", "slug", "expected", "accepted"),
    [
        ("Jane Doe", "jane-doe", 1, 1),
        ("Jane Doe", None, 2, 1),
        ("John Doe", "jane-doe", 1, 0),
        ("Jane Doe", "second-jane", 2, 1),
    ],
)
def test_cross_employer_resolution(store, name, slug, expected, accepted):
    cfg = sources()
    a, b = cfg.sources
    now = int(time.time()) + 1
    worker = Worker(store, cfg, clock=lambda: now)
    with patch("excerpt.staff.PublicSite") as site:
        sequence = [
            ROSTER,
            bio(a),
            ROSTER.replace("Jane Doe", name),
            bio(b, name, slug),
        ]
        site.return_value.read.side_effect = sequence * 2
        assert worker.run_one()["accepted"] == 1
        assert worker.run_one()["accepted"] == accepted
        with store.transaction() as db:
            assert db.scalar(select(func.count()).select_from(Person)) == expected
            assert (
                db.scalar(select(func.count()).select_from(Employment)) == 1 + accepted
            )
            if expected == 1 and accepted:
                alias = db.scalar(select(StaffIdentity).filter_by(source=b.id))
                assert alias.local_id != alias.person
                assert Pipeline(cfg).describe(db, alias.person, now)
                db.delete(db.get(StaffProof, (b.id, alias.person)))
                db.flush()
                assert Pipeline(cfg).describe(db, alias.person, now)["company"] == "one"
                suppress(db, alias.local_id, now)
        if expected == 1 and accepted:
            now += 86401
            assert worker.run_one()["accepted"] == 0
            assert worker.run_one()["accepted"] == 0
            with store.transaction() as db:
                assert db.scalar(select(Person)) is None


def test_duplicate_roster_held(store):
    cfg = sources()
    a, b = cfg.sources
    for s in [a, b]:
        s.organization["max_bios"] = 1
    page = "".join(
        ROSTER.replace("Jane", name).replace("/person", "/person" + name)
        for name in ["Jane", "John", "Jack", "Jerry", "Jeff"]
    )
    worker = Worker(store, cfg)
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [
            page,
            bio(a, name="Jack Doe", slug=None),
            page,
            bio(b, name="Jack Doe", slug=None),
        ]
        assert worker.run_one()["accepted"] == 1
        r = worker.run_one()
        assert r["accepted"] == 0 and r["bios"]["mirrored_roster"] == 1
        with store.transaction() as db:
            assert db.scalar(select(func.count()).select_from(Person)) == 1


def test_benchmark_counts_links_and_preserves_unknown(tmp_path, monkeypatch):
    db = fixture_directory(tmp_path)
    now = [int(time.time())]

    def step(elapsed):
        now[0] += elapsed

    def measure(item):
        return (
            item,
            {
                "status": "team",
                "qualified": True,
                "team": "https://example.com/team",
                "pages": 1,
                "roles": 3,
                "categories": {},
                "eligible_links": 2,
            },
            1,
        )

    monkeypatch.setattr(benchmark, "measure", measure)
    path = tmp_path / "ledger.json"
    result = benchmark.run(db, path, 20, 10, lambda: now[0], step)
    db.close()
    assert result["eligible_links"] == 4 and result["teams_with_links"] == 2
    state = json.loads(path.read_bytes())
    for sample in state["samples"]:
        del sample["eligible_links"]
    report = benchmark.report(state, now[0])
    assert report["eligible_links"] is None and report["teams_unknown_links"] == 2
    assert report["teams_without_links"] == 0
