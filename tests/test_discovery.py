import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError

import pytest
from sqlalchemy import func, select

from excerpt import discovery as d
from excerpt.contracts import Settings
from excerpt.pipeline import Pipeline, suppress
from excerpt.schema import Contact, Evidence, Need, Person, Store
from excerpt.worker import Worker

ROOT = Path(__file__).parents[1]
CATALOG = b"""
landscape:
- subcategories:
  - name: Cloud
    items:
      - homepage_url: https://www.example.com/product
        crunchbase: https://unrelated.example.net
  - name: Nonprofit
    items:
      - homepage_url: https://another.example.com/
"""


def result(*rows):
    return json.dumps(
        {
            "results": {
                "bindings": [{k: {"value": v} for k, v in row.items()} for row in rows]
            }
        }
    ).encode()


@pytest.fixture
def discovery(tmp_path, monkeypatch):
    config = Settings.read(ROOT / "examples/discovery.toml")
    source = config.sources[0]
    source.path = str(tmp_path)
    seed = result(
        {
            "company": "org/Q100",
            "industry": "wd/Q880371",
            "site": "https://example.com/",
        }
    )
    item = {
        "company": "org/Q100",
        "person": "person/Q101",
        "personLabel": "Test Example",
        "companyLabel": "Example Group",
        "country": "US",
        "statement": "source:1",
        "ref": "true",
    }
    responses = iter([CATALOG, seed, result(item, item, dict(item, country="GB"))])
    monkeypatch.setattr(d, "acquire", lambda *_: next(responses))
    monkeypatch.setattr(d.time, "sleep", lambda _: None)
    profiles, summary = d.prepare(source)
    assert (
        not profiles and summary["candidate_roles"] == 1 and summary["source_rows"] == 3
    )
    return config


def review(source, **updates):
    row = {
        "company": "wd:Q100",
        "person": "wd:Q101",
        "name": "Test Example",
        "company_name": "Example Group",
        "decision": "confirm",
        "country": "US",
        "url": "https://ir.example.com/team",
        "checked": datetime.now(UTC).isoformat(),
    }
    row.update(updates)
    Path(source.path, "reviews.jsonl").write_bytes(d.encoded(row))
    return row


def test_domain_boundary_and_sources():
    assert d.sites(CATALOG) == {"example.com"}
    assert not d.match_companies(
        [
            {
                "site": "https://example.com.fakesite.org",
                "industry": "wd/Q880371",
                "company": "wd/Q123",
            }
        ],
        {"example.com"},
        [],
    )
    assert not d.match_companies(
        [
            {
                "site": "https://example.com",
                "industry": "wd/Q880371",
                "company": "wd/Q123>",
            }
        ],
        {"example.com"},
        [],
    )


@pytest.mark.parametrize(
    ("change", "outcome"),
    [
        ({"decision": "reject"}, "conflict"),
        ({"name": "Wrong Person"}, "changed"),
        ({"country": "FR"}, "changed"),
        ({"url": "https://example.com.fake.org"}, "domain_mismatch"),
        ({"url": "https://attacker.example@example.com"}, "domain_mismatch"),
        ({"checked": (datetime.now(UTC) - timedelta(days=31)).isoformat()}, "expired"),
        ({"checked": (datetime.now(UTC) + timedelta(days=1)).isoformat()}, "expired"),
    ],
)
def test_hold_unconfirmed(discovery, change, outcome):
    source = discovery.sources[0]
    review(source, **change)
    rows, stats = d.prepare(source, offline=True)
    assert not rows and stats["decisions"] == {outcome: 1}


def test_review_replay_deletion(discovery, tmp_path):
    source = discovery.sources[0]
    review(source)
    store = Store("sqlite:///" + str(tmp_path / "test.sqlite"))
    now = int(datetime.now(UTC).timestamp())
    worker = Worker(store, discovery, lambda: now)
    assert worker.run_one()["accepted"] == 1
    worker.clock = lambda: now + d.DAY
    assert worker.run_one()["accepted"] == 1
    with store.transaction() as db:
        assert [
            db.scalar(select(func.count()).select_from(x))
            for x in (Person, Contact, Need, Evidence)
        ] == [1, 0, 1, 2]
        assert Pipeline(discovery).describe(db, "wd:Q101", now)["contacts"] == {}
        review(source, decision="reject")
        assert Pipeline(discovery).describe(db, "wd:Q101", now) is None
        suppress(db, "wd:Q101", now)
    review(source)
    worker.clock = lambda: now + 2 * d.DAY
    assert worker.run_one()["accepted"] == 0
    with store.transaction() as db:
        assert db.get(Person, "wd:Q101") is None


def test_empty_and_truncated_fail():
    for raw in [result(), result({"company": "Q1"})]:
        with pytest.raises(ValueError):
            d.unpack(raw, 1)


