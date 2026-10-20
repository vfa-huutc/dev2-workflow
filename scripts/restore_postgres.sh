#!/usr/bin/env bash
# Fresh-restore a pg_dump file into a local docker container.
#   restore_postgres.sh <container> <dump_path> <db_name>
# Custom/tar format -> pg_restore; plain .sql(.gz) -> psql.
# Prints BACKUP_FINISH_DATE from the archive header ("Archive created at") or the plain dump's
# "Completed on"/"Started on" line, else "unknown". Uses the postgres superuser inside the container.
set -euo pipefail

CONTAINER=${1:?container}; DUMP=${2:?dump_path}; DB=${3:?db_name}
[[ -f "$DUMP" ]] || { echo "dump not found: $DUMP — download the latest dev dump first" >&2; exit 1; }
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || { echo "invalid db name: $DB" >&2; exit 1; }

psql_() { docker exec -i "$CONTAINER" psql -v ON_ERROR_STOP=1 -q -U postgres "$@"; }
psql_ -d postgres -c "DROP DATABASE IF EXISTS \"$DB\" WITH (FORCE);" -c "CREATE DATABASE \"$DB\";"

if head -c 5 "$DUMP" | grep -q PGDMP; then
  IN=/tmp/$(basename "$DUMP")
  docker cp "$DUMP" "$CONTAINER:$IN"
  docker exec "$CONTAINER" pg_restore -U postgres -d "$DB" --no-owner --no-acl "$IN"
  DATE=$(docker exec "$CONTAINER" pg_restore -l "$IN" | sed -n 's/^;[[:space:]]*Archive created at \(.*\)$/\1/p' | head -1)
else
  cat_dump() { if [[ "$DUMP" == *.gz ]]; then gunzip -c "$DUMP"; else cat "$DUMP"; fi; }
  cat_dump | psql_ -d "$DB" >/dev/null
  DATE=$(cat_dump | grep -m1 -E '^-- (Completed|Started) on ' | sed -E 's/^-- (Completed|Started) on //')
fi
echo "restored $(basename "$DUMP") -> $DB"
echo "BACKUP_FINISH_DATE=${DATE:-unknown}"
