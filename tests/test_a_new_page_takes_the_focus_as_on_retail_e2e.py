"""A second page of a context takes the focus of the first one when it is shown, and closing it gives the focus back, as on retail Firefox on Windows.

``::ShowWindow`` activates the window it shows and Windows activates another one when that window is destroyed: the first page reads one ``blur`` and ``document.hasFocus()`` false, and after the close
one ``focus`` and true. Its ``visibilityState`` does not change, because the covering window does not hide it. The same steps run on RETAIL Firefox driven by Marionette (``_retail_reference``),
which is held to the expected values too, so that they come from the reference.

Red on an engine whose window takes no focus when it is shown on a display without a window manager.
"""
from __future__ import annotations

import json
import time
from typing import Any, List

import pytest
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _window_origin import launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
DEADLINE_S = 20.0

PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<script>
window.__log = [];
const note = type => window.__log.push(type + ':' + document.hasFocus() + ':' + document.visibilityState);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => note(type));
document.addEventListener('visibilitychange', () => note('visibilitychange'));
</script>"""
#: What the first page reads of itself: ``[hasFocus, visibilityState, the events since the log was cleared]``.
READ = "[document.hasFocus(), document.visibilityState, window.__log]"

SHOWN: List[Any] = [False, "visible", ["blur:false:visible"]]
CLOSED: List[Any] = [True, "visible", ["blur:false:visible", "focus:true:visible"]]


@pytest.fixture
def sites():
    with Sites() as served:
        for name in ("first", "second"):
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
    with RetailSession(retail_executable(), 1.0) as retail:
        def call(command: str, **params: Any) -> Any:
            return retail.call("content", command, params)

        def script(source: str) -> Any:
            return call("WebDriver:ExecuteScript", script=source, args=[])["value"]

        def read(expected: Any) -> Any:
            """What the first page reads, once it is ``expected`` or at the deadline."""
            call("WebDriver:SwitchToWindow", handle=first, focus=False)
            end = time.monotonic() + DEADLINE_S
            while True:
                seen = json.loads(script("const w = window.wrappedJSObject || window; return JSON.stringify([document.hasFocus(), document.visibilityState, w.__log])"))
                if seen == expected or time.monotonic() > end:
                    return seen
                time.sleep(0.1)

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
