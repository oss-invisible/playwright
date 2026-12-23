# Hunt (never merged): the context made without a page as it is (passes), then with A given a page, which warms it (fails).
export INVISIBLE_SEAL_FILE="$PWD/gate.seal.json"
sudo rm -rf /opt/ff; sudo cp -a "$(dirname "$FF")" /opt/ff; sudo chown -R root:root /opt/ff; sudo chmod -R go+rX /opt/ff
ROOT_FF="/opt/ff/$(basename "$FF")"
F=tests/test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e.py
run() {
  echo "== HUNT $1"
  sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR "PATH=$PATH" INVPW_BINARY_PATH="$ROOT_FF" STEALTHFOX_E2E_BINARY="$ROOT_FF" \
    python -u -m pytest "$F" -k test_a_context_made_without_a_page -m e2e -o addopts= -p no:cacheprovider -p no:rerunfailures -rfEs -v --tb=short 2>&1 | tee "$RUNNER_TEMP/$1.log" | grep -E "passed|failed|PASSED|FAILED|DoH tunnel\(s\) on the launch" | cut -c1-600
}
run green
sed -i 's/root.new_context(ignore_https_errors=True)         # the context A: no proxy of its own and no page/root.new_context(ignore_https_errors=True).new_page()         # HUNT: A warmed/' "$F"
grep -q "HUNT: A warmed" "$F" || exit 1
run red
grep -q "3 passed" "$RUNNER_TEMP/green.log" && grep -q "3 failed" "$RUNNER_TEMP/red.log" && [ "$(grep -c '^E .*DoH tunnel(s) on the launch' "$RUNNER_TEMP/red.log")" -ge 3 ] && echo "HUNT OK: green passes, red fails on its assertion"
