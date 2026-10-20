#!/usr/bin/env bash
# Fresh-restore a mysqldump file (.sql or .sql.gz) into a local docker container.
#   restore_mysql.sh <container> <dump_path> <db_name>
# Prints BACKUP_FINISH_DATE from the dump trailer ("-- Dump completed on …"), or "unknown". Needs MYSQL_ROOT_PASSWORD.
set -euo pipefail

CONTAINER=${1:?container}; DUMP=${2:?dump_path}; DB=${3:?db_name}
: "${MYSQL_ROOT_PASSWORD:?set MYSQL_ROOT_PASSWORD}"
[[ -f "$DUMP" ]] || { echo "dump not found: $DUMP — download the latest dev dump first" >&2; exit 1; }
[[ "$DB" =~ ^[A-Za-z0-9_]+$ ]] || { echo "invalid db name: $DB" >&2; exit 1; }

cat_dump() { if [[ "$DUMP" == *.gz ]]; then gunzip -c "$DUMP"; else cat "$DUMP"; fi; }
mysql_() { docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PASSWORD" "$CONTAINER" mysql -uroot "$@"; }

mysql_ -e "DROP DATABASE IF EXISTS \`$DB\`; CREATE DATABASE \`$DB\`;"
cat_dump | mysql_ "$DB"
DATE=$(cat_dump | tail -c 4096 | sed -n 's/^-- Dump completed on \(.*\)$/\1/p' | tail -1)
echo "restored $(basename "$DUMP") -> $DB"
echo "BACKUP_FINISH_DATE=${DATE:-unknown}"
