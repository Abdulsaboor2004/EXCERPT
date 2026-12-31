from unittest.mock import patch

import pytest

from excerpt import sources
from excerpt.leadership import extract
from excerpt.navigation import destination
from excerpt.qualify import check, next_page, role_counts
from excerpt.scoring import page_score
from excerpt.sources import Denied, Redirect
from excerpt.staff import agrees, visible

HOST = "example.com"
WWW = "www.example.com"
HOME = "https://example.com/"
ROBOT = "/robots.txt"
OK = "User-agent: *\nAllow: /"
ITEM = {"domain": HOST, "hostname": HOST, "name": "Example"}
INTRO = '<title>Example</title><nav><a href="/team">Unser Team</a></nav>'
TEAM = "<main><h2>Unser Team</h2><article><h3>René Müller</h3><p>Softwareentwickler</p></article></main>"


@pytest.mark.parametrize(
    "target",
    [
        "https://example.com.evil.org/",
        "//elsewhere.com/",
        "http://example.com/team",
        "https://example.com:444/a",
        "/a%2fb",
        "/path?query",
        "/path#frag",
        "https://user@example.com/",
        "//127.0.0.1/",
        "/a/../b",
        "/a\\b",
        "/\t/path",
        "javascript:void(0)",
    ],
)
def test_destination_rejections(target):
    with pytest.raises(Denied):
        destination(HOME, target, {HOST, WWW})


def fixture(monkeypatch, responses):
    paths = []

    def get(host, path, ip):
        paths.append((host, path))
        result = responses[host, path]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sources, "resolve", lambda host: "8.8.8.8")
    monkeypatch.setattr(sources, "get", get)
    monkeypatch.setattr(sources.time, "sleep", lambda t: None)
    return paths


def test_alias_and_language_redirect(monkeypatch):
    paths = fixture(
        monkeypatch,
        {
            (HOST, ROBOT): Redirect(301, "https://www.example.com/robots.txt"),
            (WWW, ROBOT): OK,
            (HOST, "/"): Redirect(308, "https://www.example.com/"),
            (WWW, "/"): Redirect(302, "/de/"),
            (WWW, "/de/"): INTRO,
            (WWW, "/team"): TEAM,
        },
    )
    result = check(ITEM)
    assert result["redirects"] == 2 and result["robots_redirects"] == 1
    assert result["team"] == "https://www.example.com/team"
    assert result["score"] == sum(result["factors"].values()) == 56
    assert paths.count((WWW, ROBOT)) == 1


def test_alias_gets_separate_policy(monkeypatch):
    paths = fixture(
        monkeypatch,
        {
            (HOST, ROBOT): OK,
            (HOST, "/"): Redirect(301, "https://www.example.com/private/team"),
            (WWW, ROBOT): "User-agent: *\nDisallow: /private/*",
        },
    )
    assert check(ITEM)["status"] == "robots"
    assert paths == [(HOST, ROBOT), (HOST, "/"), (WWW, ROBOT)]


def test_nonpublic_alias_dns():
    with (
        patch(
            "excerpt.sources.socket.getaddrinfo",
            side_effect=[
                [(0, 0, 0, 0, ("8.8.8.8", 443))],
                [(0, 0, 0, 0, ("10.0.0.1", 443))],
            ],
        ),
        patch(
            "excerpt.sources.get",
            side_effect=[OK, Redirect(302, "https://www.example.com/")],
        ) as get,
        patch("excerpt.sources.time.sleep"),
    ):
        assert check(ITEM)["status"] == "nonpublic address"
        assert get.call_count == 2


@pytest.mark.parametrize(
    ("targets", "reason"),
    [
        (["/a", "/"], "redirect loop"),
        (["/a", "/b", "/c"], "redirect limit"),
        (["//other.com/"], "unsafe destination"),
    ],
)
def test_redirect_stops(monkeypatch, targets, reason):
    paths = fixture(
        monkeypatch,
        {
            (HOST, ROBOT): OK,
            **{
                (HOST, address): Redirect(301, target)
                for address, target in zip(["/", "/a", "/b"], targets, strict=False)
            },
        },
    )
    assert check(ITEM)["status"] == reason
    assert len(paths) == len(targets) + 1


