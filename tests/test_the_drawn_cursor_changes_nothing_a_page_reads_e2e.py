"""The drawn pointer (``show_cursor``) lays the window out no more often than a browser without it, and a wheel right after a click reads the same.

The pointer the client draws is a node of the chrome document of the window, painted over the page. A page reaches nothing of that
document, but a node added to it or removed from it lays the window out again, and after a layout Firefox sends the content a
synthesized mouse move. In the middle of a scroll that move raises ``pointerout`` early, and the page reads it: with the pointer over
an element, a wheel shortly after a click scrolls the element from under the still pointer, and the page reads where the scroll was
when its ``pointerout`` arrived.

Red when a press adds a node to the chrome document and takes it away again: the window is laid out after the click only with the
pointer, and the page reads the scroll unfinished at ``pointerout``.
"""
from __future__ import annotations

import math
import threading
from http.server import BaseHTTPRequestHandler

import pytest

import _marionette
import _waits
from _servers import LocalServer
from _stock_twin import PRODUCT_FOCUS_PREFS, Chrome

pytestmark = pytest.mark.e2e

# Visits of each launch with a wheel right after a click, and how unlikely the two launches must be alike to be called different.
# At 0.001 a round of two systems is not red by chance, and the fault is still red: 12 of 48 against 0 of 48 gives p = 0.0002.
VISITS = 48
UNLIKELY = 0.001
# Between the release of the click and the wheel: anything a click draws and takes away a fraction of a second later is then taken
# away in the middle of the scroll, where a layout of the window is read by the page.
CLICK_TO_WHEEL_MS = 250
# The pointer rests on the element before the press, as a user's does. With two frames of rest the fault shows several times
# less often.
REST_MS = 600
# Clicks whose layouts of the window are counted.
CLICKS = 5

_NEAR_THE_BOTTOM = (220, 280)          # on the element, which leaves the pointer as soon as the page scrolls

# Each event with its target and the two vertical positions: their difference is the scroll when the page heard it. ``ended`` is
# true when the last scroll has ended.
_SCRIPT = """
window.log = [];
window.ended = false;
const describe = t => !t ? null : t === window ? 'window' : t === document ? 'document' : t.nodeName + (t.id ? '#' + t.id : '');
for (const type of ['pointerout', 'click', 'wheel']) {
  window.addEventListener(type, e => window.log.push([type, describe(e.target), e.clientY, e.pageY]),
    {capture: true, passive: true});
}
window.addEventListener('wheel', () => { window.ended = false; }, {capture: true, passive: true});
addEventListener('scrollend', () => { window.ended = true; });
"""

_PAGE = ("""<!doctype html><html><head><meta charset="utf-8"><title>page</title><style>
body { margin: 0; height: 2000px; user-select: none; }
#target { position: absolute; left: 100px; top: 100px; width: 300px; height: 200px; background: #ccc; }
#target:hover { background: #999; }
</style><script>""" + _SCRIPT + """</script></head><body>
<div id="target"></div>
</body></html>""").encode()

# The scroll the wheel asked for has ended and the page has heard the pointer leave the element.
_SCROLLED_AND_LEFT = """() => {
  const at = window.log.findIndex(e => e[0] === 'wheel');
  return at >= 0 && window.ended && window.log.slice(at).some(e => e[0] === 'pointerout');
}"""

# Layouts of every browser window, counted by the observer the docShell calls at each one. The window holds the observer: the
# docShell holds it weakly.
_WATCH_LAYOUTS = """
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  const seen = { count: 0, reflow() { this.count++; }, reflowInterruptible() { this.count++; },
    QueryInterface: ChromeUtils.generateQI(["nsIReflowObserver", "nsISupportsWeakReference"]) };
  w.a1Layouts = seen;
  w.docShell.addWeakReflowObserver(seen);
}
return JSON.stringify(true);
"""

_TAKE_LAYOUTS = """
let total = 0;
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  total += w.a1Layouts.count;
  w.a1Layouts.count = 0;
}
return JSON.stringify(total);
"""

# A node put in the window and laid out: the observer must count it.
_LAY_OUT = """
const w = Services.wm.getMostRecentWindow("navigator:browser");
const node = w.document.createElement("div");
node.textContent = "a";
w.document.documentElement.appendChild(node);
node.getBoundingClientRect();
node.remove();
w.document.documentElement.getBoundingClientRect();
return JSON.stringify(true);
"""

# The strongest the ring of a press is seen, frame by frame, from now on.
_WATCH_THE_RING = """
for (const w of Services.wm.getEnumerator("navigator:browser")) {
  w.a1Ring = 0;
  const end = Date.now() + 3000;
  const look = () => {
    const ring = w.document.querySelector("#__stealth_cursor__ > .ring");
    if (ring) w.a1Ring = Math.max(w.a1Ring, Number(w.getComputedStyle(ring).opacity));
    if (Date.now() < end) w.requestAnimationFrame(look);
  };
  w.requestAnimationFrame(look);
}
return JSON.stringify(true);
"""

_RING_SEEN = """
return JSON.stringify(Math.max(...Array.from(Services.wm.getEnumerator("navigator:browser")).map(w => w.a1Ring)));
"""

