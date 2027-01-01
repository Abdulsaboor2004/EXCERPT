import json
from zipfile import ZipFile

import duckdb
import pytest
from duckdb import connect as Snapshot

from excerpt import companies, directory, qualify


def org(key="012345678", website="https://www.example.test/"):
    return {
        "id": "https://ror.org/" + key,
        "names": [{"types": ["ror_display"], "value": "Example Software"}],
        "locations": [
            {"geonames_details": {"country_code": "DE", "lng": 13.4, "lat": 52.5}}
        ],
        "links": [{"type": "website", "value": website}],
        "status": "active",
        "types": ["company"],
    }


def dump(tmp_path, rows):
    path = tmp_path / "data.zip"
    with ZipFile(path, "w") as z:
        z.writestr("v2.json", json.dumps(rows))
    return path


def test_ror_directory(tmp_path, monkeypatch, capsys):
    pytest.importorskip("ijson")
    path = dump(
        tmp_path,
        [
            org(),
            org("012345679", "https://example.test"),
            org("012345688", "https://www.extra.test"),
            org() | {"types": ["company", "education"]},
            org() | {"status": "inactive"},
            org(website="http://insecure.test"),
            org() | {"links": org()["links"] * 2},
            org(website="https://localhost/"),
        ],
    )
    root = tmp_path / "directory"
    monkeypatch.setattr(
        "sys.argv",
        ["directory", "ror", str(path), "--release", "2.16", "--root", str(root)],
    )
    directory.main()
    stats = json.loads(capsys.readouterr().out)
    assert (
        stats["scanned"],
        stats["eligible"],
        stats["ambiguous_hosts"],
        stats["candidates"],
    ) == (8, 3, 1, 1)
    monkeypatch.setattr("sys.argv", ["qualify", "plan", "--root", str(root)])
    qualify.main()
    plan = json.loads(capsys.readouterr().out)
    assert plan["hostname"] == "www.extra.test" and "CC0" in plan["attribution"]
    assert plan["url"].endswith("012345688")
    with Snapshot(root / "companies.duckdb") as db:
        assert db.execute("select count(*) from directory_records").fetchone()[0] == 3
        with pytest.raises(ValueError, match="separate"):
            companies.refresh(db, "europe/berlin", "DE", [])
    with pytest.raises(FileExistsError):
        directory.build(root, "ror", "2.16", [], None)


def test_bad_dump_does_not_publish(tmp_path):
    pytest.importorskip("ijson")
    for rows in ([org(), {}], [org(), org()], [], [org() | {"locations": []}]):
        with pytest.raises((ValueError, duckdb.ConstraintException)):
            directory.build(
                tmp_path, "ror", "2.16", directory.ror(dump(tmp_path, rows)), None
            )
        assert not (tmp_path / "companies.duckdb").exists()
