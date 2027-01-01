from unittest.mock import patch

import pytest

from excerpt.biographies import inline_pairs, roster_labels
from excerpt.qualify import check

TEXT = "<p>Leads a distributed group building software for a distributed cloud platform.</p>"
SUMMARY = "<summary><span>Jane Fields</span><span>Software Engineer</span></summary>"
DETAILS = f"<details>{SUMMARY}{TEXT}</details>"
PAIR = "<h3>Jane Fields</h3><p>Software Engineer</p>"
CONTROL = f'<article>{PAIR}<button aria-controls="bio">Read bio</button></article>'
PANEL = f'<dialog id="bio" hidden>{PAIR}{TEXT}</dialog>'


def test_extracts_bounded_disclosures_and_dialogs():
    for page, method in ((DETAILS, "disclosure"), (CONTROL + PANEL, "dialog")):
        assert list(inline_pairs(page)) == [
            {"name": "Jane Fields", "title": "Software Engineer", "method": method}
        ]
        rows, count = roster_labels(page, "Example")
        assert count == len(rows) == 1
        assert "distributed" not in str(rows)


@pytest.mark.parametrize(
    "page",
    [
        DETAILS.replace(TEXT, ""),
        "<h2>Alumni</h2>" + DETAILS,
        DETAILS * 2,
        CONTROL + PANEL * 2,
        CONTROL + PANEL.replace("Jane Fields", "Anne Fields"),
        CONTROL + PANEL.replace("Engineer", "Manager"),
        CONTROL.replace('bio"', 'other"') + PANEL,
        CONTROL + PANEL.replace(TEXT, "<p>Former employee</p>" + TEXT),
        "<template>" + DETAILS + "</template>",
        "<div hidden>" + DETAILS + "</div>",
    ],
)
def test_inline_rejects_ambiguity(page):
    assert not list(inline_pairs(page))


def test_inline_is_single_page_evidence():
    with patch("excerpt.qualify.PublicSite") as site:
        site.return_value.read.return_value = (
            "<title>Example</title><h2>Team</h2>" + DETAILS
        )
        result = check(
            {"name": "Example", "domain": "example.test", "hostname": "example.test"}
        )
        assert result["inline_bios"] == result["roles"] == 1
        assert result["eligible_links"] == 0 and site.return_value.read.call_count == 1
        assert "Jane" not in str(result)


def test_same_link_twice_and_action_names():
    from collections import Counter

    from excerpt.staff import linked_roles

    for links in (
        '<a href="/team/jane"><img alt=""></a><a href="/team/jane">View bio</a>',
        '<a href="/team/jane">Read full bio of Jane Fields</a>',
        '<a href="/team/jane" aria-label="View biography for Jane Fields"></a>',
    ):
        page = "<article>" + PAIR + links + "</article>"
        stats = Counter()
        roles = list(
            linked_roles(
                page,
                {"name": "Example", "domain": "example.test"},
                "https://example.test/team",
                diagnostics=stats,
            )
        )
        assert len(roles) == 1 and stats == {"eligible": 1}


def test_reasons_per_label_are_private_and_exclusive():
    from excerpt.staff import linked_roles

    org = {"name": "Example", "domain": "example.test"}
    for links, reason in [
        (
            '<a href="/other">Jane Fields</a><a href="/second">Jane Fields</a>',
            "multiple_destinations",
        ),
        (
            '<a href="https://different.test/jane">Jane Fields</a>',
            "invalid_destination",
        ),
        (
            '<a href="/other">Anna Wells</a><a href="/other">Jane Fields</a>',
            "shared_destination",
        ),
        ('<a href="#bio">Read bio</a>', "invalid_destination"),
        ("<button>Read bio</button>", "no_attributed_link"),
    ]:
        stats = {}
        assert not list(
            linked_roles(
                "<article>" + PAIR + links + "</article>",
                org,
                "https://example.test/team",
                diagnostics=stats,
            )
        )
        assert stats == {reason: 1}


@pytest.mark.parametrize(
    "control",
    [
        '<button aria-controls="bio">Read bio</button>',
        '<button popovertarget="bio">View biography</button>',
        '<a href="#bio" data-bs-target="#bio">Read bio</a>',
    ],
)
def test_panel_inside_its_own_card(control):
    page = f"<article>{PAIR}<div>{control}</div>{PANEL}</article>"
    rows, count = roster_labels(page, "Example")
    assert count == len(rows) == 1
    assert rows[0]["title"] == "Software Engineer"
    assert "distributed" not in str(rows)


