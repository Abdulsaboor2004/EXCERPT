"""Prioritize directory review. Never grant crawl permission or estimate people."""

import argparse
import json
from pathlib import Path

from .research import domain_name

BASE = {
    "maps": 40,
    "companies": 55,
    "directories": 48,
    "events_news": 43,
    "registers": 38,
    "tenders": 36,
    "jobs": 34,
    "reviews": 29,
    "marketplaces": 22,
    "ads": 16,
}
# A completed EXCERPT directory or publisher-documented bulk organization data.
BULK = {
    "explore.overturemaps.org": (100, "existing_places_import"),
    "openstreetmap.org": (98, "existing_office_import"),
    "data.brreg.no": (94, "company_and_website"),
    "www.insee.fr": (90, "company_identifiers"),
}


def rank(rows):
    items = []
    seen = set()
    for row in rows:
        key = row["_id"]
        if key in seen:
            raise ValueError("Duplicate source ID")
        seen.add(key)
        category = row["category"]
        raw = row["domain"]
        domain = domain_name(raw)
        points, reason = BULK.get(raw, (BASE[category], "category_prior"))
        if (
            domain.endswith((".gov", ".gov.uk", ".gc.ca"))
            and reason == "category_prior"
        ):
            points += 6
            reason = "public_directory_review"
        items.append(
            {
                "source_id": key,
                "domain": domain,
                "category": category,
                "points": points,
                "reason": reason,
                "review_required": True,
            }
        )
    items.sort(key=lambda x: (-x["points"], x["domain"], x["source_id"]))
    return [dict(item, rank=i) for i, item in enumerate(items, 1)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    print(json.dumps(rank(json.loads(args.catalog.read_text())), indent=2))
