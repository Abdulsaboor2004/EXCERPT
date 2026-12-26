import csv
import io
import json
from zipfile import ZipFile

import pytest

from excerpt.coverage import audit

HEADER = [
    "status",
    "types",
    "locations.geonames_details.country_code",
    "names.types.ror_display",
    "links.type.website",
]


def archive(tmp_path, rows, header=HEADER):
    path = tmp_path / "release.zip"
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    with ZipFile(path, "w") as z:
        z.writestr("ror.csv", buf.getvalue())
    return path


def test_audit_counts_hosts_not_records(tmp_path):
    rows = [
        ["active", "company", country, "Example Inc", url]
        for country, url in (
            ("US", "https://www.example.com/a"),
            ("US", "https://example.com"),
            ("DE", "https://example.com"),
            ("GB", "https://partner.test"),
            ("GB", "http://other.test"),
            ("US", ""),
            ("US", "https://linkedin.com"),
            ("US", "https://a.test; https://b.test"),
            ("JP", "https://ex.jp"),
        )
    ]
    rows += [
        ["inactive", "company", "US", "Old", "https://old.test"],
        ["active", "company; funder", "US", "Fund", "https://fund.test"],
    ]
    report = audit(archive(tmp_path, rows), {"example.com", "baseline.test"})
    assert report["records"] == 11
    assert report["active_company_only"] == 9
    assert report["in_market"] == 8
    assert report["eligible_rows"] == 4
    assert report["unique_hosts"] == 2
    assert report["hosts_in_baseline"] == 1
    assert report["hosts_outside_baseline"] == 1
    assert report["country_host_pairs"] == 3
    assert report["hosts_with_multiple_rows"] == 1
    assert report["exclusions"] == {
        "missing": 1,
        "http_only": 1,
        "filtered": 1,
        "multiple": 1,
    }
    assert "example.com" not in json.dumps(report)


def test_wrong_schema(tmp_path):
    with pytest.raises(ValueError, match="schema"):
        audit(archive(tmp_path, [], ["id", "url"]), set())


def test_ambiguous_archive(tmp_path):
    path = archive(tmp_path, [])
    with ZipFile(path, "a") as z:
        z.writestr("second.csv", "")
    with pytest.raises(ValueError, match="CSV"):
        audit(path, set())


def test_empty_rates_and_zero_seconds():
    from excerpt.coverage import compare_trials

    empty = compare_trials([])["overall"]
    assert empty["per_100_domains"] is None and empty["per_worker_hour"] is None
    report = compare_trials([trial("a.test", 0, ["p1"])])["overall"]
    assert report["per_100_domains"] == 100 and report["per_worker_hour"] is None


def trial(domain, seconds, people, source="ror", region="us-west", failed=False):
    return {
        "domain": domain,
        "seconds": seconds,
        "accepted_ids": people,
        "source": source,
        "region": region,
        "failed": failed,
    }


def test_disjoint_cohorts_and_sensitivity():
    from excerpt.coverage import compare_trials

    rows = [
        trial("www.a.test", 900, ["p1", "p2", "p2"]),
        trial("a.test", 300, ["p1"]),
        trial("b.test", 900, ["p1"], region="de"),
        trial("c.test", 1500, [], failed=True),
        trial("shared.test", 500, ["p3"]),
        trial("www.shared.test", 500, ["p3"], source="osm"),
        trial("d.test", 500, ["p1"], source="osm"),
    ]
    result = compare_trials(rows)
    assert result["overall"]["accepted"] == 3
    assert result["overall"]["domains"] == 5
    assert result["shared"]["domains"] == 1
    ror = result["sources"]["ror"]
    assert ror["all"]["accepted"] == 2
    assert ror["all"]["attempts"] == 4
    assert ror["all"]["failed_attempts"] == 1
    assert ror["all"]["per_100_domains"] == pytest.approx(200 / 3, abs=0.001)
    assert ror["all"]["per_worker_hour"] == 2
    assert ror["without_top"]["accepted"] == 1 and ror["without_top"]["seconds"] == 2400
    assert ror["regions"]["de"]["accepted"] == 1
    assert result["sources"]["osm"]["all"]["accepted"] == 1
    assert "p1" not in json.dumps(result) and "a.test" not in json.dumps(result)
    assert compare_trials(list(reversed(rows))) == result


@pytest.mark.parametrize(
    "bad",
    [
        trial("x.test", -1, []),
        trial("x.test", float("nan"), []),
        trial("x.test", 100, ["p1"], failed=True),
        trial("x.test", 20, [""]),
        trial("x.test", 20, []) | {"raw": "forbidden"},
        trial("https://x.test/", 1, []),
    ],
)
def test_invalid_trial(bad):
    from excerpt.coverage import compare_trials

    with pytest.raises(ValueError):
        compare_trials([bad])


