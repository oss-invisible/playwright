# Hunt (never merged): the test as it was, printing the top of the link's box on both sides (fails at dpr 2 on Linux), then with one web font on both sides (passes).
export INVISIBLE_SEAL_FILE="$PWD/gate.seal.json"
sudo rm -rf /opt/ff; sudo cp -a "$(dirname "$FF")" /opt/ff; sudo chown -R root:root /opt/ff; sudo chmod -R go+rX /opt/ff
ROOT_FF="/opt/ff/$(basename "$FF")"
F=tests/test_a_position_lands_inside_the_border_as_on_stock_e2e.py
run() {
  echo "== HUNT $1"
  sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR "PATH=$PATH" INVPW_BINARY_PATH="$ROOT_FF" STEALTHFOX_E2E_BINARY="$ROOT_FF" \
    python -u -m pytest "$F" -m e2e -o addopts= -p no:cacheprovider -p no:rerunfailures -rfEs -vv --tb=short 2>&1 | tee "$RUNNER_TEMP/$1.log" | grep -E "passed|failed|PASSED|FAILED|^E +(stock|ours|At index)|link_top" | cut -c1-200
  grep -o '"link_top": [0-9.]*' "$RUNNER_TEMP/$1.log" | head -4
}
cp "$F" "$RUNNER_TEMP/new.py"
git show HEAD:caccia/old.py > "$F"
run old
cp "$RUNNER_TEMP/new.py" "$F"
run new
grep -q "1 failed" "$RUNNER_TEMP/old.log" && grep -q "1 passed" "$RUNNER_TEMP/new.log" && echo "HUNT OK: the old test fails, the new one passes"
