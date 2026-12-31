import json
import time
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from excerpt.contracts import Settings
from excerpt.coverage import compare_trials
from excerpt.pipeline import suppress
from excerpt.schema import StaffProof
from excerpt.trials import ledger, report
from excerpt.worker import Worker

ROSTER = (
    '<article><h3><a href="/bio">Jane Doe</a></h3><p>Software Engineer</p></article>'
)
BIO = "<h1>Jane Doe</h1><p>Software Engineer</p>"


def publisher(name="sample", source="ror"):
    return {
        "id": name,
        "driver": "staff",
        "scope": "profiles",
        "permission": "Synthetic pages only",
        "authority": 85,
        "path": f"https://{name}.test/team",
        "organization": {
            "id": name,
            "domain": name + ".test",
            "country": "DE",
            "name": name,
        },
        "estimated_api_usd": 0.01,
        "trial": {
            "campaign": "pilot",
            "source": source,
            "region": "de",
            "sector": "software",
        },
    }


def test_reclaim_after_crash_and_stale_writer(store):
    now = int(time.time())
    worker = Worker(store, Settings(sources=[publisher()]), lambda: now)
    job = worker.claim()
    with store.transaction(False) as db:
        assert report(db, "pilot")["running"] == 1
        assert not list(ledger(db, "pilot"))
    now += 901
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [ROSTER, BIO, ROSTER, BIO]
        assert worker.run_one()["accepted"] == 1
        assert worker.process(job, worker.sources[job.id])["status"] == "lease_lost"
    with store.transaction(False) as db:
        rows = list(ledger(db, "pilot"))
        assert len(rows) == 2 and rows[0].interrupted and rows[0].failed
        assert len({row.attempt_id for row in rows}) == 2
        assert rows[1].accepted_ids and not rows[0].accepted_ids
        stats = report(db, "pilot")["overall"]
        assert stats["domains"] == stats["accepted"] == stats["interrupted"] == 1
        assert stats["api_usd"] == 0.02 and stats["per_worker_hour"] is None
        assert not list(ledger(db, "another"))


def test_retry_and_suppression(store):
    now = int(time.time())
    worker = Worker(store, Settings(sources=[publisher()]), lambda: now)
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [TimeoutError("private"), ROSTER, BIO]
        assert worker.run_one()["status"] == "failed"
        now += 61
        assert worker.run_one()["accepted"] == 1
    with store.transaction() as db:
        rows = list(ledger(db, "pilot"))
        stats = compare_trials(rows)["overall"]
        assert stats["failed_attempts"] == 1 and stats["accepted"] == 1
        assert stats["candidate_label_observations"] == 1
        assert stats["api_usd"] == 0.02 and stats["seconds"] > 0
        serialized = json.dumps([r.model_dump() for r in rows])
        assert all(x not in serialized for x in ("Jane", "/bio", "private", "bio:"))
        suppress(db, db.scalar(select(StaffProof.person)), now)
    with store.transaction(False) as db:
        assert report(db, "pilot")["overall"]["accepted"] == 0
        assert len(list(ledger(db, "pilot"))) == 2


def test_atomic_finish_and_optional_config(store):
    worker = Worker(store, Settings(sources=[publisher()]))
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch("excerpt.worker.Backlog.replace", side_effect=RuntimeError()),
    ):
        site.return_value.read.side_effect = [ROSTER, BIO]
        assert worker.run_one()["status"] == "failed"
    with store.transaction(False) as db:
        assert not db.scalar(select(StaffProof))
    with pytest.raises(ValidationError):
        Settings(sources=[publisher() | {"driver": "jsonl"}])
    with pytest.raises(ValidationError):
        Settings(sources=[publisher() | {"path": "https://unknown.test/team"}])


