# Data and worker contract

## Inputs

Each TOML source needs a stable ID, a driver, path, purpose-specific scope, permission note, and authority from 1 to 100. Check the intended use with the publisher first. A note is documentation, not an automatic license check. Set `every_seconds` to 60 or more. The default is one day. Replace completed files atomically. Local paths resolve against the configuration directory.

The [validated input models](../excerpt/contracts.py) define accepted fields. Unknown fields fail validation. JSON Lines accepts a single UTF-8 object per line up to 64 KiB. Every row needs a company ID, an HTTP(S) evidence URL and a timezone-aware observation time. Never include secrets, cookies, tracking tokens or personal information in URLs. Use a safe reference to a private evidence record where appropriate.

| Scope | Row kind | Required information and behavior |
|---|---|---|
| profiles | profile | Stable person ID, name, company name, domain, sector, country and title. Start and end dates are optional ISO dates. Location, seniority, industry, work email and business phone are optional. See [examples](../examples/profiles.jsonl). |
| enrichment | enrichment | Existing person and current employer IDs. Fill missing work channels only. See [supplement](../examples/more.jsonl). |
| signals | event | Immutable event ID per source, event type in `signal`, and the time of occurrence in `observed`. The company must exist. Include a person ID for individual events. See [example](../examples/signals.jsonl). |
| intent | event | Separate customer database, explicit `intent_connected = true`, known person and matching current employer. Use approved first-party events only. |
| verification | verification | Exact existing person, employer, channel and value, plus a trusted result of verified or bounced. Use a separate, controlled feed. |

Example verification result from a synthetic provider

```json
{"kind":"verification","person":"demo:1","company":"demo:river","channel":"email","value":"alex@example.com","result":"verified","observed":"2026-02-10T00:00:00Z","url":"https://crm.example.com/evidence/1"}
```

Email syntax and phone numbering-plan checks give **valid**. Only a matching external report can give **verified**. That status falls back to valid after `verification_days` (90 by default). A bounce removes and blocks the normalized value for the same person. Invalid channels are discarded while usable fields are retained. A row with a bad channel counts under skipped or partial. No mailbox probing or automatic email generation occurs.

Use stable, globally namespaced IDs across feeds. Identical IDs are treated as the same entity. Reconcile publishers' ID namespaces before ingestion. A shared domain, similar name or shared switchboard is insufficient to identify a person. City offices share one company-country record. IDs for subsidiaries remain separate. Current role selection uses the latest dated open employment, then authority, observation date and a stable tie-breaker. An undated role can be filled later. An omitted end date is not proof that a historical job ended.

For conflicting profile fields one point of operator-set authority offsets one day of recency. This is a heuristic, not a calibrated probability. The compact evidence table records the winning citation for names, locations, roles and channels. Organization metadata uses the most recent profile update. No full-page archives or raw rejection payloads are written. Keep a separate protected audit trail if required.

## Drivers

- `jsonl` reads the normalized contract from disk. The importer checkpoints byte positions and recognizes changed input by size and modification time. Do not edit inputs mid-run.
- `html` reads a local JSON-LD page like [the synthetic example](../examples/team.html). `https` fetches one configured public staff page and its robots policy. Set the mapped organization and use publisher-stable identifiers. This narrow parser expects Person → EmployeeRole → Organization. It does not crawl links or execute browser scripts. Missing robots rules due to fetch failure, redirects, nonpublic addresses, oversized responses and detected challenges stop collection. Configure one page per host.
- `wikidata` reads a saved [Wikidata EntityData JSON snapshot](https://www.wikidata.org/wiki/Wikidata:Data_access). For [this example](../examples/wikidata.toml), save the [single example entity](https://www.wikidata.org/wiki/Special:EntityData/Q7426870.json) at `data/Q7426870.json` and choose a separate database. Use `excerpt --config examples/wikidata.toml run`. Only mapped P39 positions with explicit P2389 organization links and precise P580 dates are accepted. The file stays local. No claims are made about comprehensive staff coverage.
- To add a driver, publish a Python entry point in the `excerpt.sources` group. The entry name is the TOML driver. Its class receives a Source, exposes a stable string fingerprint, and implements `rows(start)` yielding a strictly increasing integer resume position and row dictionary. Plugins run trusted code with the worker's permissions. Review code before installation. Never install untrusted plugins.

## Scoring and deletion

Each signal type contributes its largest recent weight multiplied by 2 raised to the negative age in half-lives. Ten half-lives is the cutoff. Default half-life is 14 days. Profile completeness and seniority are separate factors. The score caps at 100. Change weights in TOML and restart the worker or query process. Inspect the returned factors. Historical signals remain in storage even when they no longer affect scores.

A CRM should identify its own authorized events before ingestion. An unidentified visit stays outside person-level scoring. PostHog can supply [identified events](https://posthog.com/docs/product-analytics/identify) through a separate bridge. Disabling intent excludes those factors from scoring but does not erase existing events.

Use the suppression command with a canonical ID. It stores a deterministic digest for replay protection. Treat that digest as sensitive. Also update aliases, upstream files, exported copies, caches and backups under your retention policy. This worker cannot revoke copies already delivered to external systems.
