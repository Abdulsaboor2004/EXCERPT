import gzip
import json
from zipfile import ZipFile

import pytest
from sqlalchemy import text

from excerpt.catalog import rank
from excerpt.registries import collect, persist


def test_rank():
    rows = [
        {"_id": str(i), "domain": domain, "category": "companies"}
        for i, domain in enumerate(["example.test", "data.brreg.no", "www.insee.fr"])
    ]
    assert [r["source_id"] for r in rank(rows)] == ["1", "2", "0"]
    assert all(r["review_required"] for r in rank(rows))
    with pytest.raises(ValueError):
        rank(rows + rows)


def test_brreg(tmp_path):
    pytest.importorskip("ijson")
    good = {
        "organisasjonsform": {"kode": "AS"},
        "organisasjonsnummer": "123456789",
        "navn": "Example AS",
        "hjemmeside": "www.example.test",
    }
    path = tmp_path / "entities.json.gz"
    path.write_bytes(
        gzip.compress(
            json.dumps(
                [
                    good | {"konkurs": True},
                    good | {"organisasjonsform": {"kode": "ENK"}},
                    good,
                ]
            ).encode()
        )
    )
    rows = list(collect("brreg", path, 10))
    assert len(rows) == 1 and rows[0][3] == "example.test"


def test_sirene(tmp_path, store):
    path = tmp_path / "sirene.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "StockUniteLegale.csv",
            "siren,denominationUniteLegale,categorieJuridiqueUniteLegale,etatAdministratifUniteLegale,statutDiffusionUniteLegale\n123456789,Example,5710,A,O\n987654321,Hidden,5710,A,P\n999111222,Independent,1000,A,O\n",
        )
    rows = list(collect("sirene", path, 10))
    assert len(rows) == 1 and rows[0][2] == "Example" and rows[0][3] is None
    if not store.local:
        with store.engine.begin() as con:
            db = con.connection.driver_connection
            assert persist(db, iter(rows), "2026-03-01") == 1
            assert persist(db, iter(rows), "2026-02-01") == 0
            assert con.scalar(text("SELECT count(*) FROM registry_candidates")) == 1
