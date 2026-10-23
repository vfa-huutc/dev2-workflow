#!/usr/bin/env bash
# Deploy a static report to Cloudflare Pages under the VFA org account, behind HTTP Basic Auth, then prove the auth works.
#   deploy.sh <report_dir> <pages_project> <vfa_account_id> [branch]
# ONE Pages project per client project (config.cloudflare.pages_project, e.g. qa-report-robo-batch), shared by every
# feature and run; each run is a preview deployment on branch <feature>-<run> inside it — never a new project per run.
# Production (branch main, https://<project>.pages.dev) is replaced by the report just deployed, plus runs.html listing
# every deployed run (scripts/pages_index.py), linked from the report header as "All reports".
# Basic Auth = scripts/pages/functions/_middleware.js, uploaded with every deploy. Its credentials are the Pages secrets
# REPORT_USER / REPORT_PASSWORD, (re)set before each deploy from $REPORT_AUTH, else ~/.dev2-workflow/report-auth/<project>
# (one line "user:password", outside any repo), else the shared default below. Never printed or put on a command line.
# Exit codes: 1 usage/deploy error or malformed credentials, 2 wrong Cloudflare account, 3 Basic Auth check failed.
set -euo pipefail

DIR=${1:?report_dir}; PROJECT=${2:?pages_project}; ACCOUNT=${3:?vfa_account_id}
BRANCH=${4:-run-$(date +%Y%m%d-%H%M)}
if [[ "$PROJECT" =~ (run-|[0-9]{8}) ]]; then
  echo "STOP: '$PROJECT' looks like a run/date name. Use the project's fixed name from config.cloudflare.pages_project;" >&2
  echo "the run goes in the branch argument (e.g. <feature>-<run>)." >&2
  exit 1
fi
BRANCH=$(echo "$BRANCH" | tr '[:upper:]_' '[:lower:]-' | tr -cd 'a-z0-9-' | cut -c1-60)  # valid Pages branch alias
WRANGLER=(npx --yes wrangler@4.147.0)
export CLOUDFLARE_ACCOUNT_ID="$ACCOUNT"

[[ -f "$DIR/index.html" ]] || { echo "no $DIR/index.html — run the report step first" >&2; exit 1; }
DIR=$(cd "$DIR" && pwd)
PAGES=$(cd "$(dirname "$0")/pages" && pwd)  # wrangler runs from here so it uploads ./functions/_middleware.js

DEFAULT_AUTH="vitalify:production"  # shared team default, guessable — a project can override it (README)
AUTH_FILE="$HOME/.dev2-workflow/report-auth/$PROJECT"
AUTH=${REPORT_AUTH:-$(head -n1 "$AUTH_FILE" 2>/dev/null || true)}
if [[ -z "$AUTH" ]]; then
  AUTH=$DEFAULT_AUTH
  echo "NOTE: using the shared default report password (no REPORT_AUTH, no $AUTH_FILE)." >&2
fi
if [[ "$AUTH" != ?*:?* ]]; then
  echo "STOP: report password must be one line 'user:password' (REPORT_AUTH or $AUTH_FILE)." >&2
  exit 1
fi

# 1. Only ever deploy as the VFA org account.
WHO=$("${WRANGLER[@]}" whoami 2>&1 || true)
if ! grep -q "$ACCOUNT" <<<"$WHO"; then
  echo "STOP: logged-in Cloudflare user has no access to VFA account $ACCOUNT." >&2
  echo "Run: npx wrangler login (with your @vitalify.asia account), then retry." >&2
  exit 2
fi

# 2. Create the Pages project on first use, then (re)set the Basic Auth secrets for production and preview.
#    Pages binds secrets at deploy time, so setting them before every deploy also applies a rotated password.
#    The list is a │-table: split cells into lines and match the exact name, so "qa" is not satisfied by "qa-report-x".
if ! "${WRANGLER[@]}" pages project list 2>/dev/null | tr -s '│ ' '\n' | grep -qxF "$PROJECT"; then
  # from $PAGES: its functions/ keeps wrangler on classic Pages (no Pages→Workers delegation)
  (cd "$PAGES" && "${WRANGLER[@]}" pages project create "$PROJECT" --production-branch main)
