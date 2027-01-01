from unittest.mock import patch

import pytest

from excerpt import paired, sources
from excerpt.contracts import Renderer

PAGE = "<main><h1>Team</h1></main>"
CARD = '<article><h3><a href="/profiles/jane">Jane Doe</a></h3><p>Senior Software Engineer</p></article>'
URL = "https://example.test/team"
ORG = {"domain": "example.test", "name": "Example"}


def test_aggregate_only():
    with (
        patch.object(paired.tier2, "blood", return_value=CARD),
        patch.object(paired, "replay", return_value=PAGE),
    ):
        result = paired.measure(PAGE, ORG, URL, Renderer(enabled=True))
    assert result["blood"]["added"] == result["blood"]["links"] == 1
    assert result["chromium"]["roles"] == 0
    assert "Jane" not in str(result) and "profiles" not in str(result)


def test_access_stops():
    with (
        patch.object(paired.tier2, "blood", return_value="captcha") as blood,
        patch.object(paired, "replay") as chromium,
    ):
        with pytest.raises(sources.Denied):
            paired.measure("captcha", ORG, URL, Renderer(enabled=True))
        blood.assert_not_called()
        assert (
            paired.measure(PAGE, ORG, URL, Renderer(enabled=True))["blood"]["status"]
            == "challenge"
        )
        chromium.assert_not_called()
