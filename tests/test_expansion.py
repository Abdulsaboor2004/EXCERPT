import json
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import func, select

from excerpt.cli import metrics
from excerpt.companies import business, init, refresh
from excerpt.contracts import Settings
from excerpt.leadership import extract
from excerpt.pipeline import DAY, Pipeline, suppress
from excerpt.schema import CompanyChannel, Person, StaffProof
from excerpt.snapshot import Snapshot
from excerpt.staff import agrees, linked_roles, published
from excerpt.worker import Worker, capacity

URL = "https://example.com/team"
ORG = {"name": "Example", "domain": "example.com", "country": "US", "id": "example"}
ROSTER = """<main><h2>Our team</h2><div><h3><a href="/staff/jane"><span>Jane</span><span>Doe</span></a></h3><p>Senior Software Engineer</p></div>
<a href="mailto:sales@example.com">Get in touch</a></main>"""
BIO = "<h1>Jane Doe</h1><p>Senior Software Engineer</p>"


def config():
    return Settings(
        sources=[
            {
                "id": "roster",
                "scope": "profiles",
                "path": URL,
                "driver": "staff",
                "authority": 80,
                "organization": ORG,
                "permission": "synthetic fixture",
                "estimated_api_usd": 0.125,
            }
        ]
    )


def test_bulk_replacement():
    db = Snapshot(":memory:")
    init(db)
    row = ("example.com", "Example", "it", "https://example.com/1")
    assert refresh(db, "us/east", "US", [row, row]) == 1
    refresh(db, "us/west", "US", [row])
    refresh(db, "europe/de", "DE", [row])
    assert db.execute("select count(*) from candidates").fetchone() == (2,)

    def broken():
        yield ("changed.com", *row[1:])
        raise RuntimeError

    for invalid, error in ((broken(), RuntimeError), ([], ValueError)):
        with pytest.raises(error):
            refresh(db, "us/east", "US", invalid)
        assert db.execute(
            "select domain from observations where region='us/east'"
        ).fetchone() == ("example.com",)
    db.close()


def test_bulk_tags():
    tag = {
        "name": " Test   Corp ",
        "office": "it",
        "website": "https://www.example.com/branch",
    }
    assert business(tag) == ("example.com", "Test Corp", "it")
    for change in (
        {"office": "government"},
        {"office": "ngo"},
        {"website": "fr.linkedin.com/team"},
        {"website": "user:pass@example.com"},
        {"website": "localhost"},
        {"disused": "yes"},
    ):
        assert business(tag | change) is None


@pytest.mark.parametrize(
    "title",
    [
        "Co-founder",
        "Sales Manager",
        "Account Executive",
        "Director of Sales",
        "Head of Product",
        "Software Engineer",
        "Senior Software Developer",
        "Sales Development Representative",
        "Engineering Manager",
        "CFO",
    ],
)
def test_bio_matching(title):
    page = ROSTER.replace("Senior Software Engineer", title)
    ((row, link),) = linked_roles(page, ORG, URL)
    assert link == "https://example.com/staff/jane"
    assert agrees(BIO.replace("Senior Software Engineer", title), row)
    assert not agrees("<h1>Jane Doe</h1><p>Former " + title + "</p>", row)
    assert not agrees("<h1>Jane Doe</h1><p>CTO</p>", row)
    assert not agrees("<h1>James Doe</h1><p>" + title + "</p>", row)


def test_ambiguous_and_external_bios():
    for page in (
        ROSTER.replace("/staff/jane", "https://example.com.evil.org/a"),
        ROSTER.replace("Senior Software Engineer", "CEO"),
        ROSTER.replace("Our team", "Former team"),
        ROSTER + '<a href="/other">Jane Doe</a>',
        ROSTER.replace("/staff/jane", "/team"),
    ):
        assert not list(linked_roles(page, ORG, URL))
    assert agrees(
        "<h1>Jane Doe</h1><p>Chief Financial Officer (CFO)<br>Born in 1975</p>",
        {"name": "Jane Doe", "title": "CFO"},
    )


