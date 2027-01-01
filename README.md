# EXCERPT

A self-hosted Python backend for importing professional records, tracking employment changes, and delivering structured business signals to a separate CRM. **Pilot release 0.1.0** runs without a cloud account, GPU, paid search provider or browser. The bundled demo is offline and synthetic.

[Pilot source rankings and OSINT coverage](SOURCE-REPORT.md) · [Credits and licenses](CREDITS.md) · [Third-party notices](THIRD-PARTY-NOTICES.txt)

## Run locally

With Python 3.12 and a local PostgreSQL role, [prepare the demo database](docs/storage.md) using `createdb excerpt`. Run the following commands in the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
excerpt run
excerpt status
excerpt find "find founder in US with email"
excerpt inspect demo:1
```

On Windows create the environment with `py -3.12 -m venv .venv` and activate with `.venv\Scripts\Activate.ps1` in PowerShell. Alternatively install `requirements.txt` and use `python -m excerpt` from the repository root.

The first demo produces **2 people, 2 companies, 3 country records, 3 employments, 2 valid contacts, 2 signals and 1 open enrichment request**. The synthetic roster includes two intentionally malformed channels. The valid fields survive and the supplement supplies a missing phone. A second run before the scheduled time does no work.

| Command | Effect |
|---|---|
| `excerpt --config examples/demo.toml --power low watch` | Poll for due sources every five seconds. Stop with Ctrl+C. |
| `excerpt --config your.toml run` | Process currently due work and exit. Use the same config for every command on that database. |
| `excerpt status` | Show counts, source failures, next run times and committed progress. Times are UTC epoch seconds. |
| `excerpt research "Example PLC"` | [Company directories, official notices and scoped search links](docs/research.md). Offline unless explicitly enabled. |
| `excerpt inspect demo:1` | Show current role, recent score factors, history, citations and missing fields. |
| `excerpt export > data/results.jsonl` | Stream one current profile per line. Keep exports private. |
| `excerpt suppress demo:1` | Delete that person's profile, roles, contacts, citations and personal signals. Block reimport by that ID. |

The search grammar accepts `[find] <title substring> in <country code> [with email]`. This is a constrained operator query. It does not run generated SQL or an LLM.

## Connect your own storage

[PostgreSQL is the default lead store](docs/storage.md). The local databases are `excerpt`, `excerpt_staff` and `excerpt_discovery`. Create them before use or set `EXCERPT_DATABASE_URL` for a dedicated target. Keep demo and customer data separate. An explicit SQLite URL remains available for compatibility. The [snapshot importer](docs/storage.md#import-an-existing-snapshot) requires an empty PostgreSQL destination.

Partition large feeds into independent files before scheduling. See [parallel workers and metrics](#run-parallel-workers-and-measure-yield) for worker limits and database requirements.

Set a private `EXCERPT_POSTGRES_PASSWORD` first. Docker users can run `docker compose up -d --build` and `docker compose exec worker python -m excerpt status`. The example uses a persistent volume, one CPU, a 512 MiB limit and restart-on-exit supervision. Stop with `docker compose down`. No ports are published.

## Discover real executive roles

Use Python 3.12 and install the current requirements in your virtual environment. This workflow needs no API keys. Discovery is separate from the synthetic demo.

```sh
python -m pip install -r requirements.txt
python -m excerpt.discovery
python -m excerpt.discovery --offline
```

The first command after setup downloads a public technology vendor catalog, runs two bounded Wikidata queries and checks configured employer rosters. The second replays the private evidence without network traffic. Use one collector per snapshot directory.

### Automatic employment checks

In [the discovery config](examples/discovery.toml), `[sources.organization.leadership]` maps an employer domain to an HTTPS leadership page or homepage. Include the domain in the catalog or supplementary domains. Only companies with an eligible Wikidata candidate and a unique domain mapping enter this pilot. A homepage allows one same-host navigation link to a team, leadership or about page. A direct URL avoids that lookup. Remove the leadership table to use manual reviews alone.

The collector checks robots rules for each path and limits requests to four concurrent hosts, one roster per host and 32 domains per configuration. It skips redirects, challenges, blocked pages and oversized responses. It processes static HTML and JSON-LD, without JavaScript or logins. A challenge result means a CAPTCHA marker was present, which can also occur in a form. Each page result, including failures, is cached for 24 hours.

- `data/discovery/team.jsonl` contains extracted name and role pairs with employer, URL, timestamp and evidence status. Treat `employer_only` as a candidate. Counts refer to roles. No stable person ID is assigned solely from a name.
- `data/discovery/leadership.json` holds the latest compact observations and page digests. HTML is discarded. `summary.json` gives fetch and reconciliation counts. `candidates.jsonl` distinguishes automated checks from final decisions.
- Automatic promotion requires exactly one matching CEO on a configured employer page, an unambiguous normalized name and country, and an eligible Wikidata CEO claim. Both observations must be less than seven days old. This is corroboration of public claims. The two publishers may rely on the same original announcement. Other titles remain in the roster for enrichment.
- Explicit rejections and conflicting CEO evidence block promotion. Valid manual confirmations remain in effect for 30 days unless contradicted. A new automatic match can renew an expired approval. Observations do not imply contact deliverability, a job change date or a right to contact someone.

Run `excerpt --config examples/discovery.toml watch` for daily checks and imports while the process is running. Run `excerpt --config examples/discovery.toml export` for a fresh export. The discovery module alone refreshes evidence files. Import is a separate scheduled step, and refreshing evidence can temporarily hide changed rows until the next import.

### Manual review

1. Open `data/discovery/candidates.jsonl` locally. The collector checks for a best-ranked CEO statement without an end date, excludes recorded deaths and company dissolutions, and groups duplicate company–person pairs. A country is a company country, not the person's residence. A catalog match alone cannot establish a current job.
2. Check the employer's public leadership page or a current announcement. Confirm the exact person, organization and role. For example, substitute the actual IDs, evidence URL and two-letter company country in the commands below. Use `--co-ceo` for a shared CEO role. Reject conflicting records with `--reject` in place of `--confirm`. Leave uncertain rows pending.
3. Run the due importer. Matching approvals and automatically corroborated roles become profiles. New decisions after a completed import take effect on the next due run. An expired or rejected review is excluded from fresh exports even while the original database row remains for history.

```sh
python -m excerpt.discovery --confirm wd:Q100 wd:Q101 --country US --url https://example.com/leadership
python -m excerpt --config examples/discovery.toml run
python -m excerpt --config examples/discovery.toml status
python -m excerpt --config examples/discovery.toml export > data/discovery/professionals.jsonl
python -m excerpt --config examples/discovery.toml watch
```

The example configuration uses `postgresql:///excerpt_discovery` unless you explicitly set `EXCERPT_DATABASE_URL`. Use the same config for every operation. Stop with Ctrl+C. No background service is installed. Keep snapshots, reviews, exports and databases private. Suppression prevents database reimport by person ID. Apply removal and retention rules to local source snapshots, review files and prior exports separately.

