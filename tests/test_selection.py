import json
import time
from unittest.mock import patch

import pytest

from excerpt import qualify, sources
from excerpt.companies import refresh
from excerpt.languages import TRANSLATIONS
from excerpt.leadership import extract
from excerpt.sitemaps import choose, parse
from excerpt.sources import Denied
from excerpt.staff import agrees, bio_reference, linked_roles

BASE = "https://example.com/"
ITEM = {"hostname": "example.com", "domain": "example.com", "name": "Example"}
HOME = "<title>Example</title>"
ROBOTS = "User-agent: *\nAllow: /\nSitemap: https://example.com/sitemap.xml"
TEAM = "<main><h2>Notre équipe</h2><article><h3>Anne Martin</h3><p>Directrice des ventes</p></article></main>"


def test_selection_and_cooldown(tmp_path):
    db = qualify.connect(tmp_path)
    rows = [
        ("aaa.com", "Example", "it"),
        ("zzzen.de", "ZZ Zen GmbH", "it"),
        ("zzz.com", "Other", "it"),
        ("alias.com", "Alias", "company"),
    ]
    refresh(db, "europe/berlin", "DE", [(d, n, s, BASE, d) for d, n, s in rows])
    refresh(
        db,
        "us/texas",
        "US",
        [
            ("tiny.com", "Tiny", "company", BASE, "tiny.com"),
            ("zzzen.de", "Another", "company", BASE, "zzzen.de"),
        ],
    )
    now = int(time.time())
    jobs = qualify.candidates(db, 10, now)
    assert len(jobs) == 5
    assert [j["domain"] for j in jobs[:2]] == ["zzzen.de", "tiny.com"]
    assert jobs[0]["brand_points"] == 25
    qualify.record(
        db,
        jobs[0],
        {
            "status": "team",
            "qualified": True,
            "team": BASE + "team",
            "roles": 2,
            "categories": {},
        },
        1,
    )
    assert len(qualify.candidates(db, 10, now)) == 4
    assert qualify.candidates(db, 1, now + 86400 * 8)[0]["previous_points"] == 15
    assert qualify.candidates(db, 1, now + 86400 * 31)[0]["previous_points"] == 0
    db.close()


def test_sector_evidence_floor(tmp_path):
    db = qualify.connect(tmp_path)
    refresh(
        db,
        "us/west",
        "US",
        [(f"org{i}.com", f"Org{i}", "it", BASE, f"org{i}.com") for i in range(10)],
    )
    now = int(time.time()) + 1
    for i in range(8):
        job = qualify.candidates(db, 1, now)[0]
        assert job["history_points"] == 0
        qualify.record(
            db,
            job,
            {
                "status": "team",
                "qualified": True,
                "team": BASE + "team",
                "roles": 1,
                "categories": {},
            },
            1,
        )
    assert qualify.candidates(db, 1, now)[0]["history_points"] == 20
    assert qualify.candidates(db, 1, now + 31 * 86400)[0]["history_points"] == 0
    db.close()


def xml(*urls, index=False):
    root, child = ("sitemapindex", "sitemap") if index else ("urlset", "url")
    return (
        f'<{root} xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<{child}><loc>{url}</loc></{child}>" for url in urls)
        + f"</{root}>"
    )


def run_site(monkeypatch, responses):
    paths = []

    def get(host, path, ip):
        assert host == "example.com"
        paths.append(path)
        result = responses[path]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(sources, "get", get)
    monkeypatch.setattr(sources, "resolve", lambda h: "8.8.8.8")
    monkeypatch.setattr(sources.time, "sleep", lambda t: None)
    return qualify.check(ITEM), paths


def test_map_index(monkeypatch):
    result, paths = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": HOME,
            "/sitemap.xml": xml(
                BASE + "post-sitemap.xml", BASE + "page-sitemap.xml", index=True
            ),
            "/page-sitemap.xml": xml(
                BASE + "jobs/team",
                BASE + "fr/notre-equipe/",
                BASE + "blog/team",
                "https://other.example/team",
            ),
            "/fr/notre-equipe/": TEAM,
        },
    )
    assert paths == [
        "/robots.txt",
        "/",
        "/sitemap.xml",
        "/page-sitemap.xml",
        "/fr/notre-equipe/",
    ]
    assert result["sitemap_outcome"] == "roster_found"
    assert result["sitemap_parsed"] == 2
    assert result["route"] == "sitemap" and result["sitemap_reads"] == 2
    assert result["team"] == BASE + "fr/notre-equipe/" and result["roles"] == 1


