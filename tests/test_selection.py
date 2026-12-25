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
        return responses[path]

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
