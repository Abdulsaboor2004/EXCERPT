# EXCERPT handoff

This is a portable project brief for a fresh coding session. Open the repository root with OpenCode. It reads [project instructions](https://opencode.ai/docs/instructions/) from AGENTS.md. Ollama supplies the model. It has no prior chat history and needs an agent with file tools to work with the checkout.

## Current state

The first milestone is reliable, low-cost unattended collection. The long-term target is 250 million distinct professionals with employment evidence. A raw label, email or duplicate job never counts toward that target. Keep the engine usable on a small Linux PC. No new subscriptions, GPUs or proxy networks are needed for the next task.

- Directory imports live in `excerpt/companies.py` and `regions.py`. The OSM and Geofabrik directory is separate from the professional database.
- `selection.py` ranks recorded hosts. `qualify.py` matches employers and tries navigation, then `sitemaps.py`. `navigation.py` and `sources.py` own network policy. `scoring.py` ranks review candidates.
- `languages.py` and `leadership.py` extract names and roles. `staff.py` checks linked biographies. `resolution.py` resolves identities. `backlog.py` schedules rechecks. `worker.py` persists the evidence.
- [Pilot results](rollout.md#ranked-selection-and-sitemaps) include 24 directory checks and a separate French and German test. Five sitemap attempts supplied no extra rosters. Five same-employer roles were corroborated in the separate test. The original 24-hour run used older code. Do not mix those samples or restart the run.
- With requirements-directory.txt installed, the last test baseline was 227 tests each on SQLite and PostgreSQL. Use SQLite for local development. PostgreSQL tests need an isolated test instance.
- Sitemap diagnostics and legacy-row handling are implemented. See [status fields](rollout.md#sitemap-status). The [source review](source-review.md) reports 10,820 ROR website hosts absent from the partial OSM sample. These are offline counts. Never interpret the difference as verified leads.
- The [directory pilot](source-review.md#ror-and-overture-pilot) produced 10,456 ROR candidates and 385 Berlin and 62 Boston-area Overture candidates. The offline plan worked in each directory. No professional yields have been measured from these samples.
- `directory.py` builds isolated snapshots. `overture.py` projects Places fields from a single shard. `coverage.py` compares snapshots and summarizes private trial ledgers. Keep accepted identities separate from directory candidates.

## Next task — matched trial design

Build a deterministic offline sampler in `excerpt/coverage.py` with synthetic tests in `tests/test_coverage.py`. Start with equal-sized disjoint groups by reviewed metro and sector, reserving shared hosts separately. Report unmatched rows and insufficient strata. ROR coordinates cluster at locality centers and ROR company type alone cannot establish sector. Require a reviewed mapping. Do not equate coordinates with precise offices or fabricate sector matches. See the [comparison design](source-review.md#proposed-comparison).

Then connect trial logging to the existing approval and identity resolution paths using synthetic attempts. Count failed domains, elapsed worker time and API costs. Reject duplicate attempt IDs on replay. No real publisher checks until the samples and permissions have been reviewed.

## Later work, in order

3. Extend conservative, exact bilingual job-title mappings from observed examples. Require negative tests for different seniority, business units, historical appointments and ambiguous names.
4. Use `excerpt.compare` on a reviewed sample of public JavaScript-dependent pages. Only add a self-hosted renderer if it produces incremental evidence at acceptable CPU and memory cost.
5. Design fair scheduling from measured accepted profiles, freshness and cost. Reserve a share for new sources. Defer model-based parsing until it beats a held-out deterministic baseline.

For a small model, request a single test and the smallest fix per turn. Inspect the diff after every turn. If a tool cannot run, record that limitation instead of assuming a pass.
