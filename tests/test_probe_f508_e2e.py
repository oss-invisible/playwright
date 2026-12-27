"""Probe, never merged (F508): which notification bar takes height from the page on the SECOND launch of a profile.

Three arms, each launching twice on one profile folder: the product (``base``); the product with the count of the restore-session suggestion at 2
(``count2``); the retail 162 with no automation, where an autoconfig file in a copy of it writes what its windows hold. In the product a copy of
the engine answers one command of the client with the bars of its own windows in place of the usual reply. The test fails on purpose, so that the
lines are in the log.
"""
import http.server
import json
import os
import shutil
import struct
import subprocess
import tempfile
import threading
import zipfile
import zlib
from pathlib import Path

import pytest

from invisible_playwright import InvisiblePlaywright

PREFS_READ = """['browser.startup.couldRestoreSession.count', 'browser.startup.page', 'browser.shell.checkDefaultBrowser',
                 'browser.sessionstore.resume_from_crash', 'browser.sessionstore.resume_session_once']"""

#: The body of a chrome function: what the browser windows hold. ``MINE`` is the window of the page that asks, or null.
CHROME_BODY = """
      const out = {inAutomation: Cu.isInAutomation, env: Services.env.get('MOZ_AUTOMATION'), prefs: {}, windows: [], errors: []};
      const branch = Services.prefs;
      for (const n of %s) {
        const type = branch.getPrefType(n);
        out.prefs[n] = type === branch.PREF_INT ? branch.getIntPref(n) : type === branch.PREF_BOOL ? branch.getBoolPref(n)
          : type === branch.PREF_STRING ? branch.getStringPref(n) : null;
      }
      try {
        const {SessionStore} = ChromeUtils.importESModule('moz-src:///browser/components/sessionstore/SessionStore.sys.mjs');
        out.canRestoreLastSession = SessionStore.canRestoreLastSession;
      } catch (e) {
        out.errors.push('sessionstore: ' + e);
      }
      for (const win of Services.wm.getEnumerator('navigator:browser')) {
        const doc = win.document;
        const toolbar = doc.getElementById('notifications-toolbar');
        out.windows.push({
          mine: win === MINE,
          inner: [win.gBrowser.selectedBrowser.getBoundingClientRect().height, win.innerHeight],
          toolbar: toolbar ? toolbar.getBoundingClientRect().height : null,
          bars: Array.from(doc.querySelectorAll('notification-message')).map(n => ({value: n.getAttribute('value'),
            height: n.getBoundingClientRect().height, text: String(n.messageText?.textContent || '').trim().slice(0, 140)})),
        });
      }
""" % PREFS_READ

HANDLER_OLD = "  async ['Page.goForward']({}) {\n"
HANDLER_NEW = """  _probeBars() {
    try {
      const MINE = this._pageTarget.linkedBrowser().documentGlobal;
%s      return JSON.stringify(out);
    } catch (e) {
      return JSON.stringify({error: String(e)});
    }
  }

  async ['Page.goForward']({}) {
    if (this._pageTarget)
      throw new Error('PROBE ' + this._probeBars() + ' PROBEEND');
""" % CHROME_BODY

AUTOCONFIG = """// probe F508
(function () {
  const path = Services.env.get('F508_LOG');
  if (!path) return;
  const Cc = Components.classes, Ci = Components.interfaces, Cu = Components.utils;
  const write = text => {
    const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile);
    file.initWithPath(path);
    const stream = Cc['@mozilla.org/network/file-output-stream;1'].createInstance(Ci.nsIFileOutputStream);
    stream.init(file, 0x02 | 0x08 | 0x10, 0o644, 0);
    stream.write(text, text.length);
    stream.close();
  };
  const read = at => {
    try {
      const MINE = null;
%s      write(JSON.stringify(Object.assign({at}, out)) + '\\n');
    } catch (e) {
      write(JSON.stringify({at, error: String(e)}) + '\\n');
    }
  };
  const observer = {observe() {
    Services.obs.removeObserver(observer, 'browser-delayed-startup-finished');
    const {setTimeout} = ChromeUtils.importESModule('resource://gre/modules/Timer.sys.mjs');
    setTimeout(() => read(5), 5000);
    setTimeout(() => read(40), 40000);
    setTimeout(() => Services.startup.quit(Ci.nsIAppStartup.eAttemptQuit), 42000);
  }};
  Services.obs.addObserver(observer, 'browser-delayed-startup-finished');
  write(JSON.stringify({at: 0, loaded: true}) + '\\n');
})();
""" % CHROME_BODY

