"""Qualify one explicitly reviewed employer domain from the US candidate queue."""

import argparse
import json
import os
import time

from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .companies import DOMAIN
from .pipeline import DAY
from .qualify import check


def qualify_one(database, domain, now):
    if not DOMAIN.fullmatch(domain):
        raise ValueError("Invalid employer domain")
    items = database.us_company_candidates
    query = {
        "country": "US",
        "domain": domain,
        "stage": "candidate",
        "enrichment.due": {"$lte": now},
    }
    doc = items.find_one(query, sort=[("_id", 1)])
    if doc is None:
        return {"status": "no_due_candidate"}
    # A single lease per domain covers all source rows, even across workers.
    leases = database.us_domain_limits
    leases.update_one({"_id": domain}, {"$setOnInsert": {"due": 0}}, upsert=True)
    if not leases.update_one(
        {"_id": domain, "due": {"$lte": now}}, {"$set": {"due": now + 7 * DAY}}
    ).modified_count:
        return {"status": "cooldown"}
    result = check(
        {
            "domain": domain,
            "hostname": domain,
            "name": doc["company_name"],
            "country": "US",
        }
    )
    missing = []
    if not result["qualified"]:
        missing.append("employer_match")
    if not result["team"]:
        missing.append("team_page")
    summary = {
        "status": result["status"],
        "roles": result["roles"],
        "qualified": result["qualified"],
    }
    updates = {
        "qualification": summary,
        "checked": now,
        "team_page": result["team"],
        "stage": "candidate" if missing else "staff_review",
        "enrichment": {"missing": missing, "due": now + 7 * DAY} if missing else None,
    }
    items.update_one({"_id": doc["_id"]}, {"$set": updates})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed-domain", required=True)
    args = parser.parse_args()
    try:
        with MongoClient(
            os.environ["EXCERPT_MONGODB_URI"], serverSelectionTimeoutMS=5000
        ) as client:
            print(
                json.dumps(
                    qualify_one(client.excerpt, args.reviewed_domain, int(time.time()))
                )
            )
    except (KeyError, ValueError, PyMongoError):
        parser.error("Check reviewed domain and MongoDB configuration")


if __name__ == "__main__":
    main()
