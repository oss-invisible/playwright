"""Study probe, branch probe/f383-background only, never merged. One browser per job (PROBE_ARM): 40 visits of the long test's page, each in a window of its own, then silence until
WAIT_S after the first visit. The server writes every request with its time and headers; a Marionette arm also writes the state of the chrome. The record goes to $RUNNER_TEMP/probe/<arm>.json."""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _servers import LocalServer
from _socks_servers import EXIT, coherent
from _stock_twin import MARIONETTE_ARGS, RETAIL_FOCUS_PREFS, Chrome
from _udp_line import measure_servers
from _window_origin import CASES, launch_case
from probe_prefs import HALF1, HALF2
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import DOCUMENT_LOADS, LOADS, PAGE, _load

pytestmark = pytest.mark.e2e

ARM = os.environ.get("PROBE_ARM", "")
CASE = "1920x1080-dpr1.0"
WAIT_S = 345
NO_OCCLUSION = {"widget.windows.window_occlusion_tracking.enabled": False}
FEEDS = "browser.newtabpage.activity-stream.testing.shouldInitializeFeeds"
NO_CAPTURE = "browser.pagethumbnails.capturing_disabled"

STATE_JS = r"""
return (async () => {
  const out = {prefs: {}};
  const pref = n => { try { const t = Services.prefs.getPrefType(n);
      return t === 32 ? Services.prefs.getStringPref(n) : t === 64 ? Services.prefs.getIntPref(n) : t === 128 ? Services.prefs.getBoolPref(n) : null; } catch (e) { return "err " + e; } };
  for (const n of ["remote.prefs.recommended", "remote.prefs.recommended.applied", "browser.newtabpage.activity-stream.testing.shouldInitializeFeeds",
      "browser.pagethumbnails.capturing_disabled", "browser.newtabpage.activity-stream.feeds.topsites", "browser.newtabpage.activity-stream.feeds.system.topsites",
      "browser.newtabpage.activity-stream.feeds.systemtick", "browser.newtab.preload"]) out.prefs[n] = pref(n);
  try { out.idle = Cc["@mozilla.org/widget/useridleservice;1"].getService(Ci.nsIUserIdleService).idleTime; } catch (e) { out.idle = "err " + e; }
  try { const {AboutNewTab} = ChromeUtils.importESModule("resource:///modules/AboutNewTab.sys.mjs");
    const as = AboutNewTab.activityStream; out.activityStream = as ? {initialized: !!as.initialized} : null;
    const rows = as && as.store && as.store.getState().TopSites.rows;
    out.topSites = rows ? rows.filter(Boolean).slice(0, 8).map(r => ({url: r.url, shot: !!r.screenshot, frecency: r.frecency})) : null;
  } catch (e) { out.activityStreamError = String(e); }
  try { const {PlacesUtils} = ChromeUtils.importESModule("resource://gre/modules/PlacesUtils.sys.mjs");
    const db = await PlacesUtils.promiseDBConnection();
    const rows = await db.executeCached("SELECT url, visit_count, frecency FROM moz_places ORDER BY frecency DESC LIMIT 4");
    out.places = rows.map(r => [r.getResultByName("url"), r.getResultByName("visit_count"), r.getResultByName("frecency")]);
  } catch (e) { out.placesError = String(e); }
  try { const d = PathUtils.join(PathUtils.profileDir, "thumbnails"); out.profileThumbnails = (await IOUtils.exists(d)) ? (await IOUtils.getChildren(d)).length : 0; }
  catch (e) { out.thumbnailsError = String(e); }
  try { const d = PathUtils.join(PathUtils.localProfileDir, "thumbnails"); out.localThumbnails = (await IOUtils.exists(d)) ? (await IOUtils.getChildren(d)).length : 0; }
  catch (e) { out.thumbnailsError = String(e); }
  return JSON.stringify(out);
})();
"""

NEWTAB_JS = r"""
const w = Services.wm.getMostRecentWindow("navigator:browser");
w.gBrowser.selectedTab = w.gBrowser.addTrustedTab("about:newtab");
return JSON.stringify(true);
"""


