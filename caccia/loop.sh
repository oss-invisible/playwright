# Hunt (never merged): the two tests of the popups after an exit change, again and again on the engine of the candidate, until a red or the budget is spent.
# Arguments: nothing. Needs FF (engine action) and, on Linux, root as the doh leg of the gate runs them.
export INVISIBLE_SEAL_FILE="$PWD/gate.seal.json"
end=$(( $(date +%s) + ${BUDGET:-1800} ))
n=0; red=0
if [ "$RUNNER_OS" = Linux ]; then
  # As the root steps of e2e.yml do: root runs a copy owned by root, not the one under the runner's home.
  sudo rm -rf /opt/ff; sudo cp -a "$(dirname "$FF")" /opt/ff; sudo chown -R root:root /opt/ff; sudo chmod -R go+rX /opt/ff
  ROOT_FF="/opt/ff/$(basename "$FF")"
  # A launch that hangs leaves no test output: after 100 s without one, say where the browser stands.
  ( sleep 100; grep -qE 'F217-T|^\.' "$RUNNER_TEMP/round.log" 2>/dev/null || sudo bash caccia/stacks.sh ) &
fi
files="tests/test_the_zone_follows_the_exit_against_retail_e2e.py tests/test_an_exit_change_and_a_persona_file_change_in_one_session_are_read_by_every_surface_e2e.py"
while [ "$(date +%s)" -lt "$end" ]; do
  n=$((n+1))
  if [ "$RUNNER_OS" = Linux ]; then
    sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR INVPW_REQUIRE_TRAP=1 "PATH=$PATH" INVPW_BINARY_PATH="$ROOT_FF" STEALTHFOX_E2E_BINARY="$ROOT_FF" \
      bash scripts/ci_run_in_private_resolver.sh python -u -m pytest $files -m e2e -o addopts='' -q -s -p no:cacheprovider -p no:rerunfailures -rfEs > "$RUNNER_TEMP/round.log" 2>&1
  else
    env -u PYTEST_ADDOPTS STEALTHFOX_E2E_BINARY="$FF" python -u -m pytest $files -m e2e -o addopts='' -q -s -p no:cacheprovider -p no:rerunfailures -rfEs > "$RUNNER_TEMP/round.log" 2>&1
  fi
  rc=$?
  lost=$(grep -c 'F217 ' "$RUNNER_TEMP/round.log")
  echo "round $n exit $rc f217 lines $lost popup ms: $(grep -o 'F217-T open_ms=[0-9]*' "$RUNNER_TEMP/round.log" | cut -d= -f2 | sort -n | awk '{a[NR]=$1} END{if (NR) printf "n=%d median=%d max=%d", NR, a[int((NR+1)/2)], a[NR]; else print "n=0"}')"
  grep -E '[0-9]+ (passed|failed)' "$RUNNER_TEMP/round.log" | tail -2
  if [ "$lost" -ne 0 ] || [ "$rc" -ne 0 ]; then red=$((red+1)); [ "$red" -gt 1 ] && { grep -E "F217 LOST |^FAILED" "$RUNNER_TEMP/round.log" | cut -c1-6000; continue; }; grep -vE "^(DOH-|MEASURE)" "$RUNNER_TEMP/round.log" | cut -c1-3000; fi
done
echo "F217-SUMMARY rounds=$n red_rounds=$red"
