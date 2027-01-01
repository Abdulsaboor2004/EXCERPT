"""Local DuckDB company snapshots. No external files, network or extension installs."""

import duckdb


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


class Result:
    def __init__(self, db, named):
        self.db = db
        self.columns = [c[0] for c in db.description] if named else None

    def row(self, values):
        return (
            Row(zip(self.columns, values, strict=True))
            if self.columns and values is not None
            else values
        )

    def fetchone(self):
        return self.row(self.db.fetchone())

    def fetchall(self):
        return [self.row(r) for r in self.db.fetchall()]

    def __iter__(self):
        while batch := self.db.fetchmany(2048):
            for row in batch:
                yield self.row(row)


class Snapshot:
    named = False

    def __init__(self, path, *, read_only=False):
        self.db = duckdb.connect(
            str(path),
            read_only=read_only,
            config={"enable_external_access": "false", "threads": "2"},
        )

    def execute(self, sql, params=None):
        return Result(self.db.execute(sql, params), self.named)

    def close(self):
        self.db.close()

    def __enter__(self):
        self.db.begin()
        return self

    def __exit__(self, error, *args):
        if error:
            self.db.rollback()
        else:
            self.db.commit()