def test_retry_after(tmp_path, monkeypatch):
    class RateLimited:
        def open(self, *a, **kw):
            raise HTTPError(d.WDQS, 429, "wait", {"Retry-After": "1200"}, None)

    monkeypatch.setattr(d, "build_opener", lambda _: RateLimited())
    with pytest.raises(HTTPError):
        d.acquire(tmp_path, d.WDQS)
    assert float((tmp_path / "retry-at").read_text()) >= d.time.time() + 1190
    with pytest.raises(TimeoutError):
        d.acquire(tmp_path, d.WDQS)


def test_no_network_when_offline(tmp_path):
    with pytest.raises(ValueError):
        d.snapshot(tmp_path, [], offline=True)


def test_review_file_duplicate(discovery):
    source = discovery.sources[0]
    r = review(source)
    with Path(source.path, "reviews.jsonl").open("ab") as f:
        f.write(d.encoded(r))
    with pytest.raises(ValueError, match="Duplicate"):
        d.prepare(source, offline=True)


def test_review_action(discovery):
    source = discovery.sources[0]
    pair = ["wd:Q100", "wd:Q101"]
    d.review_role(source, pair, "confirm", "GB", "https://example.com/executives", True)
    profiles, summary = d.prepare(source, offline=True)
    assert summary["confirmed_people"] == 1
    assert profiles[0]["title"] == "Co-Chief Executive Officer"
    with pytest.raises(ValueError, match="domain_mismatch"):
        d.review_role(source, pair, "confirm", "GB", "https://publisher.invalid/team")
    assert d.prepare(source, offline=True)[0] == profiles
    d.review_role(source, pair, "reject", None, "https://example.com/change")
    assert not d.prepare(source, offline=True)[0]


def test_unselected_market(discovery):
    source = discovery.sources[0]
    source.organization["markets"] = ["US"]
    with pytest.raises(ValueError, match="changed"):
        d.review_role(
            source,
            ["wd:Q100", "wd:Q101"],
            "confirm",
            "GB",
            "https://example.com/executives",
        )


def configure_roster(cfg, monkeypatch, page):
    source = cfg.sources[0]
    source.organization["markets"] = ["US"]
    source.organization["leadership"] = {"example.com": "https://www.example.com/team"}
    monkeypatch.setattr("excerpt.sources.fetch", lambda url: page)
    return source


def test_automatic_role_roundtrip(discovery, tmp_path, monkeypatch):
    source = configure_roster(
        discovery,
        monkeypatch,
        """
        <main><h2>Leadership</h2>
        <article><h3>Test Example</h3><p>Founder and CEO</p></article>
        <article><h3>Another Person</h3><p>Head of Sales</p></article>
        <article><h3>Another Person</h3><p>Head of Sales</p></article></main>""",
    )
    stats = d.prepare(source)[1]
    assert stats["leadership"]["checks"] == {"corroborated": 1}
    assert stats["leadership"]["team_roles"] == 2
    assert not (tmp_path / "reviews.jsonl").exists()
    rows = [
        json.loads(line) for line in (tmp_path / "team.jsonl").read_text().splitlines()
    ]
    assert [r["status"] for r in rows] == ["employer_only", "corroborated"]
    assert "person" not in rows[0]
    assert rows[1]["person"] == "wd:Q101"
    monkeypatch.setattr("excerpt.sources.fetch", lambda *_: pytest.fail("cache miss"))
    store = Store("sqlite:///" + str(tmp_path / "auto.sqlite"))
    now = int(datetime.now(UTC).timestamp())
    worker = Worker(store, discovery, lambda: now)
    assert worker.run_one()["accepted"] == 1
    worker.clock = lambda: now + d.DAY
    assert worker.run_one()["accepted"] == 1
    with store.transaction() as db:
        assert db.scalar(select(func.count()).select_from(Person)) == 1
        assert (
            Pipeline(discovery).describe(db, "wd:Q101", now)["role_source"]
            == "https://www.example.com/team"
        )
        review(source, decision="reject")
        assert Pipeline(discovery).describe(db, "wd:Q101", now) is None
    assert not d.prepare(source, offline=True)[0]


@pytest.mark.parametrize(
    ("html", "check"),
    [
        (
            "<div><b>Test Example</b><p>Founder and CTO</p></div><div><b>Someone Else</b><p>CEO</p></div>",
            "conflict",
        ),
        ("<div><b>Test Example</b><p>Former CEO</p></div>", "unresolved"),
        ("<div><b>Test Example</b><p>CEO Americas</p></div>", "unresolved"),
        (
            "<div><b>Test Example</b><p>Co-CEO</p></div><div><b>Someone Else</b><p>Co-CEO</p></div>",
            "ambiguous",
        ),
        (
            "<div><b>Test Example</b><p>CEO</p></div><div><b>Test Example</b><p>Chief Financial Officer</p></div>",
            "ambiguous",
        ),
        (
            "<div><b>Test Example</b><p>Chief Executive Officer of Another Company</p></div>",
            "unresolved",
        ),
        (
            "<section><article>Test Example</article><article>CEO</article></section>",
            "unresolved",
        ),
        (
            "<div><div class='card'>Test Example</div><div class='card'>CEO</div></div>",
            "unresolved",
        ),
        (
            "<main><h2>Past leadership</h2><div><b>Test Example</b><p>CEO</p></div></main>",
            "unresolved",
        ),
        ("<div hidden><b>Test Example</b><p>CEO</p></div>", "unresolved"),
        (
            "<section><h3>Test Example</h3><p>CEO of Example Group since 2999.</p></section>",
            "unresolved",
        ),
    ],
)
def test_wrong_or_ambiguous_roles(discovery, monkeypatch, html, check):
    source = configure_roster(discovery, monkeypatch, html)
    profiles, counts = d.prepare(source)
    assert not profiles
    assert counts["leadership"]["checks"] == {check: 1}


