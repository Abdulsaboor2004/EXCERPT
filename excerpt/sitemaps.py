"""Bounded fallback to XML sitemaps declared in a qualified site's robots.txt."""

import re
from urllib.parse import urlsplit

from lxml import etree

from .languages import TEAM, fold
from .navigation import destination
from .scoring import REJECT
from .sources import MAX_PAGE, Denied

NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
MAX_ENTRIES = 10000
SKIP = re.compile(
    r"\b(?:post|posts|news|tags?|category|author|product|press|events?|media|archive|attachment|videos?|images?|jobs?|careers?|presse|actualites|nouvelles|noticias|nachrichten|nieuws)\b"
)


class InvalidSitemap(Denied):
    """The fetched content failed the sitemap format or size checks."""


def parse(body):
    """Reject malformed documents, DTDs, unexpected roots and oversized feeds."""
    raw = body.encode("utf-8")
    if len(raw) > MAX_PAGE or b"<!DOCTYPE" in raw or b"\x00" in raw:
        raise InvalidSitemap("invalid sitemap")
    parser = etree.XMLParser(
        encoding="utf-8",
        load_dtd=False,
        resolve_entities=False,
        no_network=True,
        huge_tree=False,
        recover=False,
    )
    try:
        doc = etree.fromstring(raw, parser)
    except etree.XMLSyntaxError as exc:
        raise InvalidSitemap("invalid sitemap") from exc
    if doc.getroottree().docinfo.doctype or len(doc) > MAX_ENTRIES:
        raise InvalidSitemap("invalid sitemap")
    ns = NS if doc.tag.startswith(NS) else ""
    if doc.tag not in (ns + "sitemapindex", ns + "urlset"):
        raise InvalidSitemap("invalid sitemap")
    index = doc.tag == ns + "sitemapindex"
    values = []
    for entry in doc.iterchildren(ns + ("sitemap" if index else "url")):
        loc = entry.findall(ns + "loc")
        if len(loc) == 1 and not len(loc[0]) and loc[0].text:
            values.append(loc[0].text.strip())
    return index, values


def choose(values, base, seen, *, xml):
    """Rank an exact team slug or a relevant child map. No URL guessing."""
    pool = {}
    blocked = {v.rstrip("/") for v in seen}
    for raw in values:
        if not raw.startswith("https://"):
            continue
        try:
            link = destination(base, raw, {urlsplit(base).netloc})
        except Denied:
            continue
        path = urlsplit(link).path.rstrip("/")
        if (
            link.rstrip("/") in blocked
            or REJECT.search(fold(path))
            or SKIP.search(fold(path))
        ):
            continue
        slug = fold(
            re.sub(r"\.(?:html?|php)$", "", path.split("/")[-1], flags=re.IGNORECASE)
        )
        if xml:
            if not path.lower().endswith(".xml"):
                continue
            priority = (
                0
                if re.search(
                    r"\b(?:team|pages?|people|staff|leadership|seiten|equipe)\b", slug
                )
                else 1
            )
        elif TEAM.fullmatch(slug):
            priority = 0 if "team" in slug or "equipe" in slug else 1
        else:
            continue
        pool[link] = (priority, len(link), link)
    return min(pool, key=pool.get, default=None)


def discover(site, base, stats):
    host = urlsplit(base).netloc
    addr = choose(site.sites[host].robots.sitemaps, base, site.visited, xml=True)
    if not addr:
        stats["sitemap_outcome"] = "no_declaration"
        return None
    for _ in range(2):
        stats["sitemap_reads"] += 1
        body, final = site.read(addr)
        if not urlsplit(final).path.lower().endswith(".xml"):
            raise InvalidSitemap("invalid sitemap")
        index, values = parse(body)
        stats["sitemap_parsed"] += 1
        addr = choose(values, final, site.visited, xml=index)
        if not addr:
            stats["sitemap_outcome"] = "no_child_map" if index else "no_team_url"
            return None
        if not index:
            return addr
    stats["sitemap_outcome"] = "budget_exhausted"
    return None
