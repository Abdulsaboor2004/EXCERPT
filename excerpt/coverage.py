"""Compare offline source trials or audit ROR against an OSM directory. Counts only."""

import argparse
import csv
import hashlib
import io
import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from math import fsum
from pathlib import Path
from zipfile import ZipFile

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .companies import ATTRIBUTION, DOMAIN, business
from .contracts import PRIMARY

COUNTRY = "locations.geonames_details.country_code"
WEBSITE = "links.type.website"
NAME = "names.types.ror_display"
FIELDS = {"status", "types", COUNTRY, WEBSITE, NAME}


def organizations(path):
    # Stream a single flattened CSV without extracting archive paths to disk.
    with ZipFile(path) as archive:
        files = [
            entry
            for entry in archive.infolist()
            if entry.filename.lower().endswith(".csv")
        ]
        if len(files) != 1 or files[0].file_size > 128 * 1024**2:
            raise ValueError("Expected one ROR CSV of at most 128 MiB")
        with (
            archive.open(files[0]) as stream,
            io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as raw,
        ):
            rows = csv.DictReader(raw, strict=True)
            if not FIELDS.issubset(rows.fieldnames or []):
                raise ValueError("Expected ROR v2 CSV schema")
            for row in rows:
                if None in row or any(row[k] is None for k in FIELDS):
                    raise ValueError("Malformed ROR row")
                yield row


def audit(path, baseline):
    records = active = in_market = 0
    hosts = Counter()
    pairs = set()
    excluded = Counter()
    for row in organizations(path):
        records += 1
        if row["status"] != "active" or row["types"] != "company":
            continue
        active += 1
        country = row[COUNTRY]
        if country not in PRIMARY:
            continue
        in_market += 1
        url = row[WEBSITE].strip()
        if not url:
            excluded["missing"] += 1
        elif ";" in url:
            excluded["multiple"] += 1
        elif url.startswith("http://"):
            excluded["http_only"] += 1
        elif not url.startswith("https://"):
            excluded["filtered"] += 1
        else:
            match = business({"office": "company", "name": row[NAME], "website": url})
            if not match:
                excluded["filtered"] += 1
                continue
            domain = match[0]
            pairs.add((country, domain))
            hosts[domain] += 1
    if not records:
        raise ValueError("Empty ROR release")
    countries = Counter(country for country, _ in pairs)
    return {
        "records": records,
        "active_company_only": active,
        "in_market": in_market,
        "eligible_rows": hosts.total(),
        "exclusions": dict(excluded),
        "unique_hosts": len(hosts),
        "hosts_with_multiple_rows": sum(n > 1 for n in hosts.values()),
        "country_host_pairs": len(pairs),
        "pairs_by_country": dict(countries.most_common()),
        "baseline_hosts": len(baseline),
        "hosts_in_baseline": len(hosts.keys() & baseline),
        "hosts_outside_baseline": len(hosts.keys() - baseline),
        "sources": [
            "Research Organization Registry, CC0 1.0, https://ror.readme.io/docs/data-dump",
            ATTRIBUTION,
        ],
    }


