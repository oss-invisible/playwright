"""A bar takes its room from the page, as in retail Firefox (F573).

Juggler held every page at the viewport the client reads, also when that viewport is the size of the declared window. So at a scale the page's size was rounded (838 for
838.35 at 225%), and the find bar, the sidebar and a notification bar took no room from it: a page that measures ``innerHeight`` beside such a bar saw no change, which no
Firefox does.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 in a window of the declared size, in the same run, at the same scale, on the same system: the size the page has at
load, the room each bar takes from it, and how often a page that leaves fullscreen is resized. The notification bar of the Linux build of Firefox is taller than the Windows
one, so on Linux it is compared with the step of retail on Windows, as measured in run 52787828782: the product declares Windows.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time

import pytest

import _marionette
import _retail_reference
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _stock_twin import Chrome
from _waits import open_by_key, wait_until
from _window_origin import DEADLINE_S

# The reference reads the focus with a real foreground window, and a desktop has one.
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

ENGINE = "firefox-80"
SEED = 3
LINUX = sys.platform.startswith("linux")
# The declared screen of each scale: Windows offers 200% and 225% only on a screen that keeps 800x600 effective pixels at it, so not on 1920x1080.
SHOWN = [(1920, 1080, 1.0), (1920, 1080, 1.25), (1920, 1080, 1.5), (3840, 2160, 2.0), (3840, 2160, 2.25)]
#: The room a notification bar takes on retail Firefox 162 on Windows, CSS pixels, at the scales where it was measured.
WINDOWS_NOTIFICATION_STEP = {1.25: 39.2, 1.5: 39.33, 2.25: 39.6}
#: One CSS pixel: a bar is rounded to whole device pixels.
ONE_PX = 1.0
#: (the bar, how it closes, the axis of the page it takes from, what the chrome says of it).
BARS = (("find", "unfind", 1, "find"), ("side", "unside", 0, "side"), ("bar", "unbar", 1, "note"))

PAGE = b"""<!doctype html><meta charset=utf-8><title>p</title>
<body style="margin:0;height:3000px">
<a id=go target=_blank>second</a> <button id=fs onclick="document.documentElement.requestFullscreen()">fs</button>
<script>
const id = new URLSearchParams(location.search).get('id');
const heights = [];
let n = 0, k = 0, seen = '';
const state = () => ({inner: [innerWidth, innerHeight], vv: [visualViewport.width, visualViewport.height].map(v => Math.round(v * 100) / 100),
  screen: screen.height, full: document.fullscreenElement ? 1 : 0, n, heights});
