# PostgreSQL lead store

The CLI uses PostgreSQL by default. EXCERPT stores normalized professionals, employment history, time-limited evidence, signals, queues and suppression entries together. PostgreSQL supports the foreign keys, transactions and concurrent worker leases these updates need. A document store or graph service would add another copy to synchronize. Neither is required.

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

Set a private `EXCERPT_POSTGRES_PASSWORD` environment variable before first boot, then run `docker compose up -d --build`. The worker waits for a healthy PostgreSQL 16 instance. The database uses a named volume and publishes no port. Run `docker compose exec worker python -m excerpt status` to check the demo. The sample is for local development. Previously created SQLite volumes remain untouched.

## Import an existing snapshot

Stop writers and create a consistent SQLite backup using SQLite's backup command. Include outstanding WAL changes. Never copy a live database file by itself. Use an empty PostgreSQL database reserved for this import.

```sh
sqlite3 data/staff.sqlite ".backup 'data/staff-backup.sqlite'"
EXCERPT_DATABASE_URL=postgresql:///empty_staff python -m excerpt.migrate data/staff-backup.sqlite
EXCERPT_DATABASE_URL=postgresql:///empty_staff python -m excerpt --config examples/staff.toml status
```

The importer reads the snapshot in read-only mode. It checks table names, columns, references and leases, locks the destination tables, inserts batches of 500 in dependency order and verifies counts before committing. It refuses nonempty destinations and incompatible releases. Only aggregate counts are printed. Verify suppression counts and role evidence in the new store before changing the worker URL. Keep the backup private. For rollback, leave workers stopped and point them at the unchanged original store.

SQLite remains available by explicit URL for compatibility and tests. Bulk directory files, qualification scratch files and offline benchmarks still use their previous file formats. They are outside the lead-store migration. Capacity at 250 million professionals has not been measured.
