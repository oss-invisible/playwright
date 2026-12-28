"""The two animations a tab runs while its page loads are drawn in the browser's window on every screen, as in retail Firefox, and no window of the browser has a style sheet of ours.

A sheet of the Juggler once hid the throbber and the burst on a display the core started. Pages then loaded later, which a page reads: with a hundred small scripts after a large one, 16 ms more of load on Windows on a
Firefox without the Juggler that loaded only that sheet, and 14 ms less on ours with the two boxes drawn again (run 52384873738). So Mozilla's code draws the tab here as it does everywhere: retail is read in the same
run, ours is read with the window on a display the core started and on the user's own screen, and every window of ours is asked for its sheets. A running animation ticks the frame clock of the window, and a page
reads whether that clock runs, with a ``requestAnimationFrame`` asked from a still page while a load is held. With the clock running the frame comes at the next tick, somewhere within a period; with it stopped it
comes at once (``AT_ONCE_MS``, the reading of ``test_the_first_frames_after_a_still_page_fall_on_the_display_grid_e2e.py``).
"""
from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler

import _marionette
import pytest
from _retail_reference import RetailSession, retail_executable
from _servers import LocalServer
from _stock_twin import BrokenControl, Chrome
from _waits import watch
from test_the_first_frames_after_a_still_page_fall_on_the_display_grid_e2e import (
    AT_ONCE_MS,
)

from invisible_playwright import InvisiblePlaywright

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

SEED = 1
# A Windows user with the system's animations on: with reduced motion the tab has no animation to draw, on any browser.
ANIMATED = {"ui.prefersReducedMotion": 0}
# Frames asked while the load is held.
SAMPLES = 30
HELD_AT_MOST_S = 120
LOAD_TIMEOUT_MS = 180_000
DEADLINE_S = 30
RUNNING = ["tab-throbber-animation", "running"]
GIF = base64.b64decode("R0lGODlhAQABAIAAAP///wAAACH5BAEAAAAALAAAAAABAAEAAAICRAEAOw==")

HELD = """<!doctype html><meta charset=utf-8><title>held</title><p>a load held by an image</p><img src="/image" width=1 height=1>"""
# The page stays still long enough for the frames to stop when nothing draws (the pause of the grid test above, in milliseconds) and asks at a random phase.
ASKS = HELD + """<script>
const sleep = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const waits = [];
  while (waits.length < %d) {
    await sleep(300 + Math.random() * 100);
    const at = performance.now();
    await new Promise(r => requestAnimationFrame(r));
    waits.push(performance.now() - at);
  }
  fetch('/waits', {method: 'POST', body: JSON.stringify(waits)});
})();
</script>""" % SAMPLES

# The tab that loads `url`, read in the chrome: the two boxes' ``::before``, and the animations of the throbber.
TAB_JS = """
const [url] = arguments;
for (const win of Services.wm.getEnumerator("navigator:browser")) {
  for (const tab of win.gBrowser.tabs) {
    if (tab.linkedBrowser.currentURI.spec !== url)
      continue;
    const throbber = tab.querySelector(".tab-throbber");
    const burst = tab.querySelector(".tab-loading-burst");
    return JSON.stringify({
      busy: tab.hasAttribute("busy"),
      throbber: win.getComputedStyle(throbber, "::before").visibility,
      burst: win.getComputedStyle(burst, "::before").visibility,
      animations: throbber.getAnimations({subtree: true}).map(a => [a.animationName, a.playState]),
    });
  }
}
return JSON.stringify(null);
"""

# The sheets of every window of the browser. A sheet of this test's own, loaded the way the Juggler loaded one, shows that the listing names such a sheet.
PROBE_SHEET = "data:text/css,/*probe*/"
SHEETS_JS = """
const [probe] = arguments;
const main = Services.wm.getMostRecentWindow("navigator:browser");
main.windowUtils.loadSheetUsingURIString(probe, main.windowUtils.USER_SHEET);
try {
  const sheets = [];
  for (const win of Services.wm.getEnumerator(null))
    for (const sheet of win.InspectorUtils.getAllStyleSheets(win.document))
      sheets.push(sheet.href || "");
  return JSON.stringify(sheets);
} finally {
  main.windowUtils.removeSheetUsingURIString(probe, main.windowUtils.USER_SHEET);
}
"""
OPENS_JS = """
const [url] = arguments;
Services.wm.getMostRecentWindow("navigator:browser").openTrustedLinkIn(url, "current");
return "null";
"""


