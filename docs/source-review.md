# Free source review • 26 December 2026

## Decision

Test Research Organization Registry (ROR) and the existing OpenStreetMap (OSM) office directory against each other in the same markets. Keep job postings in a separate company-signal channel. The current evidence supports spending time on a controlled comparison before buying any infrastructure.

| Priority | Resource | Useful evidence | Limitation |
|---|---|---|---|
| 1 | [ROR v2.16](https://zenodo.org/records/24378467) | Bulk company names, identifiers and published website links. Tested offline below. | Research-oriented coverage. No proof a named person currently works there. |
| 2 | [OSM via Geofabrik](https://download.geofabrik.de/) | Existing local reference set of named offices in 17 extracts. | Partial geography and inconsistent tagging. Keep ODbL provenance. |
| 3 | [Overture Places](https://docs.overturemaps.org/guides/places/) | Broader physical location comparison. [DuckDB](https://docs.overturemaps.org/getting-data/duckdb/) can query small geographic slices. | Count distinct hosts, not location records. Preserve per-source licenses and reject unreviewed data sources. See the [two pilot regions](#ror-and-overture-pilot). |
| Separate | [Greenhouse Job Board](https://docs.greenhouse.io/job-board.html) and [Lever Postings](https://github.com/lever/postings-api) | Hiring activity for participating employers that publish boards and authorize the use. | Vacancies do not establish headcount growth, active employment or purchasing intent. Deduplicate edits and reposts. No calls made. |
| Defer | [ORCID Public API](https://info.orcid.org/public-client-terms-of-service/) and [People Data Labs](https://www.peopledatalabs.com/data-lab/dataset/company-dataset) | Reviewed for possible reuse. | ORCID's public API terms restrict commercial use. PDL's download involves a form and separate terms. Neither fits this anonymous, subscription-free CRM pilot. |

## Offline coverage audit

The [ROR release](https://zenodo.org/records/24378467) was downloaded anonymously and matched its published file checksum. The [data dump](https://ror.readme.io/docs/data-dump) is CC0. This audit uses the flattened CSV in the ZIP. The directory importer uses the canonical [v2 JSON schema](https://ror.readme.io/docs/ror-data-structure). We rebuilt a separate SQLite reference directory from the 17 cached regional PBFs. No employer website was queried, no professional was imported and no directory was written by the audit command.

```sh
python -m excerpt.coverage --ror data/source-review/ror-2.16.zip --directory data/source-review/regions.sqlite
```

Supply your own local ROR v2 release ZIP containing one CSV and an offline copy of the EXCERPT directory database. The command emits aggregate JSON only. Keep private files outside version control.

| Count | Interpretation |
|---:|---|
| 152,297 | All ROR records |
| 35,276 | Active records typed exclusively as company |
| 27,890 | A single country value in EXCERPT's primary market set |
| 11,656 | Rows with an explicit HTTPS website passing the existing business filters |
| 11,639 | Distinct country and host pairs |
| 10,905 | Distinct hosts after normalization, including 440 hosts shared by multiple rows |
| 85 | Hosts also in the 4,480-host reference set |
| 10,820 | Hosts absent from the reference set |

The 27,890 in-market rows included 15,179 HTTP-only listings, 816 missing websites and 239 other filtered rows. These are conservative exclusions. HTTPS here describes the published link only. DNS, TLS, ownership and job evidence have not been validated. Host comparison removes a leading www and keeps other subdomains distinct. A new host can still represent a known company.

The US accounted for 3,814 country and host pairs, the UK 1,345, Germany 1,128 and Canada 607. The source footprints differ. The overlap measures complementarity to a partial directory and cannot establish relative yield.

## Proposed comparison

1. Select the same two geographic areas in both sources using coordinates, not a national count versus a city sample. Preselect the same business categories and report unmatched categories. Place shared domains in a separate overlap group. Record selection rules before collecting.
2. Use equal-sized disjoint samples with the same review rules, time budget, request limits and observation period. Include unsuccessful checks in denominators. Stop when a publisher declines access. Use synthetic fixtures for testing stop behavior.
3. Report independent employer matches, team pages, candidate labels, and distinct corroborated professionals per 100 attempted domains and per worker-hour. Deduplicate identities before counting. Show results both including and excluding the largest contributing publisher and report uncertainty. No forecast from a single successful employer.
4. Advance a source only if its advantage persists across regions and repeated samples. If it adds employers without verified roles, retain it as directory coverage only.

© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). Regional extracts by [Geofabrik](https://download.geofabrik.de/). See [credits](../CREDITS.md).

## ROR and Overture pilot

On 26 December 2026 the [ROR JSON dump](https://zenodo.org/records/24378467) produced 10,456 unambiguous website hosts across the configured markets. Of 152,297 records, 27,881 were active, company-only, in market and had one display name and location. Nine companies in the earlier CSV cohort had several locations. Of 11,647 eligible records, 1,191 shared 440 hosts and were held back. This rule applies across the full snapshot, including country boundaries. A website is a discovery candidate. It does not establish ownership, current employment or permission to contact anyone.

The [Overture Places release](https://stac.overturemaps.org/2026-12-16.0/places/place/collection.json) was read directly from the public AWS objects using bounded HTTPS ranges and DuckDB. Each test queried a single shard. The numbers below come from the integrated CLI and exclude the earlier experimental read. We observed no paid API charges.

| Geographic box | Item | Places | Eligible rows | Unique candidates after holds | ROR hosts in box | Shared | Requests | Bytes read | Seconds |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Central Berlin | [00011](https://stac.overturemaps.org/2026-12-16.0/places/place/00011/00011.json) | 51,101 | 389 | 385 | 96 | 0 | 35 | 22,682,846 | 85.7 |
| Boston and Cambridge area | [00006](https://stac.overturemaps.org/2026-12-16.0/places/place/00006/00006.json) | 28,693 | 62 | 62 | 73 | 0 | 23 | 14,760,125 | 58.7 |

**Geography changes the result.** All 96 Berlin ROR candidates share one GeoNames point. In Massachusetts 69 of 73 share one point. Overture returned 343 and 49 distinct coordinates respectively. Each Overture sample also had one host present elsewhere in the global ROR candidate directory. Across both Overture samples, 445 of 447 distinct hosts were absent from the full filtered ROR directory. The three snapshots yielded 10,901 distinct candidate hosts in total. Zero in-box overlap cannot establish nationwide uniqueness. Treat ROR location as locality evidence. Match by reviewed metro areas and sectors before comparing qualification rates. No employer sites were accessed in these tests.

## Reproduce locally

Use Python 3.12 and the normal EXCERPT setup. Add the optional readers. Download the [v2.16 ZIP](https://zenodo.org/records/24378467) into the indicated private path and compare the checksum with Zenodo. Local release labels are operator-supplied. Overture rotates its public releases, so check [the catalog](https://stac.overturemaps.org/catalog.json) for availability and confirm item extents for a new release. Item numbers can change.

```sh
python -m pip install -r requirements-directory.txt
python -m excerpt.directory ror data/source-review/ror-2.16.zip --release 2.16 --root data/pilot/ror
python -m excerpt.directory overture --release 2026-12-16.0 --item 00011 --bounds 13.36 52.49 13.425 52.54 --root data/pilot/berlin
python -m excerpt.directory overture --release 2026-12-16.0 --item 00006 --bounds -71.13 42.33 -71.065 42.38 --root data/pilot/boston
python -m excerpt.coverage --snapshots data/pilot/ror data/pilot/berlin
python -m excerpt.coverage --snapshots data/pilot/ror data/pilot/boston
python -m excerpt.qualify --root data/pilot/berlin --limit 10 plan
```

Only the two `--item` commands need network access after installation and the ROR download. Substitute `--parquet path/to/shard.parquet` for `--item NNNNN` to query a trusted local file with the [native Places schema](https://docs.overturemaps.org/schema/reference/places/place/). A single shard may omit places if extents overlap. The remote reader permits up to 80 requests and 64 MiB of response bodies per import, including STAC. Redirects, denials, invalid ranges and over-budget reads stop the import. DuckDB uses one thread, a 384 MB buffer limit and no disk spill. Process memory can be higher. Select a box up to 0.25 degrees per side with at most 250,000 places.

Places must be open, have confidence at least 0.7, a first address in market and a reviewed source and license for every contribution. The ten selected categories cover offices, software, IT, engineering, consulting, advertising, marketing and internet providers. Other categories and missing statuses are excluded. Both readers require a single published HTTPS website and apply the existing commercial filters. One host with multiple eligible records in a snapshot is withheld from planning. The private `directory_records` table keeps identifiers, hostnames, locations and exact contributor licenses for review. Exports include regional credit. For Overture the URL fragment stores the place ID within the release. Keep [publisher notices and licenses](../CREDITS.md#organization-coverage-review) with any permitted derivative.

Every import needs a fresh root on a filesystem supporting hard links. Empty, interrupted or malformed imports cannot replace an existing directory. An offline plan shows organization information and stays private. Only aggregate counts belong in reports.

## Trial ledger

Run `python -m excerpt.coverage --trials data/trials.jsonl` on a separate, private JSON Lines ledger. The following inputs are synthetic.

```jsonl
{"source":"ror","region":"de","domain":"sample.test","seconds":30,"failed":false,"accepted_ids":["p1"],"employer_match":true,"team_found":true,"candidate_labels":4,"api_usd":0}
{"source":"overture","region":"de","domain":"other.test","seconds":15,"failed":true,"accepted_ids":[],"employer_match":false,"team_found":false,"candidate_labels":0,"api_usd":0}
```

Each line is one attempt, including failures and retries. Pass only opaque canonical IDs already accepted by the evidence pipeline. Never use names, emails, URLs, job labels or directory IDs for this field. The tool trusts that upstream decision. It does not read the benchmark or accept identities itself. Limits are 100,000 rows, 64 KiB per line and 16 MiB total.

Each report pools unique IDs within each cohort. Shared hosts form their own group outside the exclusive per-source and regional rates. Retries add worker time and API expense without adding another domain. Rates with zero denominators and incomplete optional stage counts are null. Candidate observations count repetitions. API spend defaults to zero for free trials and excludes hardware. The sensitivity section removes the highest-yield host in each exclusive cohort and recomputes uniqueness. Never sum regional unique counts. These metrics require actual trials before ranking sources by accepted professionals.

## Matched offline plans

For a fairer trial, prepare a local JSON Lines review with one row per reviewed host. A synthetic row looks like `{"domain":"sample.test","metro":"de-berlin","sector":"software"}`. Use independently checked metro and sector labels. Avoid inferring either from a generic company label or an exact locality coordinate. Choose a seed and per-group cap before seeing results.

```sh
python -m excerpt.coverage --snapshots data/pilot/ror data/pilot/berlin \
  --reviewed data/reviewed.jsonl --seed pilot-01 --per-group 10 --plan data/plan.jsonl
```

Unlike the geographic overlap report, sampling uses full snapshot membership so a shared host with different coordinates is still held out. Unknown or duplicate review hosts stop the run. Each metro and sector pair contributes equal numbers from the two exclusive pools, capped by the smaller pool and the requested limit. No matches means no output file. The console reports counts by stratum. Omit `--plan` to keep only the summary. A new plan is created with owner-only permissions on Linux. It never overwrites an existing path and does not launch a crawler.

The ledger also accepts an optional `attempt_id`. Once supplied on one row it must be present and unique for every attempt. Retries get new attempt IDs. Duplicate IDs fail the comparison to prevent accidental replay. Unkeyed historical ledgers cannot detect replay.
