"""Probe, never merged (F508): what a persistent profile holds after the client closes the browser, and whether the startup
trigger of the restore-session bar runs on the second launch.

Two launches on one profile folder, the product as it is. A copy of the engine writes a trace in a pref from inside the startup task that
sends the trigger, and answers one command of the client with what the message router holds. After each close the files of the profile are
read from disk. The test fails on purpose, so that the lines are in the log.
"""
import http.server
import json
import os
import shutil
import struct
import tempfile
import threading
import zipfile
import zlib
from pathlib import Path

import pytest

from invisible_playwright import InvisiblePlaywright

TRACE_FUNCTION = """    const f508 = at => {
      try {
        const run = String(Services.startup.getStartupInfo().process.getTime() % 10000000);
        let old = Services.prefs.getStringPref("f508.trace", "");
        if (!old.startsWith(run + "|")) old = run + "|";
        const w = lazy.BrowserWindowTracker.getTopWindow({ allowFromInactiveWorkspace: true });
        Services.prefs.setStringPref("f508.trace", old + at + ":" + (w ? "win" : "nowin") + ":" + Math.round(ChromeUtils.now()) + ";");
      } catch (e) {}
    };
"""
NOTIFIED = "    await lazy.TelemetryReportingPolicy.ensureUserIsNotified();\n"
READY = "    await lazy.ASRouter.waitForInitialized;\n"
SENT = '        source: "startup",\n      },\n    });\n'

GLUE_EDITS = (
    (NOTIFIED, TRACE_FUNCTION + '    f508("enter");\n' + NOTIFIED + '    f508("notified");\n'),
    (READY, READY + '    f508("ready-prompt=" + willPrompt);\n'),
    (SENT, SENT + '    f508("sent");\n'),
)

HANDLER_OLD = "  async ['Page.goForward']({}) {\n"
HANDLER_NEW = """  async _probeF508() {
    const out = {};
    const MINE = this._pageTarget.linkedBrowser().documentGlobal;
    const get = async (name, fn) => { try { out[name] = await fn(); } catch (e) { out[name] = 'ERR ' + e; } };
    const ID = 'RESTORE_SESSION_STARTUP_INFOBAR';
    const bars = () => Array.from(MINE.document.querySelectorAll('notification-message')).map(n => n.getAttribute('value'));
    await get('count', () => Services.prefs.getIntPref('browser.startup.couldRestoreSession.count'));
    await get('trace', () => Services.prefs.getStringPref('f508.trace', ''));
    await get('now', () => Math.round(ChromeUtils.now()));
    await get('bars', bars);
    await get('toolbarVisible', () => MINE.toolbar.visible);
    try {
      const {ASRouter} = ChromeUtils.importESModule('resource:///modules/asrouter/ASRouter.sys.mjs');
      const {ASRouterTargeting} = ChromeUtils.importESModule('resource:///modules/asrouter/ASRouterTargeting.sys.mjs');
      const {BrowserWindowTracker} = ChromeUtils.importESModule('resource:///modules/BrowserWindowTracker.sys.mjs');
      await get('mineIsTop', () => BrowserWindowTracker.getTopWindow({allowFromInactiveWorkspace: true}) === MINE);
      await get('initialized', () => ASRouter.initialized);
      await get('loaded', () => ASRouter.state.messages.filter(m => m.id === ID).length);
      await get('impressions', () => (ASRouter.state.messageImpressions[ID] || []).length);
      await get('blocked', () => ASRouter.state.messageBlockList.includes(ID));
      await get('canRestore', () => ASRouterTargeting.Environment.canRestoreLastSession);
      await get('activeNotifications', () => ASRouterTargeting.Environment.activeNotifications);
      await get('manual', async () => {
        await ASRouter.sendTriggerMessage({browser: MINE.gBrowser.selectedBrowser, id: 'defaultBrowserCheck', context: {source: 'startup'}});
        const {setTimeout} = ChromeUtils.importESModule('resource://gre/modules/Timer.sys.mjs');
        await new Promise(resolve => setTimeout(resolve, 3000));
        return bars();
      });
    } catch (e) {
      out.error = String(e);
    }
    return JSON.stringify(out);
  }

  async ['Page.goForward']({}) {
    if (this._pageTarget)
      throw new Error('PROBE ' + await this._probeF508() + ' PROBEEND');
"""

