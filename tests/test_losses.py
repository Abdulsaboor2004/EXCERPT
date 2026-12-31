import json
from unittest.mock import patch

import pytest

from excerpt import losses, qualify
from excerpt.coverage import Trial
from excerpt.directory import Listing, build
from excerpt.trials import PlanEntry


def entry(i):
    return PlanEntry(
        domain=f"brand{i}.test",
        source="ror" if i % 2 == 0 else "overture",
        metro="de-berlin",
        sector="software",
    )


def attempt(i, **kwargs):
    row = entry(i)
    return Trial.model_validate(
        {
            "domain": row.domain,
            "source": row.source,
            "region": row.metro,
            "sector": row.sector,
            "campaign": "demo",
            "attempt_id": str(i),
            "failed": False,
            "accepted_ids": ["a"],
            "seconds": 1,
        }
        | kwargs
    )


def test_offline_losses_and_gaps():
    plan = [entry(i) for i in range(8)]
    outcomes = [
        "missing",
        "cooldown",
        "denied",
        "failed",
        "unconfirmed",
        "no_roster",
        "roster",
        "roster",
    ]
    records = [
        losses.Outcome(
            domain=entry(i).domain, status=status, qualified=i >= 5, labels=int(i >= 6)
        )
        for i, status in enumerate(outcomes)
    ]
    summary = losses.summarize(plan, records[:-1], [], "demo")
    assert summary["overall"]["not_recorded"] == 1
    assert not summary["qualification_complete"]
    summary = losses.summarize(
        plan,
        records,
        [
            attempt(6),
            attempt(6, attempt_id="retry"),
            attempt(7, failed=True, accepted_ids=[]),
        ],
        "demo",
    )
    total = summary["overall"]
    assert total["planned"] == 8 and total["qualification_attempted"] == 6
    assert total["matched"] == 3 and total["rosters"] == 2
    assert total["staff_attempted"] == 2 and total["staff_completed"] == 1
    assert total["accepted"] == 1 and total["staff_attempts"] == 3
    assert total["outcomes"] == dict.fromkeys(outcomes[:6], 1) | {"roster": 2}
    assert not summary["staff_complete"] and not summary["qualification_complete"]
    assert ".test" not in json.dumps(summary)
    assert summary["strata"]["de-berlin/software"]["ror"]["planned"] == 4


def test_mismatched_ledgers():
    plan = [entry(0), entry(1)]
    records = [
        losses.Outcome(domain=r.domain, status="roster", qualified=True, labels=1)
        for r in plan
    ]
    for trials in (
        [attempt(0, region="other")],
        [attempt(0, campaign="other")],
        [attempt(0), attempt(0)],
        [attempt(2)],
    ):
        with pytest.raises(ValueError):
            losses.summarize(plan, records, trials, "demo")
    summary = losses.summarize(plan, records, [attempt(0), attempt(1)], "demo")
    assert summary["qualification_complete"] and summary["staff_complete"]
    assert summary["overall"]["accepted"] == 1


@pytest.mark.parametrize("workers", [1, 2, 3])
def test_collect_and_replay(tmp_path, workers):
    plan = [entry(0), entry(1)]
    roots = {}
    for i, row in enumerate(plan):
        roots[row.source] = tmp_path / row.source
        build(
            roots[row.source],
            row.source,
            "2.16",
            [
                Listing(
                    "https://example.test/a",
                    "Example",
                    "it",
                    ["https://" + row.domain],
                    "DE",
                    13,
                    52,
                    ("synthetic",),
                )
            ],
            None,
        )
    journal = tmp_path / "checks.jsonl"
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.side_effect = ["<title>No Match</title>", TimeoutError()]
        with pytest.raises(ValueError, match="parallel"):
            losses.collect(plan, roots, journal, "demo", workers=4)
        losses.collect(plan, roots, journal, "demo", workers=workers)
        records = losses.load(journal, list(reversed(plan)), "demo")
        assert [r.domain for r in records] == [r.domain for r in plan]
        assert {r.status for r in records} == {"unconfirmed", "failed"}
        assert site.call_count == 2
        with pytest.raises(FileExistsError):
            losses.collect(plan, roots, journal, "demo")
        with pytest.raises(ValueError):
            losses.load(journal, [entry(2), entry(1)], "demo")
        other = tmp_path / "repeat.jsonl"
        losses.collect(plan, roots, other, "demo")
        assert {r.status for r in losses.load(other, plan, "demo")} == {"cooldown"}
        assert site.call_count == 2
    assert journal.stat().st_mode & 0o077 == 0


def test_country_suffix_is_specific_to_ror():
    item = {
        "name": "Example (Germany)",
        "country": "DE",
        "region": "ror/de",
        "hostname": "example.test",
        "domain": "example.test",
    }
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = "<title>Example</title><h2>Team</h2><article><h3>Jane Doe</h3><p>Sales Director</p></article>"
        assert qualify.check(item)["qualified"]
        assert not qualify.check(item | {"region": "overture/de"})["qualified"]
        assert not qualify.check(item | {"country": "US"})["qualified"]
        assert not qualify.check(item | {"name": "Example (Enterprise)"})["qualified"]


