"""A popup is never smaller than the smallest window Windows allows, at any declared scale.

On Windows a window has a minimum track size (``SM_CXMINTRACK``, ``SM_CYMINTRACK``: 136x39 device pixels at scale 1.0), so ``window.open`` with a tiny size, ``resizeTo(1,1)`` and
a ``resizeBy`` far below zero stop there: a popup's ``outerWidth`` is never below its ``innerWidth``, and its frame is the same at every size. Ours declared the window and took the
minimum from the machine it ran on, so on Linux there was none, and on Windows a tiny popup read ``outerWidth`` 116 with ``innerWidth`` 100.

THE SOURCE OF THE EXPECTATION is, at scale 1.0 on Windows, retail Firefox 159 measured in the same run; at every scale, the core's formula of the minimum (win32kfull's).
A scale other than the machine's has no retail reference: ``layout.css.devPixelsPerPx`` does not move the system's minimum track size.

A popup as ``window.open`` opens it is not at the minimum height: Firefox raises a requested inner size below 100 CSS pixels to 100 (``nsWindowWatcher.cpp:2395``), so it reads
``innerHeight`` 100 and that plus the popup's chrome and border outside; a requested width above the minimum's inner width is kept (120 at scale 1.25, where the minimum is 118); ``resizeTo`` and ``resizeBy`` do not have this floor. Retail 159 at scale 1.0 reads 120x100 inside and
136x180 outside for ``width=1,height=1``, and 120x54 and 136x134 after ``resizeTo`` (GitHub run 51202954017).
"""
from __future__ import annotations

import json
import sys
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _waits import GESTURE_NEVER_EXPIRES, wait_until
from _window_origin import launch_case

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

_DEADLINE_S = 60.0

MAIN = ("<!doctype html><title>main</title><body style='margin:0'><button id=b style='position:fixed;left:20px;top:20px;width:160px;height:40px'>open</button>"
        "<pre id=log hidden></pre><script>"
        "addEventListener('message', e => { document.getElementById('log').textContent = e.data; });"
        "document.getElementById('b').onclick = () => window.open('/popup', '_blank', decodeURIComponent(location.search.slice(1)));"
        "</script>")

# The popup reads itself: opened, after resizeTo(1,1), and after resizeBy far below zero from a normal size. A size is read once it stops changing.
POPUP = """<!doctype html><title>popup</title><script>
const read = () => [innerWidth, innerHeight, outerWidth, outerHeight];
const events = [];
addEventListener('resize', () => events.push(read()));
const frame = () => new Promise(done => requestAnimationFrame(done));
const changed = () => new Promise(done => addEventListener('resize', done, {once: true}));
async function still() {
  let last = '', same = 0;
  while (same < 30) { await frame(); const now = String(read()); same = now === last ? same + 1 : 0; last = now; }
  return read();
}
async function apply(call) { const heard = changed(); call(); await heard; return still(); }
addEventListener('load', async () => {
  const out = {opened: await still()};
  out.to = await apply(() => resizeTo(1, 1));
  out.normal = await apply(() => resizeTo(500, 400));
  out.by = await apply(() => resizeBy(-1000, -1000));
  out.events = events;
  opener.postMessage(JSON.stringify(out), '*');
  close();
});
</script>"""

FEATURES = ("width=1,height=1", "width=50,height=50", "width=120,height=100")

LOG = "document.getElementById('log').textContent"


def _read(driver, url: str, features: str) -> Dict[str, Any]:
    driver.goto("%s?%s" % (url, features))
    driver.click(100, 40)
    assert wait_until(lambda: driver.eval(LOG), _DEADLINE_S, lambda: driver.wait_for_timeout(100)), "the popup of %r never reported" % features
    return json.loads(driver.eval(LOG))