def test_navigation_wins(monkeypatch):
    result, paths = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": HOME + '<a href="/roster">Team</a>',
            "/roster": TEAM,
        },
    )
    assert result["sitemap_outcome"] == "navigation_success"
    assert result["route"] == "navigation" and result["sitemap_reads"] == 0
    assert paths == ["/robots.txt", "/", "/roster"]


def test_reject_unmatched_site_and_no_guesses(monkeypatch):
    for rules, html in [(ROBOTS, "<title>Other</title>"), ("User-agent: *", HOME)]:
        _, paths = run_site(monkeypatch, {"/robots.txt": rules, "/": html})
        assert paths == ["/robots.txt", "/"]


def test_map_robots(monkeypatch):
    for path in ("/sitemap.xml", "/team"):
        result, paths = run_site(
            monkeypatch,
            {
                "/robots.txt": ROBOTS + "\nDisallow: " + path,
                "/": HOME,
                "/sitemap.xml": xml(BASE + "team"),
            },
        )
        assert result["status"] == "robots" and path not in paths
        assert result["sitemap_outcome"] == "denied"
        assert result["sitemap_parsed"] == int(path == "/team")


def test_map_budget(monkeypatch):
    result, paths = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": HOME,
            "/sitemap.xml": xml(BASE + "index.xml", index=True),
            "/index.xml": xml(BASE + "extra.xml", index=True),
        },
    )
    assert result["sitemap_outcome"] == "budget_exhausted"
    assert result["status"] == "no_roster" and len(paths) == 4
    assert result["sitemap_reads"] == 2


@pytest.mark.parametrize(
    "invalid",
    [
        '<!DOCTYPE urlset [<!ENTITY x SYSTEM "file:///fake">]><urlset/>',
        "<html/>",
        "<urlset>",
        "<urlset>" + ("<url/>" * 10001) + "</urlset>",
        "<urlset xmlns='urn:other'/>",
        "<urlset>\0</urlset>",
    ],
)
def test_invalid_map(invalid):
    with pytest.raises(Denied):
        parse(invalid)


def test_bad_links_and_duplicate_locations():
    assert parse("<urlset><url><loc>a</loc><loc>b</loc></url></urlset>") == (False, [])
    assert (
        choose(
            [
                BASE + "team",
                BASE + "news/team",
                BASE + "jobs/team",
                "/team",
                BASE + "careers/team",
                BASE + "team?x=1",
                "https://elsewhere.com/team",
                BASE + "staff#x",
                BASE + "a%2fteam",
            ],
            BASE,
            {BASE + "team/"},
            xml=False,
        )
        is None
    )


@pytest.mark.parametrize("translated,english", TRANSLATIONS.items())
def test_exact_titles(translated, english):
    row = {"name": "Anne Martin", "title": translated}
    assert agrees(f"<h1>Anne Martin</h1><p>{english}</p>", row)
    assert agrees(f"<h1>Anne Martin</h1><p>{translated}</p>", dict(row, title=english))
    assert not agrees(f"<h1>Anne Martin</h1><p>Senior {english}</p>", row)
    assert not agrees(f"<h1>Anne Martin</h1><p>{english} Europe</p>", row)


@pytest.mark.parametrize(
    "prefix,field",
    [
        ("View profile", "Job title"),
        ("Profil ansehen", "Funktion"),
        ("Voir le profil", "Fonction"),
        ("Ver perfil", "Puesto"),
        ("Vedi profilo", "Ruolo"),
        ("Bekijk profiel", "Functie"),
        ("Perfil", "Função"),
        ("Zobacz profil", "Stanowisko"),
    ],
)
def test_localized_bio(prefix, field):
    article = f'<article><h3>Anne Martin</h3><p>Directrice des ventes</p><a href="/bio">{prefix} : Anne Martin</a></article>'
    ((row, link),) = linked_roles(article, ITEM, BASE + "team")
    assert link == BASE + "bio"
    assert agrees(f"<h1>{prefix} : Anne Martin</h1><p>{field}: Sales Director</p>", row)
    assert not agrees("<h1>Anne Martin</h1><p>Directrice des ventes retraitée</p>", row)
    assert not agrees("<h1>Anne Petit</h1><p>Sales Director</p>", row)
    assert not list(
        linked_roles(article + article.replace("/bio", "/other"), ITEM, BASE + "team")
    )
    person = {
        "@type": "Person",
        "name": "Anne Martin",
        "jobTitle": "Sales Director",
        "worksFor": {"name": "Other"},
    }
    assert not bio_reference(
        '<script type="application/ld+json">' + json.dumps(person) + "</script>",
        row,
        ITEM,
        link,
    )[0]


