#!/usr/bin/env bash
# The published package with its engine (firefox-79) in an environment of its own; sets PUBLISHED_PYTHON and PUBLISHED_FF. Probe only.
set -euo pipefail
TEMP_DIR="$RUNNER_TEMP"
if command -v cygpath > /dev/null 2>&1; then TEMP_DIR="$(cygpath -m "$RUNNER_TEMP")"; fi
python -m venv "$TEMP_DIR/published"
if [ "$RUNNER_OS" = Windows ]; then PY="$TEMP_DIR/published/Scripts/python.exe"; else PY="$TEMP_DIR/published/bin/python"; fi
PLAIN=(env -u INVPW_BINARY_PATH -u INVISIBLE_SEAL_FILE -u CAND_SEAL -u PIP_FIND_LINKS -u UV_FIND_LINKS)
cd "$TEMP_DIR"
"${PLAIN[@]}" "$PY" -m pip install -q invisible-playwright "pytest>=7" "cryptography>=41" certifi psutil
P79="$("${PLAIN[@]}" "$PY" -m invisible_playwright fetch | tail -1 | tr -d '\r')"
[ -f "$P79" ]
"${PLAIN[@]}" "$PY" -c "from importlib.metadata import version as v; print('published', v('invisible-playwright'), v('invisible-core'))"
{ echo "PUBLISHED_PYTHON=$PY"; echo "PUBLISHED_FF=$P79"; } >> "$GITHUB_ENV"