const send = () => { seen = JSON.stringify(state()); navigator.sendBeacon('/r?id=' + id, JSON.stringify({k: ++k, ...state()})); };
addEventListener('resize', () => { n++; heights.push(innerHeight); send(); });
document.addEventListener('fullscreenchange', send);
addEventListener('load', send);
setInterval(() => { if (JSON.stringify(state()) !== seen) send(); }, 100);
document.getElementById('go').href = '/p?id=' + id + '2&x=1';
</script>"""

#: Chrome scope: selects the tab of the page ``id``, does ``what`` to its window and says what the window shows.
CHROME = """
const [id, what] = arguments;
for (const w of Services.wm.getEnumerator('navigator:browser')) {
  for (const tab of w.gBrowser.tabs) {
    const b = tab.linkedBrowser;
    if (!b.currentURI.spec.includes('id=' + id + '&')) continue;
    if (w.gBrowser.selectedTab !== tab) w.gBrowser.selectedTab = tab;
    if (what === 'bar') w.gNotificationBox.appendNotification('a-bar', {label: 'a notification', priority: w.gNotificationBox.PRIORITY_INFO_LOW}, []);
    if (what === 'unbar') w.gNotificationBox.removeAllNotifications(true);
    if (what === 'find') w.document.getElementById('cmd_find').doCommand();
    if (what === 'unfind') w.gBrowser.getCachedFindBar(tab).close();
    if (what === 'side') w.SidebarController.show('viewHistorySidebar');
    if (what === 'unside') w.SidebarController.hide();
    if (what === 'shrink') w.resizeBy(-120, -80);
    if (what === 'max') w.maximize();
    const two = x => Math.round(x * 100) / 100;
    const scale = w.devicePixelRatio, find = w.gBrowser.getCachedFindBar(tab), box = b.getBoundingClientRect();
    return JSON.stringify({find: find && !find.hidden ? two(find.getBoundingClientRect().height) : 0,
      side: w.SidebarController.isOpen ? two(w.document.getElementById('sidebar-box').getBoundingClientRect().width) : 0,
      note: two(w.document.getElementById('notifications-toolbar').getBoundingClientRect().height),
      box: [two(box.width), two(box.height)], pin: [b.style.width, b.style.height],
      winpx: [Math.round(w.innerWidth * scale), Math.round(w.innerHeight * scale)], state: w.windowState});
  }
}
return 'null';
"""

DECLARED = """
return JSON.stringify(['width', 'height'].map(side => Services.prefs.getIntPref('zoom.stealth.screen.avail_device_' + side)));
"""

#: Retail: the window brought to ``W`` x ``H`` device pixels of client, the size ours declares for its maximized window.
SIZE_WINDOW = """
const [W, H] = arguments;
const base = window.docShell.treeOwner.QueryInterface(Ci.nsIBaseWindow);
const scale = window.devicePixelRatio;
const got = () => [Math.round(window.innerWidth * scale), Math.round(window.innerHeight * scale)];
const [gw, gh] = got();
if (gw !== W || gh !== H) {
  if (window.windowState !== window.STATE_NORMAL) window.restore();
  const x = {}, y = {}, w = {}, h = {};
  base.getPositionAndSize(x, y, w, h);
  base.setPositionAndSize(0, 0, w.value + W - gw, h.value + H - gh, 0);
}
return JSON.stringify(got());
"""

OPEN_TAB = "gBrowser.addTab(arguments[0], {triggeringPrincipal: Services.scriptSecurityManager.getSystemPrincipal()});"


def _pause():
    time.sleep(0.1)


class Readings:
    """What the pages of one browser said last, by the ``id`` of their address."""

    def __init__(self):
        self.latest = {}

    def take(self, request):
        said = json.loads(request.body)
        page = request.query["id"][0]
        if page not in self.latest or said["k"] > self.latest[page]["k"]:
            self.latest[page] = said
        return b""


@contextlib.contextmanager
def _serving():
    readings = Readings()
    with Sites() as sites:
        sites.route("A", "/p", PAGE)
        sites.route("A", "/r", readings.take)
        yield sites.url("A", "/p"), readings


class Window:
    """A window of one browser: its chrome scripts and what its pages report."""

    def __init__(self, script, readings, declared):
        self._script, self.readings, self.declared = script, readings, declared

    def chrome(self, pid, what=""):
        return self._script(CHROME, [pid, what])

    def is_declared(self, chrome):
        return all(abs(got - wanted) <= 1 for got, wanted in zip(chrome["winpx"], self.declared))

    def read(self, pid, holds=lambda chrome, page: True):
        """``(chrome, page)`` once the chrome shows the page in its box, ``holds`` is true and two looks in a row say the same."""
        seen = {"before": None, "now": None}

        def quiet():
            seen["before"], seen["now"] = seen["now"], (self.chrome(pid), self.readings.latest.get(pid))
            chrome, page = seen["now"]
            return (chrome is not None and page is not None and seen["before"] == seen["now"] and holds(chrome, page)
                    and all(abs(box - inner) <= ONE_PX for box, inner in zip(chrome["box"], page["inner"])))

        assert wait_until(quiet, DEADLINE_S, _pause), "blocked: page %s never settled in the state the step asks: %r" % (pid, seen["now"])
        return seen["now"]


@contextlib.contextmanager
def _screen(monkeypatch, width, height):
    """Linux: a display of the declared size with openbox, the window manager of a desktop. Windows: the desktop of the job."""
    if not LINUX:
        yield
        return
    from _os_focus import a_display_of_its_own
    from _x_window_frame import a_window_manager

    with a_display_of_its_own(monkeypatch, "%dx%dx24" % (width, height)) as display, a_window_manager(display):
        yield


@contextlib.contextmanager
def _ours(binary, monkeypatch, url, readings, width, height, scale, headless=False):
    """Ours, its first tab on ``url`` as page ``f``: ``(browser, page, window)``."""
    from invisible_playwright import InvisiblePlaywright

    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    pin = {"screen.width": width, "screen.height": height, "screen.dpr": scale}
    with InvisiblePlaywright(seed=SEED, pin=pin, binary_path=binary, headless=headless, humanize=False, locale="en-US", **_marionette.launch()) as browser:
        first = browser.new_page()      # Marionette answers only once a window exists
        chrome = Chrome(first)
        try:
            page = browser.new_page()
            page.goto(url + "?id=f&x=1")
            declared = chrome.script(DECLARED)
            yield browser, page, Window(chrome.script, readings, declared)
        finally:
            chrome.close()


class _JobDisplay:
    """The display of the job, where the window manager is: retail stands on it as ours does with ``headless=False``."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def environ(self, base=None):
        return dict(os.environ if base is None else base)