@pytest.mark.parametrize(
    "page",
    [
        "<h2>Alumni</h2>" + CONTROL + PANEL,
        "<h2>Former employees</h2><h3>Engineering</h3>" + DETAILS,
        DETAILS.replace("</summary>", "<span>Anna Wells</span></summary>"),
        DETAILS.replace(TEXT, "<div hidden>" + TEXT + "</div>"),
        DETAILS.replace("<summary>", "<summary hidden>"),
        DETAILS.replace("<details>", '<details data-status="former">'),
        CONTROL + PANEL.replace("<h3>", "<h3 hidden>"),
        CONTROL + PANEL.replace("<dialog", '<dialog data-status="former"'),
        CONTROL.replace("aria-controls", "data-target") + PANEL,
        CONTROL.replace("aria-controls", 'popovertarget="other" aria-controls') + PANEL,
        CONTROL.replace("aria-controls", 'aria-controls="bio" data-target="#other" x')
        + PANEL,
    ],
)
def test_ambiguous_or_inactive_inline_content(page):
    assert not list(inline_pairs(page))


def test_current_team_heading_ends_alumni_section():
    page = "<h2>Alumni</h2>" + CONTROL + PANEL + "<h2>Our team</h2>" + DETAILS
    assert [r["method"] for r in inline_pairs(page)] == ["disclosure"]


def test_no_staff_records_from_inline_evidence_alone():
    from types import SimpleNamespace

    from excerpt.staff import Staff

    source = SimpleNamespace(
        path="https://example.test/team",
        organization={"name": "Example", "domain": "example.test"},
    )
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.return_value = DETAILS
        staff = Staff(source)
    assert not staff.records and not staff.pending
    assert staff.outcomes["inline_bios"] == 1 and not staff.outcomes["checked"]
    assert site.return_value.read.call_count == 1


def _links(actions):
    from excerpt.staff import linked_roles

    page = (
        '<article><h3 id="person">Jane Fields</h3><p>Software Engineer</p>'
        + actions
        + "</article>"
    )
    return [
        url
        for _, url in linked_roles(
            page,
            {"name": "Example", "domain": "example.test"},
            "https://example.test/team",
        )
    ]


@pytest.mark.parametrize(
    "actions",
    [
        '<a href="/jane">View full biography</a>',
        '<a href="/jane">Read full profile</a>',
        '<a href="/jane">View bio</a><a href="mailto:office@example.test">Email</a>',
        '<a href="tel:+15551234567">Phone</a><a href="/jane">Biography</a>',
        '<a href="/jane"><img alt="Jane Fields"></a><a href="https://example.test/jane">View bio</a>',
        '<a href="/jane" aria-labelledby="action person"><span id="action">View bio</span></a>',
        '<a href="/jane" aria-labelledby="person action"><span id="action">Read bio</span></a>',
        '<a href="/jane"><span>Read the full biography of</span> Jane Fields</a>',
        '<a href="/jane">Read Jane Fields’ biography</a>',
        '<a href="/jane" aria-label="View Jane Fields\'s profile"></a>',
        '<a href="/jane" aria-label="Read bio for Jane Fields"><img alt="Portrait of Jane Fields"></a>',
    ],
)
def test_profile_destination_recovery(actions):
    assert _links(actions) == ["https://example.test/jane"]


@pytest.mark.parametrize(
    "actions",
    [
        '<a href="/jane" aria-labelledby="person missing">View bio</a>',
        '<a href="/jane" aria-labelledby="person person">View bio</a>',
        '<a href="/jane" aria-labelledby="person other">View bio</a><span id="other">Alice West</span>',
        '<a href="/jane">Read Alice West’s biography</a>',
        '<a href="/jane">View bio</a><a href="/jane" aria-label="View bio for Alice West"></a>',
        '<a href="/jane">View bio</a><a href="/jane"><img alt="Portrait of Alice West"></a>',
        '<a href="/jane">View bio</a><a href="/mary">Biography</a>',
        '<a href="/jane">View bio</a><a href="https://elsewhere.test/jane">View bio</a>',
        '<a href="/jane">View bio</a><a href="/jane?x">View bio</a>',
        '<a href="mailto:person@example.test">View bio</a>',
        '<a href="/jane#bio">View bio</a>',
        '<a href="/jane" hidden>View bio</a>',
        '<a href="/jane" inert>View bio</a>',
        '<nav><a href="/jane">Jane Fields</a></nav>',
    ],
)
def test_no_recovery_for_conflicting_or_unsafe_actions(actions):
    assert not _links(actions)


