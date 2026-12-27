"""While a notification bar arrives and leaves, the page reads it frame by frame, as in retail Firefox: ours against the retail, in a window of the same size.

The bar is the popup blocker's, for a ``window.open`` with no gesture (``_notification_bar``). It slides in a transition of 300 ms and leaves the same way, so a
page reads the change of its height in several frames, never in one jump, with a ``resize`` for each. Three windows: the maximized one of the default viewport,
one of a viewport the client chose at birth, and one of a viewport of the client that it sets again while the bar is up (the window is the one of the command,
and the bar takes from the content whoever chose it). The retail window has the content area of ours and the toolbars of its system, so what is compared with it everywhere is how
the readings of the page move, the window of the page included (how many heights it has while the bar slides, and while it is sized); on Windows, where the retail
is the one of the declared system, the heights of the page too. Both scales are read: at 1.25 the height of a bar is not a whole number of CSS pixels, where a
window measured apart from its content moves by one. There the retail keeps one height of its window, and hears a resize for every height and, as the frames
fall, one that brings no new number. Marionette's recommended prefs turn the blocker off, so both browsers run without them, and with animations
on (a Windows runner may ask the system for reduced motion).
"""
from __future__ import annotations

import sys
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _notification_bar import PAGE, after_change, broken_facts, open_refused_window, still
from _retail_reference import Driver, PlaywrightDriver, run_retail_twin, size_by_content
from _stock_twin import both
from _window_origin import DEADLINE_S, wait_for

pytestmark = pytest.mark.e2e

CASES = ["1920x1080-dpr1.0", "1920x1080-dpr1.25"]
AT_BIRTH = {"width": 1280, "height": 720}
WITH_THE_BAR_UP = {"width": 1000, "height": 600}

#: What a notification bar may be tall, in CSS pixels, and how much of it the first frame may not show yet (it enters 15 pixels short of its place).
BAR_HEIGHTS = (20, 80)
SLIDE = 16

_WINDOW = 'Array.from(Services.wm.getEnumerator("navigator:browser")).find(w => w.gBrowser.selectedBrowser.currentURI.spec.endsWith("/page"))'
WINDOW_JS = """
const win = %s;
return JSON.stringify({
  chrome_inner: [win.innerWidth, win.innerHeight],
  chrome_outer: [win.outerWidth, win.outerHeight],
  blocker: Services.prefs.getBoolPref("dom.disable_open_during_load"),
});
""" % _WINDOW
#: The bar closed as its button closes it.
CLOSE_JS = """
const bar = %s.gBrowser.getNotificationBox().getNotificationWithValue("popup-blocked");
if (bar) bar.close();
return JSON.stringify({closed: !!bar});
""" % _WINDOW
RESIZES = "Number(document.documentElement.dataset.resizes || 0)"


def _phase(driver: Driver, act) -> Dict[str, Any]:
    still(driver, driver.eval)
    heard = driver.eval(RESIZES)
    steps = after_change(driver, driver.eval, act)
    return {"steps": steps, "resizes": driver.eval(RESIZES) - heard}


def _measure(sites, window: str, sized: Dict[str, Any], driver: Driver) -> Dict[str, Any]:
    """What one browser does in ``window``: the frames of the page while the bar arrives, while the window is sized with the bar up, and while the bar leaves.
    ``sized`` carries the content area ours ends at to the retail, which goes second."""
    ours = driver.kind == "ours"
    if ours and window == "chosen-at-birth":
        page = driver.page.context.browser.new_context(viewport=AT_BIRTH).new_page()
        driver = PlaywrightDriver(page, driver.chrome)
    if ours and window == "set-with-the-bar-up":
        driver.page.set_viewport_size(AT_BIRTH)      # from a window the client sized to one it sizes again: the window stays a sized one
    driver.goto(sites.url("A", "/page"))
    if ours and window != "default":
        assert wait_for(driver, lambda: driver.eval("innerHeight") == AT_BIRTH["height"], DEADLINE_S), "the viewport was never applied"
    still(driver, driver.eval)
    record: Dict[str, Any] = {"scales": driver.chrome.script(WINDOW_JS)}
    record["arrival"] = _phase(driver, lambda: open_refused_window(driver.eval))
    if window == "set-with-the-bar-up":
        if ours:
            record["resize"] = _phase(driver, lambda: driver.page.set_viewport_size(WITH_THE_BAR_UP))
            sized["chrome_inner"] = driver.chrome.script(WINDOW_JS)["chrome_inner"]
        else:
            record["resize"] = _phase(driver, lambda: size_by_content(driver.session, sized["chrome_inner"]))
    record["leaving"] = _phase(driver, lambda: driver.chrome.script(CLOSE_JS))
    return record


def _new_heights(phase: Dict[str, Any]) -> int:
    """How many times the page read a height that was not the one before."""
    heights = [step[0] for step in phase["steps"]]
    return sum(1 for a, b in zip(heights, heights[1:]) if a != b)


