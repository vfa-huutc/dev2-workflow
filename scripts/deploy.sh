#!/usr/bin/env bash
# Deploy a static report to Cloudflare Pages under the VFA org account, then prove Access protects it.
#   deploy.sh <report_dir> <pages_project> <vfa_account_id> [branch]
# ONE Pages project per client project (config.cloudflare.pages_project, e.g. qa-report-robo-batch), shared by every
# feature and run; each run is a preview deployment on branch <feature>-<run> inside it — never a new project per run.
# Exit codes: 1 usage/deploy error, 2 wrong Cloudflare account, 3 report reachable without Access.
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

# 1. Only ever deploy as the VFA org account.
WHO=$("${WRANGLER[@]}" whoami 2>&1 || true)
if ! grep -q "$ACCOUNT" <<<"$WHO"; then
  echo "STOP: logged-in Cloudflare user has no access to VFA account $ACCOUNT." >&2
  echo "Run: npx wrangler login (with your @vitalify.asia account), then retry." >&2
  exit 2
fi

# 2. Create the Pages project on first use. The list is a │-table: split cells into lines and match the exact name,
#    so project "qa" is not satisfied by an existing "qa-report-x".
if ! "${WRANGLER[@]}" pages project list 2>/dev/null | tr -s '│ ' '\n' | grep -qxF "$PROJECT"; then
  "${WRANGLER[@]}" pages project create "$PROJECT" --production-branch main
fi

deploy() {  # deploy <dir> <branch> -> prints the deployment URL
  local out url
  out=$("${WRANGLER[@]}" pages deploy "$1" --project-name "$PROJECT" --branch "$2" --commit-dirty=true 2>&1) || { echo "$out" >&2; return 1; }
  url=$(grep -Eo "https://[A-Za-z0-9.-]+\.${PROJECT}\.pages\.dev" <<<"$out" | tail -1)
  [[ -n "$url" ]] || { echo "could not find deployment URL in wrangler output" >&2; return 1; }
  echo "$url"
}

protected() {  # only proven protection passes: a redirect to Cloudflare Access login, or 401/403
  local code loc
  sleep 5
  read -r code loc < <(curl -s -o /dev/null -w '%{http_code} %{redirect_url}\n' "$1/" || echo "000 -")
  if [[ "$code" =~ ^30[1-8]$ && "$loc" == *cloudflareaccess.com* ]] || [[ "$code" == "401" || "$code" == "403" ]]; then
    echo "OK protected (HTTP $code) $1"
    return 0
  fi
  if [[ "$code" == "200" ]]; then
    echo "FAIL: $1 is publicly readable (HTTP 200). Cloudflare Access is not protecting preview URLs." >&2
  else
    echo "FAIL: could not prove $1 is behind Cloudflare Access (HTTP $code${loc:+, redirect $loc})." >&2
  fi
  echo "Fix Access (README: 'Cloudflare Access setup'), then re-run." >&2
  return 1
}

# 3. Prove Access works with an empty placeholder BEFORE any report content goes up.
PROBE=$(mktemp -d); echo '<!doctype html><title>access check</title>' > "$PROBE/index.html"
PURL=$(deploy "$PROBE" access-check) || exit 1
protected "$PURL" || exit 3

# 4. Deploy the report as a preview branch (one URL per run) and check it too.
URL=$(deploy "$DIR" "$BRANCH") || exit 1
protected "$URL" || { echo "Do not share this link." >&2; exit 3; }
echo "REPORT_URL=$URL"
