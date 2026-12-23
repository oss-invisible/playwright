# Hunt (never merged): the SOCKS test with authentication, many times, four at a time, with every step of the recorder and of the socket layer logged.
export STEALTHFOX_E2E_BINARY="$INVPW_BINARY_PATH"
cp caccia/hunt_socks.py tests/test_zz_hunt_socks.py
python -u -m pytest tests/test_zz_hunt_socks.py -m e2e -o addopts= -p no:cacheprovider -p no:rerunfailures -n 4 --maxfail=4 -q --tb=short -rfE 2>&1 \
  | tee "$RUNNER_TEMP/hunt.log" | grep -aE "passed|failed|FAILED|SOCKSLOG|MOZLOG|NETSTAT|^E " | cut -c1-260 | tail -600
