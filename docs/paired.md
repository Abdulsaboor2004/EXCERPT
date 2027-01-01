# Static and offline browser trial

The 1 January 2027 trial used two separate batches of six and eight company URLs, two workers and 25 HTTPS attempts including robots checks. No credentials, proxies or paid search APIs were needed for collection. Each browser replay used the same permitted response as the static parser. Production still uses static-first fallback. Comparison mode explicitly replays even populated pages to measure differences.

| Page | Static labels | Blood labels | Chromium labels | Eligible bio links |
|---|---:|---:|---:|---:|
| Linear | 19 | error | 19 | 0 |
| Baremetrics | 7 | error | 7 | 0 |
| Fathom Analytics | 0 | 0 | 0 | 0 |

Five redirects, three 404 responses, two challenges and one 403 stopped the other eleven checks. Some stops occurred on robots requests. No accepted professional was inferred. The two Blood errors were recorded as RuntimeError. The 120,000-byte literal input limit is a possible cause. No page sizes were recorded to confirm it. Only one page completed all three paths. This sample cannot rank the browsers.

## Reproduction

Provide a new reviewed staff TOML with an enabled [renderer](renderer.md) and runtime. Check the prior reservations and seven-day cooldown before choosing any new URLs. Use separate companies and keep the private output outside Git.

```sh
python -m excerpt.paired reviewed.toml data/new-comparison.json --workers 2
```

The command accepts up to 12 staff sources and four independent workers. It refuses to overwrite an existing report. Set EXCERPT_DATABASE_URL to a PostgreSQL connection URI to record the results in excerpt_paired_trials. JSON is written first for recovery if the database is unavailable. The comparison stores aggregate counters and reviewed source IDs only. It does not fetch biographies.

## Local deployment

Use Docker Compose with a private environment file containing EXCERPT_POSTGRES_PASSWORD. The override publishes PostgreSQL on loopback only. Keep the password file and backups private.

```sh
docker compose -p excerpt --env-file data/phase13/db.env -f compose.yaml -f compose.local.yaml up -d --wait db
```

The configured pilot uses four databases named excerpt, excerpt_staff, excerpt_discovery and excerpt_trials. The [backup script](../scripts/backup-pilot.sh) targets this installation and keeps three daily sets of logical dumps. Its systemd user timer runs at 02:30 local time when the user manager and Docker socket access are available. Check the timer after reboot. The local copies do not protect against disk failure. Copy verified archives to private independent storage before production.

Atlas holds the review catalog and aggregate results. Local MongoDB exports are point-in-time JSON copies. Atlas managed backups were not enabled. No customer data or leads were copied to Atlas. The source catalog is for review only. An entry is not authorization to crawl its publisher.