@pytest.mark.parametrize(
    ("value", "status", "reason"),
    [
        ("HTTP 404", "failed", "http"),
        ("HTTP 403", "denied", "http"),
        ("robots", "denied", "robots"),
        ("challenge", "denied", "challenge"),
    ],
)
def test_safe_reasons(value, status, reason):
    observation = losses.classify(
        "example.test",
        {"denied": True, "status": value, "qualified": False, "roles": 0},
        1,
    )
    assert observation.status == status and observation.reason == reason


def test_eligible_biographies_without_extra_fetch():
    item = {"name": "Example", "hostname": "example.test", "domain": "example.test"}
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = '<title>Example</title><main><h2>Team</h2><article><h3><a href="/person">Jane Doe</a></h3><p>Sales Director</p></article><article><h3>John Doe</h3><p>Software Engineer</p></article></main>'
        result = qualify.check(item)
        assert result["eligible_links"] == 1 and result["roles"] == 2
        assert site.return_value.read.call_count == 1
        assert "Jane" not in json.dumps(result)


def test_three_directory_trial(tmp_path):
    from excerpt.companies import refresh
    from excerpt.coverage import matched_sample

    sources = ("ror", "overture", "osm")
    roots = {source: tmp_path / source for source in sources}
    membership = {s: {s + ".test"} for s in sources}
    membership["osm"].add("shared.test")
    membership["overture"].add("shared.test")
    labels = [
        {"domain": d, "metro": "sample", "sector": "software"}
        for d in set.union(*membership.values())
    ]
    stats, selected = matched_sample(membership, labels, 1, "seed")
    assert stats["triples"] == 1 and stats["shared"] == 1
    plan = [PlanEntry.model_validate(r) for r in selected]
    assert [r.source for r in plan] == list(sources)
    for row in plan[:2]:
        build(
            roots[row.source],
            row.source,
            "2.16",
            [
                Listing(
                    "https://example.test/a",
                    "Example",
                    "it",
                    ["https://" + row.domain],
                    "DE",
                    13,
                    52,
                    ("synthetic",),
                )
            ],
            None,
        )
    roots["osm"].mkdir()
    db = qualify.connect(roots["osm"])
    refresh(
        db,
        "europe/berlin",
        "DE",
        [("osm.test", "Example", "it", "https://example.test/a", "osm.test")],
    )
    db.close()
    journal = tmp_path / "journal"
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = '<title>Example</title><h2>Team</h2><article><h3>Jane Doe</h3><p>Software Engineer</p><a href="/bio">View profile</a></article>'
        losses.collect(plan, roots, journal, "test")
        records = losses.load(journal, plan, "test")
        report = losses.summarize(plan, records, [], "test")
        assert (
            set(report["sources"]) == set(sources) and report["qualification_complete"]
        )
        assert report["overall"]["links_per_attempt"] == 1
        assert not report["paired_staff_coverage"]
        assert site.call_count == 3
        with pytest.raises(ValueError):
            losses.collect(
                plan, roots | {"osm": roots["ror"]}, tmp_path / "wrong", "test"
            )
        with pytest.raises(ValueError):
            losses.fingerprint(plan + [entry(4)], "test")
        db = qualify.connect(roots["osm"])
        refresh(
            db,
            "europe/another",
            "DE",
            [("ror.test", "Example", "it", "https://example.test/b", "ror.test")],
        )
        db.close()
        with pytest.raises(ValueError, match="Shared"):
            losses.collect(plan, roots, tmp_path / "duplicate", "test")
        assert site.call_count == 3


def test_combined_requests_include_stops_and_require_complete_evidence():
    plan = [entry(0), entry(1)]
    records = [
        losses.Outcome(
            domain=plan[0].domain,
            status="roster",
            qualified=True,
            labels=1,
            eligible_links=1,
            http_requests=4,
        ),
        losses.Outcome(domain=plan[1].domain, status="denied", http_requests=1),
    ]
    trials = [attempt(0, http_requests=3)]
    report = losses.summarize(plan, records, trials, "demo")["overall"]
    assert report["qualification_requests"] == 5
    assert report["links_per_1000_qualification_requests"] == 200
    assert report["accepted_per_1000_requests"] == 125
    for obs, staff in ((records, []), (records[:1], trials), (records, [attempt(0)])):
        assert (
            losses.summarize(plan, obs, staff, "demo")["overall"][
                "accepted_per_1000_requests"
            ]
            is None
        )


