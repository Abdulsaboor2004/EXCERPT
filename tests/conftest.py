import os
from uuid import uuid4

import pytest

from excerpt.schema import Store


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