_NODES = """
return JSON.stringify(Array.from(Services.wm.getEnumerator("navigator:browser"))
  .map(w => w.document.getElementById("__stealth_cursor__") !== null));
"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(_PAGE)))
        self.end_headers()
        self.wfile.write(_PAGE)


@pytest.fixture
def url():
    server = LocalServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _options(firefox_binary: str, drawn: bool) -> dict:
    return dict(seed=42, binary_path=firefox_binary, headless=True, humanize=False, show_cursor=drawn)


def _layouts_of_the_clicks(firefox_binary: str, url: str, drawn: bool) -> dict:
    """How often the window is laid out in the 600 ms after each click, and how strongly the ring of a press is then seen."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(**_options(firefox_binary, drawn), **_marionette.launch(PRODUCT_FOCUS_PREFS)) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30000)
        page.mouse.move(120, 150)
        page.mouse.move(*_NEAR_THE_BOTTOM)              # the node of the pointer is built at the first movement
        chrome = Chrome(page)
        try:
            chrome.script(_WATCH_LAYOUTS, ())
            chrome.script(_LAY_OUT, ())
            assert chrome.script(_TAKE_LAYOUTS, ()) > 0, "the control: the observer counted no layout of the window"
            page.wait_for_timeout(600)
            chrome.script(_TAKE_LAYOUTS, ())
            layouts = []
            for _ in range(CLICKS):
                page.mouse.click(*_NEAR_THE_BOTTOM)
                page.wait_for_timeout(600)
                layouts.append(chrome.script(_TAKE_LAYOUTS, ()))
            chrome.script(_WATCH_THE_RING, ())
            page.mouse.click(*_NEAR_THE_BOTTOM)
            if drawn:                                   # without the pointer there is no ring to wait for
                _waits.wait_until(lambda: chrome.script(_RING_SEEN, ()) > 0.1, 30, _waits.round_trip(page.context))
            ring = chrome.script(_RING_SEEN, ())
            nodes = chrome.script(_NODES, ())
        finally:
            chrome.close()
        clicks = page.evaluate("() => window.log.filter(e => e[0] === 'click' && e[1] === 'DIV#target').length")
    assert clicks == CLICKS + 1, "the control: the element heard %d clicks of %d" % (clicks, CLICKS + 1)
    return {"layouts": layouts, "ring": ring, "nodes": nodes}


def test_a_click_lays_the_window_out_as_often_with_the_pointer_drawn_as_without(firefox_binary, url, monkeypatch, capsys):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    drawn, hidden = (_layouts_of_the_clicks(firefox_binary, url, how) for how in (True, False))
    said = "layouts of the window after each click: drawn %r, not drawn %r; ring seen %.2f" % (
        drawn["layouts"], hidden["layouts"], drawn["ring"])
    with capsys.disabled():
        print("\nA1| " + said)

    assert any(drawn["nodes"]) and not any(hidden["nodes"]), "the control: the node of the pointer: %r, %r" % (
        drawn["nodes"], hidden["nodes"])
    assert drawn["ring"] > 0.1, "the control: a press plays no ring: %s" % said
    assert drawn["layouts"] == hidden["layouts"], said


def _alike(one: int, other: int, of: int) -> float:
    """Fisher's exact two-sided p for ``one`` and ``other`` hits out of ``of`` visits each."""
    hits = one + other

    def weight(x: int) -> int:
        return math.comb(of, x) * math.comb(of, hits - x)

    seen = weight(one)
    low, high = max(0, hits - of), min(hits, of)
    return sum(weight(x) for x in range(low, high + 1) if weight(x) <= seen) / math.comb(2 * of, hits)


def _scroll_at_the_pointerout(firefox_binary: str, url: str, drawn: bool) -> list:
    """Visits with a click on the element and the wheel shortly after it: where the scroll was at ``pointerout``, and at the end."""
    from invisible_playwright import InvisiblePlaywright

    seen = []
    with InvisiblePlaywright(extra_prefs=PRODUCT_FOCUS_PREFS, **_options(firefox_binary, drawn)) as browser:
        page = browser.new_page()
        for visit in range(VISITS):
            page.goto(url + "?%d" % visit, wait_until="load", timeout=30000)
            page.mouse.move(120, 150)
            page.mouse.move(*_NEAR_THE_BOTTOM)
            page.wait_for_timeout(REST_MS)
            page.mouse.down()
            page.mouse.up()
            page.wait_for_timeout(CLICK_TO_WHEEL_MS)
            page.mouse.wheel(0, 200)
            page.wait_for_function(_SCROLLED_AND_LEFT, timeout=30000)
            events, final = page.evaluate("() => [window.log, scrollY]")
            wheel = [event[0] for event in events].index("wheel")
            out = [round(event[3] - event[2]) for event in events[wheel:] if event[0] == "pointerout"]
            assert final > 100, "the control: the wheel did not scroll: %r" % final
            seen.append((out[0], round(final)))
    return seen


def test_a_wheel_right_after_a_click_reads_the_same_with_the_pointer_drawn_and_not(firefox_binary, url, capsys):
    drawn, hidden = (_scroll_at_the_pointerout(firefox_binary, url, how) for how in (True, False))
    early = [sum(1 for out, final in seen if out < final - 2) for seen in (drawn, hidden)]
    said = "scrollY at the first pointerout and at the end: drawn %r, not drawn %r; before the end %d and %d of %d, p %.4f" % (
        drawn, hidden, early[0], early[1], VISITS, _alike(early[0], early[1], VISITS))
    with capsys.disabled():
        print("\nA1| " + said)
    assert _alike(early[0], early[1], VISITS) >= UNLIKELY, said
