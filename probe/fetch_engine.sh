#!/usr/bin/env bash
# usage: fetch_engine.sh NAME ARTIFACT_ID. Downloads the engine artifact of the public series repository, checks its sha256 against the digest of the API,
# unpacks it, seals it with the installed core, and writes FF_<NAME> and SEAL_<NAME> for the later steps. Probe only.
set -euo pipefail
NAME="$1"
ID="$2"
if [ "$RUNNER_OS" = Windows ]; then SYS=win-x86_64; else SYS=linux-x86_64; fi
TEMP_DIR="$RUNNER_TEMP"
if command -v cygpath > /dev/null 2>&1; then TEMP_DIR="$(cygpath -m "$RUNNER_TEMP")"; fi
DIGEST="$(gh api "repos/oss-invisible/firefox_antidetect_patch/actions/artifacts/$ID" --jq .digest | tr -d '\r')"
printf '{"artifact_id": %s, "artifact": "asset-%s", "sha256": "%s", "system": "%s"}' "$ID" "$SYS" "${DIGEST#sha256:}" "$SYS" > "$TEMP_DIR/$NAME-plan.json"
FF="$(python scripts/ci_engine_candidate.py download --plan "$TEMP_DIR/$NAME-plan.json" --dest "$TEMP_DIR/engine-$NAME" | tail -n 1 | tr -d '\r')"
[ -f "$FF" ]
SEAL="$TEMP_DIR/$NAME.seal.json"
INVISIBLE_CORE_AUTOFIX=off INVISIBLE_CORE_PIN=allow python -m invisible_core seal --binary "$FF" --tag firefox-80 -o "$SEAL"
UPPER="$(echo "$NAME" | tr '[:lower:]' '[:upper:]')"
echo "FF_$UPPER=$FF" >> "$GITHUB_ENV"
echo "SEAL_$UPPER=$SEAL" >> "$GITHUB_ENV"