def test_trial_file(tmp_path):
    from excerpt.coverage import compare_trials, read_trials

    path = tmp_path / "trial.jsonl"
    path.write_text(json.dumps(trial("a.test", 1, ["opaque"])) + "\n")
    assert compare_trials(read_trials(path))["overall"]["accepted"] == 1
    path.write_bytes(b"x" * 65537)
    with pytest.raises(ValueError, match="budget"):
        list(read_trials(path))


def test_snapshot_comparison(tmp_path):
    from excerpt.coverage import compare_snapshots
    from excerpt.directory import Listing, build

    def listed(domain, x=1.1):
        return Listing(
            "https://example.test/" + domain,
            "Sample",
            "it",
            ["https://" + domain],
            "DE",
            x,
            1.1,
            ("test",),
        )

    a, b = tmp_path / "a", tmp_path / "b"
    bounds = [1, 1, 1.2, 1.2]
    build(
        a,
        "ror",
        "2.16",
        [listed("a.test"), listed("shared.test"), listed("c.test", 2)],
        None,
    )
    build(
        b, "overture", "2026-12-16.0", [listed("b.test"), listed("shared.test")], bounds
    )
    result = compare_snapshots(a, b)
    assert result["union"] == 3 and result["shared"] == 1
    assert result["ror"]["exclusive"] == result["overture"]["exclusive"] == 1
    assert result["ror"]["largest_coordinate_group"] == 2
    assert ".test" not in json.dumps(result)
    with pytest.raises(ValueError):
        compare_snapshots(b, a)
    from excerpt.coverage import sample_roots

    review = tmp_path / "label.jsonl"
    output = tmp_path / "plan.jsonl"
    review.write_text(
        "".join(
            json.dumps({"metro": "sample", "sector": "it", "domain": domain}) + "\n"
            for domain in ("a.test", "b.test")
        )
    )
    assert sample_roots([a, b], review, 1, "demo", output)["pairs"] == 1
    assert len(output.read_text().splitlines()) == 2
    assert output.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        sample_roots([a, b], review, 1, "demo", output)


def test_funnel_and_spend():
    from excerpt.coverage import compare_trials

    row = trial("a.test", 1, ["p1"]) | {
        "api_usd": 0.01,
        "employer_match": True,
        "team_found": True,
        "candidate_labels": 3,
    }
    result = compare_trials([row, row])["overall"]
    assert (
        result["matched_domains"] == result["team_domains"] == result["accepted"] == 1
    )
    assert result["api_usd_per_accepted"] == 0.02
    assert result["candidate_label_observations"] == 6
    partial = compare_trials([row, trial("b.test", 1, [])])["overall"]
    assert partial["matched_domains"] is None
    assert partial["candidate_label_observations"] is None


def test_matched_sampler_is_stable_balanced_and_private():
    from excerpt.coverage import matched_sample

    membership = {
        "ror": {"a.test", "b.test", "shared.test", "c.test", "missing.test"},
        "overture": {"d.test", "shared.test", "e.test"},
    }
    labels = [
        {"domain": x + ".test", "metro": "de-berlin", "sector": "it"}
        for x in ("a", "b", "d", "shared")
    ]
    labels.extend(
        [
            {"domain": "c.test", "metro": "us-boston", "sector": "it"},
            {"domain": "e.test", "metro": "us-boston", "sector": "finance"},
        ]
    )
    report, chosen = matched_sample(membership, labels, 2, "pilot")
    assert report["shared"] == 1 and report["unreviewed"] == 1
    assert report["unpaired_strata"] == 2 and report["pairs"] == 1
    assert {row["source"] for row in chosen} == set(membership)
    assert len(chosen) == 2 and all(row["metro"] == "de-berlin" for row in chosen)
    assert ".test" not in json.dumps(report)
    assert (report, chosen) == matched_sample(membership, reversed(labels), 2, "pilot")
    with pytest.raises(ValueError):
        matched_sample(
            membership, [*labels, dict(labels[0], domain="WWW.A.TEST")], 2, "pilot"
        )
    with pytest.raises(ValueError):
        matched_sample(membership, [dict(labels[0], domain="unknown.test")], 2, "pilot")


def test_replayed_trial_id():
    from excerpt.coverage import compare_trials

    row = trial("sample.test", 1, []) | {"attempt_id": "one"}
    with pytest.raises(ValueError, match="unique"):
        compare_trials([row, row])
    assert compare_trials([row, dict(row, attempt_id="two")])["overall"]["domains"] == 1
