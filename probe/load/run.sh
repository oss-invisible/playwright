#!/usr/bin/env bash
# run.sh <condition>: the load tests of the package in one condition. Only names of tests and numbers are printed.
set -uo pipefail
set +e
load=(test_load_of_many_browsers_e2e)
rest=(test_an_engine_that_is_killed_ends_the_browser_e2e test_no_first_click_is_lost_while_a_served_browser_serves_many_clients_e2e test_the_ordinary_loads_of_a_page_are_not_held_back_e2e test_the_tap_tells_what_juggler_tells_e2e)
common=(-o addopts= -o junit_family=xunit2 -v -p no:cacheprovider -p no:rerunfailures --timeout 300 --timeout-method thread)
wrap=()
if [ "$RUNNER_OS" != Windows ]; then wrap=(dbus-run-session -- xvfb-run -a -s "-screen 0 1280x1024x24 -noreset"); fi

paths() { local f; for f in "$@"; do printf 'tests/%s.py\n' "$f"; done; }

one() {  # label, minutes, then the arguments of pytest
  local label="$1" minutes="$2" started rc
  shift 2
  started=$(date +%s)
  timeout "$minutes" "${wrap[@]}" python -m pytest "${common[@]}" "$@" --junitxml="$RUNNER_TEMP/$label.xml" > "$RUNNER_TEMP/$label.out" 2>&1
  rc=$?
  echo "RUN $label exit=$rc seconds=$(( $(date +%s) - started )) passed_lines=$(grep -cE 'PASSED' "$RUNNER_TEMP/$label.out")"
  grep -oE '^\[gw[0-9]+\] node down: [A-Za-z ]+|(FAILED|ERROR) +tests/[A-Za-z0-9_./:-]+|\+ Timeout \++' "$RUNNER_TEMP/$label.out" | sort | uniq -c | sed "s/^/OUT $label /"
  if [ -f "$RUNNER_TEMP/$label.xml" ]; then python probe/load/report.py "$RUNNER_TEMP/$label.xml" "$label"; else echo "RUN $label no report"; fi
}

case "$1" in
  crowd)  # the five files at once, as before, with no cap that ends them
    mapfile -t files < <(paths "${load[@]}" "${rest[@]}")
    one crowd 45m "${files[@]}" -m "not wall_clock" -n 4 --dist loadfile --max-worker-restart 0 ;;
  kill14)  # exactly as before: the same with the cap of 14 minutes
    mapfile -t files < <(paths "${load[@]}" "${rest[@]}")
    one kill14 14m "${files[@]}" -m "not wall_clock" -n 4 --dist loadfile --max-worker-restart 0 ;;
  apart)  # the same files on the same machine, one after the other
    mapfile -t files < <(paths "${load[@]}" "${rest[@]}")
    one apart 50m "${files[@]}" -m "not wall_clock" ;;
  hammer)  # the other files at once, and beside them the one-loop test again and again, ours and stock in turns
    python probe/load/stock_one_loop.py
    mapfile -t files < <(paths "${rest[@]}")
    "${wrap[@]}" python -m pytest "${common[@]}" "${files[@]}" -m "not wall_clock" -n 3 --dist loadfile > "$RUNNER_TEMP/crowd.out" 2>&1 &
    behind=$!
    started=$(date +%s)
    for turn in $(seq 1 30); do
      for side in ours stock; do
        file=tests/test_load_of_many_browsers_e2e.py
        if [ "$side" = stock ]; then file=tests/test_probe_stock_one_loop_e2e.py; fi
        alive=no; kill -0 "$behind" 2> /dev/null && alive=yes
        echo "TURN $turn $side crowd_alive=$alive"
        one "$side$turn" 6m "$file::test_browsers_of_one_loop_finish_every_action"
      done
      [ $(( $(date +%s) - started )) -gt 1500 ] && break
    done
    wait "$behind"
    echo "RUN crowd exit=$? passed_lines=$(grep -cE 'PASSED' "$RUNNER_TEMP/crowd.out")"
    grep -oE '(FAILED|ERROR) +tests/[A-Za-z0-9_./:-]+' "$RUNNER_TEMP/crowd.out" | sed "s/^/OUT crowd /" ;;
  downloads)  # the other files at once, and beside them the downloads measure again and again, ours and stock in turns
    cp probe/load/dl_test.py tests/test_probe_dl_e2e.py
    mapfile -t files < <(paths "${rest[@]}")
    "${wrap[@]}" python -m pytest "${common[@]}" "${files[@]}" -m "not wall_clock" -n 3 --dist loadfile --junitxml="$RUNNER_TEMP/crowd.xml" > "$RUNNER_TEMP/crowd.out" 2>&1 &
    behind=$!
    turn=0
    while kill -0 "$behind" 2> /dev/null; do
      turn=$((turn + 1))
      for side in ours stock; do
        PROBE_SIDE="$side" PROBE_TURN="$turn" timeout 15m "${wrap[@]}" python -m pytest -o addopts= -s -q -p no:cacheprovider -p no:rerunfailures tests/test_probe_dl_e2e.py > "$RUNNER_TEMP/dl.out" 2>&1
        rc=$?
        grep -aoE 'DL (ours|stock) .*' "$RUNNER_TEMP/dl.out" | grep -viE 'juggler|chrome://|resource://' | sed -E 's/127\.0\.0\.1:[0-9]+/127.0.0.1:PORT/g'
        [ "$rc" = 0 ] || echo "DL $side $turn EXIT $rc $(grep -aoE '[A-Za-z]*(Error|Timeout|Failed)' "$RUNNER_TEMP/dl.out" | sort | uniq -c | tr '\n' ' ')"
      done
    done
    wait "$behind"
    echo "RUN crowd exit=$? passed_lines=$(grep -cE 'PASSED' "$RUNNER_TEMP/crowd.out")"
    if [ -f "$RUNNER_TEMP/crowd.xml" ]; then python probe/load/report.py "$RUNNER_TEMP/crowd.xml" crowd; fi ;;
esac
true
