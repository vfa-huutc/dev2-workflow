#!/usr/bin/env bash
# dev2-workflow db.migrate for apps that ship their own migrate/seed commands (Go, Rails, Laravel, Prisma, Django …):
# fresh local DB from qa/docker-compose.db.yml, then config db.migrate_cmds (run in repos.be). Reads dev2-workflow.config.json:
#   repos.be, db.app_env, db.compose (WS-relative), db.migrate_cmds ["go run ./cmd/migrate", "go run ./cmd/seeder"]
set -euo pipefail
WS="$(cd "$(dirname "$0")/.." && pwd)"
cfg() { python3 -c "import json,sys;c=json.load(open('$WS/dev2-workflow.config.json'));v=eval('c'+sys.argv[1]);print('\n'.join(v) if isinstance(v,list) else v)" "$1"; }
REPO="$(cfg "['repos']['be']")"; ENVF="$WS/$(cfg "['db']['app_env']")"; COMPOSE="$WS/$(cfg "['db']['compose']")"
set -a; . "$ENVF"; set +a
for h in "${DB_HOST:-}" "${DATABASE_HOST:-}"; do  # refuse anything not local (extend if the app names its host differently)
  [[ -z "$h" || "$h" == localhost || "$h" == 127.0.0.1 ]] || { echo "refusing non-local DB host: $h" >&2; exit 1; }
done
docker compose -f "$COMPOSE" down -v >/dev/null 2>&1 || true   # this project's own compose project: fresh every run
docker compose -f "$COMPOSE" up -d --wait
cd "$REPO"
while IFS= read -r c; do [[ -n "$c" ]] && { echo "+ $c"; bash -c "$c"; }; done <<< "$(cfg "['db']['migrate_cmds']")"
echo "MIGRATED_AT=$(date '+%Y-%m-%d %H:%M:%S') BE=$(git -C "$REPO" rev-parse --short HEAD)"
