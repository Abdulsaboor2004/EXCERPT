import io
import json
from unittest.mock import Mock

import pytest
from duckdb import connect as Snapshot

duckdb = pytest.importorskip("duckdb")
pytest.importorskip("fsspec")

from excerpt import directory
from excerpt import overture as ov

RELEASE = "2026-12-16.0"
BOX = [13.36, 52.49, 13.425, 52.54]
ITEM = "00011"
KEY = "12345678-abcd-9876-1234-123456789012"
URL = (
    f"{ov.BUCKET}/{RELEASE}/theme=places/type=place/part-{ITEM}-{KEY}-c000.zstd.parquet"
)


def test_local_projection_and_planning(tmp_path, monkeypatch, capsys):
    path = tmp_path / "places.parquet"
    with duckdb.connect() as db:
        db.execute(
            """
        COPY (SELECT $1 AS id,struct_pack("primary":='Example Software') AS names,
        struct_pack("primary":='software_development') AS taxonomy,['https://www.example.test'] websites,
        [struct_pack(country:='DE')] addresses,'open' AS operating_status,0.9 AS confidence,
        [struct_pack(dataset:='Overture',license:='CDLA-Permissive-2.0'),struct_pack(dataset:='Foursquare',license:='Apache-2.0')] AS sources,
        struct_pack(xmin:=x,ymin:=52.51) AS bbox FROM (VALUES (13.4),(14.3)) t(x)) TO $2 (FORMAT PARQUET)
        """,
            [KEY, str(path)],
        )
    monkeypatch.setattr(
        "sys.argv",
        [
            "directory",
            "overture",
            "--parquet",
            str(path),
            "--bounds",
            *map(str, BOX),
            "--release",
            RELEASE,
            "--root",
            str(tmp_path),
        ],
    )
    directory.main()
    report = json.loads(capsys.readouterr().out)
    assert report["scanned"] == report["candidates"] == 1
    with Snapshot(tmp_path / "companies.duckdb") as db:
        sector, credit, url = db.execute(
            "SELECT sector,attribution,url FROM candidates JOIN imports USING(region)"
        ).fetchone()
        assert sector == "software" and KEY in url
        assert "Foursquare Apache-2.0" in credit and "Overture CDLA" in credit


@pytest.mark.parametrize(
    ("index", "bad"),
    [
        (2, "school"),
        (5, "temporarily_closed"),
        (5, None),
        (6, 0.69),
        (6, float("nan")),
        (7, []),
        (7, [{"dataset": "unknown", "license": "CC0-1.0"}]),
        (7, [{"dataset": "meta", "license": "CC0-1.0"}]),
    ],
)
def test_scope(index, bad):
    row = [
        KEY,
        "Example",
        "software_development",
        ["https://example.test"],
        "DE",
        "open",
        0.85,
        [{"dataset": "meta", "license": "CDLA-Permissive-2.0"}],
        13.4,
        52.51,
    ]
    row[index] = bad
    assert ov.listing(row, RELEASE) is None


def reply(data=b"abc", status=206, span="bytes 0-2/9"):
    response = io.BytesIO(data)
    response.status = status
    response.headers = {"Content-Range": span}
    return response


def test_strict_range_and_budget():
    usage = {}
    budget = ov.Budget(usage)
    budget.opener = Mock()
    budget.opener.open.return_value = reply()
    assert budget.read(URL, 3, "0-2/9") == b"abc"
    assert budget.opener.open.call_args.args[0].headers["Range"] == "bytes=0-2"
    assert usage == {"download_bytes": 3, "requests": 1}
    with pytest.raises(ValueError):
        budget.read(URL, ov.MAX_BYTES)
    assert budget.opener.open.call_count == 1


@pytest.mark.parametrize(
    "response",
    [reply(status=200), reply(status=429), reply(span="bytes 1-3/9"), reply(data=b"a")],
)
def test_bad_range_stops_without_retry(response):
    budget = ov.Budget({})
    budget.opener = Mock()
    budget.opener.open.return_value = response
    for _ in range(2):
        with pytest.raises(ValueError):
            budget.read(URL, 3, "0-2/9")
    assert budget.opener.open.call_count == 1


def test_only_official_shard():
    budget = ov.Budget({})
    budget.opener = Mock()
    asset = {"href": URL, "file:size": 9}
    entry = {
        "assets": {"aws": asset},
        "id": ITEM,
        "collection": "place",
        "bbox": [13, 52, 14, 53],
    }

    def metadata():
        return reply(json.dumps(entry).encode(), 200)

    budget.opener.open.side_effect = [
        metadata(),
        reply(b"123456789", span="bytes 0-8/9"),
    ]
    fs = ov.Shard(RELEASE, ITEM, BOX, budget)
    with fs.open("places.parquet", "rb") as stream:
        assert stream.read(4) == b"1234"
    assert budget.usage["requests"] == 2
    asset["href"] = URL + "?redirect"
    budget.opener.open.side_effect = [metadata()]
    with pytest.raises(ValueError, match="shard"):
        ov.Shard(RELEASE, ITEM, BOX, budget)
    with pytest.raises(ValueError):
        list(ov.places(None, ITEM, "../", BOX, {}))
    with pytest.raises(ValueError):
        list(ov.places(None, ITEM, RELEASE, [0, 0, 1, 1], {}))
