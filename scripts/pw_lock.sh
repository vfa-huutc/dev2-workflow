#!/usr/bin/env bash
# Run a command while holding the workspace's local-stack lock:  pw_lock.sh <WS> <command…>
# One local stack (DB, stubs, fake clock) serves every Playwright process, so the authoring dry runs of parallel agents
# and the official run's chunks take turns instead of seeding over each other. Exit code = the command's.
# A lock whose holder is gone (killed with -9) is taken over.
set -uo pipefail
WS=${1:?WS}; shift
[[ $# -gt 0 ]] || { echo "usage: pw_lock.sh <WS> <command…>" >&2; exit 1; }
LOCK="$WS/qa/.stack-lock"
until mkdir "$LOCK" 2>/dev/null; do
  holder=$(cat "$LOCK/pid" 2>/dev/null || true)
  if [[ -n "$holder" ]] && ! kill -0 "$holder" 2>/dev/null &&
     [[ "$(cat "$LOCK/pid" 2>/dev/null)" == "$holder" ]]; then rm -rf "$LOCK"; continue; fi
  sleep 2
done
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT
"$@"