class _Held:
    """A server of two pages whose image is held until the page sends what it read (``/asks``), or until the block ends (``/still``)."""

    def __init__(self) -> None:
        release = self.release = threading.Event()
        self.waits = None
        held = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                if self.path == "/image":
                    release.wait(HELD_AT_MOST_S)
                    self._answer(200, "image/gif", GIF)
                elif self.path in ("/asks", "/still"):
                    self._answer(200, "text/html; charset=utf-8", (ASKS if self.path == "/asks" else HELD).encode())
                else:
                    self._answer(404, "text/plain", b"")

            def do_POST(self) -> None:
                held.waits = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self._answer(200, "text/plain", b"")
                release.set()

            def _answer(self, status: int, kind: str, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def __enter__(self) -> _Held:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


def _at_once(waits) -> int:
    return sum(1 for wait in waits if wait <= AT_ONCE_MS)


def _loading(tab) -> bool:
    return bool(tab) and tab["busy"] and RUNNING in tab["animations"]


def _retail_tab_of_a_held_load() -> dict:
    """Retail's tab while its load is held: the reading ours is held to."""
    with _Held() as held, RetailSession(retail_executable(), 1.0, prefs=dict(ANIMATED, **{"remote.prefs.recommended": False})) as session:
        def chrome(script, *args):
            return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": script, "args": list(args)})["value"])

        url = held.url + "/still"
        chrome(OPENS_JS, url)                                    # returns while the image is still held; a navigation of Marionette would wait for the load
        read = watch(lambda: chrome(TAB_JS, url), _loading, DEADLINE_S, lambda: None)
    if not read.ok:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: no tab of retail that loads %s with its throbber running: %s" % (url, read.render()))
    return read.history[-1][1]


@pytest.mark.parametrize("headless", [True, False], ids=["core_display", "users_screen"])
def test_the_loading_animations_of_a_tab_run_and_are_drawn_as_on_retail_with_no_sheet_of_ours(firefox_binary, monkeypatch, headless):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    retail = _retail_tab_of_a_held_load()
    with _Held() as held, InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=headless, humanize=False, **_marionette.launch(ANIMATED)) as browser:
        page = browser.new_page()
        chrome = Chrome(page)
        try:
            url = held.url + "/still"
            page.goto(url, wait_until="domcontentloaded")
            read = watch(lambda: chrome.script(TAB_JS, (url,)), _loading, DEADLINE_S, lambda: page.wait_for_timeout(100))
            sheets = chrome.script(SHEETS_JS, (PROBE_SHEET,))
        finally:
            chrome.close()
    assert read.ok, "no tab that loads %s with its throbber running: %s" % (url, read.render())
    if PROBE_SHEET not in sheets:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the listing does not name a sheet loaded into a window: %s" % sorted(set(sheets)))
    tab = read.history[-1][1]
    assert (tab["throbber"], tab["burst"]) == (retail["throbber"], retail["burst"]), "ours %s, retail %s" % (tab, retail)
    assert [sheet for sheet in sheets if "juggler" in sheet] == [], "a window of the browser has a sheet of ours"


def test_a_frame_asked_from_a_still_page_while_a_load_is_held_comes_as_in_retail(firefox_binary):
    with _Held() as ours, _Held() as retail:
        with InvisiblePlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False, extra_prefs=ANIMATED) as browser:
            browser.new_page().goto(ours.url + "/asks", timeout=LOAD_TIMEOUT_MS)      # returns at load, which the page's report releases
        with RetailSession(retail_executable(), 1.0, prefs=dict(ANIMATED, **{"remote.prefs.recommended": False})) as session:
            session.call("content", "WebDriver:Navigate", {"url": retail.url + "/asks"})
    assert ours.waits and retail.waits, "a page reported nothing: ours %r, retail %r" % (ours.waits, retail.waits)
    reading = "frames that came at once (<= %s ms): ours %d of %d, retail %d of %d; ours %s; retail %s" % (
        AT_ONCE_MS, _at_once(ours.waits), len(ours.waits), _at_once(retail.waits), len(retail.waits), [round(w, 1) for w in ours.waits], [round(w, 1) for w in retail.waits])
    # With the clock running a frame falls within a period of the ask, so few come at once; half of them is where the grid test above draws the line.
    if 2 * _at_once(retail.waits) >= len(retail.waits):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the clock of retail's window stopped during the load. " + reading)
    assert 2 * _at_once(ours.waits) < len(ours.waits), "the frame clock stops while our page loads, retail's does not: " + reading
