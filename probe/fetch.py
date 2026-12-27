"""Downloads the browser built by the run of probe/run.json, unpacks it, seals it and tells the later steps where it is.

    python probe/fetch.py

The engine's repository is private and the log of this one is public: nothing of the browser is printed. Appends INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE to
$GITHUB_ENV. Needs ``gh`` with GH_TOKEN and ``invisible_core``.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    plan = json.loads((HERE / "run.json").read_text(encoding="utf-8"))
    temp = Path(os.environ["RUNNER_TEMP"])
    leg = "win-x86_64" if sys.platform == "win32" else "linux-x86_64"
    asset, browser = temp / "asset", temp / "browser"
    for attempt in range(40):      # the build of this leg may still be running
        if subprocess.run(["gh", "run", "download", plan["run_id"], "-R", plan["repo"], "-n", "asset-" + leg, "-D", str(asset)], check=False).returncode == 0:
            break
        time.sleep(60)
    else:
        raise SystemExit("FAIL the browser of the run is not there after 40 minutes")
    found = [path for path in asset.rglob("*") if path.name.endswith((".tar.gz", ".zip"))]
    if len(found) != 1:
        raise SystemExit("FAIL one archive of the browser was expected, not %d" % len(found))
    if found[0].name.endswith(".zip"):
        with zipfile.ZipFile(found[0]) as source:
            source.extractall(browser)
    else:
        with tarfile.open(found[0]) as source:
            source.extractall(browser)
    name = "firefox.exe" if sys.platform == "win32" else "firefox"
    programs = sorted((path for path in browser.rglob(name) if path.is_file()), key=lambda path: len(path.parts))
    if not programs:
        raise SystemExit("FAIL no %s in the archive" % name)
    program, seal = programs[0].as_posix(), (temp / "seal.json").as_posix()
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", program, "--tag", plan["tag"], "-o", seal], check=True, stdout=subprocess.DEVNULL)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
        env.write("INVPW_BINARY_PATH=%s\nINVISIBLE_SEAL_FILE=%s\n" % (program, seal))


if __name__ == "__main__":
    main()