PAGE = b"<!doctype html><meta charset=utf-8><title>f508</title><body>f508"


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


def _rewrite(jar, cached, suffix, edits):
    with open(jar, "rb") as handle:
        kept = [(name, body) for name, body in entries(handle.read())
                if not name.endswith("/") and not ("jsloader" in name and cached in name)]
    found = [i for i, (name, _) in enumerate(kept) if name.endswith(suffix) and "jsloader" not in name]
    assert len(found) == 1, (suffix, [kept[i][0] for i in found])
    name, body = kept[found[0]]
    text = body.decode("utf-8")
    for old, new in edits:
        assert text.count(old) == 1, (old, text.count(old))
        text = text.replace(old, new)
    kept[found[0]] = (name, text.encode("utf-8"))
    with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as target:
        for name, body in kept:
            target.writestr(name, body)


@pytest.fixture(scope="module")
def probed_engine(firefox_binary, tmp_path_factory):
    folder = str(tmp_path_factory.mktemp("probe") / "engine")
    shutil.copytree(os.path.dirname(firefox_binary), folder, symlinks=True)
    _rewrite(os.path.join(folder, "omni.ja"), "juggler", "PageHandler.js", ((HANDLER_OLD, HANDLER_NEW),))
    _rewrite(os.path.join(folder, "browser", "omni.ja"), "BrowserGlue", "BrowserGlue.sys.mjs", GLUE_EDITS)
    return os.path.join(folder, os.path.basename(firefox_binary))


@pytest.fixture(scope="module")
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()


def _files(profile):
    out = {}
    prefs = profile / "prefs.js"
    said = prefs.read_text(encoding="utf-8", errors="replace").splitlines() if prefs.exists() else None
    out["prefs.js"] = None if said is None else [
        line[len("user_pref("):-2] for line in said
        if any(word in line for word in ("couldRestoreSession", "f508.trace", "sessionstore.resume", "browser.startup.page"))]
    for rel in ("sessionstore.jsonlz4", "sessionCheckpoints.json", "sessionstore-backups"):
        path = profile / rel
        if path.is_dir():
            out[rel] = sorted("%s:%d" % (child.name, child.stat().st_size) for child in path.iterdir())
        elif path.exists():
            out[rel] = json.loads(path.read_text(encoding="utf-8")) if rel.endswith(".json") else path.stat().st_size
        else:
            out[rel] = None
    if isinstance(out["sessionCheckpoints.json"], dict):
        out["sessionCheckpoints.json"] = sorted(k for k, v in out["sessionCheckpoints.json"].items() if v is True)
    return out


@pytest.mark.e2e
@pytest.mark.timeout(900)
def test_probe_f508_files(probed_engine, site):
    lines = []
    profile = Path(tempfile.mkdtemp(prefix="f508-"))
    try:
        for launch in (1, 2):
            options = {"seed": 0, "binary_path": probed_engine, "headless": True, "show_cursor": False, "locale": "en-US",
                       "timezone": "Europe/London", "pin": {"screen.dpr": 1.0}, "profile_dir": str(profile)}
            with InvisiblePlaywright(**options) as context:
                page = context.new_page()
                page.goto(site)
                page.wait_for_timeout(20000)
                lines.append("F508 launch=%d pageInner=%s" % (launch, page.evaluate("innerHeight")))
                if launch == 2:
                    try:
                        page.go_forward()
                        lines.append("F508 chrome: the engine did not answer the probe")
                    except Exception as error:
                        text = str(error)
                        lines.append("F508 chrome %s" % (text.split("PROBE ", 1)[1].split(" PROBEEND", 1)[0]
                                                         if "PROBE " in text else text[:300]))
                    page.wait_for_timeout(1000)
                    lines.append("F508 launch=2 pageInnerAfterManual=%s" % page.evaluate("innerHeight"))
            for name, value in _files(profile).items():
                lines.append("F508 after-close-%d %s = %s" % (launch, name, json.dumps(value)))
    except Exception as error:
        lines.append("F508 failed: %s" % str(error)[:600])
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    evidence = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence" / "f508"
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "lines.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    pytest.fail("\n".join(lines))
