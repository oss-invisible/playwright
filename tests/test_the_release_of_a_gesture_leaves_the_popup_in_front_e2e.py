"""The release of a key or of a mouse button leaves in front the popup its press opened, as on retail.

A keydown or a mousedown opens a popup; the release goes to what is in front, and the page that opened the popup stays behind until the popup is closed. The automation used to bring the page of
the command to the front for every command, the release included: the popup was born ``hidden`` and the opener got a ``focus`` it never gets from a user. A page reads both: ``visibilityState`` and
``hasFocus()`` of the window it opened, and its own ``focus`` events.

The same reading with a mouse click, against RETAIL Firefox in the same run, is ``test_the_release_of_a_click_leaves_the_popup_as_on_retail_e2e.py``.

Red on an automation whose release activates the page: the opener records a ``focus`` while the popup is open.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _waits import GESTURE_NEVER_EXPIRES
from _window_origin import DEADLINE_S, launch_case, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
#: The popup has the focus. The release has been answered by then, so a `focus` the release gave the opener is already in its list.
IN_FRONT = "window.__popup.document.hasFocus()"

OPENER = """<!doctype html><meta charset=utf-8><title>opener</title>
<style>html,body{margin:0}button{position:absolute;left:30px;top:20px;width:160px;height:28px}</style>
<body><button id=b>open</button>
<script>
window.__focus = [];
for (const type of ['focus', 'blur']) window.addEventListener(type, () => window.__focus.push(type));
document.getElementById('b').addEventListener('%s', () => { window.__popup = window.open('/popup', 'p', 'width=300,height=200'); });
</script>"""
POPUP = "<!doctype html><meta charset=utf-8><title>popup</title><body>popup"

#: What the opener reads of itself and of the popup it opened.
READ = ("({events: window.__focus.slice(), focused: document.hasFocus(), "
        "popup: window.__popup ? [window.__popup.document.visibilityState, window.__popup.document.hasFocus()] : null})")
LOADED = "!!(window.__popup && window.__popup.document.title === 'popup' && window.__popup.document.readyState === 'complete')"
#: The popup is in front with the focus, and the opener got one blur and no focus.
EXPECTED = {"events": ["blur"], "focused": False, "popup": ["visible", True]}


@pytest.mark.parametrize("on", ["keydown", "mousedown"])
def test_the_release_leaves_the_popup_in_front(firefox_binary, on):
    with Sites() as sites, launch_case(firefox_binary, CASE, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        sites.route("A", "/opener", OPENER % on)
        sites.route("A", "/popup", POPUP)
        page = browser.new_page()
        page.goto(sites.url("A", "/opener"))
        page.focus("#b")
        page.evaluate("() => { window.__focus = []; }")
        if on == "keydown":
            page.keyboard.press("Enter")
        else:
            page.mouse.click(110, 34)
        assert wait_for(page, lambda: page.evaluate("() => " + LOADED), DEADLINE_S), "the popup did not load"
        assert wait_for(page, lambda: page.evaluate("() => " + IN_FRONT), DEADLINE_S), "the popup is not in front: %r" % page.evaluate("() => " + READ)
        assert page.evaluate("() => " + READ) == EXPECTED


#: The opener opens an empty popup at the keydown and listens to the keys in both windows.
KEYS_OPENER = """<!doctype html><meta charset=utf-8><title>opener</title>
<body><button id=b>open</button>
<script>
window.__keys = []; window.__popupKeys = [];
for (const type of ['keydown', 'keyup']) window.addEventListener(type, e => window.__keys.push(type + ':' + e.key));
document.getElementById('b').addEventListener('keydown', () => {
  window.__popup = window.open('');
  for (const type of ['keydown', 'keyup'])
    window.__popup.addEventListener(type, e => window.__popupKeys.push(type + ':' + e.key));
});
</script>"""


def test_the_popup_in_front_receives_the_release_of_the_key_that_opened_it(firefox_binary):
    """Retail Firefox on Windows gives a release to the window that has the focus when the key is let go: the popup gets the ``keyup`` of the Enter that opened it, and no ``keydown`` of it."""
    with Sites() as sites, launch_case(firefox_binary, CASE, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        sites.route("A", "/opener", KEYS_OPENER)
        page = browser.new_page()
        page.goto(sites.url("A", "/opener"))
        page.focus("#b")
        page.keyboard.down("Enter")
        assert wait_for(page, lambda: page.evaluate("() => " + IN_FRONT), DEADLINE_S), "the popup is not in front"
        page.keyboard.up("Enter")
        assert wait_for(page, lambda: page.evaluate("() => window.__popupKeys.length > 0"), DEADLINE_S), "the popup received no key"
        assert page.evaluate("() => [window.__keys, window.__popupKeys]") == [["keydown:Enter"], ["keyup:Enter"]]
