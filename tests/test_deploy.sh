#!/usr/bin/env bash
# Run: bash tests/test_deploy.sh — deploy.sh guards with a fake wrangler and fake curl results (no network, no deploy).
set -u
here=$(cd "$(dirname "$0")/.." && pwd); tmp=$(mktemp -d)
cat > "$tmp/wrangler" <<'W'
#!/usr/bin/env bash
case "$*" in
  *whoami*) echo "│ VFA DevOps │ 68ade6e915535e84a24015c51b90317b │";;
  *"project list"*) printf '│ Project Name │ Project Domains       │ Git Provider │ Last Modified │\n│ qa-report-x  │ qa-report-x.pages.dev │ No           │ 1 day ago     │\n';;
  *"project create"*) touch "$(dirname "$0")/created-$4";;
  *"pages deploy"*) echo "Deployment complete! https://abc.qa-report-x.pages.dev";;
esac
W
chmod +x "$tmp/wrangler"; mkdir "$tmp/rep"; echo x > "$tmp/rep/index.html"
fail=0
check() {  # check <curl result> <account> <project> <expected exit>
  sed "s|WRANGLER=(npx --yes wrangler@4.147.0)|WRANGLER=($tmp/wrangler)|; s|sleep 5|:|; s#curl -s -o /dev/null -w '%{http_code} %{redirect_url}\\\\n' \"\$1/\" || echo \"000 -\"#echo \"$1\"#" \
    "$here/scripts/deploy.sh" > "$tmp/d.sh"
  bash "$tmp/d.sh" "$tmp/rep" "$3" "$2" feat-run1 >/dev/null 2>&1; rc=$?
  [[ $rc == "$4" ]] || { echo "FAIL: curl='$1' account=$2 project=$3 → exit $rc, want $4"; fail=1; }
}
A=68ade6e915535e84a24015c51b90317b
check "302 https://vfa.cloudflareaccess.com/login" $A qa-report-x 0
check "403 -" $A qa-report-x 0
check "200 -" $A qa-report-x 3
check "000 -" $A qa-report-x 3
check "302 https://evil.example/login" $A qa-report-x 3
check "302 https://vfa.cloudflareaccess.com/login" 000wrong qa-report-x 2
check "302 https://vfa.cloudflareaccess.com/login" $A qa-report-run-20261021 1
# the create step runs only when the EXACT name is missing from the (table-formatted) list: "qa" is not "qa-report-x"
check "302 https://vfa.cloudflareaccess.com/login" $A qa 1   # created, then exit 1: the fake deploy URL is not *.qa.pages.dev
[[ ! -e "$tmp/created-qa-report-x" ]] || { echo "FAIL: existing project qa-report-x was created again"; fail=1; }
[[ -e "$tmp/created-qa" ]] || { echo "FAIL: project qa was not created (name matched as a prefix of qa-report-x)"; fail=1; }
rm -rf "$tmp"; [[ $fail == 0 ]] && echo ok; exit $fail