@pytest.mark.parametrize(
    ("label", "name", "title", "group"),
    [
        ("Team", "Anna Smith", "Sales Representative", "sales"),
        ("Unser Team", "Jörg Böhm", "Vertriebsleiter", "sales"),
        ("Notre équipe", "Anaïs Marais", "Ingénieure logiciel", "engineers"),
        ("Nuestro equipo", "Javier Peña", "Gerente de ventas", "managers"),
        ("Il nostro team", "Anna Bianchi", "Sviluppatrice software", "engineers"),
        ("Ons team", "Lotte Visser", "Softwareontwikkelaar", "engineers"),
        ("Nossa equipe", "João Silva", "Executivo de vendas", "sales"),
        ("Nasz zespół", "Jan Kowalski", "Inżynier oprogramowania", "engineers"),
    ],
)
def test_languages(label, name, title, group):
    doc = visible(
        f'<a href="/about">About</a><a href="/careers/team">Team</a><nav><a href="/members">{label}</a></nav>'
    )
    assert next_page(doc, HOME, set()) == HOME + "members"
    rows = extract(
        f"<main><h2>{label}</h2><article><h3>{name}</h3><p>{title}</p></article></main>",
        "Example",
    )
    assert len(rows) == 1 and rows[0]["title"] == title
    assert role_counts(rows)[group] == 1
    assert agrees(f"<h1>{name}</h1><p>{title}</p>", rows[0])


def test_historical_sections_and_past_jobs():
    assert (
        extract(
            "<main><h2>Ehemalige Mitarbeiter</h2><div><b>Jan Müller</b><p>Vertriebsleiter</p></div></main>",
            "Example",
        )
        == []
    )
    assert (
        extract(
            "<article><h2>Anne Martin</h2><p>Directrice commerciale (ancienne)</p></article>",
            "Example",
        )
        == []
    )
    assert page_score(visible(TEAM), HOME, [], {}) == (0, {})


def test_reverse_label_and_given_name():
    body = "<ul><li><img><p>Gründer und Geschäftsführer</p><h3>Rudi Klein</h3><p>Software</p></li></ul>"
    assert extract(body, "Example") == [
        {
            "name": "Rudi Klein",
            "title": "Gründer und Geschäftsführer",
            "method": "role_first",
        }
    ]
    assert not extract(
        '<div><div class="prenom">Jean Paul</div><div>Développeur</div></div>',
        "Example",
    )


def test_compare_source_and_status():
    from excerpt.compare import compare

    response = {
        "success": True,
        "data": {"html": TEAM, "metadata": {"statusCode": 200, "sourceURL": HOME}},
    }
    assert compare(TEAM, response, HOME, "Example")["overlap"] == 1
    response["data"]["metadata"]["url"] = "https://elsewhere.org/"
    with pytest.raises(ValueError):
        compare(TEAM, response, HOME, "Example")
    response["data"]["metadata"].update(url=HOME, statusCode=403)
    with pytest.raises(ValueError):
        compare(TEAM, response, HOME, "Example")


def test_storage_fixture(tmp_path):
    from excerpt.storage_bench import benchmark

    with patch("excerpt.storage_bench.shutil.disk_usage") as usage:
        usage.return_value.free = 10**10
        result = benchmark(tmp_path, 103)
        assert result["profiles"] == 103 and result["companies"] == 2
        assert not list(tmp_path.iterdir())
        usage.return_value.free = 256
        with pytest.raises(ValueError):
            benchmark(tmp_path, 1)


def test_recheck_backoff_and_resolution(store):
    import time

    from sqlalchemy import select

    from excerpt.contracts import Settings
    from excerpt.pipeline import DAY
    from excerpt.schema import RoleNeed
    from excerpt.worker import Worker

    config = Settings.read("examples/roles.toml")
    now = int(time.time()) + 10
    page = '<main><article><h3><a href="/staff/test">Anne Martin</a></h3><p>Directrice commerciale</p></article></main>'
    other = "<h1>Anne Martin</h1><p>Ingénieure logiciel</p>"
    correct = "<h1>Anne Martin</h1><p>Directrice commerciale</p>"
    with patch("excerpt.staff.PublicSite") as sites:
        sites.return_value.read.side_effect = [
            page,
            other,
            page,
            other,
            page,
            page,
            correct,
        ]
        for day, attempts in [(0, 1), (1, 2), (2, 2), (3, None)]:
            run = Worker(store, config, clock=lambda day=day: now + day * DAY).run_one()
            assert run["status"] == "complete"
            with store.transaction() as db:
                need = db.scalar(select(RoleNeed))
                if attempts:
                    assert need.reason == "disagreement" and need.attempts == attempts
                    assert run["bios"]["pending"] == 1
                else:
                    assert need is None and run["accepted"] == 1
        assert sites.return_value.read.call_count == 7


