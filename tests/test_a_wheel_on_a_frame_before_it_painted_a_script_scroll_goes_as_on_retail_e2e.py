"""A wheel that reaches a frame of another site before the frame painted a scroll of its script goes as on retail Firefox; after the paint it scrolls the page.

A script scrolls the frame to its end and the frame stays busy, so nothing of that scroll is painted yet. A wheel turned over the frame then is given to the
frame, which the compositor still draws at its top: the frame hears it and the page around it does not move, although by the time the wheel is heard the frame
is at its end. Once the frame has painted the scroll, the same wheel is handed to the page and the page scrolls.

The verdict is "the same as retail" (``_retail_reference``), share against share over the same rounds, in one job. The wheel of ours is ``page.mouse.wheel``.
The wheel of retail is turned from chrome scope, through the entry of the widget with the compositor's hit test, which is the way the wheel of a mouse comes
in. The reference is retail and not Playwright's own Firefox: that one keeps the frame of another site in the process of its page, and its client's wheel
skips the hit test.

On retail the proof that the wheel was turned before the paint is in the page: the ``timeStamp`` of the event lies between the start and the end of the time
the frame was busy. The client of ours may hold a wheel over a busy frame of another process until the frame answers, so its events can be later than that time;
a page is not told when a wheel was turned, and what is compared is what the wheel did. The frame says it is busy with a beacon to the test's server.
"""
from __future__ import annotations

import collections
import threading

import pytest

from _fission_frames import Sites
from _retail_reference import run_retail_twin
from _stock_twin import BrokenControl, both
from _window_origin import observe, wait_for

# wall_clock: a reference browser whose focus is read has the desktop of the job alone
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

CASE = "1920x1080-dpr1.0"
ROUNDS = 12
#: How long the frame is busy: the wheel is turned as soon as the server has the beacon, and the event's own time says whether it was inside.
HOLD_MS = 3000
#: How long the page is looked at after a wheel. It is also longer than the 1.5 s for which Firefox keeps the target of a wheel.
LOOK_S = 2.0

COUNT = "<!doctype html><meta charset=utf-8><script>let turned = 0;\n" \
        "addEventListener('wheel', e => { const d = document.documentElement.dataset; d.wheels = ++turned; d.at = e.timeStamp }, {capture: true, passive: true})</script>"
TALL = "<div style='height:4000px'></div>"
FRAME = COUNT + """<script>
const say = (key, value) => { document.documentElement.dataset[key] = value };
const twoFrames = then => requestAnimationFrame(() => requestAnimationFrame(then));
addEventListener('message', event => {
  const [what, round] = event.data.split(' ');
  if (what === 'settle') twoFrames(() => say('settled', round));
  if (what === 'paint') { window.scrollTo(0, 99999); twoFrames(() => say('painted', '1')) }
  if (what === 'hold') {
    const from = performance.now();
    window.scrollTo(0, 99999);
    navigator.sendBeacon('/held');
    while (performance.now() - from < %d);
    say('held', from + ' ' + performance.now());
  }
})</script>""" % HOLD_MS + TALL

#: One notch of a wheel, as the widget gets it from a mouse.
WIDGET_WHEEL = """
const [x, y] = arguments;
const win = Services.wm.getMostRecentWindow("navigator:browser");
const box = win.gBrowser.selectedBrowser.getBoundingClientRect();
win.windowUtils.sendWheelEvent(box.x + x, box.y + y, 0, 3, 0, win.WheelEvent.DOM_DELTA_LINE, 0, 0, 3, win.windowUtils.WHEEL_EVENT_ASYNC_ENABLED);
return "1";
"""
#: 1 when the frame of the page runs in another process than the page.
OWN_PROCESS = """const bc = Services.wm.getMostRecentWindow("navigator:browser").gBrowser.selectedBrowser.browsingContext;
return bc.children[0].currentWindowGlobal.osPid === bc.currentWindowGlobal.osPid ? "0" : "1";"""