class Host(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    domain: str

    @field_validator("domain")
    @classmethod
    def normalized(cls, value):
        domain = value.lower().removeprefix("www.").removesuffix(".")
        if len(domain) > 253 or not DOMAIN.fullmatch(domain):
            raise ValueError("Expected a host")
        return domain


class Review(Host):
    metro: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    sector: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")


class Trial(Host):
    """One attempt. Canonical opaque IDs are supplied after identity resolution."""

    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True
    )
    source: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    region: str = Field(pattern=r"^[a-z0-9_/-]{1,96}$")
    attempt_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,96}$")
    seconds: float = Field(ge=0, le=86400)
    http_requests: int | None = Field(default=None, ge=0)
    failed: bool
    api_usd: float = Field(default=0, ge=0, le=1000000)
    employer_match: bool | None = None
    team_found: bool | None = None
    candidate_labels: int | None = Field(default=None, ge=0, le=1000000)
    accepted_ids: list[str]
    sector: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,48}$")
    interrupted: bool = False
    linked: int | None = Field(default=None, ge=0)
    checked: int | None = Field(default=None, ge=0)
    corroborated: int | None = Field(default=None, ge=0)
    disagreements: int | None = Field(default=None, ge=0)
    denied: int | None = Field(default=None, ge=0)
    unavailable: int | None = Field(default=None, ge=0)
    literal_ids: list[str] | None = None
    translated_ids: list[str] | None = None
    campaign: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,48}$")

    @model_validator(mode="after")
    def valid_ids(self):
        if self.translated_ids is not None and (
            not set(self.translated_ids) <= set(self.accepted_ids)
            or set(self.translated_ids) & set(self.literal_ids or [])
        ):
            raise ValueError("Invalid translation classification")
        stages = (self.candidate_labels, self.linked, self.checked, self.corroborated)
        known = [v for v in stages if v is not None]
        if known != sorted(known, reverse=True):
            raise ValueError("Verification counts cannot increase between stages")
        outcomes = (
            self.corroborated,
            self.disagreements,
            self.denied,
            self.unavailable,
        )
        if (
            self.checked is not None
            and None not in outcomes
            and sum(outcomes) != self.checked
        ):
            raise ValueError("Each biography check needs one outcome")
        if self.interrupted and not self.failed:
            raise ValueError("Interrupted attempt must be marked failed")
        if self.literal_ids is not None and not set(self.literal_ids) <= set(
            self.accepted_ids
        ):
            raise ValueError("Literal matches must be accepted")
        if self.corroborated is not None and self.corroborated < len(
            set(self.accepted_ids)
        ):
            raise ValueError("Acceptance requires corroboration")
        if self.team_found and self.employer_match is False:
            raise ValueError("Team requires an employer match")
        if self.failed and self.accepted_ids:
            raise ValueError("A failed attempt cannot accept profiles")
        if any(
            not key or key.strip() != key or len(key) > 128 for key in self.accepted_ids
        ):
            raise ValueError("Expected nonempty opaque IDs")
        return self


def _rates(rows):
    ids = set()
    domains = set()
    for row in rows:
        ids.update(row.accepted_ids)
        domains.add(row.domain)
    seconds = fsum(row.seconds for row in rows)

    def observed_hosts(field):
        if not rows or any(getattr(r, field) is None for r in rows):
            return None
        return len({r.domain for r in rows if getattr(r, field)})

    def total(field):
        values = [getattr(r, field) for r in rows]
        return sum(values) if values and None not in values else None

    literal = {key for r in rows for key in (r.literal_ids or [])}
    baseline = set()
    for r in rows:
        baseline.update(set(r.accepted_ids) - set(r.translated_ids or []))
    has_translation_data = bool(rows) and all(
        r.translated_ids is not None for r in rows
    )
    comparable = bool(rows) and all(r.literal_ids is not None for r in rows)
    interrupted = sum(row.interrupted for row in rows)
    cost = fsum(r.api_usd for r in rows)
    requests = total("http_requests") if not interrupted else None
    return {
        "attempts": len(rows),
        "http_requests": requests,
        "accepted_per_1000_requests": round(1000 * len(ids) / requests, 4)
        if requests
        else None,
        "interrupted": interrupted,
        "linked_observations": total("linked"),
        "biography_attempts": total("checked"),
        "corroborated_observations": total("corroborated"),
        "biography_disagreements": total("disagreements"),
        "biography_denied": total("denied"),
        "biography_unavailable": total("unavailable"),
        "additional_with_translations": len(ids - baseline)
        if has_translation_data
        else None,
        "literal_accepted": len(literal) if comparable else None,
        "additional_with_equivalents": len(ids - literal) if comparable else None,
        "api_usd": round(cost, 8),
        "api_usd_per_accepted": round(cost / len(ids), 8) if ids else None,
        "matched_domains": observed_hosts("employer_match"),
        "team_domains": observed_hosts("team_found"),
        "candidate_label_observations": sum(r.candidate_labels for r in rows)
        if rows and all(r.candidate_labels is not None for r in rows)
        else None,
        "failed_attempts": sum(row.failed for row in rows),
        "domains": len(domains),
        "seconds": seconds,
        "accepted": len(ids),
        "per_100_domains": round(len(ids) * 100 / len(domains), 4) if domains else None,
        "per_worker_hour": round(len(ids) * 3600 / seconds, 4)
        if seconds and not interrupted
        else None,
    }


