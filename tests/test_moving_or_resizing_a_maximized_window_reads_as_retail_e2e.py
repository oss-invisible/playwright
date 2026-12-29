"""``moveTo``, ``moveBy``, ``resizeTo`` and ``resizeBy`` on a maximized popup and on the maximized main window read as on retail Firefox.

The same page runs on retail Firefox 162.0.2 (Marionette) and on the engine. A popup is opened by a click with ``window.open(url, '', 'popup')`` from a maximized main window, so it is born
maximized; it then makes ONE call and reads itself: at once, after one task, and once the window stops changing, with every ``resize`` event it heard. The main window makes the same calls on
itself. A second page walks to another document and back, with and without an opener, and reads itself at each stop. A first popup is opened and closed before them: the size a popup returns to
is the stored size of the main window, which a fresh profile has not written when its first popup is born. THE SOURCE OF THE EXPECTATION is retail, measured in the same run on the same screen:
retail runs first and the engine is given retail's screen size.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _waits import GESTURE_NEVER_EXPIRES, wait_until
from _window_origin import DEADLINE_S

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: The calls that ask for what the window already has are calls too: each is made on a popup and on the main window.
CALLS = ("moveTo", "moveBy", "resizeTo", "resizeBy", "resizeToSame", "resizeByNothing", "moveToSame", "moveByNothing")
WALKS = ("opener", "noopener")
#: What retail has stored for the main window when a popup is about to open.
STORED_JS = """
const of = name => Services.xulStore.getValue('chrome://browser/content/browser.xhtml', 'main-window', name);
return JSON.stringify({width: of('width'), height: of('height'), sizemode: of('sizemode'), screenX: of('screenX'), screenY: of('screenY')});
"""

#: What the pages run. A reading is [innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY]; ``frames`` holds the distinct readings of the animation frames after the call, in order.
SCRIPT = """
const read = () => [innerWidth, innerHeight, outerWidth, outerHeight, screenX, screenY];
const CALLS = {moveTo: () => moveTo(100, 100), moveBy: () => moveBy(10, 10), resizeTo: () => resizeTo(800, 600), resizeBy: () => resizeBy(-100, -100),
  resizeToSame: () => resizeTo(outerWidth, outerHeight), resizeByNothing: () => resizeBy(0, 0), moveToSame: () => moveTo(screenX, screenY), moveByNothing: () => moveBy(0, 0)};
const frame = () => new Promise(done => requestAnimationFrame(done));
const task = () => new Promise(done => { const c = new MessageChannel(); c.port1.onmessage = () => done(); c.port2.postMessage(0); });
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


def _button(ident: str, label: str, column: int, row: int) -> str:
    return "<button id=%s style='left:%dpx;top:%dpx'>%s</button>" % (ident, column * 110, row * 50, label)


#: The main page: a row of buttons that open a popup, a row that makes the call on the main window itself, a row that opens the walking popups and the warm-up one; every record is in ``#log``.
MAIN = ("<!doctype html><meta charset=utf-8><title>main</title><style>html,body{margin:0}button{position:fixed;width:100px;height:40px;margin:0}</style><body>"
        + "".join(_button("popup-%s" % call, "popup %s" % call, i, 0) for i, call in enumerate(CALLS))
        + "".join(_button("main-%s" % call, "main %s" % call, i, 1) for i, call in enumerate(CALLS))
        + "".join(_button("walk-%s" % kind, "walk %s" % kind, i, 2) for i, kind in enumerate(WALKS))
        + _button("warm", "warm", len(WALKS), 2)
        + "<pre id=log hidden></pre><script>" + SCRIPT + """
const log = {};
const write = (name, record) => { log[name] = record; document.getElementById('log').textContent = JSON.stringify(log); };
addEventListener('message', e => write(e.data.name, e.data.record));
new BroadcastChannel('walk').onmessage = e => write(e.data.name, [e.data.record, e.data.persisted || false]);
for (const call of Object.keys(CALLS)) {
  document.getElementById('popup-' + call).onclick = () => window.open('/popup#' + call, '', 'popup');
  document.getElementById('main-' + call).onclick = async () => write('main ' + call, await run(call));
}
document.getElementById('walk-opener').onclick = () => window.open('/walk#opener', '', 'popup');
document.getElementById('walk-noopener').onclick = () => window.open('/walk#noopener', '', 'popup,noopener');
document.getElementById('warm').onclick = () => window.open('/warm', '', 'popup');
</script>""")

