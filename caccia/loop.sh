# Arguments: nothing. Needs FF (engine action) and, on Linux, root as the doh leg of the gate runs them.
export INVISIBLE_SEAL_FILE="$PWD/gate.seal.json"
end=$(( $(date +%s) + ${BUDGET:-1800} ))
n=0; red=0
# Hunt (never merged): the closing and hints cases as they are, then with every NS answer (the confirmation of the DoH) held 3 s.
sudo rm -rf /opt/ff; sudo cp -a "$(dirname "$FF")" /opt/ff; sudo chown -R root:root /opt/ff; sudo chmod -R go+rX /opt/ff
ROOT_FF="/opt/ff/$(basename "$FF")"
run() {
  echo "== HUNT $1"
  sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR INVPW_REQUIRE_TRAP=1 "PATH=$PATH" INVPW_BINARY_PATH="$ROOT_FF" STEALTHFOX_E2E_BINARY="$ROOT_FF" \
    bash scripts/ci_run_in_private_resolver.sh python -u -m pytest tests/test_nothing_leaves_but_the_proxy_e2e.py -k "closing or hints" -m e2e -o addopts='' -q -p no:cacheprovider -p no:rerunfailures -rfEs --tb=short 2>&1 | grep -E "passed|failed|^E .*(sent the NAME|AssertionError|CONNECTs)|^FAILED|PASSED" | cut -c1-600
}
run control
sed -i 's/server = FakeDoh(ZONE)/server = FakeDoh(ZONE, delay_types={2: 3.0})/' tests/test_nothing_leaves_but_the_proxy_e2e.py
grep -n "server = FakeDoh(ZONE, delay_types" tests/test_nothing_leaves_but_the_proxy_e2e.py || { echo "HUNT delay not applied"; exit 1; }
run ns-held-3s
echo "F217-SUMMARY done"
