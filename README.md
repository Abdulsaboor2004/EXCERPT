# EXCERPT

A self-hosted Python backend for importing professional records, tracking employment changes, and delivering structured business signals to a separate CRM. **Pilot release 0.1.0** runs without a cloud account, GPU, paid search provider or browser. The bundled demo is offline and synthetic.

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
