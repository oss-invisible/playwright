"""A command for a page in another window gives that window the focus before its key or press goes out, as on Windows.

The automation sends a key to the page it names and focuses that page's window first. Windows activates a window before ``SetFocus`` returns, so the page already has the focus when the key arrives;
GTK activates it only when the window manager answers, and a key that went out in between was heard by a document without the focus: the button did not click and nothing opened. A page reads it in
``document.hasFocus()`` inside ``keydown``, and in a click that never comes. A change of window is one ``blur`` of the window left and one ``focus`` of the window entered; and a dropdown that a press
opens right after the change stays open, although the focus-out of the window left arrives later.

Two pages, two windows of one browser. Red on an engine that answers ``SetFocus`` before the window is active.

The browser of the changes runs without Marionette: Marionette sets ``focusmanager.testmode`` (``remote/shared/RecommendedPreferences.sys.mjs:347``), and in that mode ``RaiseWindow`` only posts
the activation to a later task (``dom/base/nsFocusManager.cpp:3269``), so the key leaves before the focus, on a browser no user runs. The dropdown test needs Marionette to read the menu and puts the
pref back to the product's value.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _stock_twin import MARIONETTE_ARGS, PRODUCT_FOCUS_PREFS, Chrome
from _window_origin import launch_case, observe, wait_for
from test_a_select_dropdown_opens_at_its_element_e2e import CLOSE_JS, POPUP_STATE_JS

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
CHANGES = 10
WATCH_S = 1.0

PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<style>html,body{margin:0}button,select{position:absolute;left:30px;width:160px;height:28px}button{top:20px}select{top:80px}</style>
<body><button id=b>go</button><select id=s><option>one</option><option>two</option><option>three</option></select>
<script>
window.__keys = []; window.__clicks = 0; window.__focus = [];
const b = document.getElementById('b');
b.addEventListener('keydown', () => window.__keys.push(document.hasFocus()));
b.addEventListener('click', () => window.__clicks++);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => window.__focus.push(type));
</script>"""
#: A round trip to the page's own process: it has handled what the parent sent it before this ran.
ROUND_TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"
CLEAR = "() => { window.__keys = []; window.__clicks = 0; window.__focus = []; }"
READ = "() => ({keys: window.__keys, clicks: window.__clicks, focus: window.__focus})"


def _pages(browser, sites):
    pages = []
    for name in ("first", "second"):
        page = browser.new_page()
        page.goto(sites.url("A", "/" + name))
        page.focus("#b")
        pages.append(page)
    return pages


def _two_windows(firefox_binary, **launch):
    with Sites() as sites, launch_case(firefox_binary, CASE, **launch) as browser:
        for name in ("first", "second"):
            sites.route("A", "/" + name, PAGE % name)
        yield _pages(browser, sites)


@pytest.fixture
def two_windows(firefox_binary):
    yield from _two_windows(firefox_binary)


@pytest.fixture
def two_windows_read_by_marionette(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope read of the dropdown
    yield from _two_windows(firefox_binary, extra_args=MARIONETTE_ARGS, extra_prefs={**PRODUCT_FOCUS_PREFS, "marionette.port": 0})


def test_every_change_of_window_is_one_blur_and_one_focus_and_the_key_finds_the_focus(two_windows):
    first, second = two_windows
    first.keyboard.press("Enter")
    second.keyboard.press("Enter")
    for page in two_windows:
        page.evaluate(ROUND_TRIP)
        page.evaluate(CLEAR)

    for change in range(CHANGES):
        two_windows[change % 2].keyboard.press("Enter")
    for page in two_windows:
        page.evaluate(ROUND_TRIP)
    seen = [page.evaluate(READ) for page in two_windows]

    half = CHANGES // 2
    assert seen[0]["keys"] == [True] * half and seen[1]["keys"] == [True] * half, "a keydown reached a document without the focus: %r" % seen
    assert [s["clicks"] for s in seen] == [half, half], "an Enter on the button did not click it: %r" % seen
    assert seen[0]["focus"] == ["focus", "blur"] * half, "the first window's changes are not one blur or focus each: %r" % seen
    assert seen[1]["focus"] == ["blur", "focus"] * half, "the second window's changes are not one blur or focus each: %r" % seen


def test_a_dropdown_opened_right_after_a_change_of_window_stays_open(two_windows_read_by_marionette):
    first, second = two_windows_read_by_marionette
    second.keyboard.press("Enter")
    first.keyboard.press("Enter")      # the first window is in front; the press below changes window
    chrome = Chrome(first)
    try:
        second.mouse.click(110, 94)
        state = lambda: chrome.script(POPUP_STATE_JS)["state"]
        assert wait_for(second, lambda: state() == "open"), "the dropdown did not open: %r" % state()
        looks = observe(second, state, WATCH_S)
        assert set(looks) == {"open"}, "the dropdown closed by itself after the change of window: %r" % looks
        chrome.script(CLOSE_JS)
    finally:
        chrome.close()
