"""A page reads the same with the drawn pointer on and off (``show_cursor``).

The pointer the client draws is a node of the chrome document of the window, painted over the page. A page reaches nothing of that
document, so nothing it can ask may differ between the two launches: the mouse and pointer events with their order and fields, the
hit test, the DOM, the styles and the sizes, in a window and in the window it opens, and the time from ``window.open`` to the
request of the new document. That the two launches are not the same launch twice is read from chrome scope: the node is in a
window after a movement with the pointer drawn, and in no window without it.

In the long list of gestures the wheel scrolls with the pointer over the empty page, so that every event can be compared one by
one. A wheel shortly after a click, with the pointer over the element, has a test of its own: the scroll moves the element under the
still pointer, and the page reads where the scroll was when its ``pointerout`` arrived. A node added to or removed from the chrome
document lays the window out again, and after a layout Firefox sends the content a synthesized mouse move, which in the middle of a
scroll raises that event early. So the pointer may lay the window out no more often than a browser without it, at a click too. The
times are compared between two browsers alive together, one with the pointer drawn and one without, opening a window each in turn.

Red when the node takes the pointer (its ``pointer-events`` is not ``none``): the page stops hearing the mouse under it. Red when a
press adds a node to the chrome document and takes it away again: the window is laid out after the click only with the pointer.
"""
from __future__ import annotations

import asyncio
import math
import statistics
import threading
from http.server import BaseHTTPRequestHandler
from typing import Any

import pytest

import _marionette
from _servers import LocalServer
from _stock_twin import PRODUCT_FOCUS_PREFS, Chrome

pytestmark = pytest.mark.e2e

# The times of the two launches are equal within this fraction of the time without the pointer: the margin of the loads.
MARGIN = 0.05
# A time is the sum of the openings of one group, so that the step of the clock weighs little on it.
GROUP = 10
# Groups measured in each browser, after one group that warms them and is not measured.
GROUPS = 12
# Visits of each launch with a wheel right after a click, and how unlikely the two launches must be alike to be called different.
VISITS = 24
UNLIKELY = 0.01
# Between the release of the click and the wheel: anything a click draws and takes away a fraction of a second later is then taken
# away in the middle of the scroll, where a layout of the window is read by the page.
CLICK_TO_WHEEL_MS = 250
# Clicks whose layouts of the window are counted.
CLICKS = 5

_BUTTON_AT = (60, 40)
_NEAR_THE_BOTTOM = (220, 280)          # on the element, which leaves the pointer as soon as the page scrolls
_POINTS = [[30, 30], [220, 160], [300, 250], list(_BUTTON_AT)]

_SCRIPT = """
window.log = [];
window.mutations = [];
window.opened = [];
const describe = t => !t ? null : t === window ? 'window' : t === document ? 'document' : t.nodeName + (t.id ? '#' + t.id : '');
for (const type of ['pointerover', 'pointerenter', 'pointerrawupdate', 'pointermove', 'pointerdown', 'pointerup', 'pointercancel',
    'pointerout', 'pointerleave', 'gotpointercapture', 'lostpointercapture', 'mouseover', 'mouseenter', 'mousemove', 'mousedown',
    'mouseup', 'mouseout', 'mouseleave', 'click', 'dblclick', 'auxclick', 'contextmenu', 'wheel']) {
  window.addEventListener(type, e => window.log.push([type, describe(e.target), describe(e.relatedTarget), e.clientX, e.clientY,
    e.screenX, e.screenY, e.pageX, e.pageY, e.offsetX, e.offsetY, e.movementX, e.movementY, e.button, e.buttons, e.detail,
    e.pointerType, e.pointerId, e.width, e.height, e.pressure, e.deltaX, e.deltaY, e.deltaMode, e.isTrusted]),
    {capture: true, passive: true});
}
window.addEventListener('contextmenu', e => e.preventDefault());
addEventListener('load', () => new MutationObserver(records => {
  for (const r of records) window.mutations.push([r.type, describe(r.target), r.attributeName]);
}).observe(document, {subtree: true, childList: true, attributes: true, characterData: true}));
window.snapshot = points => ({
  events: window.log,
  mutations: window.mutations,
  hit: points.map(([x, y]) => [describe(document.elementFromPoint(x, y)), document.elementsFromPoint(x, y).map(describe)]),
  hover: [...document.querySelectorAll(':hover')].map(describe),
  focus: describe(document.activeElement),
  dom: document.documentElement.outerHTML,
  nodes: document.getElementsByTagName('*').length,
  sheets: [document.styleSheets.length, document.adoptedStyleSheets.length],
  animations: document.getAnimations().length,
  styles: ['html', 'body', '#target'].map(s => {
    const cs = getComputedStyle(document.querySelector(s));
    return [...cs].map(n => n + ':' + cs.getPropertyValue(n)).join(';');
  }),
  sizes: [innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY, scrollX, scrollY, devicePixelRatio,
    document.documentElement.clientWidth, document.documentElement.clientHeight, document.documentElement.scrollWidth,
    document.documentElement.scrollHeight, visualViewport.width, visualViewport.height, visualViewport.offsetLeft,
    visualViewport.offsetTop, visualViewport.scale, screen.width, screen.height, screen.availWidth, screen.availHeight,
    matchMedia('(pointer: fine)').matches, matchMedia('(hover: hover)').matches],
  rects: [...document.querySelectorAll('*')].map(n => { const r = n.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }),
});
"""