AUTOCONFIG_PREFS = """pref("general.config.filename", "f508.cfg");
pref("general.config.obscure_value", 0);
pref("general.config.sandbox_enabled", false);
"""

#: The retail profile of a person who has used it, as the core declares it for the product (prefs/product.py).
RETAIL_USER_JS = "".join('user_pref("%s", %s);\n' % (name, json.dumps(value)) for name, value in (
    ("browser.shell.checkDefaultBrowser", False),
    ("browser.aboutwelcome.enabled", False),
    ("browser.startup.upgradeDialog.enabled", False),
    ("browser.startup.homepage_override.mstone", "ignore"),
    ("browser.preonboarding.enabled", False),
    ("termsofuse.acceptedVersion", 4),
    ("termsofuse.acceptedDate", "1797336000000"),
    ("termsofuse.firstAcceptedDate", "1785573000000"),
    ("datareporting.policy.dataSubmissionPolicyBypassNotification", True),
    ("app.update.auto", False),
))

PAGE = b"<!doctype html><meta charset=utf-8><title>f508</title><body>f508"
AT_SECONDS = (1, 5, 15, 40)


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def entries(data):
    end = data.rfind(b"PK\x05\x06")
    count, _, offset = struct.unpack_from("<HII", data, end + 10)
    for _ in range(count):
        assert data[offset:offset + 4] == b"PK\x01\x02"
        method, = struct.unpack_from("<H", data, offset + 10)
        size, = struct.unpack_from("<I", data, offset + 20)
        lengths = struct.unpack_from("<HHH", data, offset + 28)
        local, = struct.unpack_from("<I", data, offset + 42)
        name = data[offset + 46:offset + 46 + lengths[0]].decode()
        start = local + 30 + sum(struct.unpack_from("<HH", data, local + 26))
        body = data[start:start + size]
        yield name, body if method == 0 else zlib.decompress(body, -15)
        offset += 46 + sum(lengths)


@pytest.fixture(scope="module")
def probed_engine(firefox_binary, tmp_path_factory):
    folder = str(tmp_path_factory.mktemp("probe") / "engine")
    shutil.copytree(os.path.dirname(firefox_binary), folder, symlinks=True)
    jar = os.path.join(folder, "omni.ja")
    with open(jar, "rb") as handle:
        kept = [(name, body) for name, body in entries(handle.read())
                if not name.endswith("/") and not ("jsloader" in name and "juggler" in name)]
    found = [i for i, (name, _) in enumerate(kept) if name.endswith("PageHandler.js") and "juggler" in name]
    assert len(found) == 1, found
    name, body = kept[found[0]]
    text = body.decode("utf-8")
    assert text.count(HANDLER_OLD) == 1, text.count(HANDLER_OLD)
    kept[found[0]] = (name, text.replace(HANDLER_OLD, HANDLER_NEW).encode("utf-8"))
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as target:
        for name, body in kept:
            target.writestr(name, body)
    return os.path.join(folder, os.path.basename(firefox_binary))


@pytest.fixture(scope="module")
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()


def _short(chrome):
    windows = [{"mine": w["mine"], "inner": w["inner"], "toolbar": w["toolbar"], "bars": w["bars"]} for w in chrome.get("windows", [])]
    return json.dumps({"canRestore": chrome.get("canRestoreLastSession"), "automation": [chrome.get("inAutomation"), chrome.get("env")],
                       "prefs": list((chrome.get("prefs") or {}).values()), "windows": windows, "error": chrome.get("error"),
                       "errors": chrome.get("errors")})


