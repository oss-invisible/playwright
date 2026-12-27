#!/usr/bin/env bash
# The popup, tab and link blocks of one machine: retail 162 with the candidate, retail 159 with the published package, in turn (ABBA).
# A script, not exported functions: xvfb-run is a /bin/sh and drops the functions a bash exports.
set -uo pipefail
TEMP_DIR="$RUNNER_TEMP"
if command -v cygpath > /dev/null 2>&1; then TEMP_DIR="$(cygpath -m "$RUNNER_TEMP")"; fi
cand() { python -u probe/popup_request_time.py --load idle --shard "$N" --arms retail,cand --forms popup,tab,link --rounds 84 --out "$TEMP_DIR/popup/b$1-cand"; }
pub() { env -u INVPW_BINARY_PATH -u INVISIBLE_SEAL_FILE -u CAND_SEAL FF="$PUBLISHED_FF" "$PUBLISHED_PYTHON" -u probe/popup_request_time.py --load idle --shard "$N" --arms retail159,ours79 --forms popup,tab,link --rounds 84 --out "$TEMP_DIR/popup/b$1-pub"; }
if [ $((N % 2)) = 1 ]; then cand 1; pub 1; pub 2; cand 2; else pub 1; cand 1; cand 2; pub 2; fi
