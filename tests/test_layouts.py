import json

import pytest

from excerpt.compare import compare
from excerpt.leadership import extract
from excerpt.staff import linked_roles

ORG = {"domain": "example.com", "name": "Example"}
URL = "https://example.com/team"
CARD = """
<article class="grid team-member">
<div class="job-title">Software <b>Engineer</b></div>
<div><strong class="member-name"><span>Mira</span> <span>Levin</span></strong></div>
<a href="/people/mira">Zum Profil</a>
</article>"""
MEMBER = {"name": "Mira Levin", "jobTitle": "Software Engineer"}


def embedded(person, company="Example"):
    state = {
        "props": {"pageProps": {"company": {"name": company}, "teamMembers": [person]}}
    }
    return f'<script type="application/json" id="__NEXT_DATA__">{json.dumps(state)}</script>'


def candidates(page):
    return extract(page, ORG["name"], include_embedded=True)


def test_card_and_generic_link():
    rows = candidates(CARD)
    assert rows == [
        {"name": "Mira Levin", "title": "Software Engineer", "method": "labeled_card"}
    ]
    assert list(linked_roles(CARD, ORG, URL)) == [
        (rows[0], "https://example.com/people/mira")
    ]
    for href in ("https://other.example.com/profile", "/../people", "/?name=mira"):
        assert not list(linked_roles(CARD.replace("/people/mira", href), ORG, URL))
    assert not list(
        linked_roles(
            CARD.replace("</article>", '<a href="/other">Biography</a></article>'),
            ORG,
            URL,
        )
    )


@pytest.mark.parametrize(
    "extra",
    [
        '<span class="member-name">Anna Wells</span>',
        '<span class="job-title">Account Manager</span>',
        '<span itemprop="endDate">2024</span>',
        "<h3>Former members</h3>",
        '<article class="team-member">Anna Wells</article>',
    ],
)
def test_card_conflicts(extra):
    assert not candidates(CARD.replace("</article>", extra + "</article>"))


def test_exclusions():
    assert not candidates("<h2>Alumni</h2>" + CARD)
    assert not candidates(CARD.replace("<article ", "<article hidden "))


def test_state_is_candidate_only():
    page = embedded(MEMBER) + '<a href="/mira">Mira Levin</a>'
    assert not extract(page, "Example")
    rows = candidates(page)
    assert len(rows) == 1 and rows[0]["method"] == "embedded_team"
    assert not list(linked_roles(page, ORG, URL, labels=rows))
    assert candidates(page + CARD) == candidates(CARD)


@pytest.mark.parametrize(
    "page",
    [
        embedded(MEMBER, "Another"),
        embedded({**MEMBER, "endDate": "2025"}),
        embedded({**MEMBER, "isCurrent": False}),
        embedded({**MEMBER, "status": "former"}),
        embedded({**MEMBER, "worksFor": "Another"}),
        embedded({**MEMBER, "jobTitle": "Former Software Engineer"}),
        embedded(MEMBER).replace("teamMembers", "customers"),
        embedded(MEMBER).replace("application/json", "text/javascript"),
        embedded(MEMBER).replace("props", "broken", 1),
        embedded(MEMBER).replace('{"props"', 'bad{"props"'),
        embedded(MEMBER).replace('{"props"', " " * 262144 + '{"props"'),
        "<template>" + embedded(MEMBER) + "</template>",
        embedded(MEMBER) * 2,
    ],
)
def test_reject_state(page):
    assert not candidates(page)


def test_rendered_link_delta_with_no_added_labels():
    response = {
        "success": True,
        "data": {"html": CARD, "metadata": {"statusCode": 200, "sourceURL": URL}},
    }
    result = compare(embedded(MEMBER), response, URL, "Example")
    assert result["overlap"] == 1 and result["firecrawl_only"] == 0
    assert result["static"]["eligible_links"] == 0
    assert result["firecrawl"]["eligible_links"] == 1
    assert result["firecrawl_only_links"] == 1
    assert "Mira" not in json.dumps(result)