def _product(engine, url, arm, extra_prefs, lines):
    profile = tempfile.mkdtemp(prefix="f508-")
    try:
        for launch in (1, 2):
            options = {"seed": 0, "binary_path": engine, "headless": True, "show_cursor": False, "locale": "en-US",
                       "timezone": "Europe/London", "pin": {"screen.dpr": 1.0}, "profile_dir": profile}
            if extra_prefs:
                options["extra_prefs"] = extra_prefs
            with InvisiblePlaywright(**options) as context:
                page = context.new_page()
                page.goto(url)
                elapsed = 0
                for at in AT_SECONDS:
                    page.wait_for_timeout((at - elapsed) * 1000)
                    elapsed = at
                    inner = page.evaluate("innerHeight")
                    try:
                        page.go_forward()
                        chrome = {"error": "the engine did not answer the probe"}
                    except Exception as error:
                        text = str(error)
                        chrome = (json.loads(text.split("PROBE ", 1)[1].split(" PROBEEND", 1)[0]) if "PROBE " in text
                                  else {"error": text[:200]})
                    lines.append("F508 %s launch=%d t=%d pageInner=%s %s" % (arm, launch, at, inner, _short(chrome)))
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def _retail(url, lines):
    retail = os.environ.get("INVPW_RETAIL_FIREFOX")
    if not retail:
        lines.append("F508 retail: INVPW_RETAIL_FIREFOX is not set")
        return
    work = Path(tempfile.mkdtemp(prefix="f508-retail-"))
    try:
        copy = work / "firefox"
        shutil.copytree(os.path.dirname(retail), copy, symlinks=True)
        (copy / "defaults" / "pref").mkdir(parents=True, exist_ok=True)
        (copy / "defaults" / "pref" / "zz-f508.js").write_text(AUTOCONFIG_PREFS, encoding="ascii")
        (copy / "f508.cfg").write_text(AUTOCONFIG, encoding="ascii")
        profile = work / "profile"
        profile.mkdir()
        (profile / "user.js").write_text(RETAIL_USER_JS, encoding="ascii")
        command = [str(copy / os.path.basename(retail)), "-headless", "-no-remote", "-profile", str(profile), url]
        if os.name == "nt":
            command.insert(1, "-wait-for-browser")
        for launch in (1, 2):
            log = work / ("launch%d.log" % launch)
            process = subprocess.Popen(command, env=dict(os.environ, F508_LOG=str(log)), stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
            try:
                code = process.wait(timeout=150)
            except subprocess.TimeoutExpired:
                code = "timeout"
                if os.name == "nt":
                    subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], check=False, capture_output=True)
                else:
                    os.killpg(process.pid, 9)
                process.wait(timeout=30)
            said = log.read_text(encoding="utf-8", errors="replace").splitlines() if log.exists() else []
            lines.append("F508 retail launch=%d exit=%s lines=%d" % (launch, code, len(said)))
            for line in said:
                record = json.loads(line)
                if record.get("at"):
                    lines.append("F508 retail launch=%d t=%s %s" % (launch, record["at"], _short(record)))
    finally:
        shutil.rmtree(work, ignore_errors=True)


@pytest.mark.e2e
@pytest.mark.timeout(900)
def test_probe_f508(probed_engine, site):
    lines = []
    for arm, extra in (("base", None), ("count2", {"browser.startup.couldRestoreSession.count": 2})):
        try:
            _product(probed_engine, site, arm, extra, lines)
        except Exception as error:
            lines.append("F508 %s: %s" % (arm, str(error)[:400]))
    try:
        _retail(site, lines)
    except Exception as error:
        lines.append("F508 retail: %s" % str(error)[:400])
    evidence = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence" / "f508"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "lines.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    pytest.fail("\n".join(lines))
