"""Six popups a page keeps open at once sit where retail Firefox on Windows puts them.

A page reads ``screenX``/``screenY`` of every popup it opened. Firefox staggers each new browser window from the others
and bounces at the edges of the work area (``AppWindow::StaggerPosition``), so the fourth and later popups depend on the
window size Firefox uses in that walk, not only on the first two positions.

Retail Firefox 159 on the runner's own screen is the reference, at two display scales; ours is launched declaring that
same screen and scale. Windows only: retail on Linux leaves the position to the window manager.

At 100 % the two are compared position by position. At 175 % they are not: the walk depends on the frame of the window,
which is the one of the Windows the browser runs on (retail: the runner's) or declares (ours), and a page reads the two
as ``outerWidth - innerWidth``. There the same formula is applied to each browser with the frame that browser shows.
"""
from __future__ import annotations

import json
from math import floor
from typing import Any, Dict

import pytest
import sys
from _fission_frames import Sites
from _retail_reference import SEND_JS, BrokenControl, PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _waits import GESTURE_NEVER_EXPIRES, wait_until

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

POPUPS = 6

PAGE = """<!doctype html><title>opener</title>
<button id="open" style="position:absolute;left:0;top:0;width:200px;height:100px">open</button><pre id="out" style="margin-top:120px">[]</pre>
<script>
const wins = [];
document.getElementById("open").onclick = () => wins.push(window.open("/popup?" + wins.length, "_blank", "width=500,height=400"));
setInterval(() => {
  // window.open answers with the first, empty document, already complete: the popup has come when the one it asked for is there
  document.getElementById("out").textContent = JSON.stringify(wins.map(w => w && w.location.pathname === "/popup" && w.document.readyState === "complete" && w.outerWidth > 0
      ? [w.screenX, w.screenY, w.outerWidth, w.outerHeight, w.innerWidth, w.innerHeight] : null));
}, 100);
</script>"""

SCREEN_JS = """
const s = Cc["@mozilla.org/gfx/screenmanager;1"].getService(Ci.nsIScreenManager).primaryScreen;
const l = {}, t = {}, w = {}, h = {};
s.GetRect(l, t, w, h);
return JSON.stringify({width: w.value, height: h.value});
"""

#: ``SEND_JS`` sends to the most recent browser window, and the activation that makes the opener the most recent one again is not immediate: with popups
#: open, a click sent right after ``focus()`` can land in one of them, where there is no button. The opener is the first window of the mediator.
MOST_RECENT = 'Services.wm.getMostRecentWindow("navigator:browser")'
assert MOST_RECENT in SEND_JS
OPENER_SEND_JS = SEND_JS.replace(MOST_RECENT, 'Array.from(Services.wm.getEnumerator("navigator:browser"))[0]')


class OpenerDriver(RetailDriver):
    """Retail's driver with every click sent to the window that opens the popups."""

    def _send(self, kind: str, x: float, y: float, button: int = 0, clicks: int = 0) -> Dict[str, Any]:
        return self.chrome.script(OPENER_SEND_JS, (kind, x, y, button, clicks))


AVAIL = "[screen.width, screen.height, screen.availWidth, screen.availHeight, devicePixelRatio]"


