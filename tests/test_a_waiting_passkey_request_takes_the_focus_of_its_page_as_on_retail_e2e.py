"""A WebAuthn request that waits for a person takes the focus from its page, as the dialog of Windows Hello does on retail Firefox on Windows.

THE SOURCE OF THE EXPECTATION is retail Firefox 162.0.2 on Windows runners with a desktop: while the request waits and its dialog holds the foreground, the page reads one ``blur``,
``document.hasFocus()`` false and ``matches(':-moz-window-inactive')`` true, and its ``visibilityState`` does not change. ``abort()`` gives the focus back, and a new request made by the task that
aborts ends in ``NotAllowedError``: the page does not have the focus yet, and the API refuses it.

The focus does not go in the task that asks: it goes when the dialog takes the foreground. That took 94 to 243 ms (median 135) on a machine that had shown the dialog before (106 requests, probe runs
52145413472, 52149094685, 52150154884 and 52150440642) and 476 to 3295 ms for the first dialog of a freshly started machine (16 machines), so no time is asserted.

Whether the dialog takes the foreground is up to the desktop: once input has been injected, the foreground lock of a runner can keep it behind, and the page of retail then keeps the focus (probe run
52336045701). The retail step asks the system which of the two happened and requires the ``blur`` if, and only if, the dialog holds the foreground.

The retail steps run in the row of Windows only, and on the first request of a session only: on two of four machines no later request kept the dialog open (probe run 52145413472). Ours run the same
steps on Windows and on Linux, for the first request and for a later one; the client still types, clicks, fills and navigates while a request waits, and only the page of the request loses the focus.

Red on an engine that leaves the focus to a page whose request waits.
"""
from __future__ import annotations

import json
import sys
import time
from typing import Any, List

import pytest
from _desktop_front import _user32, _visible_windows, _window
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _waits import wait_until
from _window_origin import launch_case, observe, wait_for

# wall_clock: a reference that reads the focus has the desktop of the job alone
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

CASE = "1920x1080-dpr1.0"
DEADLINE_S = 20.0
#: How long the two pages are watched for a focus that must not move.
WATCHED_S = 1.0

#: The window of the dialog of Windows Hello (``CredentialUIBroker.exe``).
DIALOG_CLASS = "Credential Dialog Xaml Host"
#: How long a dialog that is on the screen may take to take the foreground. Retail's page read its ``blur`` at most 749 ms after the dialog was visible.
TAKEN_S = 5.0

PAGE = """<!doctype html><meta charset=utf-8><title>passkey</title>
<script>
window.__log = [];
window.__pressed = 0;
window.__ends = null;
const note = type => window.__log.push(type + ':' + document.hasFocus() + ':' + document.visibilityState);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => note(type));
document.addEventListener('visibilitychange', () => note('visibilitychange'));
const bytes = () => crypto.getRandomValues(new Uint8Array(32));
const request = (kind, signal) => kind === 'create'
  ? navigator.credentials.create({signal, publicKey: {rp: {name: 'test', id: location.hostname}, user: {id: bytes(), name: 'u', displayName: 'u'},
      challenge: bytes(), pubKeyCredParams: [{type: 'public-key', alg: -7}], timeout: 120000}})
  : navigator.credentials.get({signal, publicKey: {challenge: bytes(), rpId: location.hostname, timeout: 120000}});
const end = promise => promise.then(() => ['resolved', ''], error => [error.name, error.message]);
window.__ask = kind => {
  const aborter = new AbortController();
  window.__ends = null;
  window.__one = {kind, aborter, over: false};
  const one = window.__one;
  one.end = end(request(kind, aborter.signal)).then(read => { one.over = true; return read; });
  window.__focusInItsTask = document.hasFocus();
};
window.__abort = () => {
  const one = window.__one;
  one.aborter.abort();
  one.end.then(read => { window.__ends = [read]; });
};
// abort() and a new request made by the same task
window.__abortAndAskAgain = () => {
  const one = window.__one, two = new AbortController();
  one.aborter.abort();
  Promise.all([one.end, end(request(one.kind, two.signal))]).then(read => { window.__ends = read; });
};
</script>
<input id=typed><input id=filled><button id=press onclick="window.__pressed++">press</button>"""