@contextlib.contextmanager
def _retail(monkeypatch, url, readings, scale, declared):
    """Retail Firefox in a window of ``declared`` device pixels, its first tab on ``url`` as page ``f``: ``(session, window)``."""
    monkeypatch.setattr(_retail_reference, "OwnDisplay", _JobDisplay)
    with RetailSession(retail_executable(), scale, reads_focus=True) as session:
        def script(source, args=()):
            return json.loads(session.call("chrome", "WebDriver:ExecuteScript", {"script": source, "args": list(args)})["value"])

        got = {"now": None, "before": None}

        def sized():
            got["before"], got["now"] = got["now"], script(SIZE_WINDOW, declared)
            return got["before"] == got["now"]

        assert wait_until(sized, DEADLINE_S, _pause), "blocked: the retail window never took a size: %r" % got["now"]
        session.call("content", "WebDriver:Navigate", {"url": url + "?id=f&x=1"})
        yield session, Window(script, readings, declared)


def _bar_step(window, bar):
    """One bar opened and closed on page ``f``: the room it took, the resizes the page saw, the size it had after."""
    name, close, axis, key = next(one for one in BARS if one[0] == bar)
    _, before = window.read("f", lambda chrome, page: not chrome[key])
    window.chrome("f", name)
    _, beside = window.read("f", lambda chrome, page: chrome[key] > 0)
    window.chrome("f", close)
    _, after = window.read("f", lambda chrome, page: not chrome[key])
    return {"step": round(before["vv"][axis] - beside["vv"][axis], 2), "resizes": beside["n"] - before["n"], "back": after["vv"]}


def _bars_and_fullscreen(window, enter, leave, holds):
    """On page ``f``: each bar, two entries into fullscreen and out, and the find bar again. ``holds`` is what the window is out of fullscreen."""
    got = {"bars": {bar: _bar_step(window, bar) for bar, *_ in BARS}, "exits": []}
    for _ in range(2):
        window.read("f", holds)
        enter()
        _, inside = window.read("f", lambda chrome, page: page["full"] == 1)
        leave()
        _, out = window.read("f", lambda chrome, page: page["full"] == 0 and holds(chrome, page))
        got["exits"].append({"vv": out["vv"], "resizes": out["n"] - inside["n"], "sizes": sorted(set(out["heights"][inside["n"]:])), "screen": out["screen"]})
    got["find_after"] = _bar_step(window, "find")
    return got


def _same_size(ours, retail):
    return ours["inner"] == retail["inner"] and all(abs(a - b) <= 0.02 for a, b in zip(ours["vv"], retail["vv"]))


