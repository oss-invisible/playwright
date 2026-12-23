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
    bash scripts/ci_run_in_private_resolver.sh python -u -m pytest tests/test_nothing_leaves_but_the_proxy_e2e.py -k "${SEL:-closing or hints}" -m e2e -o addopts='' -q -p no:cacheprovider -p no:rerunfailures -rfEs --tb=short 2>&1 | grep -E "passed|failed|^E .*(sent the NAME|AssertionError|CONNECTs|FakeDoh queries)|^FAILED|PASSED" | cut -c1-1500
}
cat > "$RUNNER_TEMP/first.py" <<'PY'
import sys
p = sys.argv[1]; k = sys.argv[2]
s = open(p, encoding="utf-8", newline="").read()
old = "server = FakeDoh(ZONE)"
new = ("server = FakeDoh(ZONE); server._ns = [0]; own = server._delay_of; "
       "server._delay_of = lambda name, qtype=None: (server._ns.__setitem__(0, server._ns[0] + 1) or (3.0 if server._ns[0] == %s else 0.0)) "
       "if qtype == 2 else own(name, qtype)" % k)
assert old in s, "HUNT delay not applied"
open(p, "w", encoding="utf-8", newline="").write(s.replace(old, new))
PY
cp tests/test_nothing_leaves_but_the_proxy_e2e.py "$RUNNER_TEMP/orig.py"
python "$RUNNER_TEMP/first.py" tests/test_nothing_leaves_but_the_proxy_e2e.py 2 || exit 1
SEL="(closing or hints) and launch_and_context"
run context-confirmation-held-once
echo "F217-SUMMARY done"