def test_adjacent_label():
    card = "<article><span>DE</span><h3>Anne Martin</h3><p>Projektmanagerin</p><p>A longer paragraph with many words about this role, including projects and experience.</p></article>"
    assert extract(card, "Example")[0]["title"] == "Projektmanagerin"
    assert not extract("<main><h2>Ehemalige</h2>" + card + "</main>", "Example")


def test_plan_offline(tmp_path, capsys):
    db = qualify.connect(tmp_path)
    refresh(
        db, "us/test", "US", [("example.com", "Example", "it", BASE, "example.com")]
    )
    db.close()
    with (
        patch("sys.argv", ["qualify", "--root", str(tmp_path), "plan"]),
        patch("excerpt.qualify.PublicSite") as mock,
    ):
        qualify.main()
        mock.assert_not_called()
    job = json.loads(capsys.readouterr().out)
    assert job["priority"] == 50 and "attribution" in job


def test_disagreement_across_layouts():
    html = """<main><div><h3><a href="/bio">Anne Martin</a></h3><p>Directrice des ventes</p></div>
    <article><span>FR</span><h3>Anne Martin</h3><p>Ingénieure logiciel</p><p>Longer biography.</p></article></main>"""
    assert len(extract(html, "Example")) == 2
    assert not list(linked_roles(html, ITEM, BASE + "team"))


def test_matched_no_declaration(monkeypatch):
    result, paths = run_site(monkeypatch, {"/robots.txt": "User-agent: *", "/": HOME})
    assert result["status"] == "no_roster"
    assert result["sitemap_outcome"] == "no_declaration"
    assert result["sitemap_reads"] == result["sitemap_parsed"] == 0
    assert paths == ["/robots.txt", "/"]


@pytest.mark.parametrize(
    ("body", "outcome", "parsed", "status"),
    [
        (xml(BASE + "sitemap.xml", index=True), "no_child_map", 1, "no_roster"),
        (xml("https://other.example/team"), "no_team_url", 1, "no_roster"),
        ("<urlset>", "invalid_xml", 0, "invalid sitemap"),
        (TimeoutError(), "transport_failure", 0, "TimeoutError"),
        (Denied("HTTP 403"), "denied", 0, "HTTP 403"),
        (Denied("challenge"), "denied", 0, "challenge"),
    ],
)
def test_map_stop(monkeypatch, body, outcome, parsed, status):
    result, paths = run_site(
        monkeypatch, {"/robots.txt": ROBOTS, "/": HOME, "/sitemap.xml": body}
    )
    assert paths == ["/robots.txt", "/", "/sitemap.xml"]
    assert result["sitemap_reads"] == 1 and result["sitemap_parsed"] == parsed
    assert result["sitemap_outcome"] == outcome and result["status"] == status


@pytest.mark.parametrize(
    ("body", "outcome"),
    [
        (TEAM, "roster_found"),
        (HOME, "empty_candidate"),
        (TimeoutError(), "transport_failure"),
        (Denied("HTTP 429"), "denied"),
    ],
)
def test_direct_candidate(monkeypatch, body, outcome):
    result, paths = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": HOME,
            "/sitemap.xml": xml(BASE + "team", BASE + "staff"),
            "/team": body,
        },
    )
    assert paths == ["/robots.txt", "/", "/sitemap.xml", "/team"]
    assert result["sitemap_reads"] == result["sitemap_parsed"] == 1
    assert result["sitemap_outcome"] == outcome


def test_status_handles_legacy_rows(tmp_path, monkeypatch, capsys):
    db = qualify.connect(tmp_path)
    job = ITEM | {"country": "GB", "region": "europe/uk", "url": BASE}
    result, _ = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": HOME,
            "/sitemap.xml": xml(BASE + "team"),
            "/team": TEAM,
        },
    )
    qualify.record(db, job, result, 1)
    legacy = {
        k: v
        for k, v in result.items()
        if k not in ("sitemap_parsed", "sitemap_outcome")
    }
    qualify.record(db, job | {"domain": "legacy.example"}, legacy, 1)
    db.close()
    with patch("sys.argv", ["qualify", "--root", str(tmp_path), "status"]):
        qualify.main()
    text = capsys.readouterr().out
    data = json.loads(text)
    assert data["sitemap_outcomes"] == {"legacy_unknown": 1, "roster_found": 1}
    assert data["sitemap_reads"] == 2 and data["sitemap_parsed"] == 1
    assert data["sitemap_teams"] == 2
    assert "example" not in text and "Anne" not in text


