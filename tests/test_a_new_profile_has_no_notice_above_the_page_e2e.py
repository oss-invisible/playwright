"""A new profile shows no notice of Firefox's own above the page.

Firefox 162 shows a notice about its privacy text to a profile that accepted the terms of use before 14 December 2026: a rollout of Nimbus
(updated-privacy-notice-notification-dec-2026, for version 162 and later) that Remote Settings brings after the release, so a build can start to show it
on a date of its own. The core declares a profile that has already seen it (``invisible_core.prefs.product``).

The page is read as a site reads it: it keeps its size, and a press on its last rows arrives.
"""
import pytest

from _waits import round_trip, watch
from invisible_playwright import InvisiblePlaywright

PAGE = ("data:text/html,<body style='margin:0'><script>window.__resizes=0;window.__presses=[];"
        "addEventListener('resize',()=>__resizes++);addEventListener('mousedown',e=>__presses.push(e.clientY))</script>")

#: How long the page is watched: the notice is asked for at startup, after the first sync of Remote Settings.
WATCHED_MS = 10000
#: A press that arrives is read at once; this only bounds the red case.
PRESS_DEADLINE_S = 30


@pytest.mark.e2e
def test_a_new_profile_has_no_notice_above_the_page(firefox_binary):
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary) as browser:
        page = browser.new_page()
        page.goto(PAGE)
        height = page.evaluate("innerHeight")
        page.wait_for_timeout(WATCHED_MS)
        assert page.evaluate("[innerHeight, __resizes]") == [height, 0]
        page.mouse.click(100, height - 10)
        pressed = watch(lambda: page.evaluate("__presses"), bool, PRESS_DEADLINE_S, round_trip(page.context))
        assert pressed.ok, "the press on the last rows did not arrive: %s" % pressed.render()
        assert page.evaluate("__presses") == [height - 10]