POPUP = ("<!doctype html><meta charset=utf-8><title>popup</title><body style=margin:0>x<script>" + SCRIPT + """
addEventListener('load', async () => {
  const call = location.hash.slice(1);
  opener.postMessage({name: 'popup ' + call, record: await run(call)}, '*');
  close();
});
</script>""")

WARM = "<!doctype html><meta charset=utf-8><title>warm</title><body style=margin:0>x<script>addEventListener('load', () => close());</script>"

#: The walking popup: born, then another document, then back to this one (from the cache or loaded again).
WALK = ("<!doctype html><meta charset=utf-8><title>walk</title><body style=margin:0>x<script>" + SCRIPT + """
const channel = new BroadcastChannel('walk');
const name = location.hash.slice(1);
addEventListener('pageshow', async e => {
  if (!sessionStorage.step) {
    channel.postMessage({name: name + ' born', record: await still()});
    sessionStorage.step = 'gone';
    location.href = '/walk2#' + name;
  } else if (sessionStorage.step === 'other') {
    channel.postMessage({name: name + ' back', record: await still(), persisted: e.persisted});
    close();
  }
});
</script>""")

WALK2 = ("<!doctype html><meta charset=utf-8><title>walk2</title><body style=margin:0>y<script>" + SCRIPT + """
const channel = new BroadcastChannel('walk');
const name = location.hash.slice(1);
addEventListener('load', async () => {
  channel.postMessage({name: name + ' other', record: await still()});
  sessionStorage.step = 'other';
  history.back();
});
</script>""")

#: A popup that only stays, for the client's viewport.
STAY = "<!doctype html><meta charset=utf-8><title>stay</title><body style=margin:0>x<script>" + SCRIPT + "</script>"
STAY_MAIN = "<!doctype html><meta charset=utf-8><title>main</title><body style=margin:0><button id=go style='width:100px;height:40px' onclick=\"window.open('/stay', '', 'popup')\">go</button>"

LOG = "document.getElementById('log').textContent"
SCREEN = "[screen.width, screen.height, screen.availWidth, screen.availHeight]"
MAXIMIZED = "outerWidth >= screen.availWidth && screenX <= 0"


def _click(driver, column: int, row: int) -> None:
    driver.click(column * 110 + 50, row * 50 + 20)


def _logged(driver, name: str) -> Any:
    assert wait_until(lambda: name in json.loads(driver.eval(LOG) or "{}"), DEADLINE_S * 3, lambda: driver.wait_for_timeout(100)), "%s: no record of %r in %s; %s" % (driver.kind, name, driver.eval(LOG), driver.trace())
    return json.loads(driver.eval(LOG))[name]


def _closed(driver, name: str) -> None:
    assert wait_until(lambda: driver.windows() == 1, DEADLINE_S, lambda: driver.wait_for_timeout(100)), "%s: the popup of %r did not close; %s" % (driver.kind, name, driver.trace())


