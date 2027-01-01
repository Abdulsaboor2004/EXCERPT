import json
import subprocess
import time
from unittest.mock import patch

import pytest
from sqlalchemy import select

from excerpt import tier2
from excerpt.cli import metrics
from excerpt.contracts import Renderer, Settings
from excerpt.pipeline import Pipeline, suppress
from excerpt.schema import Person, RenderObservation, StaffProof
from excerpt.sources import Denied, Redirect
from excerpt.worker import Worker

URL = "https://example.com/team"
SHELL = '<h1>Our Team</h1><main id="root"></main><script>document.querySelector("main").textContent = ""</script>'
CARD = '<article><h3><a href="/staff/jane">Jane Doe</a></h3><p>Senior Software Engineer</p></article>'
BIO = "<h1>Jane Doe</h1><p>Senior Software Engineer</p>"


def config(**opts):
    return Settings(
        renderer={"enabled": True, **opts},
        sources=[
            {
                "id": "roster",
                "path": URL,
                "scope": "profiles",
                "driver": "staff",
                "permission": "synthetic fixture",
                "authority": 80,
                "organization": {
                    "name": "Example",
                    "domain": "example.com",
                    "country": "US",
                    "id": "example",
                },
            }
        ],
    )


def test_off_by_default(store):
    cfg = config()
    cfg.renderer = Renderer()
    assert not Settings.read("examples/staff.toml").renderer.enabled
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood") as browser,
    ):
        site.return_value.read.return_value = SHELL
        assert Worker(store, cfg).run_one()["accepted"] == 0
        browser.assert_not_called()


@pytest.mark.parametrize(
    "value",
    [
        Denied("robots"),
        Redirect(302, "https://other.test/"),
        Denied("HTTP 403"),
        SHELL + "captcha",
        SHELL + '<input type="password">',
        SHELL + "sign in to continue",
        SHELL + '<meta http-equiv="refresh" content="0">',
        SHELL + "x" * 550,
    ],
)
def test_stop_before_browser(store, value):
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood") as browser,
    ):
        site.return_value.read.side_effect = [value]
        assert Worker(store, config(max_html_bytes=500)).run_one()["status"] == "failed"
        browser.assert_not_called()


@pytest.mark.parametrize(
    "page,url",
    [
        (CARD + SHELL, URL),
        ("<p>About our company.</p>", URL),
        (SHELL, "https://example.com/news/team"),
        (SHELL, "https://example.com/products"),
    ],
)
def test_non_shell(store, page, url):
    cfg = config()
    cfg.sources[0].path = url
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood") as browser,
    ):
        site.return_value.read.side_effect = [page, BIO]
        assert Worker(store, cfg).run_one()["status"] == "complete"
        browser.assert_not_called()


@pytest.mark.parametrize(
    "bio,expected",
    [
        (BIO, 1),
        (BIO.replace("Engineer", "Director"), 0),
        (BIO.replace("Jane", "June"), 0),
    ],
)
def test_evidence_required(store, bio, expected):
    now = int(time.time()) + 2
    cfg = config()
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood", return_value=CARD) as browser,
    ):
        site.return_value.read.side_effect = [SHELL, bio]
        result = Worker(store, cfg, clock=lambda: now).run_one()
        assert result["accepted"] == expected
        assert result["bios"]["blood_labels"] == result["bios"]["blood_links"] == 1
        assert site.return_value.read.call_count == 2
        browser.assert_called_once()
        with store.transaction() as db:
            stats = next(metrics(db))
            assert stats["last_render"]["status"] == "rendered"
            assert "Jane" not in json.dumps(stats) and "https" not in json.dumps(stats)
            if expected:
                pid = db.scalar(select(Person.id))
                assert Pipeline(cfg).describe(db, pid, now + 7 * 86400) is None
                suppress(db, pid, now)
                db.flush()
                assert db.scalar(select(StaffProof)) is None


def test_docker_timeout_cleanup_and_fallback(store, tmp_path):
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch("excerpt.tier2.subprocess.run") as run,
        patch.object(tier2, "replay", return_value=CARD) as chromium,
    ):
        site.return_value.read.side_effect = [SHELL, BIO]
        run.side_effect = [
            subprocess.TimeoutExpired("docker", 2),
            subprocess.CompletedProcess([], 0),
        ]
        result = Worker(store, config(runtime=tmp_path)).run_one()
        assert result["accepted"] == 1 and result["bios"]["blood_timeouts"] == 1
        args = run.call_args_list[0].args[0]
        assert "--read-only" in args and args[args.index("--network") + 1] == "none"
        assert SHELL not in str(args) and "--rm" in args
        assert run.call_args_list[1].args[0] == [
            "docker",
            "rm",
            "-f",
            args[args.index("--name") + 1],
        ]
        chromium.assert_called_once()


