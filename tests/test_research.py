import asyncio
import gzip
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from duckdb import connect as Snapshot
from lxml import etree

from excerpt import cli, companies, qualify, render, research, sources

ENTRY = """<entry><notice-code>2452</notice-code><title>EXAMPLE PLC</title>
    <published>2026-03-02T10:00:00Z</published><link href="https://www.thegazette.co.uk/notice/123"/>
    <content>Omitted details</content><author><name>Omitted author</name></author></entry>"""


def feed(*entries):
    return '<feed xmlns="http://www.w3.org/2005/Atom">' + "".join(entries) + "</feed>"


def test_local_only(monkeypatch, tmp_path, capsys):
    path = tmp_path / "directory.duckdb"
    with Snapshot(path) as db:
        companies.init(db)
        db.execute(
            "INSERT INTO imports VALUES('us/wa',1,1,?)", (companies.ATTRIBUTION,)
        )
        db.execute(
            "INSERT INTO observations VALUES('us/wa','US','example.test','Exämple & Co','it','https://example.test/')"
        )
    old = path.read_bytes()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sources, "resolve", lambda _: pytest.fail("Unexpected network"))
    monkeypatch.setattr(cli, "Store", lambda _: pytest.fail("Opened CRM"))
    monkeypatch.setattr(
        "sys.argv",
        [
            "excerpt",
            "research",
            "Exämple & Co",
            "--domain",
            "www.example.test",
            "--directory",
            str(path),
        ],
    )
    assert cli.main() == 0
    out = json.loads(capsys.readouterr().out)
    assert path.read_bytes() == old
    assert out["directories"][0]["source"] == "osm"
    assert (
        out["directories"][0]["candidates"][0]["attribution"] == companies.ATTRIBUTION
    )
    assert research.directory(path, "Exämple", "other.test")["candidates"] == []
    queries = out["manual_search"]
    assert parse_qs(urlsplit(queries["stretto"]).query) == {
        "q": ['site:cases.stretto.com/public/ "Exämple & Co"']
    }
    assert "leadership" in queries and "courtlistener" in queries


@pytest.mark.parametrize(
    "args",
    [
        ['"other"'],
        ["name site:other.test"],
        ["name\nextra"],
        ["Example", "--domain", "127.0.0.1"],
        ["Example", "--domain", "example.test/path"],
        ["Example", "--domain", "cases.stretto.com", "--website"],
        ["Example", "--website"],
        ["Example", "--crawlee"],
        ["Example", "--playwright", "x"],
    ],
)
def test_rejects_unsafe_or_incomplete(monkeypatch, args):
    monkeypatch.setattr("sys.argv", ["excerpt", "research", *args])
    monkeypatch.setattr(sources, "resolve", lambda _: pytest.fail("Unexpected network"))
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_only_corporate_references():
    body = feed(
        ENTRY,
        ENTRY,
        ENTRY.replace("2452", "2501"),
        ENTRY.replace("EXAMPLE", "OTHER EXAMPLE"),
        ENTRY.replace("www.thegazette.co.uk", "example.test"),
        ENTRY.replace("123", "124").replace("2026", "invalid"),
    )
    assert research.notices(body, "Example PLC") == {
        "reviewed": 6,
        "references": [
            {
                "code": "2452",
                "url": "https://www.thegazette.co.uk/notice/123",
                "published": "2026-03-02",
            }
        ],
    }
    assert research.notices(feed(*([ENTRY] * 11)), "Example") == {
        "reviewed": 10,
        "references": [],
    }


@pytest.mark.parametrize(
    "body", ["<html/>", "<!DOCTYPE feed>" + feed(ENTRY), "<feed>", "x" * 2_000_001]
)
def test_bad_feed(body):
    with pytest.raises((ValueError, etree.XMLSyntaxError)):
        research.notices(body, "Example")


@pytest.mark.parametrize(
    "robots,reply,status,requests",
    [
        ("Disallow: /all-notices/", feed(ENTRY), "robots", 1),
        ("Crawl-delay: 31", feed(ENTRY), "robots", 1),
        ("Allow: /", "captcha", "challenge", 2),
        ("Allow: /", sources.Redirect(302, "https://other.test/"), "HTTP 302", 2),
        ("Allow: /", feed(ENTRY), "ok", 2),
    ],
)
def test_policy_and_pinning(monkeypatch, robots, reply, status, requests):
    paths = []

    def get(host, path, ip):
        assert host == "www.thegazette.co.uk" and ip == "pin"
        paths.append(path)
        if path == "/robots.txt":
            return "User-agent: *\n" + robots
        assert parse_qs(urlsplit(path).query) == {
            "categorycode": ["24"],
            "text": ['"Example PLC"'],
            "results-page-size": ["10"],
        }
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(sources, "get", get)
    monkeypatch.setattr(sources, "resolve", lambda host: "pin")
    monkeypatch.setattr(sources.time, "sleep", lambda x: None)
    result = research.measure(lambda: research.gazette("Example PLC"))
    assert result["status"] == status
    assert len(paths) == requests
    assert "Omitted" not in str(result)


