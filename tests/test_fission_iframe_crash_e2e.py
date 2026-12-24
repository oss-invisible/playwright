"""The crash of an iframe's process leaves the tab open, on a real engine with a process per site.

⛔ THE KNOWN-BAD INPUT: with Fission on (a process per site), an out-of-process iframe's BrowserParent has the TAB's
<browser> as its owner element, so the engine reports the crash of one iframe on the tab's <browser> too. Juggler
answered every report the same way: Page.crashed, dispose the target, close the tab. A page whose only broken part was
an iframe was closed under the client.

Juggler listens for Firefox's FrameCrashedEvent on the tab's <browser> and reads `isTopFrame`: the tab stays and the
client gets no Page.crashed for an iframe (it is told the frame is gone with Page.frameDetached). The second test is the
other branch: the tab's own process crashes, the client is told and the tab is closed.

The process of the iframe is found, not guessed: the engine is asked (Marionette, chrome scope) for the OS pid of the
process that holds the top document and of the one that holds the iframe's; the test requires them to differ (the
iframe is out of process) and kills the iframe's.

The engine that does it is not published when this file is written: `engine_at_least` makes the test wait for it,
and on an older engine it is skipped, never passed.
"""
from __future__ import annotations

import http.server
import json
import threading

import pytest
from _waits import round_trip, wait_until

pytestmark = pytest.mark.e2e

#: the strategy of one process per site, the hosts resolved to the local server (one port: a.test:P and b.test:P are
#: two sites)
FISSION = {
    "fission.autostart": True,
    "fission.webContentIsolationStrategy": 1,
    "dom.ipc.processCount.webIsolated": 4,
    "network.dns.localDomains": "a.test,b.test",
}

#: for each browser window, each tab whose document has a child: [top pid, child pid]
PIDS = """
const out = [];
for (const win of Services.wm.getEnumerator('navigator:browser')) {
  for (const tab of win.gBrowser.tabs) {
    const bc = tab.linkedBrowser.browsingContext;
    if (!bc || !bc.children.length) continue;
    const pid = c => c.currentWindowGlobal && c.currentWindowGlobal.domProcess ? c.currentWindowGlobal.domProcess.osPid : null;
    out.push([pid(bc), pid(bc.children[0])]);
  }
}
return JSON.stringify(out);
"""


def _serve():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            host = (self.headers.get("Host") or "").split(":")[0]
            if self.path.startswith("/frame"):
                body = b"<!doctype html><title>frame</title><h1 id=h>in the iframe on " + host.encode() + b"</h1>"
            else:
                body = (b"<!doctype html><title>top</title><h1>top</h1>"
                        b"<iframe id=f src='http://b.test:%d/frame'></iframe>" % self.server.server_address[1])
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_the_crash_of_an_iframe_s_process_leaves_the_tab(firefox_binary, engine_at_least, monkeypatch):
    engine_at_least("firefox-62")
    import psutil
    import webfont_probe
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")   # the chrome-scope reads below
    server = _serve()
    port = server.server_address[1]
    marionette = None
    try:
        prefs = dict(FISSION, **{"marionette.port": 0})
        with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False,
                                 extra_args=["-marionette"], extra_prefs=prefs) as browser:
            context = browser.new_context()
            page = context.new_page()
            pump = round_trip(context)
            crashes, closes = [], []
            page.on("crash", lambda p: crashes.append(p))
            page.on("close", lambda p: closes.append(p))
            page.goto("http://a.test:%d/" % port, wait_until="load")
            assert wait_until(lambda: len(page.frames) == 2, 30, pump), "the iframe never became a frame of the page"
            # the iframe's document is not read, nor its address: what the client can see of a frame in another
            # process is what the rest of Fission builds

            marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port())
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
            marionette.call("Marionette:SetContext", {"value": "chrome"})
            # the tabs of the engine whose document has a child, each [top pid, child pid]: a count of TABS read from the
            # browsing contexts, not of the processes of the machine (the spare processes are no part of it)
            tabs = json.loads(marionette.call("WebDriver:ExecuteScript", {"script": PIDS, "args": []})["value"])
            assert len(tabs) == 1, "one tab with an iframe expected, the engine says %r" % (tabs,)
            top_pid, iframe_pid = tabs[0]
            assert top_pid and iframe_pid and top_pid != iframe_pid, \
                "the iframe is not out of process (top %r, iframe %r): this engine is not running a process per site" % (top_pid, iframe_pid)

            psutil.Process(iframe_pid).kill()

            # The tab stays. The client is told neither that the page crashed nor that it closed; if the engine
            # closed the tab, those events come within a moment, so they are waited for before they are denied.
            wait_until(lambda: crashes or closes or page.is_closed(), 8, pump)
            assert not crashes, "Page.crashed was sent for the crash of an iframe"
            assert not closes and not page.is_closed(), "the tab was closed for the crash of an iframe"
            assert page.evaluate("1 + 1") == 2
            assert page.text_content("h1") == "top"
            # Not asserted here: that `page.frames` drops the crashed frame. The client keeps a frame of another
            # process until the Fission lifecycle work (a frame removed from the DOM stays in `page.frames` too).
    finally:
        if marionette is not None:
            marionette.close()
        server.shutdown()


#: how many tabs the browser windows hold
TABS = """
let n = 0;
for (const win of Services.wm.getEnumerator('navigator:browser')) n += win.gBrowser.tabs.length;
return n;
"""


def test_the_crash_of_the_tab_s_process_is_told_and_closes_the_tab(firefox_binary, engine_at_least, monkeypatch):
    engine_at_least("firefox-62")
    import psutil
    import webfont_probe
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")   # the chrome-scope reads below
    server = _serve()
    port = server.server_address[1]
    marionette = None
    try:
        prefs = dict(FISSION, **{"marionette.port": 0})
        with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False,
                                 extra_args=["-marionette"], extra_prefs=prefs) as browser:
            context = browser.new_context()
            page = context.new_page()
            pump = round_trip(context)
            crashes = []
            page.on("crash", lambda p: crashes.append(p))
            page.goto("http://a.test:%d/" % port, wait_until="load")
            assert wait_until(lambda: len(page.frames) == 2, 30, pump), "the iframe never became a frame of the page"
            marionette = webfont_probe._Marionette(webfont_probe.marionette_active_port())
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
            marionette.call("Marionette:SetContext", {"value": "chrome"})
            tabs = json.loads(marionette.call("WebDriver:ExecuteScript", {"script": PIDS, "args": []})["value"])
            assert len(tabs) == 1, "one tab with an iframe expected, the engine says %r" % (tabs,)
            # the crashed tab's window closes with it and a script runs in the window the session is on: the tabs are
            # counted from a window of its own
            other = marionette.call("WebDriver:NewWindow", {"type": "window", "focus": False})["handle"]
            marionette.call("WebDriver:SwitchToWindow", {"handle": other, "focus": False})
            count = lambda: marionette.call("WebDriver:ExecuteScript", {"script": TABS, "args": []})["value"]
            before = count()

            psutil.Process(tabs[0][0]).kill()

            assert wait_until(lambda: crashes, 30, pump), "Page.crashed was not sent for the crash of the tab's process"
            assert wait_until(lambda: count() == before - 1, 30, pump), "the crashed tab stayed: %d tabs, %d before" % (count(), before)
            assert len(crashes) == 1, "Page.crashed was sent %d times" % len(crashes)
    finally:
        if marionette is not None:
            marionette.close()
        server.shutdown()
