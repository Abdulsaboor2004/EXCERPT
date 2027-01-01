# EXCERPT handoff

This is a portable project brief for a fresh coding session. Open the repository root with OpenCode. It reads [project instructions](https://opencode.ai/docs/instructions/) from AGENTS.md. Ollama supplies the model. It has no prior chat history and needs an agent with file tools to work with the checkout.

## Current state

The first milestone is reliable, low-cost unattended collection. The long-term target is 250 million distinct professionals with employment evidence. A raw label, email or duplicate job never counts toward that target. Keep the engine usable on a small Linux PC. No new subscriptions, GPUs or proxy networks are needed for the next task.

- Directory imports live in `excerpt/companies.py` and `regions.py`. The OSM and Geofabrik directory is separate from the professional database.
- `selection.py` ranks recorded hosts. `qualify.py` matches employers and tries navigation, then `sitemaps.py`. `navigation.py` and `sources.py` own network policy. `scoring.py` ranks review candidates.
- `languages.py` and `leadership.py` extract names and roles. `staff.py` checks linked biographies. `resolution.py` resolves identities. `backlog.py` schedules rechecks. `worker.py` persists the evidence.
- [Pilot results](rollout.md#ranked-selection-and-sitemaps) include 24 directory checks and a separate French and German test. Five sitemap attempts supplied no extra rosters. Five same-employer roles were corroborated in the separate test. The original 24-hour run used older code. Do not mix those samples or restart the run.
- Use an isolated PostgreSQL test instance. Directory tests run on DuckDB.
- Sitemap diagnostics and legacy-row handling are implemented. See [status fields](rollout.md#sitemap-status). The [source review](source-review.md) reports 10,820 ROR website hosts absent from the partial OSM sample. These are offline counts. Never interpret the difference as verified leads.
- The [directory pilot](source-review.md#ror-and-overture-pilot) produced 10,456 ROR candidates and 385 Berlin and 62 Boston-area Overture candidates. The offline plan worked in each directory. No professional yields have been measured from these samples.
- `directory.py` builds isolated snapshots. `overture.py` projects Places fields from a single shard. `coverage.py` compares snapshots and summarizes private trial ledgers. Keep accepted identities separate from directory candidates.
- [Matched offline plans](source-review.md#matched-offline-plans) balance reviewed metro and sector groups. Shared hosts are removed using full snapshot membership. The ledger rejects replayed attempt IDs when supplied. The sampler has now run with reviewed metro and sector labels.
- [Trial logging and comparison](trials.md) are implemented in `trials.py`, `worker.py`, `coverage.py` and the CLI. Trial tags are optional. Matched plans need existing reviewed staff mappings. Candidate labels, linked roles, checked biographies, corroborated observations and accepted people have separate counts. Whole-title matching now covers 15 role families.
- [Qualification loss analytics and accuracy](qualification.md) live in `losses.py` and `accuracy.py`. Three of six real domains matched, one supplied a roster and none supplied eligible biography links. There was no paired staff comparison. ESCO preferred-label recall reached 20/35 after tuning, but the separate alternate-label evaluation found 21/185.
- [Separate benchmark](rollout.md#separate-24-hour-run-on-2829-december-2026) started on 28 December at 14:39:03 UTC with a frozen 47ac41d runtime and a private queue of 288 previously untested hosts. Leave it untouched. The first run completed all 288 checks, matched 59 employers and found five rosters with 34 labels.
- [Selection and layout changes](rollout.md#selection-and-extraction-checks-on-28-december) use country and sector outcomes and link eligibility. The separate 12-site pilot found two labels and zero eligible biography links. The standalone Firecrawl component recovered links on synthetic fixtures. No real-world rendering gain has been demonstrated. No renderer is needed for ordinary use.

## Next task — benchmark review and comparable cohorts

Read the private benchmark status after 29 December 2026 at 14:39:03 UTC. Confirm the process has stopped before copying the qualification ledger. Report attempts, missed slots, employer matches, rosters, candidate roles, eligible links where measured, latency and access stops. Avoid inferring accepted professionals from these counts. Keep the two sample populations and code revisions separate. Reserve all prior pilot and benchmark hosts before new trials.

Evaluate the revised selector against a frozen baseline on separate, matched samples with equal request budgets. Include the number of eligible biography links per checked domain. Log new and lost links in aggregate when testing extraction on the same HTML. Never export names or page bodies into the report.

## Latest development and next checks

[Field checks and operating instructions](field-checks.md) cover the three-directory planner, accessible profile labels, offline Playwright replay, the Dutch and Polish benchmark and opt-in staff scheduling. The current free pilot used 28 distinct employer hosts apart from the active benchmark. The last reservation file on the pilot machine is `data/phase8/reserved-all.json`. Exclude these hosts from new samples and respect publisher stops. Keep private working files out of Git.

1. Check link recall on independently reviewed card layouts. The earlier experimental parser missed 15 possible destinations recovered by the old rules on Improving. The new [offline regression checks](field-checks.md#inline-biographies-and-link-regression-checks) fix several layouts and the comparison tool’s handling of www hosts. Recheck only after cooldown and permission review. Also check Unanet’s explicit biography links when eligible. Compare the same HTML in memory against 505e3cc and discard it. Confirm names and titles before counting any employment.
2. Expand the matched sample. Nine Berlin attempts yielded two employer matches, no rosters and no staff comparison. Keep observed access stops. Measure marginal yield and cost before enabling rendering or adaptive ordering in continuous collection.
3. Freeze the 57 additional ESCO alternatives as evaluation data. Two matched. Before adding more equivalents, review ambiguous job scopes and obtain a separate validation sample. Maintain role levels, units and geographical scope.

For a small model, request a single test and the smallest fix per turn. Inspect the diff after every turn. If a tool cannot run, record that limitation instead of assuming a pass.

Conservative anti-bot interstitial detection is now shared by `sources.py`, `render.py` and `compare.py` (`challenged()`), so challenge pages stop as `challenge` instead of being parsed.

## Biography handoff

`biographies.py` merges same-page evidence with existing labels. `staff.py` validates profile destinations, then still requires a separate agreeing page. `qualify.py`, `compare.py` and `losses.py` expose counts for inline biographies and link outcomes. The synthetic comparison retained six established destinations, recovered 11 targeted cases and rejected all 14 negative cases. The [31 December live checks](field-checks.md#berlin-technology-comparison-and-biography-checks-on-31-december-2026-utc) found 34 candidate labels and no eligible links on eight readable pages. The separate 36-host directory trial produced 33 DNS failures and three access stops. No source ranking is supported.

Use the latest private reservations at `data/phase11/reserved-all.json` on the pilot machine. The [100-company trial](field-checks.md#berlin-it-trial-and-profile-controls) found 16 matches, six rosters and 57 labels but zero eligible links. The resolver classified 60 failures as no address. Two separate profile controls matched after improving the marked profile article rule. They are development cases outside the commercial cohort.

Next, split invalid destinations into aggregate reason codes without storing URLs. One roster supplied 34 of 35 invalid destinations. Obtain independent commercial controls with known same-host links and visible biography text. Compare matchers on the same publisher-permitted input after the seven-day cooldown. Confirm the precise last request time for each host before fetching. Track gained and lost links, outcomes and inline counts separately. Keep only aggregate results and do not restart or modify any benchmark.

[GitHub Actions](../.github/workflows/tests.yml) runs lint, formatting and isolated DuckDB, MongoDB and PostgreSQL tests on push, pull request and manual dispatch. Live collection stays separate. See [request accounting](trials.md#request-accounting) for DNS, traffic and yield fields.

## On-demand company research

See [research](research.md) for the isolated CLI. A live two-source run returned ten Common Crawl releases and one exact Gazette reference. Stretto returned 403. The archive query stopped at robots. Offline Playwright added one synthetic label to a comparison, with no employment writes. Directory snapshots and case references remain separate from ingestion.

## PostgreSQL and isolated browser handoff

Use [the storage guide](storage.md) for PostgreSQL defaults and MongoDB publication. The demo and staff databases must remain separate. Never migrate a live benchmark. The [browser guide](renderer.md) covers static-first operation, opt-in Blood, isolated Chromium fallback and comparison metrics. Report failed tools, actual fallback paths and unverified modes explicitly. Preserve the worker caps and prioritize matching evidence over label counts.

The local pilot launcher is `data/phase12/excerpt`. It now connects to the Docker PostgreSQL service. The earlier native cluster has been removed after backup and restore. Use `data/phase12/excerpt --config data/phase12/staff.toml status` to inspect the separate staff store. Its opt-in profile selects emulated Blood and deterministic Chromium rotation. No employer requests run during status. No production data has been migrated.

Next test Docker and the isolated CDP sidecar on a compatible CPU. Collect a publisher-approved live control for inline hydration. If the operator supplies the Hoop Interactive PDF, review its links via [the local PDF catalog reader](research.md#pdf-source-catalogs). Stretto stopped at HTTP 403. Keep protected sites and case details out of automated lead collection.

## Docker pilot

See [paired trial](paired.md) for real results and storage. The two private phase13 batches have already run. Reserve all fourteen hosts during cooldown. Next distinguish oversized Blood input from other runtime errors and test smaller permitted controls. Confirm the backup timer and Docker permissions before another campaign. Keep the Atlas source catalog separate from evidence.

## Phase 14

See [large-page replay, registry imports and pilot](phase14.md). Respect the seven-day cooldown for the six hosts in the private phase14 plan. Prioritize independent roster controls with actual same-host biographies. Record rejected destination categories before broadening extraction. Validate the two registry adapters with authorized snapshots before scaling. Keep a demo separate from collection.

## US directory and roster milestone

Follow [the storage guide](storage.md) for new imports and publication. A cached Delaware extract produced 61 candidate observations and 56 domains. A catalog of 275 URLs passed syntax checks only. Synthetic tests recovered an unlinked role through a declared sitemap and rejected disagreement. Measure incremental corroborated people against the same permitted US rosters before expanding volume. No measured live employment uplift yet. Preserve publisher cooldowns and avoid publishing private identifiers.

## MongoDB setup and unlinked tables

Use [local setup](storage.md#local-mongodb-setup-on-linux) for the hidden Bash prompt and read-only probe. An eight-region US dry run validated 964 source observations across 866 domains after one duplicate. Separate Playwright and Puppeteer replays each recovered the same synthetic rich-text table label. The parser now honors explicit table headers over generic row fallback. Next measure independently corroborated roles on permitted US controls. Keep directory approval and source eligibility separate from URL validation.
