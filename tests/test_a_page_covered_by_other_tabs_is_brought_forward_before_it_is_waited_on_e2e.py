"""A click on a page covered by other tabs goes through, and the page reads the
tab being chosen before the mouse reaches it, as with a user.

The actionability check waits for two animation frames. A page covered by a tab
opened after it is hidden, and its frames come from Gecko's inactive refresh
driver: one hidden driver a tick, one second, doubling at each full round. The
tab was only chosen with the first input event, after that wait, so with sixteen
popups that animate the check outlasted the whole timeout. `humanize=False`
keeps the client from moving the pointer first, which also chooses the tab.
"""
from __future__ import annotations

import pytest
from _waits import GESTURE_NEVER_EXPIRES
from invisible_playwright.sync_api import TimeoutError as PlaywrightTimeoutError

OPENER = """<!doctype html><html><body>
<button id="open">open</button><button id="go">go</button>
<script>
window.log = [];
for (const type of ['visibilitychange', 'focus', 'blur'])
  (type === 'visibilitychange' ? document : window).addEventListener(type, () => window.log.push(type));
for (const type of ['mousemove', 'mousedown', 'mouseup', 'click'])
  document.addEventListener(type, () => window.log.push(type));
document.getElementById('open').addEventListener('click', () => {
  const w = window.open('', '_blank');
  w.document.write('<script>(function tick() { requestAnimationFrame(tick); })()<\\/script>');
  w.document.close();
});
</script></body></html>"""


def _cover(page, popups):
    for _ in range(popups):
        page.bring_to_front()
        with page.expect_popup():
            page.click("#open")
    page.wait_for_function("document.visibilityState === 'hidden'", polling=100)  # the tab switch lands after the popup is reported
    page.evaluate("window.log = []")


def _launch(firefox_binary, seed):
    from invisible_playwright import InvisiblePlaywright

    return InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, humanize=False,
                               extra_prefs=GESTURE_NEVER_EXPIRES)


@pytest.mark.e2e
def test_a_click_on_a_page_under_sixteen_animating_tabs_goes_through(firefox_binary):
    with _launch(firefox_binary, 4261) as browser:
        page = browser.new_context().new_page()
        page.set_content(OPENER)
        _cover(page, 16)
        page.click("#go")
        assert "click" in page.evaluate("window.log")


@pytest.mark.e2e
def test_a_covered_page_reads_the_tab_being_chosen_before_the_mouse(firefox_binary):
    with _launch(firefox_binary, 4262) as browser:
        page = browser.new_context().new_page()
        page.set_content(OPENER)
        _cover(page, 1)
        page.click("#go")
        log = page.evaluate("window.log")
        first_mouse = next(i for i, name in enumerate(log) if name.startswith("mouse"))
        assert log.index("visibilitychange") < log.index("focus") < first_mouse, log


@pytest.mark.e2e
def test_a_page_already_in_front_reads_only_the_mouse(firefox_binary):
    with _launch(firefox_binary, 4263) as browser:
        page = browser.new_context().new_page()
        page.set_content(OPENER)
        page.bring_to_front()
        page.wait_for_function("document.hasFocus()")
        page.evaluate("window.log = []")
        page.click("#go")
        log = page.evaluate("window.log")
        assert "click" in log, log
        assert [name for name in log if name in ("visibilitychange", "focus", "blur")] == [], log


@pytest.mark.e2e
def test_waiting_on_one_window_leaves_the_focus_of_another_alone(firefox_binary):
    with _launch(firefox_binary, 4264) as browser:
        context = browser.new_context()
        waiting = context.new_page()
        waiting.set_content('<button id="off" disabled>off</button>')
        front = context.new_page()
        front.set_content(OPENER)
        front.bring_to_front()
        front.wait_for_function("document.hasFocus()")
        front.evaluate("window.log = []")
        assert waiting.evaluate("document.visibilityState") == "visible"
        with pytest.raises(PlaywrightTimeoutError):
            waiting.click("#off", timeout=2000)
        assert front.evaluate("window.log") == []
