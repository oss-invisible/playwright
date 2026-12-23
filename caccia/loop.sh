# Hunt (never merged): the whole part of wrapper-on-this-core, again and again, until a red or the budget is spent.
end=$(( $(date +%s) + 1500 ))
n=0; red=0
while [ "$(date +%s)" -lt "$end" ] && [ "$red" -eq 0 ]; do
  n=$((n+1))
  python -u scripts/wrapper_on_this_core.py run --wrapper wrapper --binary "$FF" --os "$1" --part "$2" --parts "$3" --procs 4 \
    --junit-dir "$RUNNER_TEMP/hunt-junit-$n" > "$RUNNER_TEMP/round.log" 2>&1
  rc=$?
  lost=$(grep -c 'F217 ' "$RUNNER_TEMP/round.log")
  echo "round $n exit $rc f217 lines $lost"
  grep -E '[0-9]+ passed' "$RUNNER_TEMP/round.log" | tail -4
  # Stop only on the hunted red: a unit red of the pair of branches is not it, and ended every job of the first push after one round.
  if [ "$lost" -ne 0 ] || grep -qE "FAILED.*(zone_follows_the_exit|exit_change_and_a_persona)" "$RUNNER_TEMP/round.log"; then red=1; cat "$RUNNER_TEMP/round.log"; fi
done
echo "F217-SUMMARY rounds=$n red_rounds=$red"