@pytest.mark.parametrize("width,height,scale", SHOWN, ids=[str(scale) for _, _, scale in SHOWN])
def test_a_bar_takes_its_room_from_the_page(engine_at_least, firefox_binary, monkeypatch, record_property, width, height, scale):
    engine_at_least(ENGINE)
    with _screen(monkeypatch, width, height), _serving() as (url, readings), _serving() as (retail_url, retail_readings):
        with _ours(firefox_binary, monkeypatch, url, readings, width, height, scale) as (browser, page, window):
            def declared(chrome, said):
                return window.is_declared(chrome)

            _, first = window.read("f", declared)
            with page.context.expect_page() as other:
                open_by_key(page, "#go")
            _, second = window.read("f2", declared)
            new = browser.new_context().new_page()
            new.goto(url + "?id=c&x=1")
            _, of_a_new_context = window.read("c", declared)
            new.context.close()
            other.value.close()
            ours = _bars_and_fullscreen(window, lambda: page.click("#fs"), lambda: page.evaluate("() => { document.exitFullscreen(); }"), declared)
            sizes_declared = window.declared

        with _retail(monkeypatch, retail_url, retail_readings, scale, sizes_declared) as (session, window):
            def click():
                found = session.call("content", "WebDriver:FindElement", {"using": "css selector", "value": "#fs"})["value"]
                session.call("content", "WebDriver:ElementClick", {"id": next(iter(found.values()))})

            def leave():
                session.call("content", "WebDriver:ExecuteScript", {"script": "document.exitFullscreen();", "args": []})

            _, retail_first = window.read("f")
            session.call("chrome", "WebDriver:ExecuteScript", {"script": OPEN_TAB, "args": [retail_url + "?id=f2&x=1"]})
            _, retail_second = window.read("f2")
            retail = _bars_and_fullscreen(window, click, leave, lambda chrome, said: True)

    record_property("sizes_leaving_fullscreen", json.dumps([one["sizes"] for one in ours["exits"]]))
    print("sizes a page saw leaving fullscreen at %s: %r (retail %r)" % (scale, ours["exits"], retail["exits"]))
    wrong = []
    for label, got, wanted in (("first tab", first, retail_first), ("second tab", second, retail_second), ("new context", of_a_new_context, retail_first)):
        if not _same_size(got, wanted):
            wrong.append("%s at load: inner %r, visualViewport %r; retail %r, %r" % (label, got["inner"], got["vv"], wanted["inner"], wanted["vv"]))
    for bar, _, _, _ in BARS:
        got, wanted = ours["bars"][bar], retail["bars"][bar]["step"]
        if bar == "bar" and LINUX:
            wanted = WINDOWS_NOTIFICATION_STEP.get(scale)
        if got["step"] <= 0 or (wanted is not None and abs(got["step"] - wanted) > ONE_PX):
            wrong.append("%s bar took %r CSS pixels from the page; retail takes %r" % (bar, got["step"], wanted))
        if got["resizes"] < 1:
            wrong.append("%s bar: the page was not resized" % bar)
        if got["back"] != first["vv"]:
            wrong.append("%s bar closed: visualViewport %r, %r at load" % (bar, got["back"], first["vv"]))
    for number, out in enumerate(ours["exits"], 1):
        if out["vv"] != first["vv"]:
            wrong.append("exit %d of fullscreen: visualViewport %r, %r at load" % (number, out["vv"], first["vv"]))
        # The first resize out of fullscreen can still carry the size of the screen (F583); no other size is one a page of retail sees.
        if set(out["sizes"]) - {first["inner"][1], out["screen"]}:
            wrong.append("exit %d of fullscreen: the page was resized to heights %r, %r at load on a screen of %r" % (number, out["sizes"], first["inner"][1], out["screen"]))
    # One arm varies by one resize between two runs, retail too.
    most, of_retail = max(out["resizes"] for out in ours["exits"]), max(out["resizes"] for out in retail["exits"])
    if most > of_retail + 1:
        wrong.append("leaving fullscreen resized the page %d times; retail %d times" % (most, of_retail))
    if abs(ours["find_after"]["step"] - retail["find_after"]["step"]) > ONE_PX:
        wrong.append("after fullscreen the find bar took %r CSS pixels; retail takes %r" % (ours["find_after"]["step"], retail["find_after"]["step"]))
    assert not wrong, "\n".join(wrong)


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.25])
def test_a_hidden_window_is_the_declared_one_and_its_page_is_free(engine_at_least, firefox_binary, monkeypatch, scale):
    engine_at_least(ENGINE)
    width, height = (3840, 2160) if scale > 1.5 else (1920, 1080)
    with _serving() as (url, readings), _ours(firefox_binary, monkeypatch, url, readings, width, height, scale, headless=True) as (_, _, window):
        chrome, _ = window.read("f", lambda chrome, page: window.is_declared(chrome))
        step = _bar_step(window, "find")
    assert chrome["pin"] == ["", ""], "the page is held at %r while its window is the declared one" % chrome["pin"]
    assert chrome["state"] == 1, "the window is not maximized: %r" % chrome
    assert step["step"] > 0 and step["resizes"] >= 1, "the find bar took no room from the page: %r" % step