def test_compare_sources_and_private_export(store, tmp_path, monkeypatch, capsys):
    from excerpt import cli
    from excerpt.coverage import read_trials

    cfg = Settings(sources=[publisher(), publisher("other", "overture")])
    worker = Worker(store, cfg)
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [
            ROSTER,
            BIO,
            ROSTER,
            BIO.replace("Software Engineer", "Ingénieure logiciel"),
        ]
        assert worker.run_one()["accepted"] == worker.run_one()["accepted"] == 1
    monkeypatch.setattr(cli, "Store", lambda url: store)
    monkeypatch.setattr(cli.Settings, "read", lambda path: cfg)
    monkeypatch.setattr("sys.argv", ["excerpt", "trial-report", "pilot"])
    cli.main()
    summary = json.loads(capsys.readouterr().out)
    assert ".test" not in json.dumps(summary)
    overall = summary["overall"]
    assert overall["accepted"] == 2 and overall["literal_accepted"] == 1
    assert overall["additional_with_translations"] == 1
    assert overall["biography_attempts"] == overall["corroborated_observations"] == 2
    assert summary["sources"]["overture"]["strata"]["de/software"]["accepted"] == 1
    path = tmp_path / "ledger.jsonl"
    monkeypatch.setattr("sys.argv", ["excerpt", "trial-export", "pilot", str(path)])
    cli.main()
    assert path.stat().st_mode & 0o077 == 0
    assert compare_trials(read_trials(path))["overall"] == overall
    with pytest.raises(FileExistsError):
        cli.main()


def test_same_identity_does_not_inflate_translation_yield(store):
    cfg = Settings(sources=[publisher(), publisher("other", "overture")])
    worker = Worker(store, cfg)
    pages = []
    for s in cfg.sources:
        title = "Software Engineer" if s.id == "sample" else "Ingénieure logiciel"
        obj = {
            "@type": "Person",
            "name": "Jane Doe",
            "jobTitle": title,
            "url": f"https://{s.id}.test/bio",
            "worksFor": {"@type": "Organization", "name": s.id},
            "sameAs": "https://www.linkedin.com/in/fixture-only",
        }
        pages.extend(
            [
                ROSTER,
                BIO.replace("Software Engineer", title)
                + '<script type="application/ld+json">'
                + json.dumps(obj)
                + "</script>",
            ]
        )
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = pages
        assert worker.run_one()["accepted"] == worker.run_one()["accepted"] == 1
    with store.transaction(False) as db:
        stats = report(db, "pilot")["overall"]
        assert stats["corroborated_observations"] == 2
        assert stats["accepted"] == stats["literal_accepted"] == 1
        assert stats["additional_with_translations"] == 0


def paired(tmp_path):
    path = tmp_path / "paired.jsonl"
    rows = [
        {
            "source": source,
            "domain": name + ".test",
            "sector": "software",
            "metro": "de-berlin",
        }
        for name, source in (("sample", "ror"), ("other", "overture"))
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return path


def test_trial_plan_cli(store, tmp_path, monkeypatch, capsys):
    from excerpt import cli

    cfg = Settings(
        sources=[
            publisher(name) | {"trial": None} for name in ("sample", "other", "unused")
        ]
    )
    path = paired(tmp_path)
    monkeypatch.setattr(cli.Settings, "read", lambda path: cfg)
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch("excerpt.cli.Store", return_value=store) as connect,
    ):
        monkeypatch.setattr("sys.argv", ["excerpt", "trial-check", "paired", str(path)])
        cli.main()
        site.assert_not_called()
        connect.assert_not_called()
        assert json.loads(capsys.readouterr().out)["domains"] == 2
        monkeypatch.setattr("sys.argv", ["excerpt", "trial-run", "paired", str(path)])
        site.return_value.read.side_effect = [
            ROSTER,
            BIO,
            ROSTER,
            BIO.replace("Software Engineer", "Sales Director"),
        ]
        assert cli.main() == 0
        assert site.call_count == 2
        assert cli.main() == 0
        assert site.call_count == 2
    with store.transaction(False) as db:
        stats = report(db, "paired")
        assert stats["overall"]["attempts"] == 2
        assert stats["overall"]["biography_disagreements"] == 1
        assert stats["overall"]["accepted"] == 1
        assert stats["sources"]["overture"]["all"]["accepted"] == 0
        assert stats["sources"]["ror"]["strata"]["de-berlin/software"]["accepted"] == 1


