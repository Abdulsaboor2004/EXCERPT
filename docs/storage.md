# Storage and US imports

MongoDB stores US company observations, pending enrichment and a private view of corroborated employment. PostgreSQL retains transactional evidence, identity resolution, suppression and worker leases. DuckDB holds rebuildable regional snapshots. Rebuild these from source files in fresh roots. Do not rename an older database or mix snapshot formats. No historical data is migrated automatically.

## Native installation

With a PostgreSQL server and a role allowed to create databases, run these once. The defaults use the current database role and local socket. The demo, staff and discovery paths are separate.

```sh
createdb excerpt
createdb excerpt_staff
createdb excerpt_discovery
python -m excerpt run
python -m excerpt status
```

Set `EXCERPT_DATABASE_URL` to select an existing dedicated database instead. A value such as `postgresql://worker@db.example.com/tenant1` overrides all config-specific database defaults for that process. Supply credentials through the local PostgreSQL password file or the deployment secret manager. Use a separate database per customer. Never share a demo database with production collection.

## Compose

Set a private `EXCERPT_POSTGRES_PASSWORD` environment variable before first boot, then run `docker compose up -d --build`. The worker waits for a healthy PostgreSQL 16 instance. The database uses a named volume and publishes no port. Run `docker compose exec worker python -m excerpt status` to check the demo. The sample is for local development.

## Local MongoDB setup on Linux

1. In Atlas, select the project and cluster. [Create a database user](https://www.mongodb.com/docs/atlas/security-add-mongodb-users/) with the built-in `readWrite` role scoped to `excerpt`. Use a separate account from your Atlas login.
2. [Allow your current public IP](https://www.mongodb.com/docs/atlas/security/ip-access-list/) in the project. Update this entry if your ISP changes your address.
3. In [Connect → Drivers](https://www.mongodb.com/docs/atlas/connect-your-application/), select Python and copy the connection string. Replace the placeholders locally. [Percent-encode reserved characters](https://www.mongodb.com/docs/manual/reference/connection-string-formats/) in the username and password. Preserve the generated hostname, authentication database and query options. EXCERPT selects `excerpt` in code.
4. From the repository root in Bash, run `source scripts/mongo-env.sh`. Paste the URI at the hidden prompt. This checks connectivity and collection listing without writing data, then exports `EXCERPT_MONGODB_URI` only for this shell and its children. Use `unset EXCERPT_MONGODB_URI` to clear it.
5. Optional persistence on a private machine: run `source scripts/mongo-env.sh --save` instead. This replaces the local URI only after validation. It stores plaintext with owner-only permissions under `$XDG_CONFIG_HOME/excerpt/mongodb-uri` (default `~/.config/excerpt/mongodb-uri`). In each new terminal, run `source scripts/mongo-env.sh --load` from the project root. Keep shell tracing disabled. Containers and services require their own secret configuration.

Check an existing environment with `.venv/bin/python -m excerpt.mongo_check`. A passing check establishes read access only. It does not start a worker or sync. Only run `mongo-sync` against the intended private staff database.

## US imports

Set `EXCERPT_MONGODB_URI` privately in the worker environment. Use a separate MongoDB deployment per installation with access limited to the `excerpt` database. The Atlas chat connection does not set this variable. Never paste a URI into a ticket, command argument or commit.

```sh
python -m excerpt.us_import catalog sources.csv
python -m excerpt.us_import companies companies.csv
python -m excerpt.us_import osm data/osm/north-america_us_delaware.osm.pbf
python -m excerpt.us_import portfolio https://example.com/portfolio --reviewed
```

The default prints aggregate validation counts. Add `--write` to insert into MongoDB. Streaming imports may commit a prefix on failure. Replaying skips existing keys and preserves queue progress. Only use a trusted regional Geofabrik extract with its original filename. The region gives evidence of a US office, not headquarters or an employee's location.

- Catalog CSV requires `Directory_URL`. It creates `directory_review` entries without contacting publishers. URLs establish neither permission nor geography.
- Company CSV requires `company_name,website,country,source_url` and accepts optional `attribution`. Use explicit US country codes and public HTTPS URLs. Structured portfolios support JSON-LD ItemList organizations with an explicit US address. Review terms before fetching. Robots, redirects, challenges and byte limits apply.
- `us_company_candidates` keeps one observation per US domain and source URL. Multiple observations can support one employer. No company row establishes a person's employment.

After reviewing an employer, run `python -m excerpt.us_queue --reviewed-domain example.com`. Each invocation processes one due candidate, with a seven-day per-domain cooldown. Unresolved candidates retain missing fields. A matched team page goes to staff review. Check the official URL and organization before configuring the staff source.

## Staff publication

Add `profile_sitemap = true` under a reviewed staff source's `[sources.organization]` to check one declared same-host XML sitemap when no attributed biography link exists. A map read uses one biography slot. At least two slots are required. The worker tries unique exact name slugs under team, people, leadership, staff or bio paths. It never constructs URLs. Agreement still requires the independent biography check.

```sh
excerpt --config examples/staff.toml mongo-sync
```

Run after the staff worker completes and after any deletion reconciliation. Use the same database settings for suppression. The command publishes US employment with matching, current staff evidence and pending contact needs to `us_employment`. It omits raw HTML and contact values. Readers must filter `expires_at` against UTC now because MongoDB TTL cleanup is asynchronous. The first version scans US employment and suppression rows. Measure sync cost before scaling. PostgreSQL and MongoDB commits are separate. If MongoDB is unavailable, suppression commits locally and the next sync reapplies deletions. Keep publication private and pause readers until reconciliation succeeds.