def _records(driver, url: str, stored=None) -> Dict[str, Any]:
    """Every call on a popup and on the main window, and the walks, on the page at ``url``."""
    driver.goto(url)
    out: Dict[str, Any] = {"screen": driver.eval(SCREEN)}
    _click(driver, len(WALKS), 2)
    _closed(driver, "warm")
    if stored:
        assert wait_until(lambda: stored()["width"], DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail has not stored its main window: %s" % stored()
        out["stored"] = stored()
    for row, target in enumerate(("popup", "main")):
        for column, call in enumerate(CALLS):
            name = "%s %s" % (target, call)
            _click(driver, column, row)
            out[name] = _logged(driver, name)
            _closed(driver, name)
    for column, kind in enumerate(WALKS):
        _click(driver, column, 2)
        for stop in ("born", "other", "back"):
            out["walk %s %s" % (kind, stop)] = _logged(driver, "%s %s" % (kind, stop))
        _closed(driver, kind)
    return out


def _retail(url: str) -> Dict[str, Any]:
    from _retail_reference import RetailChrome, RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0, prefs=GESTURE_NEVER_EXPIRES, reads_focus=True) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        session.call("content", "WebDriver:MaximizeWindow", {})
        assert wait_until(lambda: driver.eval(MAXIMIZED), DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: the retail window is not maximized"
        return _records(driver, url, lambda: RetailChrome(session).script(STORED_JS))


def _launch(binary: str, screen):
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": screen[0], "screen.height": screen[1], "screen.dpr": 1.0}
    return InvisiblePlaywright(seed=42, pin=pin, binary_path=binary, headless=True, humanize=False,
                               extra_prefs=GESTURE_NEVER_EXPIRES)


def _ours(binary: str, url: str, screen) -> Dict[str, Any]:
    from _retail_reference import PlaywrightDriver

    with _launch(binary, screen) as browser:
        return _records(PlaywrightDriver(browser.new_page(), None), url)


def test_moving_or_resizing_a_maximized_window_reads_as_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites:
        for path, html in (("/main", MAIN), ("/popup", POPUP), ("/warm", WARM), ("/walk", WALK), ("/walk2", WALK2)):
            sites.route("A", path, html)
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
    for name in ("walk %s %s" % (kind, stop) for kind in WALKS for stop in ("born", "other", "back")):
        if retail[name] != ours[name]:
            different.append("%s: retail %r, ours %r" % (name, retail[name], ours[name]))
    assert not different, "%d readings differ from retail:\n%s\n%s" % (len(different), "\n".join(different), shown)


def test_a_viewport_the_client_sets_on_a_maximized_popup_makes_it_a_normal_window(firefox_binary):
    """A popup born maximized is larger than any viewport the client can set on it, so a viewport resizes it: it is a normal window from then on, at (4, 4) as the retail popup is after ``resizeTo``."""
    with Sites() as sites:
        sites.route("A", "/main", STAY_MAIN)
        sites.route("A", "/stay", STAY)
        with _launch(firefox_binary, [1920, 1080]) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/main"))
            with page.expect_popup() as info:
                page.click("#go")
            popup = info.value
            popup.wait_for_load_state()
            born = popup.evaluate("still()")
            assert born[2] >= 1920 and born[4] < 0, "BROKEN CONTROL: the popup is not born maximized: %r" % born
            popup.set_viewport_size({"width": 1000, "height": 700})
            resized = popup.evaluate("still()")
    frame = [born[2] - born[0], born[3] - born[1]]
    assert resized == [1000, 700, 1000 + frame[0], 700 + frame[1], 4, 4], "a popup the client resized: %r" % resized


def test_a_viewport_the_client_sets_restores_the_main_window_only_when_it_resizes_it(firefox_binary):
    """A viewport of the content the maximized window has resizes nothing, so the window stays maximized, also for a document that reads it anew (another site, another process). One that resizes the
    window makes it a normal window at (4, 4), and a viewport of the first size does not maximize it again."""
    with Sites() as sites:
        for site in ("A", "B"):
            sites.route(site, "/stay", STAY)
        with _launch(firefox_binary, [1920, 1080]) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/stay"))
            born = page.evaluate("still()")
            assert born[2] >= 1920 and born[4] < 0, "BROKEN CONTROL: the main window is not maximized: %r" % born
            content = {"width": born[0], "height": born[1]}
            page.set_viewport_size(content)
            same = page.evaluate("still()")
            page.goto(sites.url("B", "/stay"))
            elsewhere = page.evaluate("still()")
            page.set_viewport_size({"width": 1000, "height": 700})
            smaller = page.evaluate("still()")
            page.set_viewport_size(content)
            back = page.evaluate("still()")
    assert [same, elsewhere] == [born, born], "a viewport that resizes nothing: born %r, after it %r, on another site %r" % (born, same, elsewhere)
    assert smaller[:2] + smaller[4:] == [1000, 700, 4, 4], "a viewport that resizes the window: %r" % smaller
    frame = [smaller[2] - smaller[0], smaller[3] - smaller[1]]
    assert back == [born[0], born[1], born[0] + frame[0], born[1] + frame[1], 4, 4], "the first size again: %r, restored frame %r" % (back, frame)