def _kind(path: str, headers: Dict[str, str]) -> str:
    if path == "/favicon.ico":
        return "favicon"
    if path != "/page":
        return "other"
    if headers.get("sec-fetch-user") == "?1":
        return "goto"
    return "background" if headers.get("pragma") == "no-cache" else "other"


class _Server:
    """The long test's server (200 on /page, 404 elsewhere, no-store), writing each request with its time; ``gotos`` is the number of visits seen so far."""

    def __init__(self, host: str) -> None:
        self.host = host
        self.log: List[Dict[str, Any]] = []
        self.gotos = 0
        lock = threading.Lock()
        site = self
        body_page = PAGE.encode("utf-8")

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                pass

            def do_GET(self) -> None:
                headers = [(name, value) for name, value in self.headers.items()]
                kind = _kind(self.path, {name.lower(): value for name, value in headers})
                with lock:
                    if kind == "goto":
                        site.gotos += 1
                    site.log.append({"t": time.monotonic(), "visit": site.gotos, "path": self.path, "kind": kind, "headers": headers})
                found = self.path == "/page"
                body = body_page if found else b""
                self.send_response(200 if found else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self._server = LocalServer((host, 0), Handler)

    def __enter__(self) -> "_Server":
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()

    def url(self, path: str) -> str:
        return "http://%s:%d%s" % (self.host, self._server.server_address[1], path)

    @property
    def port(self) -> int:
        return self._server.server_address[1]


def _own_address() -> str:
    """The address of this machine on its own default route: a UDP connect picks it and sends no packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


class _Record:
    def __init__(self, site: _Server, gateways: Optional[Dict[str, Any]] = None) -> None:
        self.site = site
        self.gateways = gateways or {}
        self.seen = {name: 0 for name in self.gateways}
        self.out: Dict[str, Any] = {"arm": ARM, "platform": __import__("sys").platform, "connects": [], "states": [], "marks": {}}

    def poll(self) -> None:
        for name, gateway in self.gateways.items():
            new = list(gateway.connects)[self.seen[name]:]
            self.seen[name] += len(new)
            self.out["connects"] += [{"t": time.monotonic(), "gateway": name, "host": host, "port": port} for host, port in new]

    def state(self, label: str, read: Optional[Callable[[], Any]]) -> None:
        if read is None:
            return
        try:
            self.out["states"].append(dict(read(), label=label, t=time.monotonic()))
        except Exception as exc:        # noqa: BLE001 - a study: the requests are the answer, a state that cannot be read is written as such
            self.out["states"].append({"label": label, "error": "%s: %s" % (type(exc).__name__, exc)})


def _visits(record: _Record, driver: Any, loads: int) -> None:
    for round_ in range(loads):
        _load(record.site, driver, False, round_ < DOCUMENT_LOADS)
        record.poll()


def _quiet(record: _Record, read: Optional[Callable[[], Any]], each: Optional[Callable[[], None]] = None) -> None:
    """Nothing but the clock until WAIT_S after the first visit."""
    gotos = [entry["t"] for entry in record.site.log if entry["kind"] == "goto"]
    end = (gotos[0] if gotos else time.monotonic()) + WAIT_S
    last = acted = time.monotonic()
    while time.monotonic() < end:
        time.sleep(0.5)
        record.poll()
        if each is not None and time.monotonic() - acted >= 20:
            acted = time.monotonic()
            each()
        if time.monotonic() - last >= 60:
            last = time.monotonic()
            record.state("waiting", read)
    record.state("end", read)


def _keep(record: _Record) -> None:
    record.out["requests"] = record.site.log
    record.out["port"] = record.site.port
    folder = Path(os.environ.get("RUNNER_TEMP") or ".") / "probe"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (ARM + ".json")).write_text(json.dumps(record.out, indent=1) + "\n", encoding="utf-8")


def _log_modules(monkeypatch) -> None:
    folder = Path(os.environ.get("RUNNER_TEMP") or ".") / "probe"
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,cache2:5,nsHttp:3")
    monkeypatch.setenv("MOZ_LOG_FILE", str(folder / (ARM + ".moz")))


def _retail(monkeypatch, kept: List[_Record]) -> None:
    prefs: Dict[str, Any] = dict(RETAIL_FOCUS_PREFS)
    loads, wait = LOADS, True
    if ARM == "r-recommended":
        prefs = dict(NO_OCCLUSION)
    elif ARM == "r-nofeeds":
        prefs[FEEDS] = False
    elif ARM == "r-nocapture":
        prefs[NO_CAPTURE] = True
    elif ARM == "r-1visit":
        loads = 1
    elif ARM == "r-5visits":
        loads = 5
    elif ARM in ("r-half1", "r-half2"):
        prefs.update(HALF1 if ARM == "r-half1" else HALF2)
        wait = False
    elif ARM == "r-log":
        _log_modules(monkeypatch)
        loads, wait = 12, False
    else:
        assert ARM in ("r-base", "r-newtab"), ARM
    with _Server("127.0.0.1") as site:
        record = _Record(site)
        kept.append(record)
        with RetailSession(retail_executable(), CASES[CASE][0], prefs=prefs) as session:
            driver = RetailDriver(session)
            read = driver.chrome.script
            record.state("start", lambda: read(STATE_JS))
            _visits(record, driver, loads)
            record.state("visited", lambda: read(STATE_JS))
            if ARM == "r-newtab":
                read(NEWTAB_JS)
                record.out["marks"]["newtab"] = time.monotonic()
            if wait:
                _quiet(record, lambda: read(STATE_JS))


def _ours(firefox_binary: str, monkeypatch, kept: List[_Record]) -> None:
    loads, wait, extra = LOADS, True, {}
    marionette = ARM in ("o-bank", "o-bankfixed")
    proxies = ARM in ("o-browserproxy", "o-ctxproxy", "o-ctxonly", "o-ctxmouse", "o-ctxlocale")
    mouse = ARM in ("o-mouse", "o-ctxmouse", "o-ctxlocale")
    if marionette:
        prefs: Dict[str, Any] = {"marionette.port": 0}
        if ARM == "o-bankfixed":
            prefs.update({"remote.prefs.recommended": False, **NO_OCCLUSION})
        extra = {"extra_args": MARIONETTE_ARGS, "extra_prefs": prefs}
    elif ARM == "o-log":
        _log_modules(monkeypatch)
        loads, wait = 12, False
    else:
        assert proxies or ARM in ("o-product", "o-mouse"), ARM
    host = _own_address() if proxies else "127.0.0.1"
    with coherent(exit_ip=EXIT) as of_the_session, coherent(exit_ip=EXIT) as of_the_context, _Server(host) as site:
        gateways = {"session": of_the_session, "context": of_the_context} if proxies else {}
        record = _Record(site, gateways)
        kept.append(record)
        if ARM in ("o-browserproxy", "o-ctxproxy"):
            extra = {"proxy": of_the_session.proxy, "udp_stun_servers": measure_servers(of_the_session), "timezone": "auto"}
        with launch_case(firefox_binary, CASE, **extra) as browser:
            options = {"proxy": of_the_context.proxy} if ARM in ("o-ctxproxy", "o-ctxonly", "o-ctxmouse", "o-ctxlocale") else {}
            if ARM == "o-ctxlocale":
                options["locale"] = "de-DE"
            context = browser.new_context(**options)
            page = context.new_page()
            chrome = Chrome(page) if marionette else None
            read = (lambda: chrome.script(STATE_JS)) if chrome else None
            try:
                record.state("start", read)
                _visits(record, PlaywrightDriver(page, chrome), loads)
                record.state("visited", read)
                if wait:
                    moved = []

                    def move() -> None:
                        moved.append(1)
                        page.mouse.move(100 + 7 * len(moved), 100 + 3 * len(moved))

                    _quiet(record, read, move if mouse else None)
                    record.out["marks"]["moves"] = len(moved)
            finally:
                if chrome:
                    chrome.close()
        record.poll()


def test_the_requests_of_a_browser_and_what_comes_after(firefox_binary, _the_lab_declares_the_exit, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    kept: List[_Record] = []
    try:
        if ARM.startswith("r-"):
            _retail(monkeypatch, kept)
        else:
            _ours(firefox_binary, monkeypatch, kept)
    except BaseException as exc:
        for record in kept:
            record.out["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:600])
        raise
    finally:
        for record in kept:
            _keep(record)
