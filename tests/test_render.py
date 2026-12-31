from unittest.mock import patch

import pytest

from excerpt import render
from excerpt.sources import Denied

URL = "https://example.org/team"
SHELL = "<h2>Our team</h2><main></main><script>document.querySelector('main').innerHTML = ''</script>"
CARD = '<article><h3>Mira Levin</h3><p>Software Engineer</p><a href="/mira">View profile</a></article>'


@pytest.mark.parametrize(
    "page,status",
    [
        (SHELL + CARD, "already_linked"),
        (SHELL + "captcha", "unsupported"),
        (SHELL + "<title>Just a moment...</title>", "unsupported"),
        (SHELL + "verify you are human", "unsupported"),
        (SHELL + "Access denied", "unsupported"),
        (SHELL + '<input type="password">', "unsupported"),
        (SHELL + '<meta http-equiv="Refresh" content="0">', "unsupported"),
        ('<main></main><script src="main.js"></script>', "no_inline_script"),
    ],
)
def test_skips_without_subprocess(tmp_path, page, status):
    with patch("excerpt.render.replay") as run:
        assert render.evaluate(page, URL, "Example", tmp_path) == {"status": status}
        run.assert_not_called()


def test_offline_render_counts_only(tmp_path):
    with patch("excerpt.render.replay", return_value=CARD) as run:
        result = render.evaluate(SHELL, URL, "Example", tmp_path)
        assert result["rendered_only"] == result["rendered_only_links"] == 1
        assert "Mira" not in str(result) and "example.org" not in str(result)
        run.assert_called_once()
        with pytest.raises((Denied, ValueError)):
            render.evaluate(SHELL, "http://example.org/team", "Example", tmp_path)
        assert (
            render.review_reason(
                "<script>foo()</script>", "https://example.org/blog", "Example"
            )
            == "not_roster_page"
        )
        for challenge in ("CAPTCHA", "<title>Just a moment...</title>"):
            run.return_value = challenge
            with pytest.raises(ValueError):
                render.evaluate(SHELL, URL, "Example", tmp_path)


def test_no_unsandboxed_fallback(tmp_path):
    with (
        patch("excerpt.render.shutil.which", return_value=None),
        patch("subprocess.run") as run,
    ):
        with pytest.raises(RuntimeError):
            render.evaluate(SHELL, URL, "Example", tmp_path)
        run.assert_not_called()
