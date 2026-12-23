"""Six popups a page keeps open at once sit where retail Firefox on Windows puts them.

A page reads ``screenX``/``screenY`` of every popup it opened. Firefox staggers each new browser window from the others
and bounces at the edges of the work area (``AppWindow::StaggerPosition``), so the fourth and later popups depend on the
window size Firefox uses in that walk, not only on the first two positions.

Retail Firefox 159 on the runner's own screen is the reference, at two display scales; ours is launched declaring that
same screen and scale. Windows only: retail on Linux leaves the position to the window manager.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest
from _fission_frames import Sites
from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
from _waits import wait_until

pytestmark = pytest.mark.e2e

POPUPS = 6

PAGE = """<!doctype html><title>opener</title>
<button id="open" style="position:absolute;left:0;top:0;width:200px;height:100px">open</button><pre id="out" style="margin-top:120px">[]</pre>
<script>
const wins = [];
document.getElementById("open").onclick = () => wins.push(window.open("/popup?" + wins.length, "_blank", "width=500,height=400"));
setInterval(() => {
  document.getElementById("out").textContent = JSON.stringify(wins.map(w => w && w.document.readyState === "complete" && w.outerWidth > 0
      ? [w.screenX, w.screenY, w.outerWidth, w.outerHeight, w.innerWidth, w.innerHeight] : null));
}, 100);
</script>"""

SCREEN_JS = """
const s = Cc["@mozilla.org/gfx/screenmanager;1"].getService(Ci.nsIScreenManager).primaryScreen;
const l = {}, t = {}, w = {}, h = {};
s.GetRect(l, t, w, h);
return JSON.stringify({width: w.value, height: h.value});
"""

FIRST_WINDOW_JS = """
for (const win of Services.wm.getEnumerator("navigator:browser")) { win.focus(); break; }
return JSON.stringify({ok: true});
"""

AVAIL = "[screen.width, screen.height, screen.availWidth, screen.availHeight, devicePixelRatio]"


def read_popups(driver, url: str, before_click) -> Dict[str, Any]:
    driver.goto(url)
    screen = driver.eval(AVAIL)
    read = lambda: json.loads(driver.eval("document.getElementById('out').textContent"))
    for n in range(1, POPUPS + 1):
        before_click()
        driver.click(100, 50)
        wait_until(lambda: len(read()) == n and all(read()), 30, lambda: driver.wait_for_timeout(100))
        assert len(read()) == n and all(read()), "popup %d of %s never came: %r" % (n, driver.kind, read())
    return {"screen": screen, "popups": read()}


@pytest.mark.parametrize("dpr", [1.0, 1.75])
def test_six_popups_kept_open_sit_where_retail_puts_them(firefox_binary, dpr):
    from invisible_playwright import InvisiblePlaywright

    with Sites() as sites:
        sites.route("A", "/main", PAGE)
        sites.route("A", "/popup", "<!doctype html><title>popup</title>")
        url = sites.url("A", "/main")

        with RetailSession(retail_executable(), dpr) as session:
            retail_driver = RetailDriver(session)
            session.call("content", "WebDriver:MaximizeWindow", {})
            panel = retail_driver.chrome.script(SCREEN_JS)
            retail = read_popups(retail_driver, url, lambda: retail_driver.chrome.script(FIRST_WINDOW_JS))

        pin = {"screen.width": panel["width"], "screen.height": panel["height"], "screen.dpr": dpr}
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page()
            ours = read_popups(PlaywrightDriver(page, None), url, lambda: None)

    record = "at %s on %r\n  retail screen %r popups [x, y, ow, oh, iw, ih] %r\n  ours   screen %r popups %r" % (
        dpr, panel, retail["screen"], retail["popups"], ours["screen"], ours["popups"])
    print(record)
    assert ours["screen"] == retail["screen"], "the control failed, the two browsers are not on the same screen: " + record
    wrong = [n + 1 for n, (a, b) in enumerate(zip(ours["popups"], retail["popups"])) if a[:2] != b[:2]]
    assert not wrong, "popups %r sit elsewhere than retail's, %s" % (wrong, record)