def test_index_subset(tmp_path):
    path = tmp_path / "index.cdxj"
    base = {
        "url": "https://example.test/about/team",
        "timestamp": "20251203000100",
        "mime": "text/html",
        "status": "200",
    }
    records = [
        json.dumps(base),
        "test,example)/about/team 20260102120000 " + json.dumps(base),
        json.dumps(base | {"status": "301", "url": "https://example.test/team"}),
        json.dumps(base | {"timestamp": "bad"}),
        "invalid",
        "[]",
    ]
    records.extend(
        json.dumps(base | {"url": u})
        for u in [
            "https://www.example.test/de/ueber-uns",
            "https://other.test/team",
            "https://example.test/team/member",
            "https://example.test/private/team",
            "https://example.test/team?user=1",
            "http://example.test/team",
            "https://example.test/../team",
        ]
    )
    path.write_text("\n".join(records))
    assert research.common_crawl(path, "example.test") == {
        "scanned": len(records),
        "truncated": False,
        "invalid": 3,
        "historical_pages": [
            {"url": base["url"], "timestamp": "20260102120000"},
            {
                "url": "https://www.example.test/de/ueber-uns",
                "timestamp": base["timestamp"],
            },
        ],
    }
    path.write_bytes(b"x" * 65537)
    with pytest.raises(ValueError):
        research.common_crawl(path, "example.test")


def test_compressed_index(tmp_path, monkeypatch):
    path = tmp_path / "index.cdxj.gz"
    path.write_bytes(gzip.compress(b"{}\n" * 100))
    assert research.common_crawl(path, "example.test")["scanned"] == 100
    monkeypatch.setattr(research, "MAX_INDEX_BYTES", 150)
    with pytest.raises(ValueError, match="uncompressed"):
        research.common_crawl(path, "example.test")
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError, match="compressed index"):
        research.common_crawl(path, "example.test")


def test_catalog(monkeypatch):
    monkeypatch.setattr(sources, "resolve", lambda host: "pin")
    monkeypatch.setattr(sources.time, "sleep", lambda x: None)

    def get(host, path, ip):
        assert host == "index.commoncrawl.org"
        if path == "/robots.txt":
            return "User-agent: *\nAllow: /"
        assert path == "/collinfo.json"
        return json.dumps(
            [{"id": "CC-MAIN-2025-31"}, {"id": "other"}, {"id": "CC-MAIN-2026-01"}]
        )

    monkeypatch.setattr(sources, "get", get)
    assert research.collections()["releases"] == ["CC-MAIN-2026-01", "CC-MAIN-2025-31"]


@pytest.mark.parametrize("failure", [True, False])
def test_playwright_is_comparison_only(tmp_path, monkeypatch, failure):
    def read(site, url):
        if url.endswith("/"):
            return '<title>Example</title><a href="/team">Team</a>', url
        return '<h1>Team</h1><script>document.title="team"</script>', url

    def replay(page, url, runtime):
        assert runtime == tmp_path and url == "https://example.test/team"
        if failure:
            raise RuntimeError("offline")
        return "<article><h3>Mira Levin</h3><p>Software Engineer</p></article>"

    monkeypatch.setattr(qualify.Navigator, "read", read)
    monkeypatch.setattr(qualify, "discover", lambda *_: None)
    monkeypatch.setattr(render, "replay", replay)
    result = qualify.check(
        {"domain": "example.test", "hostname": "example.test", "name": "Example"},
        runtime=tmp_path,
    )
    assert result["roles"] == 0 and result["status"] == "no_roster"
    assert "Mira" not in str(result)
    assert result["replay"]["status"] == ("unavailable" if failure else "compared")


def test_optional_queue(tmp_path, monkeypatch):
    pytest.importorskip("crawlee")
    monkeypatch.chdir(tmp_path)

    def stop():
        raise sources.Denied("robots")

    results = asyncio.run(
        research.scheduled(
            {
                "https://example.test/": ("website", stop),
                research.INDEX: ("crawl_indexes", lambda: {"status": "ok"}),
            }
        )
    )
    assert results == {
        "website": {"status": "robots", "requests": 0},
        "crawl_indexes": {"status": "ok", "requests": 0},
    }
    assert not list(tmp_path.iterdir())


def test_pdf_domains_only(tmp_path, monkeypatch):
    from excerpt import pdf_sources

    path = tmp_path / "catalog.pdf"
    path.write_bytes(b"%PDF-1.7")
    responses = iter(
        [
            "https://company.test/thing?x=secret https://private@other.test/ https://127.0.0.1/x",
            "https://www.company.test/more https://docs.test/",
        ]
    )
    monkeypatch.setattr(pdf_sources, "extract", lambda *_: next(responses))
    assert pdf_sources.domains(path) == ["company.test", "docs.test"]
    path.write_bytes(b"invalid")
    with pytest.raises(ValueError):
        pdf_sources.domains(path)
