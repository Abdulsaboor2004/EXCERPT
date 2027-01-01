# Large roster replay and company sourcing

## Replay

Blood previously rejected every literal HTML input above 120,000 bytes before starting. For larger approved pages Docker and emulation now supply a JSON-encoded document to Blood's stdin evaluator in the same isolated environment. Above 1,040,000 encoded bytes, gzip and base64 keep compressible markup within Blood's 1 MiB script limit. An incompressible script above that limit reports OverflowError in paired trials and remains eligible for Chromium fallback. Size, timeout and final location checks still apply. This mode rewrites a blank document at the original base URL. It can differ from a network navigation. External scripts remain blocked.

Local QEMU tests recovered an inline JavaScript mutation at 125,000, 525,000 and 1,500,000 bytes of synthetic padding. The original trial omitted response sizes, so this does not prove why each earlier page failed. New comparisons record response bytes.

Biography links may lose a leading current-directory marker, surrounding spaces, explicit default HTTPS port and simple UTM source, medium or campaign fields. Other queries, fragments, traversal and host changes remain disallowed. Existing ambiguity and biography checks still determine employment.

## Source review

Run `python -m excerpt.catalog data/phase13/mongo-source_catalog.json` with the local Atlas export. The ranked list is for choosing investigations. Existing imports for Overture and OpenStreetMap are first, followed by Norway and France because they publish bulk company data. Other rows use category priors and a small public directory bonus. Ties sort by domain and ID. The list has no measured yield or permission guarantee.

## Import local snapshots

Use permitted official snapshots. The Norway API check stopped at a redirect and the French search check at a 404. Neither triggered alternate requests. The adapters were tested on synthetic data. Install requirements-directory.txt for streaming JSON. The following commands count eligible records without writing.

```sh
python -m excerpt.registries brreg data/entities.json.gz --release 2026-12-01
python -m excerpt.registries sirene data/StockUniteLegale.zip --release 2026-12-01
```

Use the actual release date. Add `--write` and set EXCERPT_DATABASE_URL to a separate PostgreSQL target to upsert registry_candidates by source and registration number. The first 1,000 qualifying records are considered by default, up to 100,000 with --limit. This bounded sample neither deletes previous rows nor reconciles a full snapshot. Norway requires AS or ASA and filters listed winding-up flags. France requires open diffusion, active status and a legal category in the 5xxx range. No websites are guessed. Never treat these records as people or jobs.

## Worker benchmark

Nine runs of the offline demo used separate PostgreSQL schemas on one Docker server. Every run completed four source jobs, two people, three employments and two signals. Median wall time including CLI startup was 2.306 seconds with one process, 3.508 with two and 3.788 with four. Startup costs dominate this small test. This checks local concurrency, not multi-machine capacity.

## Public demo recommendation

Use an Azure Container App for the UI and query API with minimum zero replicas, a small maximum and a budget alert. Serve only a curated snapshot. Keep the collector in a separate scheduled job or on the existing machine. Verify a visitor identity, then atomically reserve one of two lifetime prompts in PostgreSQL per account before any paid work. Use independent idempotency keys, a global daily budget, a short timeout and up to three company results per prompt. Return only organization, industry, country and citation. Omit personal details, arbitrary URL fetches, exports and raw HTML. Anonymous cookies alone cannot enforce a per-person quota. No deployment or credit expenditure is part of this recommendation.

## Live check on 1 January 2027

Two concurrent workers made 12 requests across six new hosts. On Help Scout (672,244 bytes), all three methods returned eight labels with no eligible biography links. On 10up and Harvest all three completed with zero labels. Railsware returned an unsupported response encoding on HTTP 200. Toggl redirected and Four Kitchens returned 404. No employment was accepted. Aggregate observations are saved in the Docker trial store.