def _facts(phase: Dict[str, Any]) -> Dict[str, bool]:
    return {
        "the height changes in steps": len({step[0] for step in phase["steps"]}) >= 3,
        "one resize for each height": phase["resizes"] == _new_heights(phase),
    }


def _moved(phase: Dict[str, Any]) -> float:
    """How far down the content went over the phase."""
    return phase["steps"][-1][1] - phase["steps"][0][1]


def _window_heights(phase: Dict[str, Any]) -> int:
    """How many heights the window of the page had over the phase: one when the window stays where it is."""
    return len({step[2] for step in phase["steps"]})


def _assert_bar(record: Dict[str, Any], who: str, window: str, device_pixel: float) -> None:
    for name, way in (("arrival", 1), ("leaving", -1)):
        phase = record[name]
        assert BAR_HEIGHTS[0] <= way * _moved(phase) <= BAR_HEIGHTS[1], "%s, %s: the content did not move by the height of a bar: %r" % (who, name, phase)
        broken = broken_facts(phase["steps"], device_pixel)
        assert not broken, "%s, %s: not true that %s: %r" % (who, name, ", nor that ".join(broken), phase)
        assert _facts(phase)["the height changes in steps"], "%s, %s: not true that the height changes in steps: %r" % (who, name, phase)
    steps = record["arrival"]["steps"]
    assert _moved(record["arrival"]) - (steps[0][0] - steps[1][0]) <= SLIDE, "%s: the first step is not the bar entering %d pixels short of its place: %r" % (who, SLIDE - 1, steps)
    if window == "set-with-the-bar-up":
        first, last = record["resize"]["steps"][0], record["resize"]["steps"][-1]
        assert abs(last[1] - first[1]) <= 1, "%s: sizing the window moved where the content starts: %r" % (who, record["resize"])
        assert abs((last[0] - first[0]) - (last[2] - first[2])) <= 1, "%s: the page and the window did not change height together: %r" % (who, record["resize"])
    else:
        assert record["leaving"]["steps"][-1] == record["arrival"]["steps"][0], "%s: after the bar the page does not read what it read before it: %r" % (who, record)


@pytest.mark.parametrize("window", ["default", "chosen-at-birth", "set-with-the-bar-up"])
@pytest.mark.parametrize("case", CASES)
def test_a_notification_bar_reaches_the_page_in_the_steps_of_retail(case, window, firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    sized: Dict[str, Any] = {}
    scale = float(case.rpartition("dpr")[2])
    device_pixel = 0.0 if scale == 1.0 else 1.0 / scale
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        sites.route("A", "/opened", "<!doctype html><title>opened</title>")
        retail, ours = run_retail_twin(case, firefox_binary, lambda driver: _measure(sites, window, sized, driver),
                                       prefs={"remote.prefs.recommended": False, "ui.prefersReducedMotion": 0})
    print("%s %s: retail %r\n%s %s: ours %r" % (case, window, retail, case, window, ours))
    # the control of the reference: without the blocker, or with a retail that does not slide, the two records would say nothing
    try:
        assert retail["scales"]["blocker"] is True, "the retail runs with the popup blocker off"
        _assert_bar(retail, "retail", window, device_pixel)
    except AssertionError as error:
        raise AssertionError("BROKEN CONTROL, no finding about ours: %s" % error) from error
    said = both(case, retail, ours, "retail")
    assert ours["scales"]["blocker"] is True, "ours runs with the popup blocker off%s" % said
    for name in [key for key in ("arrival", "resize", "leaving") if key in ours]:
        assert _window_heights(ours[name]) == _window_heights(retail[name]), "%s: the window of ours does not move as the retail's: %r, retail %r%s" % (name, ours[name], retail[name], said)
    _assert_bar(ours, "ours", window, device_pixel)
    for name in ("arrival", "leaving"):
        if device_pixel:      # two heights of the window a device pixel apart can round to one CSS height, so the count of resizes is the frames', not the browser's
            assert ours[name]["resizes"] >= _new_heights(ours[name]), "%s: a height of ours came with no resize: %r%s" % (name, ours[name], said)
        else:
            fact = "one resize for each height"
            assert _facts(ours[name])[fact] == _facts(retail[name])[fact], "%s: %s: ours %r, retail %r%s" % (name, fact, ours[name], retail[name], said)
    if window == "set-with-the-bar-up":
        assert ours["resize"]["steps"][-1][0] == WITH_THE_BAR_UP["height"], "the page is not the size the client asked for: %r%s" % (ours["resize"], said)
    if sys.platform == "win32":      # the retail of the declared system: the toolbars and the bar have the same height
        for name in ("arrival", "leaving"):
            assert abs(_moved(ours[name]) - _moved(retail[name])) <= 1, "%s: the bar of ours is not as tall as the retail's: %r, retail %r%s" % (name, ours[name], retail[name], said)
        for name in [key for key in ("arrival", "resize", "leaving") if key in ours]:
            for at in (0, -1):
                assert abs(ours[name]["steps"][at][0] - retail[name]["steps"][at][0]) <= 1, (
                    "%s: the height of the page at rest is not the retail's: %r, retail %r%s" % (name, ours[name], retail[name], said))
