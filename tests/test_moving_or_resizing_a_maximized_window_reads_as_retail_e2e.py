"""``moveTo``, ``moveBy``, ``resizeTo`` and ``resizeBy`` on a maximized popup and on the maximized main window read as on retail Firefox.

The same page runs on retail Firefox 162.0.2 (Marionette) and on the engine. A popup is opened by a click with ``window.open(url, '', 'popup')`` from a maximized main window, so it is born
maximized; it then makes ONE call and reads itself: at once, after one task, and once the window stops changing, with every ``resize`` event it heard. The main window makes the same calls on
itself. THE SOURCE OF THE EXPECTATION is retail, measured in the same run on the same screen: retail runs first and the engine is given retail's screen size.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _waits import wait_until
from _window_origin import DEADLINE_S

pytestmark = pytest.mark.e2e

#: ``moveToAgain`` is ``moveTo`` on a later popup: the size a popup returns to is the stored size of the main window, which a fresh profile has not written yet when the first popup is born.
CALLS = ("moveTo", "moveBy", "resizeTo", "resizeBy", "moveToAgain")
#: What retail has stored for the main window when a popup is about to open.
STORED_JS = """
const of = name => Services.xulStore.getValue('chrome://browser/content/browser.xhtml', 'main-window', name);
return JSON.stringify({width: of('width'), height: of('height'), sizemode: of('sizemode'), screenX: of('screenX'), screenY: of('screenY')});
"""

#: What both pages run. A reading is [innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY]; ``frames`` holds the distinct readings of the animation frames after the call, in order.
SCRIPT = """
const read = () => [innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY];
const CALLS = {moveTo: () => moveTo(100, 100), moveBy: () => moveBy(10, 10), resizeTo: () => resizeTo(800, 600), resizeBy: () => resizeBy(-100, -100), moveToAgain: () => moveTo(100, 100)};
const frame = () => new Promise(done => requestAnimationFrame(done));
const task = () => new Promise(done => setTimeout(done, 0));
async function still(seen) {
  let last = '', same = 0;
  while (same < 30) {
    await frame();
    const now = String(read());
    if (seen && now !== last) seen.push(read());
    same = now === last ? same + 1 : 0;
    last = now;
  }
  return read();
}
async function run(call) {
  const out = {resizes: [], frames: []};
  out.before = await still();
  const heard = () => out.resizes.push(read());
  addEventListener('resize', heard);
  CALLS[call]();
  out.at_once = read();
  await task();
  out.after_a_task = read();
  out.still = await still(out.frames);
  removeEventListener('resize', heard);
  return out;
}
"""

#: The main page: a row of buttons that open a popup, a row of buttons that make the call on the main window itself; every record is written in ``#log``.
MAIN = ("<!doctype html><meta charset=utf-8><title>main</title><style>html,body{margin:0}button{position:fixed;width:100px;height:40px;margin:0}</style><body>"
        + "".join("<button id=popup-%s style='left:%dpx;top:0'>popup %s</button>" % (call, i * 110, call) for i, call in enumerate(CALLS))
        + "".join("<button id=main-%s style='left:%dpx;top:50px'>main %s</button>" % (call, i * 110, call) for i, call in enumerate(CALLS))
        + "<pre id=log hidden></pre><script>" + SCRIPT + """
const log = {};
const write = (name, record) => { log[name] = record; document.getElementById('log').textContent = JSON.stringify(log); };
addEventListener('message', e => write(e.data.name, e.data.record));
for (const call of Object.keys(CALLS)) {
  document.getElementById('popup-' + call).onclick = () => window.open('/popup#' + call, '', 'popup');
  document.getElementById('main-' + call).onclick = async () => write('main ' + call, await run(call));
}
</script>""")

POPUP = ("<!doctype html><meta charset=utf-8><title>popup</title><body style=margin:0>x<script>" + SCRIPT + """
addEventListener('load', async () => {
  const call = location.hash.slice(1);
  opener.postMessage({name: 'popup ' + call, record: await run(call)}, '*');
  close();
});
</script>""")

LOG = "document.getElementById('log').textContent"
SCREEN = "[screen.width, screen.height, screen.availWidth, screen.availHeight]"
MAXIMIZED = "outerWidth >= screen.availWidth && screenX <= 0"


def _records(driver, url: str, stored=None) -> Dict[str, Any]:
    """Every call, on a popup and then on the main window, on the page at ``url``."""
    driver.goto(url)
    out: Dict[str, Any] = {"screen": driver.eval(SCREEN)}
    for row, target in enumerate(("popup", "main")):
        for i, call in enumerate(CALLS):
            name = "%s %s" % (target, call)
            if stored and target == "popup":
                out["stored before %s" % name] = stored()
            driver.click(i * 110 + 50, row * 50 + 20)
            assert wait_until(lambda: name in json.loads(driver.eval(LOG) or "{}"), DEADLINE_S * 2, lambda: driver.wait_for_timeout(100)), "%s: no record of %r on %s" % (name, driver.eval(LOG), driver.kind)
            assert wait_until(lambda: driver.windows() == 1, DEADLINE_S, lambda: driver.wait_for_timeout(100)), "%s: the popup did not close on %s" % (name, driver.kind)
            out[name] = json.loads(driver.eval(LOG))[name]
    return out


def _retail(url: str) -> Dict[str, Any]:
    from _retail_reference import RetailChrome, RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        session.call("content", "WebDriver:MaximizeWindow", {})
        assert wait_until(lambda: driver.eval(MAXIMIZED), DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: the retail window is not maximized"
        return _records(driver, url, lambda: RetailChrome(session).script(STORED_JS))


def _ours(binary: str, url: str, screen) -> Dict[str, Any]:
    from invisible_playwright import InvisiblePlaywright

    from _retail_reference import PlaywrightDriver

    pin = {"screen.width": screen[0], "screen.height": screen[1], "screen.dpr": 1.0}
    with InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False) as browser:
        return _records(PlaywrightDriver(browser.new_page(), None), url)


def test_moving_or_resizing_a_maximized_window_reads_as_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites:
        sites.route("A", "/main", MAIN)
        sites.route("A", "/popup", POPUP)
        url = sites.url("A", "/main")
        retail = _retail(url)
        ours = _ours(firefox_binary, url, retail["screen"])
    shown = "retail %s\nours %s" % (json.dumps(retail, sort_keys=True), json.dumps(ours, sort_keys=True))
    print(shown)
    born = retail["popup moveTo"]["before"]
    assert born[2] >= retail["screen"][2], "BROKEN CONTROL: the retail popup is not born maximized\n%s" % shown
    different = [] if retail["screen"] == ours["screen"] else ["screen: retail %r, ours %r" % (retail["screen"], ours["screen"])]
    for name in ("%s %s" % (target, call) for target in ("popup", "main") for call in CALLS):
        for step in ("before", "at_once", "after_a_task", "still", "resizes"):
            if retail[name][step] != ours[name][step]:
                different.append("%s, %s: retail %r, ours %r" % (name, step, retail[name][step], ours[name][step]))
    assert not different, "%d readings differ from retail:\n%s\n%s" % (len(different), "\n".join(different), shown)
