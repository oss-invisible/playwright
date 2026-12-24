"""A second page of a context takes the focus of the first one when it is shown, and closing it gives the focus back, as on retail Firefox on Windows.

``::ShowWindow`` activates the window it shows and Windows activates another one when that window is destroyed: the first page reads one ``blur`` and ``document.hasFocus()`` false, and after the close
one ``focus`` and true. Its ``visibilityState`` does not change, because the covering window does not hide it. Closing a window that is behind changes nothing for the one in front; closing the
one in front of four gives the focus to the one that was active before, neither the first opened nor the last; and a key and a click sent to the opener right after its popup is closed each arrive
once. The same steps run on RETAIL Firefox driven by Marionette (``_retail_reference``), which is held to the expected values too, so that they come from the reference.

The reference is retail Firefox on WINDOWS, and ours reads its sequence on both systems. The retail closing cases run in the rows of Windows only: a stock Firefox on Linux is not that reference, and
under an Xvfb display with no window manager two of the three are red on it (run 51428762047, ``test_retail_after_a_close[close_the_front_of_four]`` and
``test_retail_after_a_close[type_after_the_popup_closes]``).

Red on an engine whose window takes no focus when it is shown on a display without a window manager.
"""
from __future__ import annotations

import json
import sys
import time
from typing import Any, List

import pytest
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _waits import GESTURE_NEVER_EXPIRES, wait_until
from _window_origin import launch_case, wait_for

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

CASE = "1920x1080-dpr1.0"
DEADLINE_S = 20.0

#: How long a window that must read no event is given to read one.
QUIET_S = 1.0


def _pause() -> None:
    time.sleep(0.1)


def _stay_quiet() -> None:
    time.sleep(QUIET_S)


PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<script>
window.__log = [];
window.__in = [];
const note = type => window.__log.push(type + ':' + document.hasFocus() + ':' + document.visibilityState);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => note(type));
document.addEventListener('visibilitychange', () => note('visibilitychange'));
document.addEventListener('keydown', () => window.__in.push('keydown:' + document.hasFocus()));
</script>
<button id=open style="position:absolute;left:30px;top:20px;width:160px;height:28px" onclick="window.open('/second', 'p', 'width=300,height=200')">open</button>
<button id=press style="position:absolute;left:30px;top:80px;width:160px;height:28px" onclick="window.__in.push('click:' + document.hasFocus())">press</button>"""
#: What the first page reads of itself: ``[hasFocus, visibilityState, the events since the log was cleared]``.
READ = "[document.hasFocus(), document.visibilityState, window.__log]"

SHOWN: List[Any] = [False, "visible", ["blur:false:visible"]]
CLOSED: List[Any] = [True, "visible", ["blur:false:visible", "focus:true:visible"]]


@pytest.fixture
def sites():
    with Sites() as served:
        for name in ("first", "second", "third", "fourth"):
            served.route("A", "/" + name, PAGE % name)
        yield served


def test_a_new_page_of_the_context_takes_the_focus_and_the_close_gives_it_back(firefox_binary, sites):
    with launch_case(firefox_binary, CASE) as browser:
        context = browser.new_context()      # the context of browser.new_page() refuses a second page, as on stock
        first = context.new_page()
        first.goto(sites.url("A", "/first"))
        first.bring_to_front()
        assert wait_for(first, lambda: first.evaluate("document.hasFocus()"), DEADLINE_S), "the first page never had the focus"
        first.evaluate("() => { window.__log = []; }")
        read = lambda: first.evaluate("() => " + READ)

        second = context.new_page()
        second.goto(sites.url("A", "/second"))
        wait_for(first, lambda: read() == SHOWN, DEADLINE_S)
        assert read() == SHOWN, "the first page after the second one was shown: %r" % read()
        assert second.evaluate("document.hasFocus()") is True, "the new page did not take the focus"

        second.close()
        wait_for(first, lambda: read() == CLOSED, DEADLINE_S)
        assert read() == CLOSED, "the first page after the second one closed: %r" % read()


def test_retail_reads_the_same(sites):
    with RetailSession(retail_executable(), 1.0, reads_focus=True) as retail:
        def call(command: str, **params: Any) -> Any:
            return retail.call("content", command, params)

        def script(source: str) -> Any:
            return call("WebDriver:ExecuteScript", script=source, args=[])["value"]

        def read(expected: Any) -> Any:
            """What the first page reads, once it is ``expected`` or at the deadline."""
            call("WebDriver:SwitchToWindow", handle=first, focus=False)
            look = "const w = window.wrappedJSObject || window; return JSON.stringify([document.hasFocus(), document.visibilityState, w.__log])"
            wait_until(lambda: json.loads(script(look)) == expected, DEADLINE_S, _pause)
            return json.loads(script(look))

        first = call("WebDriver:GetWindowHandle")["value"]
        call("WebDriver:Navigate", url=sites.url("A", "/first"))
        script("(window.wrappedJSObject || window).__log.length = 0")
        second = call("WebDriver:NewWindow", type="window", focus=True)["handle"]
        call("WebDriver:SwitchToWindow", handle=second, focus=False)
        call("WebDriver:Navigate", url=sites.url("A", "/second"))
        seen = read(SHOWN)
        assert seen == SHOWN, "retail does not read what this file expects after the second window was shown: %r" % seen

        call("WebDriver:SwitchToWindow", handle=second, focus=False)
        call("WebDriver:CloseWindow")
        seen = read(CLOSED)
        assert seen == CLOSED, "retail does not read what this file expects after the close: %r" % seen


#: The window in front, read again after the one behind it has closed.
UNTOUCHED: List[Any] = [True, "visible", []]
#: A window behind, before and after it gets the focus back.
BEHIND: List[Any] = [False, "visible", []]
BACK: List[Any] = [True, "visible", ["focus:true:visible"]]
#: One key and one click, each with the document focused.
ONCE = ["keydown:true", "click:true"]


class Ours:
    """The pages of one context of the product."""

    def __init__(self, context: Any, sites: Sites) -> None:
        self.context, self.sites = context, sites

    def open(self, name: str) -> Any:
        page = self.context.new_page()
        page.goto(self.sites.url("A", "/" + name))
        return page

    def front(self, page: Any) -> None:
        page.bring_to_front()
        assert wait_for(page, lambda: page.evaluate("document.hasFocus()"), DEADLINE_S), "a page brought to the front never had the focus"

    def clear(self, page: Any) -> None:
        page.evaluate("() => { window.__log = []; window.__in = []; }")

    def close(self, page: Any) -> None:
        page.close()

    def read(self, page: Any, expected: Any, what: str = READ) -> Any:
        wait_for(page, lambda: page.evaluate("() => " + what) == expected, DEADLINE_S)
        return page.evaluate("() => " + what)

    def popup(self, opener: Any) -> Any:
        with opener.expect_popup() as opened:
            opener.click("#open")
        opened.value.wait_for_load_state()
        return opened.value

    def key_and_click(self, page: Any) -> None:
        page.keyboard.press("a")
        page.click("#press")


class Retail:
    """The windows of a retail Firefox driven by Marionette."""

    def __init__(self, session: RetailSession, sites: Sites) -> None:
        self.session, self.sites = session, sites
        self.first = self.call("WebDriver:GetWindowHandle")["value"]

    def call(self, command: str, **params: Any) -> Any:
        return self.session.call("content", command, params)

    def script(self, source: str) -> Any:
        return self.call("WebDriver:ExecuteScript", script="const w = window.wrappedJSObject || window; " + source, args=[])["value"]

    def switch(self, handle: str, focus: bool = False) -> None:
        self.call("WebDriver:SwitchToWindow", handle=handle, focus=focus)

    def open(self, name: str) -> str:
        if name == "first":
            handle = self.first
        else:
            handle = self.call("WebDriver:NewWindow", type="window", focus=True)["handle"]
        self.switch(handle)
        self.call("WebDriver:Navigate", url=self.sites.url("A", "/" + name))
        return handle

    def front(self, handle: str) -> None:
        self.switch(handle, focus=True)
        assert self.read(handle, True, "document.hasFocus()") is True, "a window brought to the front never had the focus"

    def clear(self, handle: str) -> None:
        self.switch(handle)
        self.script("w.__log.length = 0; w.__in.length = 0")

    def close(self, handle: str) -> None:
        self.switch(handle)
        self.call("WebDriver:CloseWindow")

    def read(self, handle: str, expected: Any, what: str = READ) -> Any:
        self.switch(handle)
        look = "return JSON.stringify(%s)" % what.replace("window.__", "w.__")
        wait_until(lambda: json.loads(self.script(look)) == expected, DEADLINE_S, _pause)
        return json.loads(self.script(look))

    def actions(self, kind: str, *steps: Any) -> None:
        source = {"type": kind, "id": kind, "actions": list(steps)}
        if kind == "pointer":
            source["parameters"] = {"pointerType": "mouse"}
        self.call("WebDriver:PerformActions", actions=[source])
        self.call("WebDriver:ReleaseActions")

    def click(self, x: int, y: int) -> None:
        self.actions("pointer", {"type": "pointerMove", "x": x, "y": y, "origin": "viewport"}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0})

    def popup(self, opener: str) -> str:
        before = set(self.call("WebDriver:GetWindowHandles"))
        self.switch(opener)
        self.click(110, 34)
        new = lambda: [h for h in self.call("WebDriver:GetWindowHandles") if h not in before]
        wait_until(new, DEADLINE_S, _pause)
        opened = new()
        assert opened, "retail opened no popup"
        return opened[0]

    def key_and_click(self, handle: str) -> None:
        self.switch(handle)
        self.actions("key", {"type": "keyDown", "value": "a"}, {"type": "keyUp", "value": "a"})
        self.click(110, 94)


def _close_behind(windows: Any) -> None:
    first = windows.open("first")
    windows.front(first)
    second = windows.open("second")
    windows.front(second)
    windows.clear(second)
    windows.close(first)
    _stay_quiet()
    seen = windows.read(second, UNTOUCHED)
    assert seen == UNTOUCHED, "the window in front after the one behind it closed: %r" % seen


def _close_the_front_of_four(windows: Any) -> None:
    first = windows.open("first")
    second = windows.open("second")
    third = windows.open("third")
    fourth = windows.open("fourth")
    windows.front(second)
    windows.front(fourth)
    for behind in (first, second, third):
        windows.clear(behind)
    seen = windows.read(second, BEHIND)
    assert seen == BEHIND, "the second window before the close: %r" % seen
    windows.close(fourth)
    _stay_quiet()
    seen = windows.read(second, BACK)
    assert seen == BACK, "the window that was active before, after the close: %r" % seen
    seen = windows.read(first, BEHIND)
    assert seen == BEHIND, "the window opened first, after the close: %r" % seen
    seen = windows.read(third, BEHIND)
    assert seen == BEHIND, "the window opened last of those left, after the close: %r" % seen


def _type_after_the_popup_closes(windows: Any) -> None:
    opener = windows.open("first")
    windows.front(opener)
    popup = windows.popup(opener)
    assert windows.read(opener, False, "document.hasFocus()") is False, "the popup did not take the focus from its opener"
    windows.clear(opener)
    windows.close(popup)
    windows.key_and_click(opener)
    _stay_quiet()
    seen = windows.read(opener, ONCE, "window.__in")
    assert seen == ONCE, "the key and the click sent right after the popup closed: %r" % seen


SCENARIOS = [_close_behind, _close_the_front_of_four, _type_after_the_popup_closes]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.__name__.strip("_"))
def test_ours_after_a_close(firefox_binary, sites, scenario):
    with launch_case(firefox_binary, CASE, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        scenario(Ours(browser.new_context(), sites))


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.__name__.strip("_"))
def test_retail_after_a_close(sites, scenario):
    with RetailSession(retail_executable(), 1.0, reads_focus=True) as session:
        scenario(Retail(session, sites))