#: What a page reads of itself: the focus, the state of its window, its visibility and the events since the log was cleared.
READ = "[document.hasFocus(), document.documentElement.matches(':-moz-window-inactive'), document.visibilityState, window.__log]"
BEFORE: List[Any] = [True, False, "visible", []]
WAITING: List[Any] = [False, True, "visible", ["blur:false:visible"]]
OVER: List[Any] = [True, False, "visible", ["blur:false:visible", "focus:true:visible"]]
NOT_ALLOWED = ["NotAllowedError", "CredentialsContainer request is not allowed."]


def _pause() -> None:
    time.sleep(0.05)


@pytest.fixture
def sites():
    with Sites() as served:
        served.route("B", "/passkey", PAGE)
        served.route("B", "/other", PAGE)
        yield served


def _read(page: Any, expected: Any, what: str = READ) -> Any:
    """What ``page`` reads, once it is ``expected`` or at the deadline."""
    wait_for(page, lambda: page.evaluate("() => " + what) == expected, DEADLINE_S)
    return page.evaluate("() => " + what)


def _dialog_is_up(in_front: bool = False) -> bool:
    """Whether the system shows the dialog of Windows Hello; with ``in_front``, whether that dialog holds the foreground."""
    user32 = _user32()
    windows = [user32.GetForegroundWindow() or 0] if in_front else _visible_windows(user32)
    return any(_window(user32, window)[1] == DIALOG_CLASS for window in windows)


def _open(context: Any, sites: Sites) -> Any:
    page = context.new_page()
    page.goto(sites.url("B", "/passkey"))
    return page


def _front(page: Any) -> None:
    page.bring_to_front()
    assert wait_for(page, lambda: page.evaluate("document.hasFocus()"), DEADLINE_S), "a page brought to the front never had the focus"
    page.evaluate("() => { window.__log = []; }")


def _ask(page: Any, kind: str) -> None:
    """A request of ``page``, waited for until the page has lost the focus."""
    page.evaluate("kind => window.__ask(kind)", kind)
    assert page.evaluate("() => window.__focusInItsTask") is True, "the focus went in the task of the request, before any dialog can be up"
    seen = _read(page, WAITING)
    assert seen == WAITING, "the page while its request waits: %r" % seen
    assert page.evaluate("() => window.__one.over") is False, "the request did not wait: %r" % page.evaluate("() => window.__one.end")


def _abort_and_ask_again(page: Any) -> None:
    page.evaluate("() => window.__abortAndAskAgain()")
    wait_for(page, lambda: page.evaluate("() => window.__ends !== null"), DEADLINE_S)
    ends = page.evaluate("() => window.__ends")
    assert ends and ends[0][0] == "AbortError" and ends[1] == NOT_ALLOWED, "the aborted request and the one made by the same task: %r" % ends
    seen = _read(page, OVER)
    assert seen == OVER, "the page after abort(): %r" % seen


@pytest.mark.parametrize("kind", ["create", "get"])
def test_a_waiting_request_takes_the_focus_of_its_page_and_abort_gives_it_back(kind, firefox_binary, sites):
    with launch_case(firefox_binary, CASE) as browser:
        page = _open(browser.new_context(), sites)
        for _request in ("the first of the session", "a later one"):
            _front(page)
            _ask(page, kind)
            _abort_and_ask_again(page)