def _ours(binary: str, case: str, url: str) -> Dict[str, Dict[str, Any]]:
    from _retail_reference import PlaywrightDriver

    with launch_case(binary, case, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        driver = PlaywrightDriver(browser.new_page(), None)
        return {features: _read(driver, url, features) for features in FEATURES}


def _retail(url: str) -> Dict[str, Dict[str, Any]]:
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        driver = RetailDriver(session)
        return {features: _read(driver, url, features) for features in FEATURES}


def _hold(readings: Dict[str, Dict[str, Any]], scale: float) -> None:
    from invisible_core import window_frame as wf

    dpi = wf.dpi_of_scale(scale)
    border = wf.border(dpi)
    narrow = round(wf.min_track_width(dpi) / scale)
    narrow_inner = round((wf.min_track_width(dpi) - 2 * border) / scale)
    # The height has a second floor: no window is shorter than its chrome document, 95px (browser-shared.css, :root min-height), plus the frame around the client area.
    lowest = max(wf.min_track_height(dpi), round(95 * scale) + wf.popup_client_top(dpi) + border)
    low = round(lowest / scale)
    low_inner = round((lowest - wf.popup_ui(scale) - border) / scale)
    # What window.open itself gives: an inner height of 100 (nsWindowWatcher's floor), more than the minimum above.
    opened_h = (100, round((round(100 * scale) + wf.popup_ui(scale) + border) / scale))
    for features, seen in readings.items():
        # The width window.open asks for, where it is above the minimum's inner width; else the minimum.
        asked = int(dict(pair.split("=") for pair in features.split(","))["width"])
        opened_w = (asked, round((round(asked * scale) + 2 * border) / scale)) if asked > narrow_inner else (narrow_inner, narrow)
        frame_w, frame_h = seen["normal"][2] - seen["normal"][0], seen["normal"][3] - seen["normal"][1]
        assert abs(frame_w - 2 * border / scale) < 1, "%s at %s: the frame of the normal window is not two declared borders: %r" % (features, scale, seen["normal"])
        # innerWidth and outerWidth are two device sizes, each rounded to CSS pixels on its own, so at a fractional scale the frame a page subtracts differs by one pixel
        # between the minimum (round(166/1.25) - round(148/1.25) = 133 - 118) and a normal size (500 - 486): the device frame is the same, its CSS reading is not.
        narrow_frame, low_frame = narrow - narrow_inner, low - low_inner
        for step in ("opened", "to", "by"):
            inner_w, inner_h, outer_w, outer_h = seen[step]
            assert (inner_w, outer_w) == (opened_w if step == "opened" else (narrow_inner, narrow)), "%s %s at %s: the width is not the expected one: %r" % (features, step, scale, seen[step])
            assert (inner_h, outer_h) == (opened_h if step == "opened" else (low_inner, low)), "%s %s at %s: the height is not the expected one: %r" % (features, step, scale, seen[step])
        assert seen["to"] == seen["by"], "%s at %s: resizeTo(1,1) and resizeBy(-1000,-1000) stop at different sizes: %r %r" % (features, scale, seen["to"], seen["by"])
        assert seen["events"], "%s at %s: no resize event" % (features, scale)
        for inner_w, inner_h, outer_w, outer_h in seen["events"]:
            assert (outer_w - inner_w, outer_h - inner_h) == (narrow_frame if outer_w == narrow else frame_w, low_frame if outer_h == low else frame_h) and outer_w >= narrow and outer_h >= low, "%s at %s: a resize event read %r" % (features, scale, (inner_w, inner_h, outer_w, outer_h))


def test_a_popup_is_opened_and_resized_no_smaller_than_the_minimum(firefox_binary, monkeypatch):
    with Sites() as sites:
        sites.route("A", "/main", MAIN)
        sites.route("A", "/popup", POPUP)
        url = sites.url("A", "/main")
        ours = _ours(firefox_binary, "1920x1080-dpr1.0", url)
        _hold(ours, 1.0)
        _hold(_ours(firefox_binary, "1920x1080-dpr1.25", url), 1.25)
        if sys.platform == "win32":
            monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
            retail = _retail(url)
            _hold(retail, 1.0)
            for features in FEATURES:
                for step in ("opened", "to", "normal", "by"):
                    assert ours[features][step] == retail[features][step], "%s %s: ours %r, retail %r" % (features, step, ours[features][step], retail[features][step])


def test_a_popup_the_client_resizes_keeps_its_frame(firefox_binary):
    """``set_viewport_size`` resizes a popup from the browser window, not through its page: the outer size follows the inner one and the frame stays."""
    with Sites() as sites:
        sites.route("A", "/main", MAIN)
        sites.route("A", "/popup", "<!doctype html><title>popup</title>")
        with launch_case(firefox_binary, "1920x1080-dpr1.0", extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            page = browser.new_page()
            page.goto("%s?%s" % (sites.url("A", "/main"), "width=500,height=400"))
            with page.expect_popup() as opened:
                page.click("#b")
            popup = opened.value
            popup.wait_for_load_state()
            read = "() => [innerWidth, innerHeight, outerWidth - innerWidth, outerHeight - innerHeight]"
            born = popup.evaluate(read)
            assert born[2] >= 0 and born[3] >= 0, born
            for width, height in ((300, 200), (700, 500)):
                popup.set_viewport_size({"width": width, "height": height})
                popup.wait_for_function("([w, h]) => innerWidth === w && innerHeight === h", arg=[width, height])
                seen = popup.evaluate(read)
                assert seen == [width, height, born[2], born[3]], "a popup born %r reads %r at %dx%d" % (born, seen, width, height)
            # The page asks again: the outer size follows its request, the one set aside by the client does not stick.
            for script, outer in (("() => window.resizeTo(520, 430)", [520, 430]), ("() => window.resizeBy(40, 30)", [560, 460])):
                popup.evaluate(script)
                popup.wait_for_function("([w, h, fw, fh]) => outerWidth === w && outerHeight === h && innerWidth === w - fw && innerHeight === h - fh", arg=outer + born[2:])
