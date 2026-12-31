"""Compare static employer HTML with an offline Firecrawl v2 scrape response."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from .biographies import roster_labels
from .discovery import host
from .leadership import identity
from .navigation import destination
from .qualify import role_counts
from .sources import MAX_PAGE, challenged
from .staff import linked_roles


def read(path, limit):
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("Invalid sample size")
    return raw.decode("utf-8")


def compare(static, response, url, company):
    if not urlsplit(url).hostname or url != destination(
        url, url, {urlsplit(url).hostname}
    ):
        raise ValueError("Provide the canonical HTTPS source")
    if not isinstance(response, dict) or response.get("success") is not True:
        raise ValueError("Failed Firecrawl response")
    data = response.get("data")
    if not isinstance(data, dict):
        raise TypeError("Expected a v2 data object")
    meta = data.get("metadata")
    if (
        not isinstance(meta, dict)
        or meta.get("statusCode") != 200
        or meta.get("sourceURL") != url
        or meta.get("url", url) != url
    ):
        raise ValueError("Expected a successful result for the exact same page")
    return compare_pages(static, data.get("html"), url, company, "firecrawl")


def compare_pages(static, rendered, url, company, engine):
    """Compare two captures in memory. Do not export names, targets or HTML."""
    result = {}
    identities = []
    linked = []
    org = {"domain": host(url), "name": company}
    for key, page in (("static", static), (engine, rendered)):
        if (
            not isinstance(page, str)
            or not page.strip()
            or len(page.encode()) > MAX_PAGE
            or challenged(page)
        ):
            raise ValueError("Unsupported or challenged page")
        rows, inline = roster_labels(page, company, include_embedded=True)
        reasons = {}
        linked.append(
            {
                (identity(r["name"]), identity(r["title"]), link)
                for r, link in linked_roles(
                    page, org, url, labels=rows, diagnostics=reasons
                )
            }
        )
        identities.append({(identity(r["name"]), identity(r["title"])) for r in rows})
        result[key] = {
            "roles": len(rows),
            "eligible_links": len(linked[-1]),
            "inline_bios": inline,
            "link_reasons": reasons,
            "categories": role_counts(rows),
        }
    a, b = identities
    return {
        **result,
        "overlap_links": len(linked[0] & linked[1]),
        "static_only_links": len(linked[0] - linked[1]),
        f"{engine}_only_links": len(linked[1] - linked[0]),
        "overlap": len(a & b),
        "static_only": len(a - b),
        f"{engine}_only": len(b - a),
    }


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--static", type=Path, required=True)
    arg.add_argument("--response", type=Path, required=True)
    arg.add_argument("--url", required=True)
    arg.add_argument("--company", required=True)
    args = arg.parse_args()
    print(
        json.dumps(
            compare(
                read(args.static, MAX_PAGE),
                json.loads(read(args.response, 4 * MAX_PAGE)),
                args.url,
                args.company,
            )
        )
    )
