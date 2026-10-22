#!/usr/bin/env bash
# Run: bash tests/test_deploy.sh — deploy.sh guards with a fake wrangler and a fake curl (no network, no deploy).
set -u
here=$(cd "$(dirname "$0")/.." && pwd); tmp=$(mktemp -d)
cat > "$tmp/wrangler" <<'W'
#!/usr/bin/env bash
case "$*" in
  *whoami*) echo "│ VFA DevOps │ 68ade6e915535e84a24015c51b90317b │";;
  *"project list"*) echo "qa-report-x";;
  *"secret put"*) echo "$*=$(cat)" >> "$FAKE_LOG";;
  *"pages deploy"*) [[ -f functions/_middleware.js ]] || exit 1; echo "Deployment complete! https://abc.qa-report-x.pages.dev";;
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
chmod +x "$tmp/wrangler" "$tmp/curl"; mkdir "$tmp/rep"; echo x > "$tmp/rep/index.html"
export FAKE_LOG="$tmp/log" FAKE_WANT='user = "qa:p\"w\\x"' PATH="$tmp:$PATH" HOME="$tmp/home"
sed "s|WRANGLER=(npx --yes wrangler@4.147.0)|WRANGLER=($tmp/wrangler)|; s|sleep 5|:|" "$here/scripts/deploy.sh" > "$tmp/d.sh"
ln -s "$here/scripts/pages" "$tmp/pages"; trap 'rm -rf "$tmp"' EXIT
fail=0
check() {  # check <anon code> <authed code> <account> <project> <expected exit> [REPORT_AUTH]
  : > "$FAKE_LOG"
  out=$(FAKE_ANON=$1 FAKE_AUTHED=$2 REPORT_AUTH=${6-'qa:p"w\x'} bash "$tmp/d.sh" "$tmp/rep" "$4" "$3" feat-run1 2>&1); rc=$?
  [[ $rc == "$5" ]] || { echo "FAIL: anon=$1 authed=$2 account=$3 project=$4 → exit $rc, want $5"; fail=1; }
  [[ "$out" != *'p"w'* ]] || { echo "FAIL: password printed"; fail=1; }
}
A=68ade6e915535e84a24015c51b90317b
check 401 200 $A qa-report-x 0
grep -c 'secret put REPORT_PASSWORD --project-name qa-report-x --env preview=p"w\\x$' "$FAKE_LOG" | grep -q 1 \
  && grep -q 'REPORT_USER --project-name qa-report-x --env production=qa$' "$FAKE_LOG" || { echo "FAIL: secrets not set for both envs"; fail=1; }
check 200 200 $A qa-report-x 3         # public
check 401 401 $A qa-report-x 3         # right password refused
check 403 200 $A qa-report-x 3         # not our middleware
check 000 000 $A qa-report-x 3         # unreachable
check 401 200 000wrong qa-report-x 2
check 401 200 $A qa-report-run-20261021 1
check 401 200 $A qa-report-x 1 ""      # no credentials anywhere
mkdir -p "$tmp/home/.dev2-workflow/report-auth"; printf 'qa:p"w\\x\n' > "$tmp/home/.dev2-workflow/report-auth/qa-report-x"
check 401 200 $A qa-report-x 0 ""      # credentials from the file
[[ $fail == 0 ]] && echo ok; exit $fail
