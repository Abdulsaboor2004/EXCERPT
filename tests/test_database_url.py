from excerpt.cli import database_url
from excerpt.contracts import Settings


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
    monkeypatch.setenv("EXCERPT_DATABASE_URL", "postgresql:///override")
    assert database_url(Settings.read("examples/demo.toml")) == "postgresql:///override"
