"""What a page sees when a ``goto`` arrives while a navigation of its own is in flight: ours against retail Firefox.

The page starts a ``fetch``, an image and ``location.href = ...``, and the server holds all three. Then the address is loaded
by the browser: ``page.goto`` on ours, ``browser.loadURI`` from chrome on retail, the load of an address typed by a user.
The page writes to ``localStorage``, in order, what it hears until it is gone: ``beforeunload``, ``pagehide``,
``visibilitychange``, ``unload``, the events of the Navigation API with ``navigation.transition``, and how the ``fetch`` and
the image end. The page that the ``goto`` loads reads the list. The verdict is "the same list as the reference"
(``tests/_retail_reference.py``), with and without a ``beforeunload`` listener, which changes what Firefox does with a
document it is about to leave. Both browsers run without Marionette's recommended prefs.
"""
from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler
from typing import Any, Dict
from urllib.parse import parse_qs, urlsplit

import pytest

from _retail_reference import Driver, run_retail_twin
from _servers import LocalServer
from _stock_twin import both
from _waits import wait_until
from _window_origin import CASES, DEADLINE_S

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

#: The scale of the screen changes nothing of this: one case of the retail runs.
CASE = sorted(CASES)[0]

#: What the server holds: the navigation of the page, its fetch and its image.
HELD = ("/hold-nav", "/hold-fetch", "/hold-img")

#: The longest the server keeps a request the test never releases: a guard, not a pace.
HOLD_S = 120.0

PAGE = """<!doctype html><meta charset=utf-8><title>in flight</title>
<script>
function put(...entry) {
  const log = JSON.parse(localStorage.getItem("log") || "[]");
  log.push(entry);
  localStorage.setItem("log", JSON.stringify(log));
}
localStorage.removeItem("log");
const transition = () => navigation.transition ? navigation.transition.navigationType : null;
navigation.addEventListener("navigate",
  e => put("navigate", e.navigationType, new URL(e.destination.url).pathname, transition()));
navigation.addEventListener("navigateerror", e => put("navigateerror", e.error && e.error.name, transition()));
navigation.addEventListener("navigatesuccess", () => put("navigatesuccess", transition()));
for (const [target, name] of [[window, "pagehide"], [window, "unload"], [document, "visibilitychange"]])
  target.addEventListener(name, () => put(name, document.visibilityState, transition()));
if (location.search.includes("listener=1"))
  addEventListener("beforeunload", () => put("beforeunload", transition()));
document.addEventListener("load-two", () => {
  const query = location.search;
  fetch("/hold-fetch" + query).then(() => put("fetch", "answered"), e => put("fetch", e.name));
  const image = new Image();
  image.onload = () => put("image", "load");
  image.onerror = () => put("image", "error");
  image.onabort = () => put("image", "abort");
  image.src = "/hold-img" + query;
});
document.addEventListener("leave", () => { location.href = "/hold-nav" + location.search; });
</script>"""

LOAD_JS = """
const [url] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
win.gBrowser.selectedBrowser.loadURI(Services.io.newURI(url),
  {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()});
return JSON.stringify({ok: true});
"""


class Holding:
    """The page, the address the goto loads, and three addresses that are not answered until ``release``."""

    def __init__(self):
        self.seen: list = []
        self.released: Dict[str, threading.Event] = {}
        seen, released = self.seen, self.released

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                url = urlsplit(self.path)
                run = parse_qs(url.query).get("run", [""])[0]
                seen.append((run, url.path))
                if url.path in HELD:
                    released.setdefault(run, threading.Event()).wait(HOLD_S)
                    self.close_connection = True
                    return
                body = (PAGE if url.path == "/start" else "<!doctype html><title>next</title>").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def url(self, path: str) -> str:
        return "http://127.0.0.1:%d%s" % (self.server.server_address[1], path)

    def release(self, run: str) -> None:
        self.released.setdefault(run, threading.Event()).set()

    def close(self) -> None:
        for event in list(self.released.values()):
            event.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def _arrived(driver: Driver) -> bool:
    try:
        return driver.eval("location.pathname === '/next' && document.readyState === 'complete'")
    except Exception:       # noqa: BLE001  the document the script ran in was being replaced
        return False


@pytest.mark.parametrize("listener", [0, 1], ids=["no-beforeunload-listener", "beforeunload-listener"])
def test_a_goto_over_a_navigation_in_flight_ends_the_page_as_on_retail(listener, firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope load
    holding = Holding()
    try:

        def run(driver: Driver) -> Dict[str, Any]:
            name = driver.kind
            query = "?run=%s&listener=%d" % (name, listener)
            driver.goto(holding.url("/start" + query))
            scales = driver.scales()
            # events of the document: the script of a driver does not see the page's own functions on retail. The fetch and the
            # image are at the server before the page leaves: a navigation started in the same task can end a fetch not yet sent
            for event, paths in (("load-two", ("/hold-fetch", "/hold-img")), ("leave", ("/hold-nav",))):
                driver.eval("document.dispatchEvent(new Event('%s'))" % event)
                wanted = {(name, path) for path in paths}
                held = wait_until(lambda wanted=wanted: wanted <= set(holding.seen), DEADLINE_S, lambda: driver.wait_for_timeout(50))
                assert held, "BROKEN CONTROL: %r did not reach the server: %r" % (paths, holding.seen)
            target = holding.url("/next" + query)
            if driver.kind == "ours":
                driver.goto(target)
            else:
                driver.chrome.script(LOAD_JS, (target,))
                assert wait_until(lambda: _arrived(driver), DEADLINE_S, lambda: driver.wait_for_timeout(50)), \
                    "BROKEN CONTROL: retail never arrived at the address"
            log = json.loads(driver.eval("localStorage.getItem('log')") or "[]")
            holding.release(name)
            return {"scales": scales, "log": log}

        retail, ours = run_retail_twin(CASE, firefox_binary, run, prefs={"remote.prefs.recommended": False},
                                       reads_focus=True)
    finally:
        holding.close()
    print("what the page heard, in order:\n  retail %s\n  ours   %s" % (retail["log"], ours["log"]))
    heard = [entry[0] for entry in retail["log"]]
    assert "pagehide" in heard and ("beforeunload" in heard) == bool(listener), \
        "BROKEN CONTROL, no finding about ours: %r" % retail["log"]
    assert ours["log"] == retail["log"], (
        "what the page heard when the goto arrived over its navigation differs from retail%s"
        % both(CASE, retail, ours, "retail"))
