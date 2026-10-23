#!/usr/bin/env bash
# Run: bash tests/test_deploy.sh — deploy.sh guards with a fake wrangler and a fake curl (no network, no deploy).
set -u
here=$(cd "$(dirname "$0")/.." && pwd); tmp=$(mktemp -d)
cat > "$tmp/wrangler" <<'W'
#!/usr/bin/env bash
case "$*" in
  *whoami*) echo "│ VFA DevOps │ 68ade6e915535e84a24015c51b90317b │";;
  *"project list"*) printf '│ Project Name │ Project Domains       │ Git Provider │ Last Modified │\n│ qa-report-x  │ qa-report-x.pages.dev │ No           │ 1 day ago     │\n';;
  *"project create"*) touch "$(dirname "$0")/created-$4";;
  *"secret put"*) echo "$*=$(cat)" >> "$FAKE_LOG";;
  *"deployment list"*) echo '[{"Branch":"feat-run-20261021-1730","Deployment":"https://d1.qa-report-x.pages.dev"},{"Branch":"access-check","Deployment":"https://p.qa-report-x.pages.dev"}]';;
  *"pages deploy"*) [[ -f functions/_middleware.js ]] || exit 1
    [[ "$*" == *"--branch main"* ]] && rm -rf "$(dirname "$0")/prod" && cp -R "$3" "$(dirname "$0")/prod"
    echo "Deployment complete! https://abc.qa-report-x.pages.dev";;
esac
W
cat > "$tmp/curl" <<'C'
#!/usr/bin/env bash
if [[ " $* " == *" -K - "* ]]; then
  [[ "$(cat)" == "$FAKE_WANT" ]] && echo -n "$FAKE_AUTHED" || echo -n 401
else
  echo -n "$FAKE_ANON"
fi
C
chmod +x "$tmp/wrangler" "$tmp/curl"; mkdir "$tmp/rep"; echo '<h1>r</h1><div class=meta>m</div>' > "$tmp/rep/index.html"; echo css > "$tmp/rep/report.css"
export FAKE_LOG="$tmp/log" FAKE_WANT='user = "qa:p\"w\\x"' PATH="$tmp:$PATH" HOME="$tmp/home"
sed "s|WRANGLER=(npx --yes wrangler@4.147.0)|WRANGLER=($tmp/wrangler)|; s|sleep 5|:|" "$here/scripts/deploy.sh" > "$tmp/d.sh"
ln -s "$here/scripts/pages" "$tmp/pages"; ln -s "$here/scripts/pages_index.py" "$tmp/pages_index.py"; trap 'rm -rf "$tmp"' EXIT
fail=0
check() {  # check <anon code> <authed code> <account> <project> <expected exit> [REPORT_AUTH]
  : > "$FAKE_LOG"
  out=$(FAKE_ANON=$1 FAKE_AUTHED=$2 REPORT_AUTH=${6-'qa:p"w\x'} bash "$tmp/d.sh" "$tmp/rep" "$4" "$3" feat-run1 2>&1); rc=$?
  [[ $rc == "$5" ]] || { echo "FAIL: anon=$1 authed=$2 account=$3 project=$4 → exit $rc, want $5"; fail=1; }
  [[ "$out" != *'p"w'* && "$out" != *'vitalify:production'* ]] || { echo "FAIL: password printed"; fail=1; }  # "@vitalify.asia" in the login hint is not the password
}
secrets() {  # secrets <user> <password> — both set for production and preview by the last check
  local e
  for e in production preview; do
    grep -qxF "pages secret put REPORT_USER --project-name qa-report-x --env $e=$1" "$FAKE_LOG" &&
    grep -qxF "pages secret put REPORT_PASSWORD --project-name qa-report-x --env $e=$2" "$FAKE_LOG" ||
      { echo "FAIL: secrets for $e are not $1:<password>"; fail=1; }
  done
}
A=68ade6e915535e84a24015c51b90317b
check 401 200 $A qa-report-x 0; secrets qa 'p"w\x'
# production = this report (branch main, protected) + runs.html listing the runs (not the probe branch), linked from it
[[ "$out" == *"PRODUCTION_URL=https://qa-report-x.pages.dev"* ]] || { echo "FAIL: no PRODUCTION_URL"; fail=1; }
cmp -s "$tmp/rep/report.css" "$tmp/prod/report.css" || { echo "FAIL: production is not the deployed report"; fail=1; }
grep -q 'href="runs.html">All reports' "$tmp/prod/index.html" || { echo "FAIL: report does not link runs.html"; fail=1; }
grep -q "https://d1.qa-report-x.pages.dev/'>run-20261021-1730" "$tmp/prod/runs.html" && ! grep -q "access-check" "$tmp/prod/runs.html" ||
  { echo "FAIL: runs.html does not list the run"; fail=1; }
check 200 200 $A qa-report-x 3         # public
check 401 401 $A qa-report-x 3         # right password refused
check 403 200 $A qa-report-x 3         # not our middleware
check 000 000 $A qa-report-x 3         # unreachable
check 401 200 000wrong qa-report-x 2
check 401 200 $A qa-report-run-20261021 1
check 401 200 $A qa-report-x 1 "nocolon"  # malformed
FAKE_WANT='user = "vitalify:production"' check 401 200 $A qa-report-x 0 ""  # nothing set → shared default
secrets vitalify production
mkdir -p "$tmp/home/.dev2-workflow/report-auth"; printf 'qa:p"w\\x\n' > "$tmp/home/.dev2-workflow/report-auth/qa-report-x"
check 401 200 $A qa-report-x 0 ""      # the file wins over the default
secrets qa 'p"w\x'
printf 'file:other\n' > "$tmp/home/.dev2-workflow/report-auth/qa-report-x"
check 401 200 $A qa-report-x 0         # REPORT_AUTH wins over the file
secrets qa 'p"w\x'
# the create step runs only when the EXACT name is missing from the (table-formatted) list: "qa" is not "qa-report-x"
check 401 200 $A qa 1                  # created, then exit 1: the fake deploy URL is not *.qa.pages.dev
[[ ! -e "$tmp/created-qa-report-x" ]] || { echo "FAIL: existing project qa-report-x was created again"; fail=1; }
[[ -e "$tmp/created-qa" ]] || { echo "FAIL: project qa was not created (name matched as a prefix of qa-report-x)"; fail=1; }
[[ $fail == 0 ]] && echo ok; exit $fail