@pytest.mark.parametrize(
    ("title", "english"),
    [
        ("Dateningenieurin", "Data Engineer"),
        ("Ingénieure de données", "Data Engineer"),
        ("Ingeniero de datos", "Data Engineer"),
        ("Ingegnere dei dati", "Data Engineer"),
        ("Engenheira de dados", "Data Engineer"),
        ("Inżynier danych", "Data Engineer"),
        ("Verkoopmanager", "Sales Manager"),
        ("Gerente de ventas", "Sales Manager"),
        ("Produktmanagerin", "Product Manager"),
        ("Kierownik sprzedaży", "Sales Manager"),
        ("Marketingmanagerin", "Marketing Manager"),
        ("Representante de vendas", "Sales Representative"),
    ],
)
def test_translated_linked_employment(title, english):
    article = f'<article><h3><a href="/bio">Anna Smith</a></h3><p>{title}</p></article>'
    ((role, _),) = linked_roles(article, ITEM, BASE + "team")
    assert role["title"] == title
    assert agrees(f"<h1>Anna Smith</h1><p>{english}</p>", role)
    assert not agrees(f"<h1>Anna Smith</h1><p>{english} Enterprise</p>", role)
    assert not agrees(f"<h1>Anna Smith</h1><p>Senior {english}</p>", role)
    assert not agrees(
        f"<h1>Anna Smith</h1><p>{english}<br>Corporate Division</p>", role
    )
    assert not agrees(f"<h2>Former staff</h2><h1>Anna Smith</h1><p>{english}</p>", role)
    assert not agrees(f"<h1>Anna Smith</h1><p>{english}</p><h1>Anna Smith</h1>", role)
    assert not list(
        linked_roles(article + article.replace("/bio", "/other"), ITEM, BASE + "team")
    )


@pytest.mark.parametrize(
    "bad",
    [
        "<h1>Jane Doe</h1>Former<p>Sales Manager</p>",
        "<h1>Jane Doe</h1><p>Sales Manager<br>2018–2022</p>",
        "<h1>Jane Doe</h1><p>Sales Director</p>",
        "<h1>Jane Doe</h1><p>Sales Manager, EMEA</p>",
        "<h2>Ehemalige</h2><h1>Jane Doe</h1><p>Sales Manager</p>",
    ],
)
def test_translated_role_conflict(bad):
    assert not agrees(bad, {"name": "Jane Doe", "title": "Gerente de ventas"})


@pytest.mark.parametrize(
    ("label", "target"),
    [
        ("Projektmanager/Projektmanagerin", "Project Manager"),
        (
            "Desarrollador de software / Desarrolladora de software",
            "Software Developer",
        ),
        ("Kierownik ds. produktu", "Product Manager"),
        ("Développeur de logiciels/Développeuse de logiciels", "Software Developer"),
    ],
)
def test_whole_role_variants(label, target):
    from excerpt.staff import agreement

    row = {"name": "Anna Smith", "title": label}
    assert agreement(f"<h1>Anna Smith</h1><p>{target}</p>", row) == "translated"
    assert agrees(f"<h1>Anna Smith</h1><p>{label}</p>", dict(row, title=target))
    assert not agrees(f"<h1>Anna Smith</h1><p>Senior {target}</p>", row)


@pytest.mark.parametrize(
    "label",
    [
        "Projektmanager/Produktmanagerin",
        "Projektmanager/Leitung",
        "Projektmanager/Projektmanagerin EMEA",
        "Projektmanager/in",
        "Projektmanager/Projektmanagerin/Projektmanager",
        "Projektmanager/Ehemalige Projektmanagerin",
    ],
)
def test_ambiguous_combination(label):
    assert not agrees(
        "<h1>Anna Smith</h1><p>Project Manager</p>",
        {"name": "Anna Smith", "title": label},
    )


def test_prioritizes_linked_rosters_and_limits_repeat_value(tmp_path):
    db = qualify.connect(tmp_path)
    now = int(time.time()) + 1
    rows = [
        (f"brand{i}.test", f"Brand{i}", "it", BASE, f"brand{i}.test") for i in range(11)
    ]
    refresh(db, "us/test", "US", rows)
    for i, job in enumerate(qualify.candidates(db, 11, now)[:8]):
        qualify.record(
            db,
            job,
            {
                "team": BASE,
                "status": "team",
                "roles": 200,
                "qualified": True,
                "categories": {},
                "eligible_links": (0, 1, 200, 0, 0, 0, 0, 0)[i],
            },
            1,
        )
    jobs = qualify.candidates(db, 11, now + 8 * 86400)
    assert [j["link_points"] for j in jobs[:2]] == [12, 12]
    assert jobs[-1]["previous_points"] == -3 and jobs[-1]["link_points"] == 0
    assert jobs[-1]["history_points"] < 20
    assert len(qualify.candidates(db, 11, now)) == 3
    assert all(
        j["link_points"] == 0 for j in qualify.candidates(db, 11, now + 31 * 86400)
    )
    db.close()