@pytest.mark.parametrize("kind", ["create", "get"])
def test_retail_takes_the_focus_of_the_page_of_a_waiting_request_the_same_way(kind, sites):
    with RetailSession(retail_executable(), 1.0, reads_focus=True) as retail:
        def script(source: str) -> Any:
            return retail.call("content", "WebDriver:ExecuteScript", {"script": "const w = window.wrappedJSObject || window; " + source, "args": []})["value"]

        def read(what: str) -> Any:
            return json.loads(script("return JSON.stringify(%s)" % what.replace("window.__", "w.__")))

        def read_until(expected: Any) -> Any:
            wait_until(lambda: read(READ) == expected, DEADLINE_S, _pause)
            return read(READ)

        retail.call("content", "WebDriver:Navigate", {"url": sites.url("B", "/passkey")})
        wait_until(lambda: read("document.hasFocus()") is True, DEADLINE_S, _pause)
        script("w.__log.length = 0")
        seen = read(READ)
        assert seen == BEFORE, "the retail page before the request: %r" % seen
        assert wait_until(lambda: not _dialog_is_up(), DEADLINE_S, _pause), "a dialog of an earlier request is still on the desktop"
        script("w.__ask('%s')" % kind)
        assert read("window.__focusInItsTask") is True, "retail took the focus in the task of the request"
        assert wait_until(_dialog_is_up, DEADLINE_S, _pause), "retail showed no dialog for its request: %r" % read("window.__one.over")
        if wait_until(lambda: _dialog_is_up(in_front=True), TAKEN_S, _pause):
            seen = read_until(WAITING)
            assert seen == WAITING, "retail does not read what this file expects while its dialog holds the foreground: %r" % seen
            script("w.__abortAndAskAgain()")
            wait_until(lambda: read("window.__ends") is not None, DEADLINE_S, _pause)
            ends = read("window.__ends")
            assert ends and ends[0][0] == "AbortError" and ends[1] == NOT_ALLOWED, "retail ends the two requests as %r" % ends
            seen = read_until(OVER)
            assert seen == OVER, "retail does not read what this file expects after abort(): %r" % seen
        else:
            seen = [read(READ), read("window.__one.over")]
            assert seen == [BEFORE, False], "retail took the focus of its page while its dialog stayed behind: %r" % seen
            script("w.__abort()")
            wait_until(lambda: read("window.__ends") is not None, DEADLINE_S, _pause)
            ends = read("window.__ends")
            assert ends and ends[0][0] == "AbortError", "retail ends the aborted request as %r" % ends
            seen = read(READ)
            assert seen == BEFORE, "the retail page whose dialog stayed behind, after abort(): %r" % seen
        assert wait_until(lambda: not _dialog_is_up(), DEADLINE_S, _pause), "the dialog stayed after abort()"


def test_the_client_types_clicks_fills_and_navigates_while_a_request_waits(firefox_binary, sites):
    with launch_case(firefox_binary, CASE) as browser:
        page = _open(browser.new_context(), sites)
        _front(page)
        page.click("#typed")
        _ask(page, "create")
        page.keyboard.type("abc")
        page.click("#press")
        page.fill("#filled", "def")
        done = "[document.getElementById('typed').value, document.getElementById('filled').value, window.__pressed, window.__one.over]"
        seen = _read(page, ["abc", "def", 1, False], done)
        assert seen == ["abc", "def", 1, False], "the input of the client while the request waits: %r" % seen
        seen = page.evaluate("() => [document.hasFocus(), document.documentElement.matches(':-moz-window-inactive')]")
        assert seen == [False, True], "the input of the client gave the page the focus back: %r" % seen
        # The page goes away with its request: the next one has the focus. Its log is not read: the focus may come back before or after it has loaded.
        page.goto(sites.url("B", "/other"), timeout=30_000)
        flags = "[document.hasFocus(), document.documentElement.matches(':-moz-window-inactive'), document.visibilityState]"
        seen = _read(page, BEFORE[:3], flags)
        assert seen == BEFORE[:3], "the page after goto() with a request waiting: %r" % seen


def test_only_the_page_of_the_request_loses_the_focus(firefox_binary, sites):
    with launch_case(firefox_binary, CASE) as browser:
        context = browser.new_context()
        asking = _open(context, sites)
        other = _open(context, sites)
        _front(asking)
        other.evaluate("() => { window.__log = []; }")
        _ask(asking, "create")
        behind = "[document.hasFocus(), document.visibilityState, window.__log]"
        seen = _read(other, [False, "visible", []], behind)
        assert seen == [False, "visible", []], "the page behind while the other one asks: %r" % seen

        other.bring_to_front()
        front: List[Any] = [True, False, "visible", ["focus:true:visible"]]
        seen = _read(other, front)
        assert seen == front, "the other page brought to the front while the request waits: %r" % seen
        asking.evaluate("() => window.__one.aborter.abort()")
        # Past the time the engine gives the focus back: the page in front keeps it, and the one behind does not take it.
        both = lambda: [other.evaluate("() => " + READ), asking.evaluate("() => [document.hasFocus(), window.__log]")]
        held = [front, [False, ["blur:false:visible"]]]
        seen = observe(other, both, WATCHED_S)
        assert seen == [held], "the two pages after the request of the one behind is aborted: %r" % seen

        asking.bring_to_front()
        seen = _read(asking, OVER)
        assert seen == OVER, "the page of the aborted request brought to the front: %r" % seen