fi
for env in production preview; do
  printf '%s' "${AUTH%%:*}" | "${WRANGLER[@]}" pages secret put REPORT_USER --project-name "$PROJECT" --env "$env" >/dev/null &&
  printf '%s' "${AUTH#*:}" | "${WRANGLER[@]}" pages secret put REPORT_PASSWORD --project-name "$PROJECT" --env "$env" >/dev/null ||
    { echo "could not set the report secrets ($env)" >&2; exit 1; }
done

deploy() {  # deploy <dir> <branch> -> prints the deployment URL
  local out url
  out=$(cd "$PAGES" && "${WRANGLER[@]}" pages deploy "$1" --project-name "$PROJECT" --branch "$2" --commit-dirty=true 2>&1) || { echo "$out" >&2; return 1; }
  url=$(grep -Eo "https://[A-Za-z0-9.-]+\.${PROJECT}\.pages\.dev" <<<"$out" | tail -1)
  [[ -n "$url" ]] || { echo "could not find deployment URL in wrangler output" >&2; return 1; }
  echo "$url"
}

status() {  # status <url> [with-auth] -> HTTP code; credentials reach curl on stdin (-K -), never on its command line
  if [[ -n "${2:-}" ]]; then
    local esc=${AUTH//\\/\\\\}; esc=${esc//\"/\\\"}
    curl -s -o /dev/null -w '%{http_code}' -K - "$1" <<<"user = \"$esc\"" || echo 000
  else
    curl -s -o /dev/null -w '%{http_code}' "$1" || echo 000
  fi
}

protected() {  # only proven protection passes: 401 without credentials AND 200 with the right ones
  local anon authed i
  for i in {1..36}; do  # a new project's DNS/TLS can take a few minutes: retry while unreachable (000)
    sleep 5
    anon=$(status "$1/"); [[ "$anon" == 000* ]] || break
  done
  authed=$(status "$1/" auth)
  if [[ "$anon" == "401" && "$authed" == "200" ]]; then
    echo "OK protected (HTTP 401 without login, 200 with) $1"
    return 0
  fi
  [[ "$anon" == "401" ]] || echo "FAIL: $1 without credentials → HTTP $anon (want 401). Basic Auth is not protecting it." >&2
  [[ "$authed" == "200" ]] || echo "FAIL: $1 with the report credentials → HTTP $authed (want 200)." >&2
  echo "See README 'Report password (Basic Auth)', then re-run." >&2
  return 1
}

# 3. Prove Basic Auth works with an empty placeholder BEFORE any report content goes up.
PROBE=$(mktemp -d); echo '<!doctype html><title>auth check</title>' > "$PROBE/index.html"
PURL=$(deploy "$PROBE" access-check) || exit 1
protected "$PURL" || exit 3

# 4. Deploy the report as a preview branch (one URL per run) and check it too.
URL=$(deploy "$DIR" "$BRANCH") || exit 1
protected "$URL" || { echo "Do not share this link." >&2; exit 3; }
echo "REPORT_URL=$URL"

# 5. Production = this report (replacing the previous one) + runs.html, the list of every deployed run.
#    The run's own URL above is already published: a production problem is reported, it does not undo it.
IDX=$(mktemp -d); mkdir "$IDX/site"; cp -R "$DIR"/. "$IDX/site/"
if (cd "$PAGES" && "${WRANGLER[@]}" pages deployment list --project-name "$PROJECT" --environment preview --json) > "$IDX/deployments.json" 2>/dev/null &&
   python3 "$(dirname "$0")/pages_index.py" "$IDX/deployments.json" "$IDX/site" "$PROJECT" >/dev/null; then
  python3 -c "import sys;p=sys.argv[1];s=open(p).read();open(p,'w').write(s.replace('<div class=meta>','<p class=hint><a href=\"runs.html\">All reports of this project</a></p><div class=meta>',1))" "$IDX/site/index.html"
else
  echo "WARN: could not list the project's runs; production gets this report without runs.html." >&2
fi
if PURL_MAIN=$(deploy "$IDX/site" main); then
  protected "$PURL_MAIN" || { echo "Production is not protected — do not share https://$PROJECT.pages.dev." >&2; exit 3; }
  echo "PRODUCTION_URL=https://$PROJECT.pages.dev"
else
  echo "WARN: could not update production; the run's report above is deployed." >&2
fi