def compare_trials(records):
    rows = [Trial.model_validate(row) for row in records]
    if len({row.campaign for row in rows}) > 1:
        raise ValueError("Compare one campaign at a time")
    attempts = {row.attempt_id for row in rows if row.attempt_id is not None}
    if attempts and len(attempts) != len(rows):
        raise ValueError("Provide one unique attempt ID per row or omit all IDs")
    owners = defaultdict(set)
    for row in rows:
        owners[row.domain].add(row.source)
    exclusive = defaultdict(list)
    shared = []
    for row in rows:
        if len(owners[row.domain]) > 1:
            shared.append(row)
        else:
            exclusive[row.source].append(row)
    sources = {}
    for source in sorted({r.source for r in rows}):
        cohort = exclusive[source]
        by_region = defaultdict(list)
        by_domain = defaultdict(set)
        strata = defaultdict(list)
        for row in cohort:
            by_region[row.region].append(row)
            if row.sector:
                strata[row.region + "/" + row.sector].append(row)
            by_domain[row.domain].update(row.accepted_ids)
        top = min(
            by_domain, key=lambda host: (-len(by_domain[host]), host), default=None
        )
        sources[source] = {
            "all": _rates(cohort),
            "strata": {k: _rates(v) for k, v in sorted(strata.items())},
            "regions": {k: _rates(v) for k, v in sorted(by_region.items())},
            "without_top": _rates([r for r in cohort if r.domain != top]),
        }
    return {"overall": _rates(rows), "shared": _rates(shared), "sources": sources}


def read_trials(path, model=Trial):
    with path.open("rb") as stream:
        number = 0
        while line := stream.readline(65537):
            number += 1
            if len(line) > 65536 or number > 100000 or stream.tell() > 16 * 1024**2:
                raise ValueError("Trial input exceeds the offline budget")
            try:
                yield model.model_validate_json(line)
            except ValueError:
                raise ValueError(f"Invalid {model.__name__} at line {number}") from None


def _snapshot(root, source, bounds=None):
    uri = (root / "companies.sqlite").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        name, release, raw = db.execute(
            "SELECT source,release,bounds FROM snapshot"
        ).fetchone()
        extent = json.loads(raw)
        if name != source or (
            extent is not None and bounds is not None and extent != bounds
        ):
            raise ValueError("Expected matching ROR and Overture snapshot roots")
        w, s, e, n = box = bounds or extent
        rows = db.execute(
            """SELECT r.domain,r.lon,r.lat FROM directory_records r
            JOIN observations o USING(region,domain,url)
            WHERE r.lon BETWEEN ? AND ? AND r.lat BETWEEN ? AND ?""",
            (w, e, s, n),
        )
        hosts = set()
        groups = Counter()
        for domain, x, y in rows:
            hosts.add(domain)
            groups[x, y] += 1
    return (
        box,
        hosts,
        {
            "release": release,
            "hosts": len(hosts),
            "coordinates": len(groups),
            "largest_coordinate_group": max(groups.values(), default=0),
        },
    )


def compare_snapshots(ror, overture):
    """Use the Overture box and the hosts already cleared by each snapshot."""
    box, right, b = _snapshot(overture, "overture")
    _, left, a = _snapshot(ror, "ror", box)
    return {
        "bounds": box,
        "ror": {**a, "exclusive": len(left - right)},
        "overture": {**b, "exclusive": len(right - left)},
        "shared": len(left & right),
        "union": len(left | right),
    }


def directory_sources(names):
    names = set(names)
    sources = tuple(s for s in ("ror", "overture", "osm") if s in names)
    if len(sources) < 2 or set(sources) != names:
        raise ValueError(
            "Choose two or three distinct sources from ROR, Overture and OSM"
        )
    return sources


def directory_kind(db):
    if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshot'"
    ).fetchone():
        records = db.execute("SELECT source FROM snapshot LIMIT 2").fetchall()
        if len(records) == 1 and records[0][0] in ("ror", "overture"):
            return records[0][0]
    elif [r[0] for r in db.execute("SELECT DISTINCT attribution FROM imports")] == [
        ATTRIBUTION
    ]:
        return "osm"
    raise ValueError("Wrong snapshot")


def check_directory(db, source):
    if directory_kind(db) != source:
        raise ValueError("Wrong snapshot")


