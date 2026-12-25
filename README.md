# EXCERPT

A self-hosted Python backend for importing professional records, tracking employment changes, and delivering structured business signals to a separate CRM. **Pilot release 0.1.0** runs without a cloud account, GPU, paid search provider or browser. The bundled demo is offline and synthetic.

[Pilot source rankings and OSINT coverage](SOURCE-REPORT.md) · [Credits and licenses](CREDITS.md) · [Third-party notices](THIRD-PARTY-NOTICES.txt)

## Run locally

From a checkout with Python 3.12 and virtual environment support, run these commands in the repository root.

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
| `excerpt inspect demo:1` | Show current role, recent score factors, history, citations and missing fields. |
| `excerpt export > data/results.jsonl` | Stream one current profile per line. Keep exports private. |
| `excerpt suppress demo:1` | Delete that person's profile, roles, contacts, citations and personal signals. Block reimport by that ID. |

The search grammar accepts `[find] <title substring> in <country code> [with email]`. This is a constrained operator query. It does not run generated SQL or an LLM.

## Connect your own storage

SQLite defaults to `data/excerpt.sqlite` under the working directory. Use a **separate database per customer and for the demo**. Supply `EXCERPT_DATABASE_URL` through the environment to select a different database. For example, use `sqlite:///data/pilot.sqlite` for a second local database or `postgresql://user@host/database` for PostgreSQL with credentials supplied securely. Use a dedicated schema and least-privileged account. The engine creates tables on first use. There is no automatic migration of existing tables.

Initialize one process first. For parallel collection, launch additional workers with the same PostgreSQL database, source IDs, settings and immutable inputs. Each worker leases a separate source. Partition large feeds into independent files before scheduling. SQLite is intended for one process. The power setting changes the batch size from 20 to 100 or 400, in low, balanced and high modes respectively. Low mode pauses briefly after each full batch. It does not change publisher access rules.

Docker users can run `docker compose up -d --build` and `docker compose exec worker python -m excerpt status`. The example uses a persistent volume, one CPU, a 512 MiB limit and restart-on-exit supervision. Stop with `docker compose down`. No ports are published.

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

The example configuration uses `data/discovery.sqlite` unless you explicitly set `EXCERPT_DATABASE_URL`. Use the same config for every operation. Stop with Ctrl+C. No background service is installed. Keep snapshots, reviews, exports and databases private. Suppression prevents database reimport by person ID. Apply removal and retention rules to local source snapshots, review files and prior exports separately.

**Data credits and limits.** [Wikidata structured data](https://www.wikidata.org/wiki/Wikidata:Data_access) is available under CC0. EXCERPT normalizes company, industry and [CEO statements](https://www.wikidata.org/wiki/Property:P169). It extracts and normalizes homepage hosts from the [CNCF Cloud Native Landscape](https://github.com/cncf/landscape#license), licensed alternatively under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It excludes generated Crunchbase data, logos and third-party metadata. The catalog is used for matching only. Retain applicable attribution when sharing derived data. Company pages provide role evidence. Publication does not establish marketing permission or contact deliverability.

This pilot covers selected technology sectors, English labels and up to 200 matching companies per query. It stops on empty or capped results rather than treating them as a complete refresh. It does not infer company contacts, job start dates, intent or automatic outreach permission. Check the local summary for counts before relying on a new source.

## Bring a source

Start with [the demo configuration](examples/demo.toml) and [the ingestion contract](docs/contract.md). Source providers, contact verification services, CRM integrations and data rights are separate from the engine. No real contact database ships with this repository.

- Load authorized JSON Lines files, issuer-provided structured staff pages or a narrowly mapped Wikidata snapshot.
- Import public events and optional identified first-party engagement through separate input scopes. Customer activity is disabled by default.
- Apply expiry to third-party verification evidence, queue missing fields, retain compact citations and calculate explainable scores on read.
- Use the JSON Lines output or a read-only database connection from a separate application. No sending, CRM UI, billing, hosted directory or automatic visitor identification is included.

## Development

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check excerpt tests
```

Set `EXCERPT_TEST_POSTGRES` to a disposable PostgreSQL connection URL to exercise the same suite there. Tests create and drop isolated schemas. See [design and limits](docs/design.md) before planning a deployment.

## License

EXCERPT is source-available under the [PolyForm Shield License 1.0.0](LICENSE). The license restricts competing products and services, including free substitutes. Noncompeting commercial use is possible under its terms. Source publishers and dependencies retain their own terms.