@pytest.mark.parametrize(
    "output", [CARD + "captcha", CARD + '<input type="password">', "a" * 600]
)
def test_render_stop_and_cache(store, tmp_path, output):
    cfg = config(runtime=tmp_path, max_html_bytes=512)
    from excerpt.backlog import Backlog

    backlog = Backlog(store, cfg.sources[0], 1000)

    def run():
        tier2.enhance(cfg.renderer, SHELL, URL, cfg.sources[0].organization, backlog)

    with (
        patch.object(tier2, "blood", return_value=output) as blood,
        patch.object(tier2, "replay") as fallback,
    ):
        with pytest.raises(Denied):
            run()
        with pytest.raises(Denied, match="render_cached"):
            run()
        blood.assert_called_once()
        backlog.now += 86400
        with pytest.raises(Denied):
            run()
        assert blood.call_count == 2
        fallback.assert_not_called()
        with store.transaction() as db:
            assert "Jane" not in db.scalar(select(RenderObservation.summary))


def test_cdp_client(tmp_path):
    cfg = Renderer(enabled=True, mode="cdp", runtime=tmp_path)
    with (
        patch("excerpt.tier2.shutil.which", return_value="/usr/bin/node"),
        patch(
            "excerpt.tier2.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, stdout=CARD.encode()),
        ) as run,
    ):
        assert tier2.blood(cfg, SHELL, URL, 1) == CARD
        assert json.loads(run.call_args.kwargs["input"])[2] == "cdp"
        assert set(run.call_args.kwargs["env"]) == {
            "PATH",
            "HOME",
            "DOCKER_CONFIG",
            "NODE_PATH",
        }


def test_no_bio_budget(store):
    cfg = config()
    cfg.sources[0].organization["max_bios"] = 0
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood", return_value=CARD),
    ):
        site.return_value.read.side_effect = [SHELL]
        assert Worker(store, cfg).run_one()["accepted"] == 0
        site.return_value.read.assert_called_once()


def test_emulation_is_networkless(tmp_path):
    for name in ["qemu-x86_64", "blood-browser"]:
        (tmp_path / name).touch()
    cfg = Renderer(enabled=True, mode="emulated", runtime=tmp_path)
    output = json.dumps([URL, CARD]).encode()
    with (
        patch(
            "excerpt.tier2.sandbox",
            return_value=["bwrap", "--unshare-all", "--clearenv"],
        ),
        patch(
            "excerpt.tier2.subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, stdout=output),
        ) as run,
    ):
        assert tier2.blood(cfg, SHELL, URL, 2) == CARD
        cmd = run.call_args.args[0]
        assert "--unshare-all" in cmd and "--share-net" not in cmd
        assert SHELL not in str(cmd) and run.call_args.kwargs["input"] == SHELL.encode()
        run.return_value.stdout = json.dumps(["https://other.test/team", CARD]).encode()
        with pytest.raises(Denied, match="blocked"):
            tier2.blood(cfg, SHELL, URL, 2)


def test_rendered_jsonld_label_is_not_proof(store):
    script = (
        '<script type="application/ld+json">'
        + json.dumps(
            {
                "@type": "Organization",
                "name": "Example",
                "employee": {"@type": "Person", "name": "Anne Lee", "jobTitle": "CFO"},
            }
        )
        + "</script>"
    )
    with (
        patch("excerpt.staff.PublicSite") as site,
        patch.object(tier2, "blood", return_value="<main>" + script + "</main>"),
    ):
        site.return_value.read.return_value = SHELL
        result = Worker(store, config()).run_one()
        assert result["bios"]["blood_labels"] == 1
        assert result["accepted"] == result["bios"]["blood_links"] == 0


def test_cdp_sidecar_joins_only_its_network():
    cfg = Renderer(enabled=True, mode="cdp", cdp_sidecar=True)
    with patch(
        "excerpt.tier2.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout=CARD.encode()),
    ) as run:
        assert tier2.blood(cfg, SHELL, URL, 2) == CARD
        args = run.call_args.args[0]
        assert args[args.index("--network") + 1] == "container:excerpt-blood"
        assert "-p" not in args and "--read-only" in args


@pytest.mark.parametrize(
    "field,value",
    [
        ("image", "other/image"),
        ("timeout_seconds", 0),
        ("max_html_bytes", 2000001),
        ("mode", "unrestricted"),
    ],
)
def test_renderer_config(field, value):
    with pytest.raises(ValueError):
        Renderer.model_validate({field: value})


@pytest.mark.parametrize("size", [120001, 1500000])
def test_large_pages_use_bounded_stdin(size):
    raw = "<main>" + ("x" * size) + "</main>"
    data = json.dumps([URL, CARD]).encode()
    with patch(
        "excerpt.tier2.subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, stdout=data),
    ) as run:
        assert tier2.blood(Renderer(enabled=True), raw, URL, 2) == CARD
        assert raw not in str(run.call_args.args)
        assert b"document.write" in run.call_args.kwargs["input"]
        assert len(run.call_args.kwargs["input"]) <= 1024**2
