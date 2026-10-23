#!/usr/bin/env bash
# Run: bash tests/test_pw_lock.sh — pw_lock.sh serialises commands, passes the exit code, takes over a dead holder's lock.
set -u
here=$(cd "$(dirname "$0")/.." && pwd); ws=$(mktemp -d); mkdir "$ws/qa"; trap 'rm -rf "$ws"' EXIT
fail=0
for n in 1 2 3; do
  "$here/scripts/pw_lock.sh" "$ws" bash -c "echo start $n >> '$ws/log'; sleep 0.3; echo end $n >> '$ws/log'" &
done
wait
# every start is followed by its own end: no two commands held the stack at once
paste -d' ' - - < "$ws/log" | awk '$2 != $4 { bad = 1 } END { exit bad }' || { echo "FAIL: commands overlapped"; cat "$ws/log"; fail=1; }
[[ ! -e "$ws/qa/.stack-lock" ]] || { echo "FAIL: lock left behind"; fail=1; }
"$here/scripts/pw_lock.sh" "$ws" bash -c 'exit 7'; [[ $? == 7 ]] || { echo "FAIL: exit code not passed"; fail=1; }
mkdir "$ws/qa/.stack-lock"; echo 999999 > "$ws/qa/.stack-lock/pid"  # holder killed with -9
out=$(perl -e "alarm 10; exec @ARGV" "$here/scripts/pw_lock.sh" "$ws" echo took-over 2>&1) && [[ "$out" == took-over ]] || { echo "FAIL: dead holder's lock not taken over"; fail=1; }
[[ $fail == 0 ]] && echo ok
exit $fail
