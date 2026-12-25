"""Read a local Wikidata EntityData snapshot. Keep only explicitly linked, dated positions."""

import hashlib
import json
from pathlib import Path


class WikidataRoles:
    def __init__(self, source):
        self.mapping = source.organization
        raw = Path(source.path).read_bytes()
        self.fingerprint = hashlib.sha256(raw).hexdigest()
        self.entities = json.loads(raw)["entities"]

    @staticmethod
    def day(qualifiers, prop):
        values = qualifiers.get(prop, [])
        if len(values) != 1:
            return None
        value = values[0].get("datavalue", {}).get("value", {})
        if value.get("precision") == 11 and value.get("calendarmodel", "").endswith(
            "/Q1985727"
        ):
            return value["time"][1:11]

    def rows(self, start):
        index = 0
        for person, entity in self.entities.items():
            for claim in entity.get("claims", {}).get("P39", []):
                index += 1
                if index <= start or claim["rank"] == "deprecated":
                    continue
                role = claim["mainsnak"].get("datavalue", {}).get("value", {}).get("id")
                quals = claim.get("qualifiers", {})
                employer = quals.get("P2389", [])
                if len(employer) != 1:
                    continue
                org = employer[0].get("datavalue", {}).get("value", {}).get("id")
                company = self.mapping.get(org)
                title = self.mapping.get("roles", {}).get(role)
                since = self.day(quals, "P580")
                until = self.day(quals, "P582")
                if (
                    not company
                    or not title
                    or not since
                    or ("P582" in quals and not until)
                ):
                    continue
                yield (
                    index,
                    {
                        "kind": "profile",
                        "person": "wd:" + person,
                        "company": "wd:" + org,
                        "name": entity.get("labels", {}).get("en", {}).get("value"),
                        "title": title,
                        "started": since,
                        "ended": until,
                        "observed": entity["modified"],
                        "sector": company["sector"],
                        "company_name": company["name"],
                        "country": company["country"],
                        "domain": company["domain"],
                        "url": "https://www.wikidata.org/wiki/"
                        + person
                        + "?oldid="
                        + str(entity["lastrevid"]),
                    },
                )