**Data credits and limits.** [Wikidata structured data](https://www.wikidata.org/wiki/Wikidata:Data_access) is available under CC0. EXCERPT normalizes company, industry and [CEO statements](https://www.wikidata.org/wiki/Property:P169). It extracts and normalizes homepage hosts from the [CNCF Cloud Native Landscape](https://github.com/cncf/landscape#license), licensed alternatively under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It excludes generated Crunchbase data, logos and third-party metadata. The catalog is used for matching only. Retain applicable attribution when sharing derived data. Company pages provide role evidence. Publication does not establish marketing permission or contact deliverability.

This pilot covers selected technology sectors, English labels and up to 200 matching companies per query. It stops on empty or capped results rather than treating them as a complete refresh. It does not infer company contacts, job start dates, intent or automatic outreach permission. Check the local summary for counts before relying on a new source.

## Regional discovery, team pages and sustained testing

[Compare two or three directories](docs/trials.md#two-directory-sampling-without-ror) with up to three concurrent hosts. The [100-company field report](docs/field-checks.md#berlin-it-trial-and-profile-controls) separates DNS failures, candidate labels and verified roles. EXCERPT can recognize visible inline biographies and check marked profile articles with repeated page titles. A same-page biography alone cannot verify employment.

[Regional rollout and benchmark instructions](docs/rollout.md) cover the 100-entry manifest, automatic employer qualification, multilingual team-page scoring, sales and engineering checks, cross-company identity matching and the 24-hour measurement process.

[Import ROR and Overture Places](docs/source-review.md#reproduce-locally) with optional DuckDB, fsspec and ijson readers. Each source gets a separate SQLite directory. Compare website coverage with `python -m excerpt.coverage --snapshots ROR_ROOT OVERTURE_ROOT`. See the [Berlin and Boston results](docs/source-review.md#ror-and-overture-pilot), [offline trial metrics](docs/source-review.md#trial-ledger), [OSM comparison](docs/source-review.md#offline-coverage-audit) and [sitemap diagnostics](docs/rollout.md#sitemap-status).

[Measure qualification losses and title accuracy](docs/qualification.md) with `python -m excerpt.losses` and `python -m excerpt.accuracy`. The report separates missing domains, cooldowns, access stops, employer matches, rosters and accepted people.

[Field checks and setup](docs/field-checks.md) cover three-way ROR, Overture and OSM comparisons, accessible biography links, isolated JavaScript replay, independent Dutch and Polish title evaluation and the optional `adaptive_staff` scheduler. Static collection still runs without browser dependencies or API keys.

[Compare employment verification](docs/trials.md) with `trial-check`, `trial-run`, `trial-report` and `trial-export`. The staff worker records opted-in attempts automatically and compares literal and translated titles on the same pages. Only aggregate results belong in public reports.

The [selection and extraction checks](docs/rollout.md#selection-and-extraction-checks-on-28-december) cover nested cards, embedded team labels and a local rendering experiment. Use `python -m excerpt.compare` with saved Firecrawl v2 HTML to measure added role labels and eligible biography links separately. No browser is required for the default pipeline.

Preview the ranked queue offline with `python -m excerpt.qualify --limit 10 plan`. [Selection, sitemap discovery and bilingual verification](docs/rollout.md#ranked-selection-and-sitemaps) describe the limits and measurements. For local coding agents, see [project guidance](AGENTS.md) and the [next development task](docs/next.md).

Directory qualification accepts up to two HTTPS redirects within the recorded domain and its exact www alias. The staff worker still requires direct links. Review the [ranking rules and pilot results](docs/rollout.md#multilingual-discovery) before selecting rosters. Run `excerpt --config examples/roles.toml status` to inspect pending biography checks. The queue persists across restarts and shares the existing per-employer request budget.

## Discover company websites in bulk

[All 147 API listings were screened](docs/api-audit.md). Two duplicate entries led to one usable dataset. EXCERPT can stream regional [Geofabrik extracts](https://download.geofabrik.de/) of [© OpenStreetMap contributors’ data](https://www.openstreetmap.org/copyright) into a separate directory. No subscription or API key is required.

```sh
umask 077
python -m pip install -r requirements-bulk.txt
python -m excerpt.companies --region europe/liechtenstein --country LI
python -m excerpt.companies --region europe/luxembourg --country LU
python -m excerpt.companies --region north-america/us/district-of-columbia --country US
python -m excerpt.companies --export > data/osm/candidates.jsonl
```

Use a **single-country region** and its two-letter code. The operator supplies the country. Explicitly conflicting address tags are dropped. Each download is limited to 128 MiB by default. Check available disk and publisher sizes before increasing `--max-mib`. Files are cached for a day. Add `--pbf /path/to/region.osm.pbf` to process an existing extract offline, including a larger file. The region key controls which previous observations are replaced. Failed or empty imports leave the previous region intact.

The SQLite view `candidates` in `data/osm/companies.sqlite` keeps one website host per country after removing the www prefix. It includes the OSM object link and source region. Filters require a named business office and exclude social links, known noncommercial tags, names and domains including .org. This can miss legitimate companies and still let irrelevant ones through. Multiple employers can share a host. Review candidates before adding any employer to [the staff configuration](examples/staff.toml). Bulk import never starts a crawl.

Keep the OSM directory and attribution separate. The [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/) applies to the underlying database. Preserve attribution and review applicable share-alike obligations before distributing or publicly using derivatives.

## Check non-CEO employment and shared company contacts

[Optional isolated roster rendering](docs/renderer.md) uses Blood Browser on eligible empty JavaScript shells. Chromium fallback supports Playwright, Puppeteer and Selenium. Static extraction remains enabled by default.

Review the employer URLs and allowed uses before running. Leave `EXCERPT_DATABASE_URL` unset for the separate local `postgresql:///excerpt_staff` database. Keep the same configuration for all commands.

```sh
umask 077
excerpt --config examples/staff.toml run
excerpt --config examples/staff.toml export > data/staff.jsonl
excerpt --config examples/staff.toml company-contacts
excerpt --config examples/staff.toml metrics
```

Each staff source maps one employer to its own HTTPS roster. The driver checks robots rules, pins the public address and paces same-host requests. It follows neither redirects nor login challenges. A daily budget of 0–12 biography links rotates across successful runs. The default is six. Use `watch` in place of `run` for scheduled refreshes. Keep a roster small enough to cover it within seven days.

- The parser reads cards, tables, definition lists, split labels, Schema.org Person microdata and JSON-LD. It recognizes English executive, founder, director, manager, sales and engineering titles. It skips ambiguous links, historical labels and CEO claims in the staff flow.
- A profile needs a unique name and link, a matching biography heading and a matching adjacent title. Only a small list of title aliases is normalized. Both pages are from **one employer**. The export includes the roster URL, biography URL and basis for the match. IDs use the employer, name and biography URL. A changed URL can create a second ID. The staff worker can link profiles across employers with corroborating structured evidence. See [identity resolution](docs/rollout.md#identity-resolution).
- The active export excludes missing or conflicting roles after a completed check. Unchanged deferred roles retain their original expiry. If the whole roster fails, existing evidence still expires after seven days. Historical records remain available for inspection. A missing page does not automatically establish a departure.
- The separate company channel feed accepts explicit same-domain shared mailboxes and labeled business phone links. It reports normalized syntax or numbering-plan validity only. Delivery, ownership, consent and bounce rates are untested. It does not infer personal addresses, send messages or attach a switchboard to a person.

## Run parallel workers and measure yield

With a dedicated PostgreSQL database configured, run `excerpt --config examples/staff.toml --power balanced --workers 2 run`. Use `watch` for continuous scheduling. Multiple hosts can share the queue with identical configurations and source inputs. Workers lease different sources. A single roster stays with one worker. SQLite allows one worker. The standalone regional importer runs separately. Use one importer per directory.

Low, balanced and high cap batches at 20, 100 and 400 rows. CPU load and available Linux memory can reduce a batch or add a pause. These are host-level readings. Use process or container limits for hard ceilings. Power settings never relax source limits.

The `metrics` command groups recorded attempts by source. Unique counts include distinct fully accepted profile IDs since instrumentation began, even after evidence expires. Suppression removes the membership. Replays do not increase that count. Enrichment, event and partially accepted rows do not count. Never sum source counts to infer global uniqueness. Elapsed worker time includes network waits. The optional source field `estimated_api_usd` defaults to zero per attempt, including failed attempts. Estimates exclude compute, storage and bandwidth. Idle polls and abruptly terminated attempts are absent. The bulk command reports its own regional counts, elapsed seconds and API cost.

## Bring a source

Start with [the demo configuration](examples/demo.toml) and [the ingestion contract](docs/contract.md). Source providers, contact verification services, CRM integrations and data rights are separate from the engine. No real contact database ships with this repository.

- Load authorized JSON Lines files, issuer-provided structured staff pages or a narrowly mapped Wikidata snapshot.
- Import public events and optional identified first-party engagement through separate input scopes. Customer activity is disabled by default.
- Apply expiry to third-party verification evidence, queue missing fields, retain compact citations and calculate explainable scores on read.
- Use the JSON Lines output or a read-only database connection from a separate application. No sending, CRM UI, billing, hosted directory or automatic visitor identification is included.

## Development

[EXCERPT tests](https://github.com/Abdulsaboor2004/EXCERPT/actions/workflows/tests.yml) runs on pushes and pull requests. To run it again, open **Actions → EXCERPT tests → Run workflow**, choose the branch and click **Run workflow**. The workflow runs Ruff and the synthetic tests with SQLite and a disposable PostgreSQL 16 service. It uses no collector credentials, real leads or live collection tasks.

To run the SQLite checks locally with Python 3.12, use a virtual environment.

```sh
python -m pip install -r requirements-dev.txt -r requirements-directory.txt -r requirements-bulk.txt
python -m pytest -q --tb=short
ruff check excerpt tests
ruff format --check excerpt tests
```

Set `EXCERPT_TEST_POSTGRES` to a disposable PostgreSQL connection URL to exercise the same suite there. Tests create and drop isolated schemas. See [design and limits](docs/design.md) before planning a deployment.

## License

EXCERPT is source-available under the [PolyForm Shield License 1.0.0](LICENSE). The license restricts competing products and services, including free substitutes. Noncompeting commercial use is possible under its terms. Source publishers and dependencies retain their own terms.