@pytest.mark.parametrize(
    "problem", ["unknown", "duplicate", "budget", "unpaired", "conflicting", "nonstaff"]
)
def test_bad_plan_rejected_before_fetch(tmp_path, problem):
    from excerpt.trials import bind_plan

    a, b = [publisher(name) | {"trial": None} for name in ("sample", "other")]
    path = paired(tmp_path)
    if problem == "unknown":
        path.write_text(path.read_text().replace("other.test", "unlisted.test"))
    if problem == "duplicate":
        path.write_text(path.read_text() * 2)
    if problem == "budget":
        b["organization"]["max_bios"] = 1
    if problem == "unpaired":
        path.write_text(path.read_text().splitlines()[0])
    if problem == "conflicting":
        b["trial"] = publisher()["trial"]
    if problem == "nonstaff":
        b["driver"] = "html"
    with pytest.raises(ValueError):
        bind_plan(Settings(sources=[a, b]), "paired", path)


def test_denied_and_unavailable_biographies_are_separate(store):
    from excerpt.sources import Denied

    worker = Worker(
        store, Settings(sources=[publisher(), publisher("other", "overture")])
    )
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [
            ROSTER,
            Denied("robots"),
            ROSTER,
            TimeoutError(),
        ]
        assert worker.run_one()["accepted"] == worker.run_one()["accepted"] == 0
    with store.transaction(False) as db:
        result = report(db, "pilot")["overall"]
        assert result["biography_attempts"] == 2
        assert result["biography_denied"] == result["biography_unavailable"] == 1
        assert result["corroborated_observations"] == 0


def test_reject_incoherent_or_mixed_campaigns():
    from excerpt.coverage import Trial

    row = {
        "domain": "sample.test",
        "seconds": 10,
        "failed": False,
        "accepted_ids": [],
        "campaign": "demo",
        "region": "de",
        "source": "ror",
    }
    with pytest.raises(ValueError):
        compare_trials([row, row | {"campaign": "another"}])
    with pytest.raises(ValidationError):
        Trial.model_validate(row | {"checked": 1, "corroborated": 2})
    with pytest.raises(ValidationError):
        Trial.model_validate(
            row
            | {
                "checked": 2,
                "corroborated": 0,
                "denied": 0,
                "unavailable": 0,
                "disagreements": 1,
            }
        )


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("regular", "new"),
        ("adaptive", "best"),
        ("explore", "new"),
        ("expired", "new"),
        ("changed", "new"),
        ("overdue", "new"),
        ("suppressed", "new"),
        ("paid", "new"),
        ("leased", "new"),
        ("future", "new"),
    ],
)
def test_adaptive_staff_uses_only_comparable_evidence(store, mode, expected):
    from excerpt.schema import Job, Person, TrialAttempt, TrialPerson

    now = int(time.time())
    cfg = Settings(
        adaptive_staff=mode != "regular",
        sources=[
            publisher(key) | {"estimated_api_usd": 0.0} for key in ("new", "best")
        ],
    )
    worker = Worker(store, cfg, lambda: now)
    with store.transaction() as db:
        db.add(Person(id="test:1", name="Sample Person", updated=now))
        db.flush()
        for i in range(3 if mode == "explore" else 2):
            db.add(
                TrialAttempt(
                    id=f"sample{i}",
                    publisher="best",
                    domain="previous.test" if mode == "changed" else "best.test",
                    campaign="pilot",
                    source="ror",
                    region="de",
                    sector="software",
                    started=now - (31 * 86400 if mode == "expired" else 10),
                    status="complete",
                    seconds=8,
                    api_usd=1 if mode == "paid" else 0,
                )
            )
            db.flush()
            if mode != "suppressed":
                db.add(
                    TrialPerson(attempt=f"sample{i}", person="test:1", method="literal")
                )
        if mode == "overdue":
            db.get(Job, "new").last_ok = now - 3 * 86400
        if mode == "leased":
            db.get(Job, "new").token = "expired"
        if mode == "future":
            db.get(Job, "best").due = now + 5
    assert worker.claim().id == expected