def test_market_and_expiry(discovery, monkeypatch, tmp_path):
    source = configure_roster(
        discovery,
        monkeypatch,
        "<div><h3>Test Example</h3><p>CEO of Example Group since 2023.</p></div>",
    )
    source.organization["markets"] = ["US", "GB"]
    assert d.prepare(source)[1]["leadership"]["checks"] == {"ambiguous": 1}
    source.organization["markets"] = ["US"]
    assert len(d.active_reviews(source)) == 1
    path = tmp_path / "leadership.json"
    cache = json.loads(path.read_bytes())
    cache["example.com"]["checked"] = (
        datetime.now(UTC) - timedelta(days=8)
    ).isoformat()
    path.write_bytes(d.encoded(cache))
    assert not d.active_reviews(source)
    assert not d.prepare(source, offline=True)[0]


def test_jsonld_requires_employer_and_current_role(discovery, monkeypatch):
    person = {
        "@type": "Person",
        "name": "Test Example",
        "jobTitle": "Co-CEO",
        "worksFor": {"@type": "Organization", "name": "Example Group"},
    }
    data = {
        "@graph": [
            person,
            dict(person, name="Former Person", endDate="2019"),
            dict(
                person,
                name="Someone Else",
                worksFor={"@type": "Organization", "name": "Other"},
            ),
        ]
    }
    page = (
        '<html><script type="application/ld+json">'
        + json.dumps(data)
        + "</script></html>"
    )
    source = configure_roster(discovery, monkeypatch, page)
    profiles, counts = d.prepare(source)
    assert counts["leadership"]["team_roles"] == 1
    assert profiles[0]["title"] == "Co-Chief Executive Officer"


def test_no_network_for_missing_or_changed_pages(discovery, monkeypatch):
    source = configure_roster(
        discovery, monkeypatch, "<div><h3>Test Example</h3><p>CEO</p></div>"
    )
    assert not d.prepare(source, offline=True)[0]
    assert d.prepare(source)[0]
    source.organization["leadership"]["example.com"] = "https://example.com/leadership"
    assert not d.active_reviews(source)
    source.organization["leadership"]["example.com"] = (
        "https://example.com.evil.org/team"
    )
    with pytest.raises(ValueError, match="Invalid employer"):
        d.prepare(source)


def test_landing_page_and_second_robots_check(monkeypatch):
    from excerpt import sources
    from excerpt.leadership import collect

    monkeypatch.setattr(
        sources.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, 0, ("8.8.8.8", 443))]
    )
    monkeypatch.setattr(sources.time, "sleep", lambda _: None)
    paths = []

    def request(host, path, ip):
        paths.append(path)
        if path == "/robots.txt":
            return "User-agent: *\nDisallow: /team"
        return '<a href="//another.com/team">Team</a><a href="/company">Company</a><a href="/team">Our Team</a>'

    monkeypatch.setattr(sources, "get", request)
    row = collect(("example.com", "https://www.example.com/", "Example Group"))
    assert row["status"] == "robots"
    assert paths == ["/robots.txt", "/"]
    assert row["url"] == "https://www.example.com/team"


def test_conflicting_current_ceo_holds_prior_review(discovery, monkeypatch):
    source = configure_roster(
        discovery, monkeypatch, "<div><h3>Alex Rivers</h3><p>CEO</p></div>"
    )
    review(source)
    assert d.prepare(source)[1]["decisions"] == {"conflict": 1}
    assert not d.active_reviews(source)


def test_homepage_chooses_single_team_link(monkeypatch):
    from excerpt.leadership import collect

    def fetch(home, follow):
        assert (
            follow(
                '<a href="/about">About</a><a href="/team?ref=1">Team</a><a href="/company/leadership">Leadership</a>'
            )
            == home + "company/leadership"
        )
        return "<article><h3>Alex Rivers</h3><p>CEO</p></article>"

    monkeypatch.setattr("excerpt.sources.fetch", fetch)
    row = collect(("example.com", "https://www.example.com/", "Example Group"))
    assert row["url"] == "https://www.example.com/company/leadership"
    assert row["roles"] == [{"name": "Alex Rivers", "title": "CEO", "method": "card"}]