def stagger(avail_width, avail_height, frame, dpr):
    """Where Firefox on Windows puts ``POPUPS`` windows kept open, in CSS px; ``frame`` is ``outerWidth - innerWidth``.

    A new window has the size of the stored main window, 90 % of the work area up to 1280x1040 plus the frame (the main
    window draws its own title bar, so nothing is above its client area). It starts at (4, 4) device px and, on each
    collision, moves by 22 CSS px, bouncing at the right and left edges and returning to the top at the bottom one
    (``AppWindow::StaggerPosition``); then Windows keeps it in the work area, widened by the resize border
    (``nsWindow::ConstrainPosition``). Lengths are turned into device px with the scale of the layout units
    (``60 / round(60 / dpr)``), the walk's constants and the window's size in it with the scale of the screen.
    """
    half_up = lambda value: floor(value + 0.5)
    scale = 60 / half_up(60 / dpr)
    device = lambda css: floor(css * scale + 0.5)
    css = lambda pixels: floor(pixels / scale + 0.5)
    screen = lambda value: floor(value * dpr + 0.5)
    border = device(frame / 2)
    width, height = device(avail_width), device(avail_height)
    born = []
    for size, nonclient in ((int(min(avail_width * 0.9, 1280)), device(frame)),
                            (int(min(avail_height * 0.9, 1040)), device(frame / 2))):
        spec = size + css(nonclient)
        born.append(device(css(device(spec) - nonclient) + css(nonclient)))
    spec_width, spec_height = screen(css(born[0])), screen(css(born[1]))
    offset, slop = screen(22), screen(4)
    opened, positions = [], []
    for _ in range(POPUPS):
        x = y = 4
        bounced_x = bounced_y = 0
        again = True
        while again:
            again = False
            for other_x, other_y in opened:
                if abs(other_x - x) <= slop and abs(other_y - y) <= slop:
                    x += -offset if bounced_x & 1 else offset
                    y += offset
                    if not bounced_x & 1 and x + spec_width > width:
                        x, bounced_x = width - spec_width, bounced_x + 1
                    if bounced_x & 1 and x < 0:
                        x, bounced_x = 0, bounced_x + 1
                    if y + spec_height > height:
                        y, bounced_y = 0, bounced_y + 1
                    again = bounced_x < 2 or bounced_y == 0
                    break
        x = max(min(x, width + border - born[0]), -border)
        y = max(min(y, height + border - born[1]), 0)
        opened.append((x, y))
        positions.append([half_up(x / scale), half_up(y / scale)])
    return positions


def read_popups(driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    screen = driver.eval(AVAIL)
    read = lambda: json.loads(driver.eval("document.getElementById('out').textContent"))
    for n in range(1, POPUPS + 1):
        driver.click(100, 50)
        wait_until(lambda n=n: len(read()) == n and all(read()), 30, lambda: driver.wait_for_timeout(100))
        if driver.kind == "retail" and not (len(read()) == n and all(read())):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: popup %d of retail never came: %r" % (n, read()))
        assert len(read()) == n and all(read()), "popup %d of %s never came: %r" % (n, driver.kind, read())
    return {"screen": screen, "popups": read()}


@pytest.mark.parametrize("dpr", [1.0, 1.75])
def test_six_popups_kept_open_sit_where_retail_puts_them(firefox_binary, dpr):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("A", "/main", PAGE)
        sites.route("A", "/popup", "<!doctype html><title>popup</title>")
        url = sites.url("A", "/main")

        with RetailSession(retail_executable(), dpr, reads_focus=True) as session:
            retail_driver = OpenerDriver(session)
            session.call("content", "WebDriver:MaximizeWindow", {})
            panel = retail_driver.chrome.script(SCREEN_JS)
            retail = read_popups(retail_driver, url)

        pin = {"screen.width": panel["width"], "screen.height": panel["height"], "screen.dpr": dpr}
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False,
                                 extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
            page = browser.new_page()
            ours = read_popups(PlaywrightDriver(page, None), url)

    record = "at %s on %r\n  retail screen %r popups [x, y, ow, oh, iw, ih] %r\n  ours   screen %r popups %r" % (
        dpr, panel, retail["screen"], retail["popups"], ours["screen"], ours["popups"])
    print(record)
    assert ours["screen"] == retail["screen"], "the control failed, the two browsers are not on the same screen: " + record
    assert [p[4:] for p in ours["popups"]] == [p[4:] for p in retail["popups"]], "inner sizes differ: " + record
    if dpr == 1.0:
        wrong = [n + 1 for n, (a, b) in enumerate(zip(ours["popups"], retail["popups"])) if a[:2] != b[:2]]
        assert not wrong, "popups %r sit elsewhere than retail's, %s" % (wrong, record)
        return
    for who, seen in (("retail", retail), ("ours", ours)):
        _, _, avail_width, avail_height = seen["screen"][:4]
        expected = stagger(avail_width, avail_height, seen["popups"][0][2] - seen["popups"][0][4], dpr)
        got = [p[:2] for p in seen["popups"]]
        assert got == expected, "%s: expected %r from its frame, got %r, %s" % (who, expected, got, record)