def test_other_layouts():
    data = {
        "@type": "Organization",
        "name": "Example",
        "employee": {"@type": "Person", "name": "Anne Lee", "jobTitle": "CFO"},
    }
    page = (
        '<main><script type="application/ld+json">'
        + json.dumps(data)
        + "</script>"
        + """
    <dl><dt>Joe Lee</dt><dd>Sales Manager</dd></dl>
    <div itemscope itemtype="https://schema.org/Person"><span itemprop="jobTitle">Senior Software Engineer</span><strong itemprop="name">Mary Doe</strong></div>
    <table><tr><th><span>Jane</span><span>Doe</span></th><td>Engineering <b>Manager</b></td></tr></table>
    <section hidden><dl><dt>Paul Doe</dt><dd>Sales Manager</dd></dl></section>
    <h2>Past team</h2><dl><dt>Lara Doe</dt><dd>Director</dd></dl></main>"""
    )
    assert {x["name"] for x in extract(page, "Example")} == {
        "Anne Lee",
        "Joe Lee",
        "Mary Doe",
        "Jane Doe",
    }
    assert all(x["name"] != "Anne Lee" for x in extract(page, "Other"))


def test_public_channels():
    page = (
        ROSTER
        + """<div>Sales <a href="tel:+1-202-555-0123">Call</a></div>
    <a href="mailto:abuse@example.com">abuse</a><a href="mailto:info@elsewhere.com">info</a>
    <a href="mailto:jane@example.com">Jane</a><a hidden href="mailto:hello@example.com">hidden</a>
    <div>Personal <a href="tel:+12025550124">Call</a></div>"""
    )
    assert published(page, ORG) == [
        ("email", "sales@example.com"),
        ("phone", "+12025550123"),
    ]


def test_staff_worker_and_refresh(store):
    cfg = config()
    now = int(time.time()) + 2
    worker = Worker(store, cfg, clock=lambda: now)
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [
            ROSTER,
            BIO,
            ROSTER,
            BIO,
            "<main>Empty roster</main>",
        ]
        for _ in range(2):
            assert worker.run_one()["accepted"] == 1
            assert worker.run_one() is None
            now += DAY + 1
        with store.transaction() as db:
            pid = db.scalar(select(Person.id))
            row = Pipeline(cfg).describe(db, pid, now)
            assert (
                row["roster_source"] == URL
                and row["role_source"].endswith("staff/jane")
                and not row["contacts"]
            )
            assert Pipeline(cfg).describe(db, pid, now + 7 * DAY) is None
            assert db.scalar(select(func.count()).select_from(CompanyChannel)) == 1
            stats = next(metrics(db))
            assert (
                stats["unique_accepted_professionals"] == 1 and stats["attempts"] == 2
            )
            assert stats["estimated_api_usd"] == 0.25
        assert worker.run_one()["accepted"] == 0
        with store.transaction() as db:
            assert Pipeline(cfg).describe(db, pid, now) is None
            assert db.scalar(select(StaffProof)) is None
            assert db.scalar(select(CompanyChannel)) is None
            suppress(db, pid, now)
            db.flush()
            assert next(metrics(db))["unique_accepted_professionals"] == 0


def test_capacity():
    with (
        patch("os.cpu_count", return_value=4),
        patch("os.getloadavg", return_value=(0, 0, 0)),
    ):
        with patch.object(Path, "read_text", return_value="MemAvailable: 2000000 kB"):
            assert capacity("high") == (400, 0)
            with patch("os.getloadavg", return_value=(5, 5, 5)):
                assert capacity("high") == (20, 0.5)
        with patch.object(Path, "read_text", return_value="MemAvailable: 400000 kB"):
            assert capacity("balanced") == (20, 0.5)


def test_small_budget_rotates_and_preserves_unchanged_evidence(store):
    cfg = config()
    cfg.sources[0].organization["max_bios"] = 1
    now = int(time.time()) + 3
    worker = Worker(store, cfg, clock=lambda: now)
    second = ROSTER.replace("Jane", "Zara").replace("/staff/jane", "/staff/zara")
    page = ROSTER + second
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [
            page,
            BIO,
            page,
            BIO.replace("Jane", "Zara"),
            ROSTER,
            BIO,
        ]
        for expected in [1, 2, 1]:
            assert worker.run_one()["accepted"] == 1
            with store.transaction() as db:
                assert (
                    db.scalar(select(func.count()).select_from(StaffProof)) == expected
                )
            now += DAY + 1


def test_bulk_noncommercial_filters():
    row = {"name": "Example", "office": "company", "website": "example.com"}
    for changes in (
        {"website": "example.gov.uk"},
        {"name": "University of Example"},
        {"operator:type": "ngo"},
        {"amenity": "school"},
    ):
        assert business(row | changes) is None


def test_failed_run_metrics(store):
    cfg = config()
    with patch("excerpt.staff.PublicSite", side_effect=TimeoutError):
        assert Worker(store, cfg).run_one()["status"] == "failed"
    with store.transaction() as db:
        row = next(metrics(db))
        assert row["failed_or_lost"] == 1
        assert row["unique_accepted_professionals"] == 0
        assert row["estimated_api_usd"] == 0.125