def test_link_outcomes_preserve_unknowns_and_reject_untrusted_keys():
    plan = [entry(0), entry(1)]
    result = {
        "qualified": True,
        "roles": 2,
        "eligible_links": 1,
        "inline_bios": 1,
        "status": "team",
        "link_reasons": {"eligible": 1, "no_attributed_link": 1},
    }
    records = [losses.classify(r.domain, result, 1) for r in plan]
    report = losses.summarize(plan, records, [], "demo")["overall"]
    assert report["inline_bios"] == report["eligible_links"] == 2
    assert report["link_reasons"] == {"eligible": 2, "no_attributed_link": 2}
    for reasons in ({"eligible": 2}, {"eligible": 1}, {"eligible": 1, "untrusted": 1}):
        with pytest.raises(ValueError):
            losses.classify(plan[0].domain, result | {"link_reasons": reasons}, 1)
    records[1] = losses.classify(
        plan[1].domain, result | {"link_reasons": None, "inline_bios": None}, 1
    )
    report = losses.summarize(plan, records, [], "demo")["overall"]
    assert report["link_reasons"] is report["inline_bios"] is None


def test_dns_failures_and_zero_requests_are_distinct_from_no_roster():
    plan = [entry(i) for i in range(4)]
    records = [
        losses.classify(
            row.domain,
            {
                "status": status,
                "roles": 0,
                "qualified": status == "no_roster",
                "denied": status == "robots",
                "http_requests": requests,
            },
            0.25,
        )
        for row, (status, requests) in zip(
            plan,
            [("gaierror", 0), ("robots", 1), ("no_roster", 3), ("gaierror", 2)],
            strict=True,
        )
    ]
    report = losses.summarize(plan, records, [], "demo")
    assert report["qualification_complete"]
    overall = report["overall"]
    assert overall["stop_reasons"] == {"dns": 2, "robots": 1}
    assert overall["qualification_decisions"] == 1
    assert overall["attempts_without_http"] == 1
    assert overall["qualification_requests"] == 6
    assert overall["outcomes"] == {"failed": 2, "denied": 1, "no_roster": 1}
    assert report["sources"]["ror"]["attempts_without_http"] == 1
    assert report["sources"]["overture"]["qualification_decisions"] == 0
    assert overall["accepted_per_1000_requests"] is None
    records[0].http_requests = None
    partial = losses.summarize(plan, records, [], "demo")["overall"]
    assert partial["qualification_requests"] is partial["attempts_without_http"] is None


def test_resolution_failure_before_first_get(monkeypatch):
    import socket

    def unresolved(*args, **kwargs):
        raise socket.gaierror(-2, "private error detail")

    monkeypatch.setattr("excerpt.sources.resolve", unresolved)
    item = {"name": "Example", "domain": "example.test", "hostname": "example.test"}
    with patch("excerpt.sources.HTTPSConnection") as conn:
        _, result, seconds = qualify.measure(item)
        conn.assert_not_called()
    event = losses.classify(item["domain"], result, seconds)
    assert event.reason == "dns"
    assert event.status == "failed" and event.http_requests == 0
    assert "private error detail" not in str(result)


def test_two_directory_plan_without_ror(tmp_path):
    from excerpt.companies import refresh
    from excerpt.coverage import read_trials, sample_roots

    roots = {"overture": tmp_path / "ot", "osm": tmp_path / "os"}
    build(
        roots["overture"],
        "overture",
        "2.16",
        [
            Listing(
                "https://example.test/a",
                "Example",
                "it",
                ["https://brand1.test"],
                "DE",
                13,
                52,
                ("synthetic",),
            )
        ],
        None,
    )
    roots["osm"].mkdir()
    db = qualify.connect(roots["osm"])
    refresh(
        db,
        "europe/berlin",
        "DE",
        [("brand0.test", "Example", "it", "https://example.test/b", "brand0.test")],
    )
    db.close()
    labels = tmp_path / "labels"
    labels.write_text(
        "".join(
            json.dumps(
                {"domain": entry(i).domain, "metro": "de-berlin", "sector": "software"}
            )
            + "\n"
            for i in range(2)
        )
    )
    out = tmp_path / "plan"
    assert sample_roots(list(roots.values()), labels, 1, "seed", out)["pairs"] == 1
    plan = list(read_trials(out, PlanEntry))
    assert [r.source for r in plan] == ["overture", "osm"]
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = "<title>Example</title><h2>Team</h2><article><h3>Jane Fields</h3><p>Sales Director</p></article>"
        losses.collect(plan, roots, tmp_path / "journal", "demo")
    records = losses.load(tmp_path / "journal", plan, "demo")
    assert site.call_count == 2
    assert not losses.summarize(plan, records, [], "demo")["paired_staff_coverage"]
    trials = [attempt(1), attempt(0, source="osm")]
    assert losses.summarize(plan, records, trials, "demo")["paired_staff_coverage"]
    with pytest.raises(ValueError):
        sample_roots([roots["osm"]] * 2, labels, 1, "seed", None)
