#!/usr/bin/env bash
# The engine under study (probe/engine.env: the repository and the run that built it): download, sha256 check against the digest of the API, unpack, seal
# with the installed core, and set FF, INVPW_BINARY_PATH, INVISIBLE_SEAL_FILE and CAND_SEAL for the later steps. Probe only.
set -euo pipefail
if [ "$RUNNER_OS" = Windows ]; then SYS=win-x86_64; else SYS=linux-x86_64; fi
TEMP_DIR="$RUNNER_TEMP"
if command -v cygpath > /dev/null 2>&1; then TEMP_DIR="$(cygpath -m "$RUNNER_TEMP")"; fi
ID="$(gh api "repos/$REPO/actions/runs/$RUN/artifacts?name=asset-$SYS" --jq '.artifacts[0].id' | tr -d '\r')"
DIGEST="$(gh api "repos/$REPO/actions/artifacts/$ID" --jq .digest | tr -d '\r')"
printf '{"artifact_id": %s, "artifact": "asset-%s", "sha256": "%s", "system": "%s"}' "$ID" "$SYS" "${DIGEST#sha256:}" "$SYS" > "$TEMP_DIR/cand-plan.json"
sed -i "s#^SERIES_REPO = .*#SERIES_REPO = \"$REPO\"#" scripts/ci_engine_candidate.py
FF="$(python scripts/ci_engine_candidate.py download --plan "$TEMP_DIR/cand-plan.json" --dest "$TEMP_DIR/engine" | tail -n 1 | tr -d '\r')"
[ -f "$FF" ]
SEAL="$TEMP_DIR/engine.seal.json"
INVISIBLE_CORE_AUTOFIX=off INVISIBLE_CORE_PIN=allow python -m invisible_core seal --binary "$FF" --tag firefox-80 -o "$SEAL"
{
  echo "FF=$FF"
  echo "INVPW_BINARY_PATH=$FF"
  echo "INVISIBLE_SEAL_FILE=$SEAL"
  echo "CAND_SEAL=$SEAL"
} >> "$GITHUB_ENV"
