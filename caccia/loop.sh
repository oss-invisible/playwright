# Hunt (never merged): the two tests of the popups after an exit change, again and again on the engine of the candidate, until a red or the budget is spent.
# Arguments: nothing. Needs FF (engine action) and, on Linux, root as the doh leg of the gate runs them.
export INVISIBLE_SEAL_FILE="$PWD/gate.seal.json"
end=$(( $(date +%s) + 1800 ))
n=0; red=0
files="tests/test_the_zone_follows_the_exit_against_retail_e2e.py tests/test_an_exit_change_and_a_persona_file_change_in_one_session_are_read_by_every_surface_e2e.py"
while [ "$(date +%s)" -lt "$end" ] && [ "$red" -eq 0 ]; do
  n=$((n+1))
  if [ "$RUNNER_OS" = Linux ]; then
    sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR INVPW_REQUIRE_TRAP=1 "PATH=$PATH" INVPW_BINARY_PATH="$FF" STEALTHFOX_E2E_BINARY="$FF" \
      bash scripts/ci_run_in_private_resolver.sh python -u -m pytest $files -m e2e -o addopts='' -q -s -p no:cacheprovider -p no:rerunfailures -rfEs > "$RUNNER_TEMP/round.log" 2>&1
  else
    env -u PYTEST_ADDOPTS STEALTHFOX_E2E_BINARY="$FF" python -u -m pytest $files -m e2e -o addopts='' -q -s -p no:cacheprovider -p no:rerunfailures -rfEs > "$RUNNER_TEMP/round.log" 2>&1
  fi
  rc=$?
  lost=$(grep -c 'F217 ' "$RUNNER_TEMP/round.log")
  echo "round $n exit $rc f217 lines $lost"
  grep -E '[0-9]+ (passed|failed)' "$RUNNER_TEMP/round.log" | tail -2
  if [ "$lost" -ne 0 ] || [ "$rc" -ne 0 ]; then red=1; grep -vE "^(DOH-|MEASURE)" "$RUNNER_TEMP/round.log" | cut -c1-3000; fi
done
echo "F217-SUMMARY rounds=$n red_rounds=$red"
