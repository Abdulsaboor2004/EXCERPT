"""Offline title benchmark. This service uses the ESCO classification of the European Commission."""

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from .discovery import AGENT, NoRedirect, save
from .leadership import identity, role_ok
from .staff import agreement

API = "https://ec.europa.eu/esco/api/resource/occupation"
PREFIX = "http://data.europa.eu/esco/occupation/"
LANGUAGES = ("de", "es", "fr", "it", "nl", "pl", "pt")
OCCUPATIONS = {
    "sales manager": "a7594892-ff23-4e2a-aedf-2f967ebca15c",
    "project manager": "bea99fea-0383-4c63-b944-70d4799de2c5",
    "product manager": "9f508305-80ce-4111-8722-f2c9b4a44890",
    "marketing manager": "6fcf4638-e7c7-4978-9302-9a7b63a3d57c",
    "software developer": "f2b15a0e-e65a-438a-affb-29b9d50b77d1",
}
INDEPENDENT = {
    "ICT system analyst": "a6a0b60f-08da-4faa-bf54-942987efb471",
    "commercial sales representative": "14031d4a-6e99-442f-b4fe-18262b6432b2",
    "ICT application developer": "bd272aee-adc9-4a06-a15c-a73b4b4a46a7",
    "data scientist": "258e46f9-0075-4a2e-adae-1ff0477e0f30",
    "ICT project manager": "8b6388a4-4904-471b-9331-d3b1211f5525",
}
LIMIT = 2_000_000


def validate(record, title, *, occupations=OCCUPATIONS, languages=LANGUAGES):
    labels = record.get("preferredLabel", {})
    if (
        record.get("uri") != PREFIX + occupations[title]
        or record.get("status") != "released"
        or labels.get("en") != title
        or not all(
            isinstance(labels.get(k), str) and 0 < len(labels[k].strip()) <= 256
            for k in languages
        )
    ):
        raise ValueError("Unexpected ESCO record or labels")
    return {k: labels[k] for k in languages}


def dataset(root, fetch=False, alternatives=False, *, independent=False):
    occupations = INDEPENDENT if independent else OCCUPATIONS
    languages = ("nl", "pl") if independent else LANGUAGES
    if fetch:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    rows = {}
    alternate = {}
    for title, code in occupations.items():
        path = root / (code + ".json")
        if fetch and not path.exists():
            time.sleep(2)
            url = API + "?" + urlencode({"uri": PREFIX + code, "language": "en"})
            request = Request(
                url, headers={"User-Agent": AGENT, "Accept": "application/json"}
            )
            with build_opener(NoRedirect()).open(request, timeout=25) as response:
                if response.status != 200:
                    raise ValueError("Unexpected ESCO response")
                raw = response.read(LIMIT + 1)
                if len(raw) > LIMIT:
                    raise ValueError("Oversize ESCO record")
                validate(
                    json.loads(raw), title, occupations=occupations, languages=languages
                )
                save(path, raw)
        if path.stat().st_size > LIMIT:
            raise ValueError("Oversize local record")
        record = json.loads(path.read_bytes())
        rows[title] = validate(
            record, title, occupations=occupations, languages=languages
        )
        if alternatives:
            alternate[title] = record["alternativeLabel"]
    return held_out(rows, alternate) if alternatives else rows


def held_out(rows, alternate):
    """Exclude preferred labels and terms shared between selected occupations."""
    owners = defaultdict(set)
    excluded = set()
    for title, labels in rows.items():
        for lang, preferred in labels.items():
            excluded.add((lang, identity(preferred)))
            words = alternate[title].get(lang, [])
            if (
                not isinstance(words, list)
                or len(words) > 200
                or any(not isinstance(w, str) or not 0 < len(w) <= 256 for w in words)
            ):
                raise ValueError("Invalid ESCO variants")
            for word in words:
                owners[lang, identity(word)].add(title)
    result = {title: {lang: [] for lang in labels} for title, labels in rows.items()}
    for (lang, word), titles in sorted(owners.items()):
        if len(titles) == 1 and (lang, word) not in excluded:
            result[next(iter(titles))][lang].append(word)
    return result


def metrics(counts):
    def ratio(value, n):
        return round(value / n, 4) if n else None

    return {
        **{k: counts[k] for k in ("tp", "tn", "fp", "fn")},
        "precision": ratio(counts["tp"], counts["tp"] + counts["fp"]),
        "recall": ratio(counts["tp"], counts["tp"] + counts["fn"]),
        "accuracy": ratio(counts["tp"] + counts["tn"], counts.total()),
    }


def benchmark(rows):
    if (
        len(rows) < 2
        or len({tuple(sorted(labels)) for labels in rows.values()}) != 1
        or not all(rows.values())
    ):
        raise ValueError("Use at least two concepts with the same languages")
    overall = Counter()
    literal = Counter()
    languages = defaultdict(Counter)
    roles = defaultdict(Counter)
    for role, labels in rows.items():
        for lang, variants in labels.items():
            for label in [variants] if isinstance(variants, str) else variants:
                for candidate in rows:
                    page = "<h1>Sample Person</h1><p>" + escape(candidate) + "</p>"
                    match = agreement(page, {"name": "Sample Person", "title": label})
                    pos, neg = ("tp", "fn") if candidate == role else ("fp", "tn")
                    key = pos if match else neg
                    overall[key] += 1
                    languages[lang][key] += 1
                    roles[role][key] += 1
                    literal[pos if match == "literal" else neg] += 1
    return {
        "digest": hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        "overall": metrics(overall),
        "literal": metrics(literal),
        "languages": {k: metrics(v) for k, v in languages.items()},
        "concepts": {k: metrics(v) for k, v in roles.items()},
    }


def diagnostics(rows):
    """Measure rejection stages and scope changes separately from ESCO recall."""
    stages = Counter()
    false_matches = Counter()
    for title, by_language in rows.items():
        for lang, variants in by_language.items():
            for label in [variants] if isinstance(variants, str) else variants:
                row = {"name": "Sample Person", "title": label}

                def matches(candidate, row=row):
                    return agreement(
                        "<h1>Sample Person</h1><p>" + escape(candidate) + "</p>", row
                    )

                if matches(title):
                    stages["matched"] += 1
                elif not role_ok(title):
                    stages["unsupported_reference"] += 1
                elif not role_ok(label):
                    stages["unsupported_label"] += 1
                else:
                    stages["no_equivalence"] += 1
                for field, variation in {
                    "seniority": "Senior " + title,
                    "unit": title + " – Cloud Division",
                    "geography": title + " EMEA",
                    "history": ("Voormalig " if lang == "nl" else "Były ") + title,
                }.items():
                    false_matches[field] += int(bool(matches(variation)))
    return {
        "stages": dict(stages),
        "controls_per_kind": stages.total(),
        "false_matches": dict(false_matches),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--independent",
        action="store_true",
        help="Separate Dutch and Polish occupations with scope controls",
    )
    parser.add_argument("--root", type=Path, default=Path("data/esco"))
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Fetch missing occupation metadata from the European Commission",
    )
    parser.add_argument(
        "--alternatives",
        action="store_true",
        help="Use distinct alternate labels outside the preferred sample",
    )
    args = parser.parse_args()
    rows = dataset(
        args.root, args.fetch, args.alternatives, independent=args.independent
    )
    result = benchmark(rows)
    if args.independent:
        result["diagnostics"] = diagnostics(rows)
    print(
        json.dumps(
            {
                "credit": "This service uses the ESCO classification of the European Commission. https://esco.ec.europa.eu/",
                **result,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
