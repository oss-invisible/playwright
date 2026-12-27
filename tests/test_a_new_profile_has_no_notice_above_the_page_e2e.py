"""A new profile shows no notice of Firefox's own above the page.

Firefox 162 shows a notice about its privacy text to a profile that accepted the terms of use before 14 December 2026: a rollout of Nimbus
(updated-privacy-notice-notification-dec-2026, for version 162 and later) that Remote Settings brings after the release, so a build can start to show it
on a date of its own. The core declares a profile that has already seen it (``invisible_core.prefs.product``).

The page is read as a site reads it: it keeps its size, and a press on its last rows arrives.

A profile that is kept has a second launch, and Firefox has notices that wait for it: after one normal quit it offers the session of before, and
a Linux without unprivileged user namespaces gets a warning, which no Windows has. Each takes a strip of ``innerHeight``. The core declares a
profile already in use, where Firefox has done both, so the page is as high on the second launch as on the first.

The last test is the control of the other two: a bar put above the page on purpose is read by the same reading they judge.
"""
import pytest

from _canvas_readers import serve
from _notification_bar import open_refused_window
from _waits import round_trip, watch
from invisible_playwright import InvisiblePlaywright

HTML = ("<body style='margin:0'><script>window.__resizes=0;window.__presses=[];"
        "addEventListener('resize',()=>__resizes++);addEventListener('mousedown',e=>__presses.push(e.clientY))</script>")
PAGE = "data:text/html," + HTML

#: How long the page is watched: the notice is asked for at startup, after the first sync of Remote Settings.
WATCHED_MS = 10000
#: A press that arrives is read at once; this only bounds the red case.
PRESS_DEADLINE_S = 30
#: Asks for a window from a frame of the page, with no gesture: the popup blocker refuses it and says so in a bar, the one bar a page can bring up.
ASKS_FOR_A_WINDOW = ("<script>(function ask(){if(document.documentElement.dataset.go){delete document.documentElement.dataset.go;"
                     "window.open('/opened')}requestAnimationFrame(ask)})()</script>")


def _watched(page):
    """``[innerHeight, resizes]`` once the page has been watched: a bar above it shows in both."""
    page.wait_for_timeout(WATCHED_MS)
    return page.evaluate("[innerHeight, __resizes]")


@pytest.mark.e2e
def test_a_new_profile_has_no_notice_above_the_page(firefox_binary):
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary) as browser:
        page = browser.new_page()
        page.goto(PAGE)
        height = page.evaluate("innerHeight")
        assert _watched(page) == [height, 0]
        page.mouse.click(100, height - 10)
        pressed = watch(lambda: page.evaluate("__presses"), bool, PRESS_DEADLINE_S, round_trip(page.context))
        assert pressed.ok, "the press on the last rows did not arrive: %s" % pressed.render()
        assert page.evaluate("__presses") == [height - 10]


@pytest.mark.e2e
def test_a_profile_that_is_kept_is_as_high_on_its_second_launch(firefox_binary, tmp_path):
    read = []
    # a page of a site, so the first launch leaves a session that Firefox can offer to restore
    with serve(HTML) as url:
        for _ in range(2):
            with InvisiblePlaywright(seed=42, binary_path=firefox_binary, profile_dir=tmp_path / "profile") as context:
                page = context.new_page()
                page.goto(url)
                read.append(_watched(page))
    first, second = read
    assert first[1] == 0 and second == first, "the first launch reads %s, the second %s ([innerHeight, resizes])" % (first, second)


@pytest.mark.e2e
def test_a_bar_put_above_the_page_on_purpose_is_read(firefox_binary):
    with serve(HTML + ASKS_FOR_A_WINDOW) as url:
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary) as browser:
            page = browser.new_page()
            page.goto(url)
            height = page.evaluate("innerHeight")
            open_refused_window(page.evaluate)
            now = _watched(page)
    assert now[0] < height and now[1] > 0, "a bar put above the page is not read: %s, the page was %s high" % (now, height)
