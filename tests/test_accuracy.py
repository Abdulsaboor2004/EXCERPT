import pytest

from excerpt.accuracy import benchmark, validate


def test_missed_translation_and_false_match():
    rows = {
        "software developer": {
            "de": "Softwareentwicklerin",
            "fr": "Développeuse d’applications",
        },
        "sales manager": {"de": "Vertriebsmanager", "fr": "Développeuse logiciel"},
    }
    report = benchmark(rows)
    assert report["overall"] == {
        "tp": 2,
        "tn": 3,
        "fp": 1,
        "fn": 2,
        "precision": 0.6667,
        "recall": 0.5,
        "accuracy": 0.625,
    }
    assert report["languages"]["de"]["recall"] == 1
    assert report["languages"]["fr"]["precision"] == 0
    assert report["literal"]["precision"] is None


def test_labels_are_plain_text():
    report = benchmark(
        {
            "software developer": {"de": "<b>Softwareentwicklerin</b>"},
            "sales manager": {"de": "Vertriebsmanager"},
        }
    )
    assert report["overall"]["fn"] == 1


def test_missing_or_wrong_source():
    with pytest.raises(ValueError):
        validate({"uri": "https://example.test", "preferredLabel": {}}, "sales manager")
    with pytest.raises(ValueError):
        benchmark(
            {
                "software developer": {"de": "Softwareentwicklerin"},
                "sales manager": {"fr": "Directeur"},
            }
        )


def test_holdout_excludes_duplicate_preferred_and_ambiguous():
    from excerpt.accuracy import held_out

    preferred = {
        "software developer": {"de": "Entwickler"},
        "sales manager": {"de": "Vertriebsmanager"},
    }
    variants = {
        "software developer": {
            "de": [
                "Entwickler",
                "Shared",
                "Softwareentwicklerin",
                "Softwareentwicklerin",
            ]
        },
        "sales manager": {"de": ["SHARED", "Entwickler"]},
    }
    result = held_out(preferred, variants)
    assert result["sales manager"]["de"] == []
    assert benchmark(result)["overall"]["tp"] == 1


def test_independent_occupations_and_qualification_controls():
    from excerpt.accuracy import INDEPENDENT, OCCUPATIONS, diagnostics
    from excerpt.staff import agrees

    assert not set(INDEPENDENT.values()) & set(OCCUPATIONS.values())
    rows = {
        "ICT project manager": {
            "nl": "ICT-projectmanager",
            "pl": "kierownik projektów w zakresie technologii informacyjno-telekomunikacyjnych",
        },
        "data scientist": {"nl": "data scientist", "pl": "unknown"},
    }
    report = diagnostics(rows)
    assert report["stages"] == {"matched": 3, "unsupported_label": 1}
    assert report["controls_per_kind"] == 4
    assert report["false_matches"] == dict.fromkeys(
        ("seniority", "unit", "geography", "history"), 0
    )
    assert not agrees(
        "<h1>Sample Person</h1><p>Project Manager</p>",
        {"name": "Sample Person", "title": "ICT-projectmanager"},
    )
    assert not agrees(
        "<h1>Sample Person</h1><p>Data Scientist</p>",
        {"name": "Sample Person", "title": "Data Manager"},
    )
