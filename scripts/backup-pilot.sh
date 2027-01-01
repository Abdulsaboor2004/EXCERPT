#!/usr/bin/env bash
# Private rotating logical dumps for the local pilot only.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
dir=data/phase13/backups
mkdir -p "$dir"
exec 9>"$dir/.lock"
flock -n 9
tmp=$(mktemp -d "$dir/.incomplete.XXXXXXXX")
for db in excerpt excerpt_staff excerpt_discovery excerpt_trials; do
  available=$(df -Pk "$dir" | awk 'END{print $4}')
  required=$(docker exec excerpt-db-1 psql -XAt -U excerpt -d "$db" -c "SELECT pg_database_size(current_database())/1024")
  (( available > 2097152 + required )) || { echo "Insufficient space for backup" >&2; exit 1; }
  docker exec excerpt-db-1 pg_dump -U excerpt -Fc "$db" > "$tmp/$db.dump"
  docker exec -i excerpt-db-1 pg_restore --list < "$tmp/$db.dump" >/dev/null
done
(cd "$tmp" && sha256sum ./*.dump > SHA256SUMS)
mv -T "$tmp" "$dir/$(date -u +%Y%m%dT%H%M%SZ)"
mapfile -t copies < <(find "$dir" -mindepth 1 -maxdepth 1 -type d -name '????????T??????Z' | sort -r)
for old in "${copies[@]:3}"; do
  [[ -f "$old/SHA256SUMS" ]] || continue
  rm -- "$old"/{excerpt,excerpt_staff,excerpt_discovery,excerpt_trials}.dump "$old/SHA256SUMS"
  rmdir "$old"
done