def said(driver, key):
    """What the frame wrote of ``key`` on its root element, "" before it did."""
    return driver.eval_in_frame("document.documentElement.dataset.%s || ''" % key)


def tell(driver, message, key, value):
    """Post ``message`` to the frame and wait until it says ``key`` is ``value``."""
    driver.eval("document.querySelector('iframe').contentWindow.postMessage('%s', '*') || 1" % message)
    assert wait_for(driver, lambda: said(driver, key) == value, 30.0), "the frame never answered %r" % message


def wheel(driver, point):
    """The wheel of the browser ``driver`` drives: the client's on ours, the widget's on retail."""
    if driver.kind == "ours":
        driver.page.mouse.wheel(0, 100)
    else:
        driver.chrome.script(WIDGET_WHEEL, point)


def one_round(driver, url, beacon, held):
    """What the page and the frame read of one wheel, as one sentence."""
    driver.goto(url)
    tell(driver, "settle 1", "settled", "1")
    point = driver.eval("(() => { const r = document.querySelector('iframe').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] })()")
    driver.move(*point)
    tell(driver, "settle 2", "settled", "2")
    own = driver.chrome.script(OWN_PROCESS, [])
    if held:
        beacon.clear()
        driver.eval("document.querySelector('iframe').contentWindow.postMessage('hold', '*') || 1")
        assert beacon.wait(30), "the frame never said it was busy"
    else:
        tell(driver, "paint", "painted", "1")
    wheel(driver, point)
    if held:
        assert wait_for(driver, lambda: said(driver, "held") != "", 30.0), "the frame never came out of its busy time"
        tell(driver, "settle 3", "settled", "3")
    else:
        wait_for(driver, lambda: driver.eval("scrollY") > 0, 10.0)
    outer = observe(driver, lambda: driver.eval("scrollY"), LOOK_S)[-1]
    heard = [("page", driver.eval("document.documentElement.dataset.wheels || ''")), ("frame", said(driver, "wheels"))]
    read = ["page scrolled" if outer > 0 else "page still",
            "frame at its end" if driver.eval_in_frame("scrollY") > 3000 else "frame short of its end",
            "wheel heard by " + ("+".join(name for name, count in heard if count) or "nobody"),
            "frame in its own process" if own == 1 else "frame in the process of the page"]
    if held and driver.kind == "retail":
        at, span = said(driver, "at"), said(driver, "held").split()
        if not at or not float(span[0]) < float(at) < float(span[1]):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the wheel of retail was not turned while the frame was busy (event at %r, busy %r)" % (at, span))
    return ", ".join(read)


def shares(url, beacon):
    def measure(driver):
        return {"scales": driver.scales(),
                "wheel": {name: dict(collections.Counter(one_round(driver, url, beacon, name == "before the paint") for _ in range(ROUNDS)))
                          for name in ("before the paint", "after the paint")}}
    return measure


def test_a_wheel_on_a_frame_before_it_painted_a_script_scroll_goes_as_on_retail(firefox_binary):
    beacon = threading.Event()
    with Sites() as sites:
        sites.route("B", "/frame", FRAME)
        sites.route("B", "/held", lambda handler: beacon.set() or "")
        sites.route("A", "/", COUNT + "<iframe width=400 height=300 src='%s'></iframe>" % sites.url("B", "/frame") + TALL)
        retail, ours = run_retail_twin(CASE, firefox_binary, shares(sites.url("A", "/"), beacon), reads_focus=True)
    reference, got = retail["wheel"], ours["wheel"]
    # the control: the steps reach the two states on retail, or nothing is said about ours
    lost = "page still, frame at its end, wheel heard by frame, frame in its own process"
    if reference["before the paint"] != {lost: ROUNDS} or not all(read.startswith("page scrolled") for read in reference["after the paint"]):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox did not reach the two states: %r" % (reference,))
    assert got == reference, "a wheel on a frame before and after it painted a script's scroll does not go as on retail" + both(CASE, reference, got)
