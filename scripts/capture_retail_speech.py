"""Writes what retail Firefox on Windows reads in tests/data/speech_recognition_page.html.

Run on Windows, with the retail build of Mozilla extracted from its installer:

    python scripts/capture_retail_speech.py <folder of firefox.exe> <output file>

The output is the data of tests/test_speech_recognition_as_retail_e2e.py (tests/data/retail_speech_recognition_<major>.json). The browser runs headless on an empty
profile with Marionette, which gives the click that install() needs; the page and the model catalogue are the two servers of tests/_speech_witness.py, the same ones
our browser reads from. Two profiles: the default one, and one with the microphone blocked (permissions.default.microphone = 2). The catalogue is pointed at the
loopback (browser.ml.modelHubRootUrl) so that no run asks the real one, and what the browser asked of it is written too. The file carries the version, the build id
and the sha256 of firefox.exe and xul.dll, and the Windows build. It is never edited by hand.
"""
from __future__ import annotations

import configparser
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from _speech_witness import CATALOGUE_PREF, Catalogue, PageServer  # noqa: E402
from webfont_probe import _Marionette, marionette_active_port  # noqa: E402

PROFILE = {
    "marionette.port": 0,
    "remote.prefs.recommended": False,
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.page": 0,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
    "app.update.disabledForTesting": True,
}
VARIANTS = {"default": {}, "microphone_blocked": {"permissions.default.microphone": 2}}
SCRIPT_TIMEOUT_MS = 300000


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def script(marionette: _Marionette, source: str):
    return marionette.call("WebDriver:ExecuteScript", {"script": source, "args": []})["value"]


def read(executable: Path, page: PageServer, extra: dict) -> dict:
    catalogue = Catalogue()
    profile = tempfile.mkdtemp(prefix="retail-speech-")
    prefs = {**PROFILE, **extra, CATALOGUE_PREF: catalogue.url}
    Path(profile, "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in sorted(prefs.items())), encoding="utf-8")
    process = subprocess.Popen([str(executable), "--wait-for-browser", "-headless", "-no-remote", "-profile", profile, "-marionette", "about:blank"],
                               env=dict(os.environ, MOZ_CRASHREPORTER_DISABLE="1"))
    try:
        marionette = _Marionette(marionette_active_port(Path(profile), timeout=120))
        marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
        marionette.call("WebDriver:SetTimeouts", {"script": SCRIPT_TIMEOUT_MS, "pageLoad": SCRIPT_TIMEOUT_MS})
        marionette.call("WebDriver:Navigate", {"url": page.url})
        reading = script(marionette, "return window.result;")
        marionette.call("WebDriver:Navigate", {"url": page.url + "?install"})
        button = marionette.call("WebDriver:FindElement", {"using": "css selector", "value": "#install"})["value"]
        marionette.call("WebDriver:ElementClick", {"id": next(iter(button.values()))})
        install = script(marionette, "return window.installAfter();")
        return {"page": reading, "install": install, "asked": catalogue.asked()}
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        process.wait(timeout=60)
        catalogue.close()
        shutil.rmtree(profile, ignore_errors=True)


def main() -> int:
    folder, output = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    executable = folder / "firefox.exe"
    ini = configparser.ConfigParser()
    ini.read(folder / "application.ini", encoding="utf-8")
    captured = {
        "version": ini["App"]["Version"],
        "buildid": ini["App"]["BuildID"],
        "sha256": {name: sha256(folder / name) for name in ("firefox.exe", "xul.dll")},
        "windows": platform.version(),
        "script": "scripts/capture_retail_speech.py",
    }
    page = PageServer()
    try:
        variants = {name: read(executable, page, extra) for name, extra in VARIANTS.items()}
    finally:
        page.close()
    output.write_text(json.dumps({"captured": captured, "variants": variants}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(variants, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