def test_comparison_counts_recoveries_without_exposing_labels():
    from excerpt.compare import compare_pages

    result = compare_pages(
        DETAILS,
        DETAILS
        + "<article>"
        + PAIR
        + '<a href="/jane">View full biography</a></article>',
        "https://example.test/team",
        "Example",
        "replay",
    )
    assert result["static"]["link_reasons"] == {"no_attributed_link": 1}
    assert result["replay"]["link_reasons"] == {"eligible": 1}
    assert result["replay_only_links"] == result["replay"]["inline_bios"] == 1
    assert not any(s in str(result) for s in ("Jane", "/jane", "distributed"))


def test_recovered_link_requires_a_separate_agreeing_page():
    from types import SimpleNamespace

    from excerpt.staff import Staff

    source = SimpleNamespace(
        path="https://example.test/team",
        organization={
            "name": "Example",
            "domain": "example.test",
            "id": "example",
            "country": "US",
        },
    )
    page = (
        "<article>"
        + PAIR
        + '<a href="/jane">View full biography</a><a href="mailto:office@example.test">Email</a></article>'
    )
    with patch("excerpt.staff.PublicSite") as site:
        for title, expected in [("Sales Manager", 0), ("Software Engineer", 1)]:
            site.return_value.read.side_effect = [
                page,
                f"<h1>Jane Fields</h1><p>{title}</p>",
            ]
            staff = Staff(source)
            assert staff.outcomes["checked"] == 1 and len(staff.records) == expected
            assert staff.link_reasons == {"eligible": 1}


@pytest.mark.parametrize("hostname", ["example.test", "www.example.test"])
def test_compare_and_replay_use_same_employer_domain_but_exact_host(hostname):
    from excerpt.compare import compare_pages
    from excerpt.render import review_reason

    url = f"https://{hostname}/team"
    page = (
        f'<script>void(0)</script><article>{PAIR}<a href="/jane">View bio</a></article>'
    )
    other = "www.example.test" if hostname == "example.test" else "example.test"
    foreign = page.replace("/jane", f"https://{other}/jane")
    report = compare_pages(page, foreign, url, "Example", "replay")
    assert report["static"]["eligible_links"] == 1
    assert report["replay"]["eligible_links"] == 0
    assert review_reason(page, url, "Example") == "already_linked"
    assert review_reason(foreign, url, "Example") == "candidate"


def test_local_disclosure_action_needs_an_unambiguous_owner():
    details = f"<details><summary>Read bio</summary>{TEXT}</details>"
    assert len(list(inline_pairs(f"<article>{PAIR}{details}</article>"))) == 1
    for page in (
        f"{PAIR}{details}",
        f"<article>{PAIR}{PAIR}{details}</article>",
        f"<article>{PAIR}{details.replace('Read bio', 'Read more')}</article>",
        f"<article>{PAIR}{details.replace(TEXT, '<h3>Anna Wells</h3>' + TEXT)}</article>",
    ):
        assert not list(inline_pairs(page))


def test_historical_section_cannot_supply_link_for_current_name():
    from excerpt.staff import linked_roles

    page = f'<h2>Team</h2><article>{PAIR}</article><h2>Alumni</h2><a href="/alumni/jane">Jane Fields</a>'
    assert not list(
        linked_roles(
            page,
            {"name": "Example", "domain": "example.test"},
            "https://example.test/team",
        )
    )


@pytest.mark.parametrize(
    "body",
    [
        PAIR + TEXT,
        "<h3>Jane Fields</h3><h4>Software Engineer</h4>" + TEXT,
        '<h3><a href="/jane">Jane Fields</a></h3><span>Software Engineer</span><div class="bio">'
        + TEXT
        + "</div>",
        '<h3>Jane Fields</h3><p>Software Engineer</p><p itemprop="description">Jane develops reporting tools for a distributed cloud platform.</p>',
    ],
)
def test_visible_inline_biography(body):
    page = "<article>" + body + "</article>"
    assert list(inline_pairs(page)) == [
        {"name": "Jane Fields", "title": "Software Engineer", "method": "visible_bio"}
    ]
    labels, count = roster_labels(page, "Example")
    assert count == len(labels) == 1
    assert "distributed" not in str(labels)