def test_history_does_not_transfer_to_other_region(tmp_path):
    db = qualify.connect(tmp_path)
    now = int(time.time()) + 1
    rows = [("sample.test", "Sample", "it", BASE, "sample.test")]
    refresh(db, "us/east", "US", rows)
    job = qualify.candidates(db, 1, now)[0]
    qualify.record(
        db,
        job,
        {
            "team": BASE,
            "status": "team",
            "roles": 3,
            "qualified": True,
            "categories": {},
            "eligible_links": 1,
        },
        1,
    )
    refresh(db, "europe/berlin", "DE", rows)
    assert not qualify.candidates(db, 1, now)
    choice = qualify.candidates(db, 1, now + 8 * 86400)[0]
    assert choice["country"] == "US"
    db.execute("delete from observations where country='US'")
    other = qualify.candidates(db, 1, now + 8 * 86400)[0]
    assert other["previous_points"] == other["link_points"] == 0
    db.close()


def test_market_history_is_bounded_and_needs_enough_checks(tmp_path):
    db = qualify.connect(tmp_path)
    now = int(time.time()) + 1
    for country in ("US", "DE", "FR"):
        rows = [
            (
                f"brand{country}{i}.test".lower(),
                f"Brand{country}{i}",
                "it",
                BASE,
                f"brand{country}{i}.test".lower(),
            )
            for i in range(9)
        ]
        refresh(db, "test/" + country.lower(), country, rows)
    for country, n in (("US", 8), ("DE", 8), ("FR", 7)):
        for job in [
            j for j in qualify.candidates(db, 30, now) if j["country"] == country
        ][:n]:
            hit = country == "US"
            qualify.record(
                db,
                job,
                {
                    "team": BASE if hit else None,
                    "status": "team" if hit else "no_roster",
                    "roles": 1 if hit else 0,
                    "qualified": True,
                    "categories": {},
                    "eligible_links": int(hit),
                },
                1,
            )
    jobs = {j["country"]: j for j in qualify.candidates(db, 30, now)}
    assert (
        0
        <= jobs["DE"]["history_points"]
        < jobs["FR"]["history_points"]
        < jobs["US"]["history_points"]
        <= 20
    )
    assert jobs["FR"]["history_points"] == 50 * 8 // (23 + 8)
    db.close()


def test_explicit_team_link_preferred_over_embedded_state(monkeypatch):
    state = {
        "props": {
            "pageProps": {
                "company": {"name": "Example"},
                "teamMembers": [
                    {"name": "Mira Levin", "jobTitle": "Software Engineer"}
                ],
            }
        }
    }
    home = (
        HOME
        + '<h2>Our team</h2><script id="__NEXT_DATA__" type="application/json">'
        + json.dumps(state)
        + "</script>"
    )
    result, paths = run_site(
        monkeypatch,
        {
            "/robots.txt": ROBOTS,
            "/": home + '<a href="/team">Our team</a>',
            "/team": TEAM,
        },
    )
    assert paths == ["/robots.txt", "/", "/team"]
    assert result["team"] == BASE + "team" and result["embedded_roles"] == 0
    result, paths = run_site(monkeypatch, {"/robots.txt": ROBOTS, "/": home})
    assert result["embedded_roles"] == 1 and result["eligible_links"] == 0


def test_team_review_order_and_unknown_link_counts(tmp_path, capsys):
    db = qualify.connect(tmp_path)
    rows = [(f"org{i}.test", f"Org{i}", "it", BASE, f"org{i}.test") for i in range(3)]
    refresh(db, "us/test", "US", rows)
    for item, count, score in zip(
        qualify.candidates(db, 3, int(time.time())), (0, None, 2), (96, 75, 40)
    ):
        details = {
            "status": "team",
            "qualified": True,
            "categories": {},
            "roles": 3,
            "team": BASE,
            "score": score,
        }
        if count is not None:
            details["eligible_links"] = count
        qualify.record(db, item, details, 1)
    stats = qualify.summary(db)
    assert stats["eligible_links"] == 2 and stats["teams_with_links"] == 1
    assert stats["teams_without_links"] == stats["teams_unknown_links"] == 1
    db.close()
    with patch("sys.argv", ["qualify", "--root", str(tmp_path), "teams"]):
        qualify.main()
    assert [
        json.loads(line)["details"].get("eligible_links")
        for line in capsys.readouterr().out.splitlines()
    ] == [2, None, 0]