_PAGE = ("""<!doctype html><html><head><meta charset="utf-8"><title>page</title><style>
body { margin: 0; height: 2000px; user-select: none; }
button { position: absolute; left: 20px; top: 20px; width: 80px; height: 40px; }
#target { position: absolute; left: 100px; top: 100px; width: 300px; height: 200px; background: #ccc; }
#target:hover { background: #999; }
</style><script>""" + _SCRIPT + """</script></head><body>
<button id="open" onclick="window.opened.push(performance.timeOrigin + performance.now()); window.open('/child')">open</button>
<div id="target"></div>
</body></html>""").encode()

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


_TWO_FRAMES = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


def _settle(page: Any) -> None:
    page.evaluate(_TWO_FRAMES)


def _gestures(page: Any) -> None:
    """The same movements and buttons in every window: over the empty page, over the element with a hover style, and the wheel."""
    page.mouse.move(30, 30)
    page.mouse.move(220, 160, steps=6)
    _settle(page)                                  # the node of the pointer is built a frame after the first movement
    page.mouse.move(221, 161)
    page.mouse.down()
    page.mouse.up()
    page.mouse.click(230, 170)
    page.mouse.dblclick(240, 180)
    page.mouse.click(250, 190, button="right")
    page.mouse.move(120, 150)
    page.mouse.down()
    page.mouse.move(300, 250, steps=4)
    page.mouse.up()
    heard = page.evaluate("() => window.log.filter(e => e[1] === 'DIV#target').map(e => e[0])")
    assert "click" in heard and "mousemove" in heard, "the control: the element under the pointer heard %r" % heard
    page.mouse.move(500, 450)                      # the empty page, before and after the scroll
    _settle(page)
    page.mouse.wheel(0, 200)
    page.evaluate("""() => new Promise(done => { let last = -1; const tick = () => {
        if (scrollY > 0 && scrollY === last) return done(); last = scrollY; setTimeout(tick, 200); }; tick(); })""")
    _settle(page)


def _open(page: Any) -> Any:
    with page.expect_popup() as born:
        page.mouse.click(*_BUTTON_AT)
    child = born.value
    child.wait_for_load_state("load")
    return child


