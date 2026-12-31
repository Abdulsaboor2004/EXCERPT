# Comparing employment evidence

Use a paired trial to compare how often reviewed employer rosters lead to accepted profiles. This measures the **staff verification stage**. It cannot measure how many originally discovered domains never supplied a usable roster. Use the [qualification loss report](qualification.md) for upstream failures. A roster and its linked biography share a publisher.

## Run a paired trial

1. Create a [matched plan](source-review.md#matched-offline-plans). Assign a fresh campaign name to each fixed plan, time window and matcher version. Keep the reviewed inputs and attribution private.
2. Prepare a staff configuration like [the staff example](../examples/staff.toml). Each planned domain needs one reviewed staff mapping, the official roster URL, a permission note, authority and company metadata. Use stable publisher IDs and keep the normal suppression database and request schedule. A plan cannot add a new URL. The worker ignores unrelated configurations during a paired run.
3. Validate the plan offline. The inputs must balance ROR, Overture and optionally OSM domains within each metro, sector, country, biography budget and refresh interval. Use the same source authority for comparable evidence. Trial checks require a biography budget of 1 to 12 per publisher.
4. Run the due checks only after review. Use the same configuration and database for the report and export. Existing cooldowns and leases remain in effect.

```sh
excerpt --config data/reviewed.toml trial-check pilot-01 data/plan.jsonl
excerpt --config data/reviewed.toml trial-run pilot-01 data/plan.jsonl
excerpt --config data/reviewed.toml trial-report pilot-01
excerpt --config data/reviewed.toml trial-export pilot-01 data/pilot-01.jsonl
python -m excerpt.coverage --trials data/pilot-01.jsonl
```

Only `trial-run` fetches employer pages. `trial-check` requires no database. The remaining commands use the normal staff database, by default `data/staff.sqlite`, or the configured EXCERPT_DATABASE_URL. Use the same plan and campaign when retrying. A scheduled publisher may already be cooling down. Compare actual attempted counts in the report with the planned counts before drawing conclusions. A repeated invocation never forces a refresh. Avoid competing workers using different configurations for the same publisher ID.

For a separate observational trial under ordinary `run` or `watch`, add this optional table within a reviewed staff source. Direct tags do not enforce paired sampling. A conflicting tag fails the paired plan check.

```toml
[sources.trial]
campaign = "observational-01"
source = "ror"
region = "de-berlin"
sector = "software"
```

See [three-directory checks and adaptive scheduling](field-checks.md) for matched triples and optional ordering of observational trials.

## Interpret the counts

| Metric | Meaning |
|---|---|
| Candidate label observations | Name and role pairs extracted from the roster before link checks. |
| Linked observations | Unambiguous, eligible same-host biography links. |
| Biography attempts | Checks actually attempted within the request and recheck budgets. |
| Disagreements, denied, unavailable | Separate counts for failed agreement, publisher or fetch-policy stops, and technical failures during biography checks. |
| Corroborated observations | Roster and adjacent biography titles agree and structured evidence has no detected conflict. This count precedes mirror, suppression and canonical identity checks. |
| Accepted | Distinct canonical people accepted during the campaign, after identity resolution and suppression. A historical observation does not certify a current job. |
| Literal accepted | Accepted people with at least one literal visible title match after normalization and removal of known field labels. |
| Additional with equivalents | Accepted people with no literal match, including abbreviations and translations. |
| Additional with translations | Accepted people whose successful visible title comparisons all required a translation. A literal or abbreviation match elsewhere in the same cohort removes that person from this count. |

The last three measures use the same fetched pages. They describe the visible title comparison on accepted observations. They are not an independent second crawl or a precision estimate. The matcher uses whole-title equivalents across 15 role families. Original labels remain in the employment evidence. Different levels, units, former appointments and conflicting identities stay outside acceptance.

Each source has regional, metro/sector and largest-contributor sensitivity results. A domain present under both source labels enters the shared cohort. Accepted IDs are unioned again for the pooled report. Never add per-source unique counts. The report leaves employer match and team discovery rates unavailable because reviewed staff inputs have already passed that selection step.

## Recovery and privacy

A worker claims the job and creates the attempt in one transaction. The final result, accepted memberships, staff evidence and checkpoint commit together. Retries add attempts and cost. An expired claim becomes interrupted when reclaimed. While pending it remains in the running count and is absent from exports. Interrupted attempts count as failed, with unknown duration. The worker-hour rate is unavailable for affected cohorts. Elapsed seconds include measured work only. API cost is the configured estimate per claim, including failed or interrupted claims.

The private export includes domains and campaign-scoped pseudonymous IDs. It excludes names, evidence URLs, raw pages and job tokens. It uses a new owner-only file on Linux and refuses to overwrite a path. The [offline limits](source-review.md#trial-ledger) apply. Removing a person cascades to trial memberships. Rebuild private exports after suppression and remove obsolete copies. Stage counts remain historical.

## Reproduce the checks without network access

```sh
.venv/bin/python -m pytest -q --tb=short tests/test_trials.py tests/test_selection.py
```

Synthetic paired runs cover agreement, disagreement, identity reuse, blocked pages, missing pages, interrupted leases, suppression and private exports. No individual records are needed to run them. A separate organization-only replay verified the ROR ZIP checksum and reproduced 10,456 hosts. A fresh [Berlin Overture query](source-review.md#ror-and-overture-pilot) returned 385 candidates from 51,101 places in 35 requests and 22,682,846 response bytes. Neither directory result measures professional yield.

## Request accounting

Each measured qualification or staff attempt counts attempted HTTPS GETs, including robots policies, redirects and failed sends. A DNS failure can occur before the first GET or after a redirect. The loss report records it under `stop_reasons.dns`. `attempts_without_http` counts measured attempts that issued zero GETs. The two counts can overlap.

`qualification_complete` means every planned domain was attempted. `qualification_decisions` counts the attempts that concluded with a roster, no roster or an unconfirmed employer name. Access stops and technical failures remain in the attempt denominator.

Staff request counts sit in the additive `trial_traffic` table. Older rows without counts remain readable. In staff reports, `accepted_per_1000_requests` counts distinct accepted identities per thousand staff GET attempts. In a joined loss report, the denominator includes qualification and staff requests. The combined rate needs every planned domain attempted, staff coverage for every roster, known traffic and a nonzero denominator. Interrupted or unmetered attempts make the affected rate unavailable. No new request runs just to calculate these metrics.

## Two directory sampling without ROR

For reviewed sampling, supply any two distinct snapshot types among ROR, Overture and OpenStreetMap. EXCERPT checks snapshot metadata and Geofabrik attribution. The existing three-source mode still accepts ROR and Overture plus `--osm`. Use private copies, exclude prior reservations and review permissions before collection. The following example uses Overture and OpenStreetMap.

```sh
python -m excerpt.coverage --snapshots data/test/overture data/test/osm \
  --reviewed data/test/labels.jsonl --per-group 50 --seed sample-11 \
  --plan data/test/plan.jsonl
python -m excerpt.losses collect --campaign sample-11 --plan data/test/plan.jsonl \
  --overture data/test/overture --osm data/test/osm --workers 3 \
  --journal data/test/journal.jsonl
python -m excerpt.losses report --campaign sample-11 --plan data/test/plan.jsonl \
  --journal data/test/journal.jsonl
```

Only the middle command contacts publishers. The default is one worker. Use two or three to check distinct domains concurrently. The caller writes the journal and SQLite changes in plan order. This does not change the one-worker restriction for SQLite ingestion. The collector accepts up to 100 reviewed domains in total across all groups. See the [Berlin trial](field-checks.md#berlin-it-trial-and-profile-controls).
