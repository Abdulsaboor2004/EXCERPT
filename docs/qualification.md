# Qualification losses and multilingual accuracy

## Six-domain pilot · 26 December 2026

The pilot used isolated copies of [ROR and Overture snapshots](source-review.md#ror-and-overture-pilot) and no paid APIs. We chose software companies with a documented presence in the Berlin or Boston metro area. ROR coordinates can represent city centers. A location match does not identify a branch or establish headquarters. The small sample was selected for comparability and is unsuitable for estimating market-wide yield.

| Metro | Source | Attempted | Employer match | Roster with labels | Eligible biography links observed | Qualification seconds |
|---|---|---:|---:|---:|---:|---:|
| Berlin | ROR | 2 | 1 | 0 | — | 12.012 |
| Berlin | Overture | 2 | 1 | 0 | — | 11.110 |
| Boston area | ROR | 1 | 0 | 0 | — | 2.695 |
| Boston area | Overture | 1 | 1 | 1 | 0 | 43.378 |

[CosmoCode](https://www.cosmocode.de/en/services/) returned HTTP 404 during qualification. [BISDN](https://www.bisdn.de/company/) and [Hygraph](https://hygraph.com/about-us) matched but the bounded navigation and sitemap checks yielded no eligible roster. [7Learnings](https://7learnings.com/pricing-software/) and [Tamr](https://www.tamr.com/contact-tamr) triggered the existing challenge detector. We stopped on those responses. A marker in HTML can trigger this detector without an interactive challenge. We excluded Wistia from the sample after [terms review](https://wistia.com/terms).

[Newton Energy Group](https://newton-energy.com/about-neg/) publishes [energy software](https://newton-energy.com/enelytix/). Its [team page](https://newton-energy.com/our-team/) supplied one candidate role. A separate observational staff check took 21.947 seconds and yielded no eligible biography links. No biography was requested and no professional was accepted. The temporary staff database and ledger were discarded. The opposite cohort had no roster, so there was **no paired staff verification result**. Keep both directories under evaluation. No source ranking or scaling forecast follows from these checks.

The six qualification checks took 69.195 worker-seconds. We reclassified the saved HTTP 404 as a failed request after separating HTTP failures from access stops. The original qualification run predated link counts. The single roster's link count came from the staff check. New qualifications count eligible links from the HTML already fetched. For ROR in Germany and the US, the homepage name check ignores an exact matching parenthesized country suffix. The original directory name remains unchanged.

## Reproduce the workflow

Build a [matched plan](source-review.md#matched-offline-plans) for a single pair of source snapshots. Choose a fresh campaign label and private journal path. Use dedicated, writable copies of the snapshots, preserve prior check times and exclude any active queues. Review each source and its permitted use before collection. Never run two collectors on the same directory. Only the first command below makes website requests.

```sh
python -m excerpt.losses collect --campaign sample-01 --plan data/plan.jsonl \
  --ror data/pilot/ror --overture data/pilot/berlin --journal data/checks.jsonl
python -m excerpt.losses report --campaign sample-01 --plan data/plan.jsonl \
  --journal data/checks.jsonl
python -m excerpt.losses report --campaign sample-01 --plan data/plan.jsonl \
  --journal data/checks.jsonl --trials data/sample-01.jsonl
```

Collection checks up to 100 distinct reviewed domains. It reads the recorded origin, updates qualification status in each directory, honors the seven-day cooldown, and never overwrites an existing journal. The journal contains domains, counts, timings and a digest of the normalized plan and campaign. Keep it private. Reordering a plan is harmless. Changing labels, hosts or campaign invalidates the journal. The digest does not authenticate inputs or bind the contents of a snapshot. Keep snapshot versions fixed.

The offline report shows totals by source and by metro and sector. A missing directory row, cooldown or absent journal result is outside the attempted denominator. Failures and access stops remain in it. An employer may match before a follow-up fails. The roster ratio uses matched employers. Null link coverage means the check predates link counting. Staff attempts come only from the optional [trial export](trials.md) for roster domains in the same campaign. Omitted trials mean no staff evidence was supplied. A completed staff run can still yield zero identities. Retries add time and cost, while canonical identities are deduplicated within each group. Do not sum subgroup unique counts.

For a paired staff trial, separately review the discovered URLs and prepare a balanced subset of roster domains using the original labels. Keep the full qualification plan for loss analysis. A plan entry does not authorize a staff fetch. The report rejects duplicate attempt IDs, foreign domains and mismatched labels. Compare coverage flags alongside counts. Equal numbers of completed checks do not establish statistical significance.

## Multilingual title benchmark

This publication uses the [ESCO classification](https://esco.ec.europa.eu/) of the European Commission. We evaluated EXCERPT's matching rules against five occupation concepts across seven languages. The [web service](https://esco.ec.europa.eu/en/use-esco/use-esco-services-api/esco-web-service-api) supplies occupation metadata. There are no people in the source material. For each localized title we tested the matching English occupation and the other four English occupations using the same synthetic biography heading. The benchmark isolates title agreement. It does not measure name extraction, actual job status or CRM accuracy.

| Sample | Correct same-concept matches | Missed | Wrong matches | Correct rejections | Recall |
|---|---:|---:|---:|---:|---:|
| Preferred labels before updates | 6 | 29 | 0 | 140 | 17.14% |
| Preferred labels after updates | 20 | 15 | 0 | 140 | 57.14% |
| Separate alternate labels after updates | 21 | 164 | 0 | 740 | 11.35% |

The preferred labels informed the rule changes. The alternate labels were evaluated afterward without further tuning. They use the same concepts and languages. We normalized case and whitespace, discarded duplicates within each language and removed preferred forms and terms shared across concepts in that language. Exact literal matches accounted for two of the 21 alternate hits. The 740 negative comparisons cover only four alternatives per title. Zero observed false matches here cannot establish general precision. ESCO can group roles that EXCERPT separates by seniority, such as manager and director. Some conservative rejections therefore count as misses.

| Language | Preferred hits out of 5 | Alternate hits / total |
|---|---:|---:|
| German | 2 | 9 / 25 |
| Spanish | 2 | 2 / 21 |
| French | 3 | 4 / 24 |
| Italian | 2 | 4 / 28 |
| Dutch | 5 | 0 / 41 |
| Polish | 4 | 0 / 12 |
| Portuguese | 2 | 2 / 34 |

```sh
python -m excerpt.accuracy --fetch
python -m excerpt.accuracy
python -m excerpt.accuracy --alternatives
```

Only `--fetch` downloads missing records. It requests five fixed concepts over HTTPS, pauses between calls and caps each response at 2 MB. Offline runs report input digests. The service can change, so retain the cache for repeatability. The preferred-label digest was `484b257a090847b64d45e9f3b9161de63592bc293879ca21c6e4c7a6e8c5c5f0`. The alternate-label digest was `0cbbdcacedeaeae1fa4c492f4d182be1b61d481124e7f4f0783503cd9cb7cd35`.

The next useful check is a separate evaluation of Dutch and Polish terms with explicit level, scope and historical counterexamples. Keep the current alternate sample frozen as a regression reference.
