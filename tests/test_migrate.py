import pytest
from sqlalchemy import select

from excerpt.cli import database_url
from excerpt.contracts import Settings
from excerpt.migrate import copy_snapshot
from excerpt.schema import Block, Company, Person, Store


def test_postgres_default(monkeypatch):
    monkeypatch.delenv("EXCERPT_DATABASE_URL", raising=False)
    assert database_url(Settings.read("examples/demo.toml")) == "postgresql:///excerpt"
    assert (
        database_url(Settings.read("examples/staff.toml"))
        == "postgresql:///excerpt_staff"
    )
    assert (
        database_url(Settings.read("examples/discovery.toml"))
        == "postgresql:///excerpt_discovery"
    )
    monkeypatch.setenv("EXCERPT_DATABASE_URL", "sqlite:///:memory:")
    assert database_url(Settings.read("examples/demo.toml")) == "sqlite:///:memory:"


def test_migrate_empty_only(store, tmp_path):
    path = tmp_path / "snapshot.sqlite"
    old = Store("sqlite:///" + str(path))
    with old.transaction() as db:
        db.add(Block(digest="test", added=123))
        db.add(Company(id="c", domain="example.test", name="Example", updated=1))
        db.add(Person(id="synthetic", name="Example Person", location=None, updated=1))
    old.engine.dispose()
    before = path.read_bytes()
    if store.local:
        with pytest.raises(ValueError, match="PostgreSQL"):
            copy_snapshot(path, store)
        return
    counts = copy_snapshot(path, store)
    assert counts["suppression"] == counts["people"] == counts["companies"] == 1
    assert path.read_bytes() == before
    with pytest.raises(ValueError, match="empty"):
        copy_snapshot(path, store)
    with store.transaction() as db:
        assert db.scalar(select(Block.digest)) == "test"
        assert db.scalar(select(Person.id)) == "synthetic"
