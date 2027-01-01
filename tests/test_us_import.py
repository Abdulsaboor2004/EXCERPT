import json
import os
import time
from pathlib import Path
from uuid import uuid4

import mongomock
import pytest
from pymongo import MongoClient

from excerpt.mongo import sync
from excerpt.pipeline import suppress
from excerpt.schema import Company, Employment, Need, Person, StaffProof
from excerpt.us_import import csv_rows, ingest, portfolio

ROW = {
    "company_name": "Example Co",
    "country": "US",
    "website": "https://www.example.com/",
    "source_url": "https://example.test/portfolio",
}


@pytest.fixture
def mongo_db():
    client = (
        MongoClient("mongodb://127.0.0.1:27017", serverSelectionTimeoutMS=5000)
        if os.getenv("EXCERPT_TEST_LOCAL_MONGO") == "1"
        else mongomock.MongoClient()
    )
    name = "excerpt_test_" + uuid4().hex
    try:
        yield client[name]
    finally:
        client.drop_database(name)
        client.close()


def test_us_validation_replay_and_queue(mongo_db):
    collection = mongo_db.us_company_candidates
    bad = [
        {"country": "CA"},
        {"country": ""},
        {"website": "https://127.0.0.1/"},
        {"website": "https://user:pass@example.com/"},
        {"source_url": "http://example.test/"},
        {"company_name": "=formula"},
    ]
    assert ingest(
        [ROW, ROW] + [ROW | change for change in bad], collection=collection, now=5
    ) == {"scanned": 8, "valid": 1, "inserted": 1, "duplicate": 1, "rejected": 6}
    assert ingest([ROW], collection=collection, now=15)["inserted"] == 0
    assert collection.find_one()["enrichment"]["due"] == 5
    assert collection.find_one()["domain"] == "example.com"


def test_catalog_cannot_seed_companies(tmp_path: Path):
    file = tmp_path / "list.csv"
    file.write_text(
        "Directory_URL\nhttps://example.com/companies\nhttps://example.com/companies\n"
    )
    rows = list(csv_rows(file, ["Directory_URL"]))
    assert ingest(rows, sources=True) == {"scanned": 2, "valid": 1, "duplicate": 1}
    assert ingest(rows)["rejected"] == 2
    with pytest.raises(ValueError):
        list(csv_rows(file, ["country"]))


def test_structured_directory():
    org = {
        "@type": "Organization",
        "name": "Example Co",
        "address": {"addressCountry": "US"},
        "url": ROW["website"],
    }
    page = {
        "@type": "ItemList",
        "itemListElement": [
            {"item": org},
            org | {"address": {}},
            org | {"@type": "Person"},
        ],
    }
    rows = portfolio(
        '<script type="application/ld+json">' + json.dumps(page) + "</script>",
        ROW["source_url"],
    )
    assert ingest(rows) == {"valid": 1, "scanned": 2, "rejected": 1}


def test_us_proof_projection(store, mongo_db):
    now = int(time.time())
    collection = mongo_db.us_employment
    with store.transaction() as db:
        db.add(
            Company(
                id="c", name="Example", domain="example.com", industry=None, updated=now
            )
        )
        db.add(Person(id="p", name="Jane Fields", location=None, updated=now))
        db.flush()
        db.add(
            Employment(
                id="j",
                person="p",
                company="c",
                country="US",
                title="Software Engineer",
                started="",
                ended=None,
                observed=now,
                authority=50,
                seniority=None,
            )
        )
        db.add(Need(person="p", missing="phone,email", due=now))
    assert sync(store, collection, now) == 0
    with store.transaction() as db:
        db.add(
            StaffProof(
                source="s",
                person="p",
                company="c",
                title="Software Engineer",
                observed=now,
                roster="https://example.com/team",
                bio="https://example.com/team/jane-fields",
            )
        )
    assert sync(store, collection, now) == 1
    assert collection.find_one()["enrichment"]["missing"] == ["phone", "email"]
    assert sync(store, collection, now + 7 * 86400) == 0
    assert collection.count_documents({}) == 0
    assert sync(store, collection, now) == 1
    with store.transaction() as db:
        suppress(db, "p", now)
    assert sync(store, collection, now) == 0
    assert collection.count_documents({}) == 0


def test_us_queue_requires_due_review_and_paces_domains(monkeypatch, mongo_db):
    from excerpt.us_queue import qualify_one

    db = mongo_db
    ingest(
        [ROW, ROW | {"source_url": "https://other.test/"}],
        collection=db.us_company_candidates,
        now=12,
    )

    def check(item):
        assert item["domain"] == "example.com"
        return {
            "status": "team",
            "roles": 2,
            "qualified": True,
            "team": "https://example.com/team",
        }

    monkeypatch.setattr("excerpt.us_queue.check", check)
    assert qualify_one(db, "example.com", 11)["status"] == "no_due_candidate"
    assert qualify_one(db, "example.com", 12)["roles"] == 2
    assert db.us_company_candidates.count_documents({"stage": "staff_review"}) == 1
    assert qualify_one(db, "example.com", 13)["status"] == "cooldown"
    assert db.us_employment.count_documents({}) == 0
