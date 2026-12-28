# EXCERPT handoff

This is a portable project brief for a fresh coding session. Open the repository root with OpenCode. It reads [project instructions](https://opencode.ai/docs/instructions/) from AGENTS.md. Ollama supplies the model. It has no prior chat history and needs an agent with file tools to work with the checkout.

## Current state

The first milestone is reliable, low-cost unattended collection. The long-term target is 250 million distinct professionals with employment evidence. A raw label, email or duplicate job never counts toward that target. Keep the engine usable on a small Linux PC. No new subscriptions, GPUs or proxy networks are needed for the next task.

- Directory imports live in `excerpt/companies.py` and `regions.py`. The OSM and Geofabrik directory is separate from the professional database.
- `selection.py` ranks recorded hosts. `qualify.py` matches employers and tries navigation, then `sitemaps.py`. `navigation.py` and `sources.py` own network policy. `scoring.py` ranks review candidates.
- `languages.py` and `leadership.py` extract names and roles. `staff.py` checks linked biographies. `resolution.py` resolves identities. `backlog.py` schedules rechecks. `worker.py` persists the evidence.
- [Pilot results](rollout.md#ranked-selection-and-sitemaps) include 24 directory checks and a separate French and German test. Five sitemap attempts supplied no extra rosters. Five same-employer roles were corroborated in the separate test. The original 24-hour run used older code. Do not mix those samples or restart the run.
- With requirements-directory.txt installed, the last test baseline was 359 tests each on SQLite and PostgreSQL. Use SQLite for local development. PostgreSQL tests need an isolated test instance.
- Sitemap diagnostics and legacy-row handling are implemented. See [status fields](rollout.md#sitemap-status). The [source review](source-review.md) reports 10,820 ROR website hosts absent from the partial OSM sample. These are offline counts. Never interpret the difference as verified leads.
- The [directory pilot](source-review.md#ror-and-overture-pilot) produced 10,456 ROR candidates and 385 Berlin and 62 Boston-area Overture candidates. The offline plan worked in each directory. No professional yields have been measured from these samples.
- `directory.py` builds isolated snapshots. `overture.py` projects Places fields from a single shard. `coverage.py` compares snapshots and summarizes private trial ledgers. Keep accepted identities separate from directory candidates.
- [Matched offline plans](source-review.md#matched-offline-plans) balance reviewed metro and sector groups. Shared hosts are removed using full snapshot membership. The ledger rejects replayed attempt IDs when supplied. The sampler has now run with reviewed metro and sector labels.
- [Trial logging and comparison](trials.md) are implemented in `trials.py`, `worker.py`, `coverage.py` and the CLI. Trial tags are optional. Matched plans need existing reviewed staff mappings. Candidate labels, linked roles, checked biographies, corroborated observations and accepted people have separate counts. Whole-title matching covers 88 localized labels across ten role families.
- [Qualification loss analytics and accuracy](qualification.md) live in `losses.py` and `accuracy.py`. Three of six real domains matched, one supplied a roster and none supplied eligible biography links. There was no paired staff comparison. ESCO preferred-label recall reached 20/35 after tuning, but the separate alternate-label evaluation found 21/185.
- [Separate benchmark](rollout.md#separate-24-hour-run-on-2829-december-2026) started on 28 December at 14:39:03 UTC with a frozen 47ac41d runtime and a private queue of 288 previously untested hosts. Leave it untouched. The first run completed all 288 checks, matched 59 employers and found five rosters with 34 labels.
- [Selection and layout changes](rollout.md#selection-and-extraction-checks-on-28-december) use country and sector outcomes and link eligibility. The separate 12-site pilot found two labels and zero eligible biography links. The standalone Firecrawl component recovered links on synthetic fixtures. No real-world rendering gain has been demonstrated. No renderer is needed for ordinary use.

## Next task — benchmark review and comparable cohorts

Read the private benchmark status after 29 December 2026 at 14:39:03 UTC. Confirm the process has stopped before copying the qualification ledger. Report attempts, missed slots, employer matches, rosters, candidate roles, eligible links where measured, latency and access stops. Avoid inferring accepted professionals from these counts. Keep the two sample populations and code revisions separate. Reserve all prior pilot and benchmark hosts before new trials.

Evaluate the revised selector against a frozen baseline on separate, matched samples with equal request budgets. Include the number of eligible biography links per checked domain. Log new and lost links in aggregate when testing extraction on the same HTML. Never export names or page bodies into the report.

## Independent title review

Build a second, independent Dutch and Polish evaluation using public occupation metadata and synthetic counterexamples. Keep the current alternate sample frozen. Break down near misses by seniority, unit, geography and historical context before changing any equivalence. Do not merge director and manager just because they share an occupation code. Preserve the original labels.

Expand matched software cohorts with independently reviewed sites and equal budgets. Include all qualification stops, ensure nonzero eligible link counts before staff review, and compare actual completed groups before ranking sources. Use isolated copies and respect prior cooldowns.

## Later work, in order

1. Use `excerpt.compare` on a reviewed sample of public JavaScript-dependent pages. Only add a self-hosted renderer if it produces incremental evidence at acceptable CPU and memory cost.
2. Design fair scheduling from measured accepted profiles, freshness and cost. Reserve a share for new sources. Defer model-based parsing until it beats a held-out deterministic baseline.

For a small model, request a single test and the smallest fix per turn. Inspect the diff after every turn. If a tool cannot run, record that limitation instead of assuming a pass.
