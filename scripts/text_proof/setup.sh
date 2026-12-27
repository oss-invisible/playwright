#!/usr/bin/env bash
# What a job of text-proof.yml needs before it reads: the core and the wrapper, the Playwright that drives the browser, and the browser itself.
#
#   setup.sh published     the wrapper of this branch (harness/) and the engine it fetches
#   setup.sh <run id>      cand-core/ and cand-wrapper/, and the package of that run of release.yml in $RUN_REPO, sealed with $SEAL_TAG
#
# FF (the browser's executable), INVISIBLE_SEAL_FILE and the security state go to $GITHUB_ENV.
set -euo pipefail
source=$1
root=$PWD
case "$(uname -s)" in
  Linux) leg=linux-x86_64 ;;
  *) leg=win-x86_64 ;;
esac
# A path as Python reads it: on Windows the shell's /d/a/... is D:/a/...
native() { if [ "$leg" = win-x86_64 ]; then cygpath -m "$1"; else echo "$1"; fi; }

python -m pip install --quiet --upgrade pip
if [ "$source" = published ]; then
  wrapper=$root/harness
  python -m pip install --quiet "$(native "$wrapper")"
else
  wrapper=$root/cand-wrapper
  python -m pip install --quiet "$(native "$root/cand-core")" "$(native "$wrapper")"
fi
python -m pip install --quiet "playwright==$(tr -d '\r\n' < "$wrapper/scripts/playwright_pin.txt")" psutil
if [ "$leg" = linux-x86_64 ]; then
  # Headless on Linux is the wrapper's own hidden display (Xvfb).
  python -m playwright install-deps firefox > /dev/null
  sudo apt-get install -y -q xvfb > /dev/null
fi
(cd "$wrapper" && python scripts/ci_lab_security_state.py set --pin ci/security-state.pin.json)

temp=$(native "$RUNNER_TEMP")
if [ "$source" = published ]; then
  FF=$(cd "$RUNNER_TEMP" && python -m invisible_playwright fetch | tail -1 | tr -d '\r')
else
  # The package is data: it goes into two new folders of its own, and nothing here runs from inside them.
  mkdir "$RUNNER_TEMP/asset" "$RUNNER_TEMP/ours"
  gh run download "$source" -R "$RUN_REPO" -n "asset-$leg" -D "$(native "$RUNNER_TEMP/asset")"
  if [ "$leg" = win-x86_64 ]; then
    7z x -y -o"$temp/ours" "$RUNNER_TEMP"/asset/*.zip > /dev/null
    exe=firefox.exe
  else
    tar -xzf "$RUNNER_TEMP"/asset/*.tar.gz -C "$RUNNER_TEMP/ours"
    exe=firefox
  fi
  FF=$(find "$RUNNER_TEMP/ours" -maxdepth 3 -type f -name "$exe" | head -1)
  [ -n "$FF" ] || { echo "no $exe in the package"; exit 1; }
  FF=$(native "$FF")
  # As the gate seals the binary under test: a local seal with the tag of the candidate, or the core refuses a build it is not sealed to.
  seal=$temp/engine.seal.json
  INVISIBLE_CORE_AUTOFIX=off INVISIBLE_CORE_PIN=allow python -m invisible_core seal --binary "$FF" --tag "$SEAL_TAG" -o "$seal"
  echo "INVISIBLE_SEAL_FILE=$seal" >> "$GITHUB_ENV"
fi
[ -n "$FF" ] || { echo "no browser"; exit 1; }
echo "FF=$FF" >> "$GITHUB_ENV"
echo "the browser: $FF"
