"""Explainable review priority for employer pages. Scores never confer verification."""

import re
from urllib.parse import urlsplit

from .languages import ABOUT, TEAM, fold
from .navigation import destination
from .sources import Denied

REJECT = re.compile(
    r"\b(?:jobs?|careers?|karriere|vacatures|recruitment|recrutement|alumni|login|register|customers?|clients?|investors?|blog|privacy|testimonials?|stellenangebote)\b"
)


def links(doc, base, visited):
    seen = {s.rstrip("/") for s in visited}
    ranked = {}
    for a in doc.xpath("//a[@href]"):
        label = fold(" ".join(a.itertext()).strip() or a.get("aria-label", ""))
        if not TEAM.fullmatch(label) and label not in ABOUT:
            continue
        try:
            link = destination(base, a.get("href"), {urlsplit(base).netloc})
        except (ValueError, Denied):
            continue
        path = fold(urlsplit(link).path)
        if link.rstrip("/") in seen or REJECT.search(path):
            continue
        score = 60 if TEAM.fullmatch(label) else 20
        if a.xpath("ancestor::nav|ancestor::header"):
            score += 10
        if TEAM.fullmatch(fold(urlsplit(link).path.rstrip("/").split("/")[-1])):
            score += 15
        ranked[link] = max(ranked.get(link, 0), score)
    return sorted(ranked, key=lambda link: (-ranked[link], len(link), link))


def page_score(doc, url, rows, categories):
    if not rows:
        return 0, {}
    labels = [fold(el.text_content()) for el in doc.xpath("//h1|//h2|//h3")]
    parts = {
        "employer_name": 20,
        "distinct_names": min(30, len({fold(r["name"]) for r in rows}) * 6),
    }
    if any(TEAM.fullmatch(label) for label in labels):
        parts["team_heading"] = 15
    if TEAM.fullmatch(fold(urlsplit(url).path.rstrip("/").split("/")[-1])):
        parts["team_path"] = 10
    if any(
        row["method"] in ("microdata", "organization_employee", "jsonld")
        for row in rows
    ):
        parts["structured"] = 10
    parts["role_groups"] = 5 * sum(bool(n) for n in categories.values())
    return sum(parts.values()), parts