def _read(firefox_binary: str, url: str, drawn: bool) -> dict:
    """What a window and the window it opens read after the same gestures, and whether chrome holds the node of the pointer."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(**_options(firefox_binary, drawn), **_marionette.launch(PRODUCT_FOCUS_PREFS)) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30000)
        _gestures(page)
        opener = page.evaluate("points => window.snapshot(points)", _POINTS)
        page.evaluate("() => { window.log = []; window.scrollTo(0, 0); }")
        _settle(page)
        child = _open(page)
        _gestures(child)
        opened = child.evaluate("points => window.snapshot(points)", _POINTS)
        chrome = Chrome(child)
        try:
            nodes = chrome.script(_NODES, ())
        finally:
            chrome.close()
    return {"the window": opener, "the window it opens": opened, "nodes": nodes}


def test_a_page_reads_the_same_with_the_pointer_drawn_and_not(firefox_binary, url, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    drawn, hidden = _read(firefox_binary, url, True), _read(firefox_binary, url, False)

    assert any(drawn["nodes"]), "the control: with the pointer drawn no window holds its node: %r" % drawn["nodes"]
    assert not any(hidden["nodes"]), "the control: without the pointer a window holds its node: %r" % hidden["nodes"]
    heard = {(event[0], event[1]) for event in hidden["the window"]["events"]}
    for type_ in ("pointermove", "mousemove", "mousedown", "mouseup", "click", "dblclick", "contextmenu"):
        assert (type_, "DIV#target") in heard, "the control: the element heard no %s: %r" % (type_, sorted(heard, key=str))
    assert any(type_ == "wheel" for type_, _ in heard), "the control: the page heard no wheel: %r" % sorted(heard, key=str)

    for window in ("the window", "the window it opens"):
        for what, without in hidden[window].items():
            with_it = drawn[window][what]
            if what == "events":
                for at, (one, other) in enumerate(zip(with_it, without)):
                    assert one == other, "%s, event %d: drawn %r, not drawn %r" % (window, at, one, other)
                assert len(with_it) == len(without), "%s: %d events drawn, %d not drawn" % (window, len(with_it), len(without))
            else:
                assert with_it == without, "%s, %s: drawn %.600r, not drawn %.600r" % (window, what, with_it, without)


def _layouts_of_the_clicks(firefox_binary: str, url: str, drawn: bool) -> dict:
    """How often the window is laid out in the 600 ms after each click, and how strongly the ring of a press is then seen."""
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(**_options(firefox_binary, drawn), **_marionette.launch(PRODUCT_FOCUS_PREFS)) as browser:
        page = browser.new_page()
        page.goto(url, wait_until="load", timeout=30000)
        page.mouse.move(120, 150)
        page.mouse.move(*_NEAR_THE_BOTTOM)              # the node of the pointer is built at the first movement
        page.wait_for_timeout(1500)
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
            page.wait_for_timeout(600)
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
            page.wait_for_timeout(600)
            page.mouse.down()
            page.mouse.up()
            page.wait_for_timeout(CLICK_TO_WHEEL_MS)
            page.mouse.wheel(0, 200)
            page.wait_for_timeout(1500)
            events, final = page.evaluate("() => [window.log, scrollY]")
            wheel = [event[0] for event in events].index("wheel")
            out = [round(event[8] - event[4]) for event in events[wheel:] if event[0] == "pointerout"]
            assert out and final > 100, "the control: no pointerout after the wheel, or no scroll: %r, %r" % (out, final)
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


async def _time_a_window(page: Any) -> float:
    """From ``window.open`` in the click of the page to the request of the new document, in milliseconds."""
    async with page.expect_popup() as born:
        await page.mouse.click(*_BUTTON_AT)
    child = await born.value
    await child.wait_for_load_state("load")
    asked = await child.evaluate("() => performance.timeOrigin + performance.getEntriesByType('navigation')[0].requestStart")
    opened = await page.evaluate("() => window.opened[window.opened.length - 1]")
    await child.close()
    await page.bring_to_front()
    return asked - opened


def test_a_new_window_asks_for_its_document_as_soon_with_the_pointer_drawn_as_without(firefox_binary, url, capsys):
    from invisible_playwright.async_api import InvisiblePlaywright

    async def measure() -> dict:
        times = {True: [], False: []}
        # No chrome-scope reads here, so no Marionette: two browsers alive together cannot both listen on its port.
        async with InvisiblePlaywright(extra_prefs=PRODUCT_FOCUS_PREFS, **_options(firefox_binary, True)) as drawn_browser:
            async with InvisiblePlaywright(extra_prefs=PRODUCT_FOCUS_PREFS,
                                           **_options(firefox_binary, False)) as hidden_browser:
                pages = {}
                for drawn, browser in ((True, drawn_browser), (False, hidden_browser)):
                    page = pages[drawn] = await browser.new_page()
                    await page.goto(url, wait_until="load", timeout=30000)
                    await page.mouse.move(120, 150)        # the node of the pointer is in the opening window
                    await page.evaluate(_TWO_FRAMES)
                for group in range(GROUPS + 1):
                    sums = {True: 0.0, False: 0.0}
                    for pair in range(GROUP):
                        # The order in the pair turns: what a window costs the machine falls on both in the same way.
                        for drawn in ((True, False) if pair % 2 else (False, True)):
                            sums[drawn] += await _time_a_window(pages[drawn])
                    for drawn, total in sums.items():
                        times[drawn].append(total)
        return {drawn: measured[1:] for drawn, measured in times.items()}

    times = asyncio.run(asyncio.wait_for(measure(), 420))
    assert all(t > 0 for t in times[True] + times[False]), "the control: a request before its window.open: %r" % times
    difference = statistics.median(one - other for one, other in zip(times[True], times[False]))
    without = statistics.median(times[False])
    said = "window.open to the request, ms, sum of %d: drawn %.2f, not drawn %.2f, median of the pairs %+.2f (%+.1f%%)" % (
        GROUP, statistics.median(times[True]), without, difference, 100 * difference / without)
    with capsys.disabled():
        print("\nA1| " + said)
    assert abs(difference) <= MARGIN * without, said
