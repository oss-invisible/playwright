# Diagnostic only. Runs both failing cases three times each, with the Juggler trace.
out="$1"; mkdir -p "$out"
T=tests
run() { if [ "$RUNNER_OS" = Linux ]; then xvfb-run -a "$@"; else "$@"; fi; }
for i in 1 2 3; do
  for c in gzip crash; do
    d="$out/$c$i"; mkdir -p "$d/trace"
    export INVISIBLE_JUGGLER_TRACE_DIR="$d/trace" INVPW_PROBE_LOG="$d/probe.log"
    if [ "$c" = gzip ]; then t="$T/test_a_broken_gzip_body_ends_as_on_stock_e2e.py::test_a_broken_gzip_body_ends_as_on_stock[document]"
    else t="$T/test_fission_iframe_crash_e2e.py::test_the_crash_of_the_tab_s_process_is_told_and_closes_the_tab"; fi
    if PYTHONPATH=$T PYTHONUNBUFFERED=1 run python -m pytest "$t" -m e2e -o addopts= -p no:cacheprovider -p no:rerunfailures -q --timeout 300 > "$d/pytest.log" 2>&1; then echo "== $c $i green"; else echo "== $c $i red"; grep -E "^E " "$d/pytest.log" | head -8; tail -3 "$d/pytest.log"; fi
    [ -f "$d/probe.log" ] && cut -c1-300 "$d/probe.log"
    if [ "$c" = gzip ]; then
      d="$out/events$i"; mkdir -p "$d/trace"; export INVISIBLE_JUGGLER_TRACE_DIR="$d/trace" INVPW_PROBE_LOG="$d/probe.log"
      PYTHONPATH="$T" PYTHONUNBUFFERED=1 run timeout 200 python probe/gzip_events.py "$FF" 2>&1 | tee "$d/events.log" | cut -c1-600
    fi
  done
done
