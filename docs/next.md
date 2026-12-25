# EXCERPT handoff

This is a portable project brief for a fresh coding session. Open the repository root with OpenCode. It reads [project instructions](https://opencode.ai/docs/instructions/) from AGENTS.md. Ollama supplies the model. It has no prior chat history and needs an agent with file tools to work with the checkout.

## Current state

The first milestone is reliable, low-cost unattended collection. The long-term target is 250 million distinct professionals with employment evidence. A raw label, email or duplicate job never counts toward that target. Keep the engine usable on a small Linux PC. No new subscriptions, GPUs or proxy networks are needed for the next task.

- Directory imports live in `excerpt/companies.py` and `regions.py`. The OSM and Geofabrik directory is separate from the professional database.
- `selection.py` ranks recorded hosts. `qualify.py` matches employers and tries navigation, then `sitemaps.py`. `navigation.py` and `sources.py` own network policy. `scoring.py` ranks review candidates.
- `languages.py` and `leadership.py` extract names and roles. `staff.py` checks linked biographies. `resolution.py` resolves identities. `backlog.py` schedules rechecks. `worker.py` persists the evidence.
- [Pilot results](rollout.md#ranked-selection-and-sitemaps) include 24 directory checks and a separate French and German test. Five sitemap attempts supplied no extra rosters. Five same-employer roles were corroborated in the separate test. The original 24-hour run used older code. Do not mix those samples or restart the run.
- The last test baseline was 184 tests each on SQLite and PostgreSQL. Use SQLite for local development. PostgreSQL tests need an isolated test instance.

## Next task 1 — explain sitemap outcomes offline

Start with `excerpt/sitemaps.py`, `excerpt/qualify.py` and `tests/test_selection.py`. Work on this task alone.

1. Write a failing synthetic test for an eligible, matched site with no declared XML map. Add a compact `sitemap_outcome` field to qualification details. Distinguish navigation success without trying maps, no eligible declaration, no eligible team URL, map budget exhausted, denied, invalid XML, transport failure, empty candidate page and roster found. Use stable codes. Keep the existing overall status.
2. Count outcomes in `qualify.summary` and show them in `qualify status`. Old JSON rows without the field must remain readable. Distinguish attempted requests from successful XML reads. Do not include raw XML, personal data or individual URLs in aggregate output.
3. Cover a direct map, an index, a loop, an off-host entry, a robots denial, a timeout and a successful roster. Keep the two-map and one-candidate limits and existing host, XML and pacing checks. No extra network requests.
4. Run `.venv/bin/python -m pytest -q tests/test_selection.py --tb=short` first. Then run the full checks in AGENTS.md. Record actual results and update this handoff. Leave a local diff for review.

## Later work, in order

2. Compare the new ranking against earlier sector-only selection using disjoint, region-matched samples. Track yield both with and without the biggest publisher. Count distinct accepted profiles per 100 domains and per worker-hour. A matched name alone is insufficient.
3. Extend conservative, exact bilingual job-title mappings from observed examples. Require negative tests for different seniority, business units, historical appointments and ambiguous names.
4. Use `excerpt.compare` on a reviewed sample of public JavaScript-dependent pages. Only add a self-hosted renderer if it produces incremental evidence at acceptable CPU and memory cost.
5. Design fair scheduling from measured accepted profiles, freshness and cost. Reserve a share for new sources. Defer model-based parsing until it beats a held-out deterministic baseline.

For a small model, request a single test and the smallest fix per turn. Inspect the diff after every turn. If a tool cannot run, record that limitation instead of assuming a pass.
