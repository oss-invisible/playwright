"""A user who presses a button again does not move the mouse: the pointer is on it and the pause was short, so the page hears no
`mousemove` between the two clicks and both report the same point. The hand used to draw a new point for every action (F340)."""
from __future__ import annotations

import pytest

PAGE = """<!doctype html><html><body style="margin:0">
<button id="b" style="position:absolute;left:300px;top:200px;width:200px;height:80px">b</button>
<script>
window.heard = [];
for (const type of ['mousemove', 'click'])
  document.addEventListener(type, e => window.heard.push([type, e.clientX, e.clientY]));
</script></body></html>"""


def _second_action(firefox_binary, seed, first):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=seed, binary_path=firefox_binary, headless=True, humanize=True) as browser:
        page = browser.new_context().new_page()
        page.set_content(PAGE)
        first(page)
        before = page.evaluate("window.heard")
        page.click("#b")
        after = page.evaluate("window.heard")
        return before, after[len(before):]


@pytest.mark.e2e
def test_a_second_click_presses_where_the_pointer_is(firefox_binary):
    before, after = _second_action(firefox_binary, 4253, lambda page: page.click("#b"))
    assert [type_ for type_, _, _ in after] == ["click"], after
    assert after[0] == before[-1], (before[-1], after)


@pytest.mark.e2e
def test_a_click_after_a_hover_presses_where_the_pointer_is(firefox_binary):
    before, after = _second_action(firefox_binary, 4254, lambda page: page.hover("#b"))
    assert [type_ for type_, _, _ in after] == ["click"], after
    assert after[0][1:] == before[-1][1:], (before[-1], after)