@pytest.mark.parametrize(
    "body",
    [
        PAIR,
        PAIR + "<p>Short snippet.</p>",
        PAIR
        + "<p>Subscribe to our mailing list for regular company updates today.</p>",
        PAIR.replace("Engineer", "Engineer at Another Company") + TEXT,
        PAIR + "<h3>Anna Wells</h3>" + TEXT,
        PAIR
        + "<p>Former engineer who now advises a group of international partners.</p>",
        PAIR + "<div hidden>" + TEXT + "</div>",
        PAIR + "<article>" + TEXT + "</article>",
        PAIR + "<p>" + "Leads projects " * 130 + "</p>",
        PAIR + "<p>Anna Wells leads this global team of engineers and developers.</p>",
        PAIR
        + '<p><a href="/offer">Leads a distributed group building software for a distributed cloud platform.</a></p>',
        PAIR + TEXT + '<meta itemprop="endDate" content="2024">',
    ],
)
def test_visible_inline_rejects_loose_prose(body):
    assert not list(inline_pairs("<article>" + body + "</article>"))


@pytest.mark.parametrize(
    "wrap",
    [
        "<section hidden>{}</section>",
        "<h2>Former team</h2>{}",
        "<dialog>{}</dialog>",
        "<template>{}</template>",
        "<div inert>{}</div>",
    ],
)
def test_visible_inline_respects_context(wrap):
    assert not list(inline_pairs(wrap.format("<article>" + PAIR + TEXT + "</article>")))


HEADING = '<div class="block-page-title"><h1>Jane Fields</h1></div>'
TITLE = '<div class="field field--name-field-profile-title"><div><div>Software Engineer</div></div></div>'
PROFILE = f'<article class="node node--profile"><header><h1>Jane Fields</h1></header><div>{TITLE}{TEXT}</div></article>'
ROLE = {"name": "Jane Fields", "title": "Software Engineer"}


@pytest.mark.parametrize("copies", [0, 1, 2])
def test_profile_article_with_responsive_name_copies(copies):
    from excerpt.staff import agreement

    assert agreement(HEADING * copies + PROFILE, ROLE) == "literal"


@pytest.mark.parametrize(
    "page",
    [
        HEADING.replace("Jane Fields", "Anna Wells") + PROFILE,
        HEADING * 3 + PROFILE,
        "<h1>Jane Fields</h1>" + PROFILE,
        HEADING + PROFILE.replace("Jane Fields", "Anna Wells"),
        HEADING + PROFILE.replace("Software Engineer", "Former Software Engineer"),
        HEADING + PROFILE.replace("Software Engineer", "Senior Software Engineer"),
        HEADING + PROFILE.replace("Software Engineer", "Software Engineer Europe"),
        PROFILE.replace(TITLE, TITLE * 2),
        PROFILE.replace(TITLE, "") + TITLE,
        PROFILE.replace(TITLE, '<div itemprop="jobTitle">Sales Manager</div>' + TITLE),
        PROFILE.replace("<header>", '<header><meta itemprop="endDate" content="2026">'),
        PROFILE.replace("<article ", '<article data-status="alumni" '),
        PROFILE.replace("<header>", "<header><p>Former employee</p>"),
        PROFILE.replace(TITLE, "<aside>" + TITLE + "</aside>"),
        PROFILE.replace(TITLE, "<div hidden>" + TITLE + "</div>"),
        PROFILE.replace("node--profile", "unrelated"),
        PROFILE + PROFILE,
    ],
)
def test_profile_article_rejects_ambiguous_claims(page):
    from excerpt.staff import agreement

    assert not agreement(page, ROLE)


def test_adjacent_title_wrapper_with_intervening_text():
    from excerpt.staff import agreement

    page = "<header><h1>Jane Fields</h1></header>Previous role<p>Software Engineer</p>"
    assert not agreement(page, ROLE)


@pytest.mark.parametrize(
    "extra",
    [
        "<h2>Former team</h2>",
        "<p>Sales Director</p>",
        "<h2>Anna Wells</h2>",
    ],
)
def test_profile_article_conflicting_role_between_heading_and_field(extra):
    from excerpt.staff import agreement

    assert not agreement(PROFILE.replace(TITLE, extra + TITLE), ROLE)


def test_profile_article_end_to_end():
    from types import SimpleNamespace

    from excerpt.staff import Staff

    source = SimpleNamespace(
        path="https://example.test/team",
        organization={
            "name": "Example",
            "domain": "example.test",
            "id": "example",
            "country": "US",
        },
    )
    page = "<article>" + PAIR + '<a href="/jane">View full biography</a></article>'
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.read.side_effect = [page, HEADING * 2 + PROFILE]
        driver = Staff(source)
    assert driver.outcomes["checked"] == len(driver.records) == 1
    assert list(driver.methods.values()) == ["literal"]
    assert "distributed" not in str(driver.records)


