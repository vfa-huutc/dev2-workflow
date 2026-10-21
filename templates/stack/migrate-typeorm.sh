#!/usr/bin/env bash
# dev2-workflow db.migrate for Node + TypeORM apps (source = migrate): fresh local DBs on the shared stack + LocalStack,
# schema synced from the app's own entities (sync-schema.ts drops and recreates this project's databases).
# Workspace lives OUTSIDE the repo; nothing is written into it. Reads dev2-workflow.config.json:
#   repos.be, db.app_env (local env file), db.config_module (TypeORM options module, e.g. src/configs/db/msSql)
set -euo pipefail
WS="$(cd "$(dirname "$0")/.." && pwd)"
cfg() { python3 -c "import json,sys;c=json.load(open('$WS/dev2-workflow.config.json'));print(eval('c'+sys.argv[1]))" "$1"; }
REPO="$(cfg "['repos']['be']")"; ENVF="$WS/$(cfg "['db']['app_env']")"; MOD="$(cfg "['db']['config_module']")"
# Node version the project declares (engines / .nvmrc / Dockerfile / CI) — config "node": "24" → ~/.nvm/versions/node/v24.*
use_node() {
  [[ -z "${1:-}" ]] && return 0
  local dir; dir=$(ls -d "$HOME"/.nvm/versions/node/v"$1".*/bin 2>/dev/null | sort -V | tail -1)
  [[ -n "$dir" ]] || { echo "Node $1 not found under ~/.nvm/versions/node — install it (nvm install $1)" >&2; exit 1; }
  export PATH="$dir:$PATH"
}
use_node "$(cfg "['db'].get('node','')")"
cd "$WS"
set -a; . "$ENVF"; set +a
docker compose -p qa --env-file "$WS/../_stack/stack.env" -f "$WS/../_stack/docker-compose.yml" up -d --wait  # shared stack
export REPO_DIR="$REPO" DB_CONFIG_MODULE="$MOD" NODE_PATH="$REPO/node_modules" TS_NODE_PROJECT="$REPO/tsconfig.json"
"$REPO/node_modules/.bin/ts-node" -r tsconfig-paths/register --transpile-only qa/db/sync-schema.ts
if [[ -f qa/db/extra-ddl.sql ]]; then  # tables the code reaches by raw SQL only (no entity)
  docker exec -i qa-mssql /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -P "$MSSQL_SA_PASSWORD" -C -b -I -d "${EXTRA_DDL_DB:-$RDS_DATABASE}" < qa/db/extra-ddl.sql
fi
node qa/db/localstack-init.cjs
echo "MIGRATED_AT=$(date '+%Y-%m-%d %H:%M:%S') BE=$(git -C "$REPO" rev-parse --short HEAD)"
