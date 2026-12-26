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
