import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from pymongo.errors import OperationFailure, ServerSelectionTimeoutError

from excerpt import mongo_check


@pytest.mark.parametrize(
    "failure",
    [
        OperationFailure("hidden"),
        ServerSelectionTimeoutError("hidden"),
        ValueError("hidden"),
    ],
)
def test_no_uri_or_exception_details(monkeypatch, capsys, failure):
    monkeypatch.setenv("EXCERPT_MONGODB_URI", "mongodb://hidden@example.test/")
    with patch.object(mongo_check, "MongoClient", side_effect=failure):
        assert mongo_check.main() == 1
    assert "hidden" not in capsys.readouterr().err


def test_missing_configuration(monkeypatch):
    monkeypatch.delenv("EXCERPT_MONGODB_URI", raising=False)
    with patch.object(mongo_check, "MongoClient") as client:
        assert mongo_check.main() == 1
        client.assert_not_called()


def test_read_only_probe(monkeypatch):
    monkeypatch.setenv("EXCERPT_MONGODB_URI", "mongodb://example.test")
    with patch.object(mongo_check, "MongoClient") as client:
        assert mongo_check.main() == 0
        db = client.return_value.__enter__.return_value
        db.admin.command.assert_called_once_with("ping")
        db.excerpt.list_collection_names.assert_called_once_with()


@pytest.mark.skipif(os.name != "posix", reason="Linux shell setup")
def test_shell_save_load(tmp_path):
    script = Path("scripts/mongo-env.sh").resolve()
    stub = tmp_path / ".venv/bin/python"
    stub.parent.mkdir(parents=True)
    stub.write_text('#!/bin/sh\ntest "$EXCERPT_MONGODB_URI" = "mongodb://synthetic"\n')
    stub.chmod(0o700)
    result = subprocess.run(
        [
            "bash",
            "-c",
            """set -eu
source "$helper" --save
unset EXCERPT_MONGODB_URI
source "$helper" --load
test "$EXCERPT_MONGODB_URI" = "mongodb://synthetic"
if source "$helper" --save; then exit 1; fi
test "$EXCERPT_MONGODB_URI" = "mongodb://synthetic"
""",
        ],
        input="mongodb://synthetic\nwrong\n",
        env={"helper": str(script), "HOME": str(tmp_path)},
        text=True,
        capture_output=True,
        check=False,
        cwd=tmp_path,
    )
    assert result.returncode == 0
    assert "synthetic" not in result.stdout + result.stderr
    assert (
        tmp_path / ".config/excerpt/mongodb-uri"
    ).read_text() == "mongodb://synthetic\n"
