#!/usr/bin/env bash
# Start one app of the project against the local stack.  qa/start-app.sh <name>   (name = key in config.start_apps)
# config.start_apps.<name> = {"repo": "/abs/repo", "env": "qa/<app>.local.env", "cmd": "./node_modules/.bin/nest start",
#   "health": "http://localhost:3010/…", "restore": ["src/app/graphql/graphql.schema.ts"], "clock": true}
# Logs to qa/run-<name>.log. Files the app regenerates on boot ("restore") are put back once it is up, so the repo stays clean.
set -euo pipefail
WS="$(cd "$(dirname "$0")/.." && pwd)"; NAME=${1:?app name}
get() { python3 -c "import json,sys;a=json.load(open('$WS/dev2-workflow.config.json'))['start_apps']['$NAME'];v=a.get(sys.argv[1],'');print(' '.join(v) if isinstance(v,list) else v)" "$1"; }
# Node version the project declares (engines / .nvmrc / Dockerfile / CI) — config "node": "24" → ~/.nvm/versions/node/v24.*
use_node() {
  [[ -z "${1:-}" ]] && return 0
  local dir; dir=$(ls -d "$HOME"/.nvm/versions/node/v"$1".*/bin 2>/dev/null | sort -V | tail -1)
  [[ -n "$dir" ]] || { echo "Node $1 not found under ~/.nvm/versions/node — install it (nvm install $1)" >&2; exit 1; }
  export PATH="$dir:$PATH"
}
use_node "$(get node)"
REPO="$(get repo)"; ENVF="$WS/$(get env)"; CMD="$(get cmd)"; HEALTH="$(get health)"; RESTORE="$(get restore)"; CLOCK="$(get clock)"
dirty_before=""
for f in $RESTORE; do dirty_before+="$(git -C "$REPO" status --porcelain -- "$f")"; done
(
  for _ in $(seq 1 120); do curl -s -o /dev/null "$HEALTH" && break; sleep 2; done
  if [[ -z "$dirty_before" && -n "$RESTORE" ]]; then git -C "$REPO" checkout -- $RESTORE; fi
) &
cd "$REPO"
set -a; . "$ENVF"; set +a
if [[ "$CLOCK" == "True" || "$CLOCK" == "true" ]]; then
  export QA_CLOCK_FILE="$WS/qa/clock.json" NODE_OPTIONS="--require $WS/qa/fake-clock.cjs ${NODE_OPTIONS:-}"
fi
exec bash -c "$CMD" > "$WS/qa/run-$NAME.log" 2>&1