def matched_sample(membership, labels, limit, seed):
    """Balance reviewed strata across two or three distinct directories."""
    sources = directory_sources(membership)
    if not 1 <= limit <= 1000 or not seed:
        raise ValueError("Expected a seed and a limit from 1 to 1000")
    union, shared = set(), set()
    for source in sources:
        shared.update(union & membership[source])
        union.update(membership[source])
    seen = set()
    strata = defaultdict(lambda: {source: [] for source in sources})
    for label in labels:
        row = Review.model_validate(label)
        if row.domain in seen or row.domain not in union:
            raise ValueError("Duplicate or unknown review host")
        seen.add(row.domain)
        if row.domain in shared:
            continue
        source = next(k for k in sources if row.domain in membership[k])
        strata[row.metro, row.sector][source].append(row.domain)

    def ordering(domain):
        return hashlib.sha256(f"{seed}|{domain}".encode()).digest()

    plan = []
    groups = []
    metric = "pairs" if len(sources) == 2 else "triples"
    for (metro, sector), pools in sorted(strata.items()):
        available = {source: len(domains) for source, domains in pools.items()}
        size = min(limit, *available.values())
        groups.append({"metro": metro, "sector": sector, **available, metric: size})
        selected = {s: sorted(pools[s], key=ordering)[:size] for s in sources}
        for i in range(size):
            for s in sources:
                plan.append(
                    {
                        "source": s,
                        "domain": selected[s][i],
                        "metro": metro,
                        "sector": sector,
                    }
                )
    return {
        "shared": len(shared),
        "unreviewed": len(union - shared - seen),
        metric: len(plan) // len(sources),
        "unpaired_strata": sum(not group[metric] for group in groups),
        "strata": groups,
    }, plan


def sample_roots(roots, reviewed, limit, seed, output):
    membership = {}
    for root in roots:
        uri = (root / "companies.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            source = directory_kind(db)
            if source in membership:
                raise ValueError("Duplicate directory source")
            membership[source] = {
                r[0] for r in db.execute("SELECT domain FROM observations")
            }
    report, plan = matched_sample(
        membership, read_trials(reviewed, Review), limit, seed
    )
    if output and plan:
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            for row in plan:
                print(json.dumps(row), file=stream)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--trials", type=Path, help="Bounded offline trial ledger in JSON Lines format"
    )
    group.add_argument("--ror", type=Path)
    group.add_argument(
        "--snapshots", type=Path, nargs=2, metavar=("FIRST_ROOT", "SECOND_ROOT")
    )
    parser.add_argument(
        "--directory",
        type=Path,
        help="Offline companies.sqlite snapshot",
    )
    parser.add_argument(
        "--reviewed", type=Path, help="JSON Lines of reviewed metro and sector labels"
    )
    parser.add_argument(
        "--osm", type=Path, help="Include a third, Geofabrik directory in sampling"
    )
    parser.add_argument("--per-group", type=int)
    parser.add_argument("--seed")
    parser.add_argument(
        "--plan", type=Path, help="Optional new private JSON Lines plan"
    )
    args = parser.parse_args()
    if args.directory and not args.ror:
        parser.error("--directory goes with --ror")
    if args.osm and not args.reviewed:
        parser.error("--osm requires a reviewed sample")
    if args.reviewed and not args.snapshots:
        parser.error("--reviewed requires --snapshots")
    if not args.reviewed and any(
        v is not None for v in (args.per_group, args.seed, args.plan)
    ):
        parser.error("Sampling options require --reviewed")
    if args.reviewed:
        if not args.per_group or not args.seed:
            parser.error("Choose --per-group and --seed before sampling")
        print(
            json.dumps(
                sample_roots(
                    args.snapshots + ([args.osm] if args.osm else []),
                    args.reviewed,
                    args.per_group,
                    args.seed,
                    args.plan,
                ),
                indent=2,
            )
        )
        return
    if args.snapshots:
        print(json.dumps(compare_snapshots(*args.snapshots), indent=2))
        return
    if args.trials:
        print(json.dumps(compare_trials(read_trials(args.trials)), indent=2))
        return
    if not args.directory:
        parser.error("--ror requires --directory")
    uri = args.directory.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        baseline = {r[0] for r in db.execute("SELECT DISTINCT domain FROM candidates")}
    print(json.dumps(audit(args.ror, baseline), indent=2))


if __name__ == "__main__":
    main()