def test_backlog_suppression(store):
    import time

    from sqlalchemy import select

    from excerpt.contracts import Settings
    from excerpt.pipeline import DAY, suppress
    from excerpt.schema import RoleNeed
    from excerpt.worker import Worker

    config = Settings.read("examples/roles.toml")
    now = int(time.time()) + 10
    page = '<main><article><h3><a href="/staff/test">Anne Martin</a></h3><p>Directrice commerciale</p></article></main>'
    with patch("excerpt.staff.PublicSite") as sites:
        sites.return_value.read.side_effect = [page, Denied("robots"), page]
        Worker(store, config, clock=lambda: now).run_one()
        with store.transaction() as db:
            need = db.scalar(select(RoleNeed))
            assert need.reason == "denied" and need.due == now + 7 * DAY
            suppress(db, need.local_id, now)
        Worker(store, config, clock=lambda: now + 8 * DAY).run_one()
        with store.transaction() as db:
            assert not db.scalar(select(RoleNeed))
        assert sites.return_value.read.call_count == 3


@pytest.mark.parametrize(
    "page",
    [
        "<title>Just a moment...</title><div>Checking your browser</div>",
        "<html><body>Please verify you are human to continue</body></html>",
        "<title>Attention Required! | Cloudflare</title>",
        "<p>Solve the captcha below</p>",
    ],
)
def test_challenge_interstitial_stops_qualification(monkeypatch, page):
    from excerpt.losses import classify

    paths = fixture(monkeypatch, {(HOST, ROBOT): OK, (HOST, "/"): page})
    result = check(ITEM)
    assert result["denied"] is True
    assert result["status"] == "challenge"
    outcome = classify(HOST, result, 0)
    assert outcome.status == "denied" and outcome.reason == "challenge"
    assert paths == [(HOST, ROBOT), (HOST, "/")]


def test_temporary_dns_failure_retries_once_before_pinning():
    import socket

    again = socket.gaierror(socket.EAI_AGAIN, "temporary")
    reply = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))]
    with (
        patch(
            "excerpt.sources.socket.getaddrinfo", side_effect=[again, reply]
        ) as lookup,
        patch("excerpt.sources.time.sleep") as sleep,
    ):
        assert sources.resolve(HOST) == "8.8.8.8"
        assert lookup.call_count == 2
        sleep.assert_called_once_with(1)
    with (
        patch(
            "excerpt.sources.socket.getaddrinfo",
            side_effect=[again, reply + [(2, 1, 6, "", ("127.0.0.1", 443))]],
        ),
        patch("excerpt.sources.time.sleep"),
        pytest.raises(Denied, match="nonpublic"),
    ):
        sources.resolve(HOST)


@pytest.mark.parametrize(
    "temporary,reason,calls", [(True, "temporary", 2), (False, "no_address", 1)]
)
def test_dns_preflight_failure_never_sends_http(temporary, reason, calls):
    import socket

    from excerpt.losses import classify

    error = socket.gaierror(
        socket.EAI_AGAIN if temporary else socket.EAI_NONAME, "private detail"
    )
    with (
        patch("excerpt.sources.socket.getaddrinfo", side_effect=error) as lookup,
        patch("excerpt.sources.time.sleep"),
        patch("excerpt.sources.HTTPSConnection") as conn,
    ):
        result = check(ITEM)
        assert lookup.call_count == calls
        conn.assert_not_called()
    assert result["status"] == "gaierror" and result["dns_error"] == reason
    assert "private detail" not in str(result)
    assert classify(HOST, result, 1).dns_error == reason