@pytest.mark.parametrize(
    "raw",
    [
        " ./jane ",
        "https://example.test:443/jane",
        "/jane?utm_source=team&utm_medium=web",
    ],
)
def test_safe_profile_normalization(raw):
    from excerpt.staff import linked_roles

    page = f'<article>{PAIR}<a href="{raw}">View bio</a></article>'
    rows = list(
        linked_roles(
            page,
            {"domain": "example.test", "name": "Example"},
            "https://example.test/team",
        )
    )
    assert [url for _, url in rows] == ["https://example.test/jane"]


@pytest.mark.parametrize(
    "raw",
    [
        ".//evil.test/jane",
        "./../jane",
        "/jane?utm_source=a&key=abc",
        "/jane#bio",
        "https://evil.test:443/jane",
        "//evil.test/jane?utm_source=ok",
    ],
)
def test_unsafe_profile_rejected(raw):
    from excerpt.sources import Denied
    from excerpt.staff import biography_destination

    with pytest.raises((ValueError, Denied)):
        biography_destination(
            "https://example.test/team", raw, "example.test", "example.test"
        )


def test_unlinked_roster_uses_header_positions():
    header = (
        "<thead><tr><th>Department</th><th>Role</th><th>Full name</th></tr></thead>"
    )
    row = "<tr><td>Platform</td><td>Software Engineer</td><td>Jane Fields</td></tr>"

    def labels(body, heading=header):
        return roster_labels(
            f"<table>{heading}<tbody>{body}</tbody></table>", "Example"
        )

    assert labels(row) == (
        [
            {
                "name": "Jane Fields",
                "title": "Software Engineer",
                "method": "staff_table",
            }
        ],
        0,
    )
    assert labels(row + row) == ([], 0)
    assert labels(row.replace("Platform", "Former")) == ([], 0)
    assert labels(row, header.replace("Role", "Interest")) == ([], 0)
    assert labels(row.replace("<td>", '<td colspan="2">')) == ([], 0)


@pytest.mark.parametrize(
    "slug,role,expected",
    [
        ("jane-fields", "Software Engineer", 1),
        ("jane-fields", "Sales Manager", 0),
        ("other-fields", "Software Engineer", 0),
    ],
)
def test_unlinked_requires_independent_bio(slug, role, expected):
    from types import SimpleNamespace

    from excerpt.staff import Staff

    base = "https://example.test/"
    source = SimpleNamespace(
        path=base + "team",
        organization={
            "country": "US",
            "id": "example",
            "name": "Example",
            "domain": "example.test",
            "max_bios": 2,
            "profile_sitemap": True,
        },
    )
    xml = f"<urlset><url><loc>{base}staff/{slug}</loc></url><url><loc>https://other.test/staff/jane-fields</loc></url></urlset>"
    with patch("excerpt.staff.PublicSite") as site:
        site.return_value.robots.sitemaps = [base + "sitemap.xml"]
        site.return_value.read.side_effect = [
            "<article>" + PAIR + "</article>",
            xml,
            f"<h1>Jane Fields</h1><p>{role}</p>",
        ]
        driver = Staff(source)
        assert len(driver.records) == expected
        assert site.return_value.read.call_count == (3 if slug == "jane-fields" else 2)
        source.organization["max_bios"] = 1
        site.return_value.read.side_effect = ["<article>" + PAIR + "</article>"]
        assert not Staff(source).records


def test_unlinked_rich_text_table_respects_column_and_history_guards():
    row = "<tr><td><p>Jane Fields</p></td><td><p>Software Engineer</p></td></tr>"
    table = f"<table><tr><th>Name</th><th>Role</th></tr>{row}</table>"
    assert roster_labels(table, "Example")[0] == [
        {"name": "Jane Fields", "title": "Software Engineer", "method": "staff_table"}
    ]
    flat = table.replace("<p>", "").replace("</p>", "")
    for invalid in [
        table.replace("Jane Fields", "Jane</p><p>Fields"),
        flat.replace("Role", "Previous role"),
        flat.replace("<table>", "<table><caption>Former staff</caption>"),
        flat.replace("Role", "Interests"),
        flat.replace("<td>Jane", "<td inert>Jane"),
        flat.replace("<tr><td>", "<tr data-status='inactive'><td>"),
    ]:
        assert roster_labels(invalid, "Example") == ([], 0)