@pytest.mark.parametrize("width,height,scale", [(1920, 1080, 1.25), (3840, 2160, 2.25)], ids=["1.25", "2.25"])
def test_a_window_shrunk_by_hand_and_maximized_again_holds_the_declared_size(engine_at_least, firefox_binary, monkeypatch, width, height, scale):
    """With no bar open a page sees no resize when the window is shrunk from the chrome or when the client sizes another tab; maximized again it reads as at load."""
    engine_at_least(ENGINE)
    with _screen(monkeypatch, width, height), _serving() as (url, readings), _ours(firefox_binary, monkeypatch, url, readings, width, height, scale) as (_, page, window):
        _, load = window.read("f", lambda chrome, said: window.is_declared(chrome))
        with page.context.expect_page() as other:
            open_by_key(page, "#go")
        window.read("f2")
        window.chrome("f", "shrink")
        _, shrunk = window.read("f")
        window.chrome("f", "max")
        chrome, maximized = window.read("f", lambda chrome, said: chrome["state"] == 1)
        other.value.set_viewport_size({"width": 900, "height": 500})
        window.read("f2", lambda chrome, said: said["inner"] == [900, 500])
        _, beside = window.read("f")

    assert [shrunk["n"], maximized["n"], beside["n"]] == [load["n"]] * 3, "the first page was resized: %r, %r, %r; %r at load" % (shrunk, maximized, beside, load)
    assert maximized["vv"] == load["vv"] and beside["vv"] == load["vv"], "maximized again the page reads %r, beside a sized tab %r; %r at load" % (
        maximized["vv"], beside["vv"], load["vv"])
    # openbox maximizes to the screen of the PC, not to the declared window: there the page stays held at the declared size.
    if not LINUX:
        assert chrome["pin"] == ["", ""], "maximized again the page is held at %r" % chrome["pin"]


# At 2.25 the free page reads 838.35 pixels of height, the client says 838 and the command gives the page that whole number, once.
@pytest.mark.parametrize("width,height,scale,resizes", [(1920, 1080, 1.5, 0), (3840, 2160, 2.25, 1)], ids=["1.5", "2.25"])
def test_the_viewport_the_client_reads_sized_again_leaves_the_window(engine_at_least, firefox_binary, monkeypatch, width, height, scale, resizes):
    engine_at_least(ENGINE)
    with _screen(monkeypatch, width, height), _serving() as (url, readings), _ours(firefox_binary, monkeypatch, url, readings, width, height, scale) as (_, page, window):
        _, load = window.read("f", lambda chrome, said: window.is_declared(chrome))
        page.set_viewport_size(page.viewport_size)
        chrome, after = window.read("f")

    assert window.is_declared(chrome) and chrome["state"] == 1, "the window changed: %r, declared %r" % (chrome, window.declared)
    assert after["n"] - load["n"] <= resizes, "the page was resized %d times" % (after["n"] - load["n"])
    assert all(abs(a - b) <= ONE_PX for a, b in zip(after["vv"], load["vv"])), "visualViewport %r, %r before" % (after["vv"], load["vv"])


def test_a_chosen_viewport_does_not_move_beside_a_bar(engine_at_least, firefox_binary, monkeypatch):
    engine_at_least(ENGINE)
    with _screen(monkeypatch, 1920, 1080), _serving() as (url, readings), _ours(firefox_binary, monkeypatch, url, readings, 1920, 1080, 1.25) as (browser, _, window):
        chosen = browser.new_context(viewport={"width": 1280, "height": 720}).new_page()
        chosen.goto(url + "?id=c&x=1")
        _, load = window.read("c")
        read = {}
        for name, close, _, key in BARS:
            window.chrome("c", name)
            _, beside = window.read("c", lambda chrome, said, key=key: chrome[key] > 0)
            window.chrome("c", close)
            window.read("c", lambda chrome, said, key=key: not chrome[key])
            read[name] = (beside["vv"], beside["n"] - load["n"])

    assert load["inner"] == [1280, 720], "the page does not have the viewport the client chose: %r" % load
    assert read == {name: (load["vv"], 0) for name, *_ in BARS}, "a chosen viewport moved beside a bar: %r, %r at load" % (read, load["vv"])
