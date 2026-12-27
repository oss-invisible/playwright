"""A page reads the same with the drawn pointer on and off (``show_cursor``).

The pointer the client draws is a node of the chrome document of the window, painted over the page. A page reaches nothing of that
document, so nothing it can ask may differ between the two launches: the mouse and pointer events with their order and fields, the
hit test, the DOM, the styles and the sizes, in a window and in the window it opens, and the time from ``window.open`` to the
request of the new document. That the two launches are not the same launch twice is read from chrome scope: the node is in a
window after a movement with the pointer drawn, and in no window without it.

The wheel scrolls with the pointer over the empty page: a scroll under a still pointer over the element raises boundary events
that carry where the page was at that frame, so they differ between two launches with the same setting. The times are compared
between two browsers alive together, one with the pointer drawn and one without, opening a window each in turn.

Red when the node takes the pointer (its ``pointer-events`` is not ``none``): the page stops hearing the mouse under it.
"""
from __future__ import annotations

import asyncio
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
# Pairs of windows measured, one in each browser, after one pair that warms them and is not measured.
OPENINGS = 120

_BUTTON_AT = (60, 40)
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
                for pair in range(OPENINGS + 1):
                    # The order in the pair turns: what a window costs the machine falls on both in the same way.
                    for drawn in ((True, False) if pair % 2 else (False, True)):
                        times[drawn].append(await _time_a_window(pages[drawn]))
        return {drawn: measured[1:] for drawn, measured in times.items()}

    times = asyncio.run(asyncio.wait_for(measure(), 240))
    assert all(t > 0 for t in times[True] + times[False]), "the control: a request before its window.open: %r" % times
    difference = statistics.median(one - other for one, other in zip(times[True], times[False]))
    without = statistics.median(times[False])
    said = "window.open to the request, ms: drawn %.2f, not drawn %.2f, median of the pairs %+.2f (%+.1f%%)" % (
        statistics.median(times[True]), without, difference, 100 * difference / without)
    with capsys.disabled():
        print("\nA1| " + said)
    assert abs(difference) <= MARGIN * without, said
