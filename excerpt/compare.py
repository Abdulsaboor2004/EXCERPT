"""Compare static employer HTML with an offline Firecrawl v2 scrape response."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from .leadership import extract, identity
from .navigation import destination
from .qualify import role_counts
from .sources import MAX_PAGE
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
    result = {}
    identities = []
    linked = []
    org = {"domain": urlsplit(url).hostname, "name": company}
    for key, page in (("static", static), ("firecrawl", data.get("html"))):
        if (
            not isinstance(page, str)
            or not page.strip()
            or len(page.encode()) > MAX_PAGE
            or "captcha" in page.lower()
        ):
            raise ValueError("Unsupported or challenged page")
        rows = extract(page, company, include_embedded=True)
        linked.append(
            {
                (identity(r["name"]), identity(r["title"]), link)
                for r, link in linked_roles(page, org, url, labels=rows)
            }
        )
        identities.append({(identity(r["name"]), identity(r["title"])) for r in rows})
        result[key] = {
            "roles": len(rows),
            "eligible_links": len(linked[-1]),
            "categories": role_counts(rows),
        }
    a, b = identities
    return {
        **result,
        "overlap_links": len(linked[0] & linked[1]),
        "static_only_links": len(linked[0] - linked[1]),
        "firecrawl_only_links": len(linked[1] - linked[0]),
        "overlap": len(a & b),
        "static_only": len(a - b),
        "firecrawl_only": len(b - a),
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