def test_adaptive_disabled_for_matched_collection(tmp_path):
    from excerpt.trials import bind_plan

    cfg = Settings(
        adaptive_staff=True,
        sources=[publisher(k) | {"trial": None} for k in ("sample", "other")],
    )
    assert not bind_plan(cfg, "demo", paired(tmp_path)).adaptive_staff


def test_three_directory_cli_count(tmp_path, monkeypatch, capsys):
    from excerpt import cli

    cfg = Settings(
        sources=[publisher(k) | {"trial": None} for k in ("sample", "other", "third")]
    )
    path = paired(tmp_path)
    with path.open("a") as plan:
        print(
            json.dumps(
                {
                    "domain": "third.test",
                    "source": "osm",
                    "metro": "de-berlin",
                    "sector": "software",
                }
            ),
            file=plan,
        )
    monkeypatch.setattr(cli.Settings, "read", lambda path: cfg)
    monkeypatch.setattr("sys.argv", ["excerpt", "trial-check", "example", str(path)])
    cli.main()
    assert json.loads(capsys.readouterr().out) == {"domains": 3, "triples": 1}


def test_duplicate_acceptances_do_not_win_schedule(store):
    from excerpt.schema import Person, TrialAttempt, TrialPerson

    now = int(time.time())
    worker = Worker(
        store,
        Settings(
            adaptive_staff=True,
            sources=[
                publisher(k) | {"estimated_api_usd": 0.0}
                for k in ("repeat", "distinct")
            ],
        ),
        lambda: now,
    )
    with store.transaction() as db:
        for i in range(2):
            db.add(Person(id=f"test:{i}", name="Sample Person", updated=now))
        db.flush()
        for k in ("repeat", "distinct"):
            for i in range(2):
                token = f"{k}{i}"
                db.add(
                    TrialAttempt(
                        id=token,
                        publisher=k,
                        domain=k + ".test",
                        campaign="pilot",
                        source="ror",
                        region="de",
                        sector="software",
                        started=now - 12,
                        status="complete",
                        seconds=10,
                        api_usd=0,
                    )
                )
                db.flush()
                db.add(
                    TrialPerson(
                        attempt=token,
                        person="test:0" if k == "repeat" else f"test:{i}",
                        method="literal",
                    )
                )
    assert worker.claim().id == "distinct"


def test_metered_accepted_per_thousand_requests(store):
    from excerpt.sources import current_requests

    worker = Worker(store, Settings(sources=[publisher()]))
    with (
        patch("excerpt.sources.resolve", return_value="8.8.8.8"),
        patch("excerpt.sources.time.sleep"),
        patch("excerpt.sources.HTTPSConnection") as conn,
    ):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.headers.get.return_value = "identity"
        response.read.side_effect = [
            b"User-agent: *\nAllow: /",
            ROSTER.encode(),
            BIO.encode(),
        ]
        assert worker.run_one()["accepted"] == 1
        assert conn.return_value.request.call_count == 3
    assert current_requests() is None
    with store.transaction(False) as db:
        stats = report(db, "pilot")["overall"]
        assert stats["http_requests"] == 3
        assert stats["accepted_per_1000_requests"] == 333.3333
        row = next(ledger(db, "pilot"))
        replay = row.model_copy(update={"attempt_id": "other"})
        assert (
            compare_trials([row, replay])["overall"]["accepted_per_1000_requests"]
            == 166.6667
        )
        replay.http_requests = None
        assert (
            compare_trials([row, replay])["overall"]["accepted_per_1000_requests"]
            is None
        )