@pytest.mark.parametrize(
    "name_attr,title_attr", [('class="member-name"', ""), ("", 'class="job-title"')]
)
def test_partially_marked_heading_layout(name_attr, title_attr):
    page = f'<article class="team-member"><h3 {name_attr}>Mira Levin</h3><p {title_attr}>Software Engineer</p></article>'
    assert len(extract(page, "Example")) == 1
    assert not candidates(page.replace("</article>", "<h3>Anna Wells</h3></article>"))


def test_embedded_history_and_card_state():
    assert not candidates("<h2>Alumni</h2>" + embedded(MEMBER))
    assert not candidates(
        CARD.replace('class="grid', 'data-status="former" class="grid')
    )
    assert not candidates(
        CARD.replace('class="grid', 'data-end-date="2024" class="grid')
    )
    assert not list(linked_roles(CARD.replace("/people/mira", "/"), ORG, URL))


@pytest.mark.parametrize(
    "anchor",
    [
        '<a href="/mira" aria-label="View profile: Mira Levin"></a>',
        '<a href="/mira" aria-labelledby="heading"></a>',
        '<a href="/mira"><img alt="Mira Levin"></a>',
        '<a href="/mira">View profile</a>',
        '<a href="/mira">Zobacz profil</a>',
    ],
)
def test_accessible_profile(anchor):
    page = (
        '<article><h3 id="heading">Mira Levin</h3><p>Software Engineer</p>'
        + anchor
        + "</article>"
    )
    assert [u for _, u in linked_roles(page, ORG, URL)] == ["https://example.com/mira"]


@pytest.mark.parametrize(
    "anchor",
    [
        '<a href="/mira" aria-label="Anna Wells">Mira Levin</a>',
        '<a href="/mira" aria-labelledby="missing"></a>',
        '<a href="/mira" aria-labelledby="heading"></a><div id="heading">Anna Wells</div>',
        '<a href="/mira">View profile</a><a href="/other">View profile</a>',
        '<a href="/mira" aria-label="View profile: Mira Levin"><img alt="Anna Wells"></a>',
        '<a href="/mira" aria-label="View profile: Anna Wells"></a>',
        '<a href="/mira">Contact us</a>',
        '<a href="/mira">View profile</a><h4>Anna Wells</h4>',
        '<a href="https://evil.test/x" aria-label="View profile: Mira Levin"></a>',
    ],
)
def test_conflicting_or_ambiguous_profile(anchor):
    page = (
        '<article><h3 id="heading">Mira Levin</h3><p>Software Engineer</p>'
        + anchor
        + "</article>"
    )
    assert not list(linked_roles(page, ORG, URL))


@pytest.mark.parametrize(
    "text",
    [
        "Read bio",
        "Read full bio",
        "View bio",
        "View full bio",
        "Read biography",
        "View biography",
    ],
)
def test_nested_bio_action_requires_unique_local_pair(text):
    page = f'<div><h3>Mira Levin</h3><p>Software Engineer</p><div><a href="/mira">{text}</a></div></div>'
    assert [url for _, url in linked_roles(page, ORG, URL)] == [
        "https://example.com/mira"
    ]
    for extra in (
        "<p>Anna Wells</p>",
        '<a href="/other">View bio</a>',
        "<p>Former member</p>",
    ):
        assert not list(
            linked_roles(page.replace("<div><a", extra + "<div><a"), ORG, URL)
        )
    assert not list(linked_roles(page.replace(text, "Read more"), ORG, URL))


@pytest.mark.parametrize(
    "decoration",
    [
        '<img alt="Headshot of Mira Levin">',
        '<img alt="Leadership portrait">',
        "<span>View Bio</span>",
        "<span>Read more</span>",
        "<span>Software Engineer</span><span>→</span>",
    ],
)
def test_named_link_with_decorative_content(decoration):
    name = '<a href="/people/mira"><span>Mira Levin</span>' + decoration + "</a>"
    page = "<article><h3>Mira Levin</h3><p>Software Engineer</p>" + name + "</article>"
    assert [u for r, u in linked_roles(page, ORG, URL)] == [
        "https://example.com/people/mira"
    ]


def test_conflicting_named_link_with_extra_content():
    page = '<article><h3>Mira Levin</h3><p>Software Engineer</p><a href="/people/mira"><span>Mira Levin</span><span>Anna Wells</span><span>View bio</span></a></article>'
    assert not list(linked_roles(page, ORG, URL))
