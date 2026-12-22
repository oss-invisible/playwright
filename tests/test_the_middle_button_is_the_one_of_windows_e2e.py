"""A middle click in an empty <textarea> pastes nothing and starts the autoscroll, as on Windows.

What a page reads. After the user selects text, a middle click in an empty field fires no ``paste`` event and leaves the value empty; and the same click starts Firefox's autoscroll, so moving the mouse down scrolls the page
(``scrollY``). The Linux build of Firefox has the X11 habit instead (``modules/libpref/init/all.js`` ``middlemouse.paste`` true, ``browser/app/profile/firefox.js`` ``general.autoScroll`` false): it pastes the selection of the host
into the field and does not autoscroll, and with ``middlemouse.paste`` a field also blocks the autoscroll (``toolkit/actors/AutoScrollChild.sys.mjs`` ``isAutoscrollBlocker``). Windows has the two the other way round, so a
runner of Windows is green with or without the declaration of the core.
"""
from __future__ import annotations

import pytest

from _waits import wait_until

pytestmark = pytest.mark.e2e

DEADLINE_S = 30

_PAGE = """<!doctype html><title>middle button</title>
<style>html,body{margin:0;height:5000px}p{position:absolute;left:20px;top:150px;margin:0;font:20px sans-serif}
textarea{position:absolute;left:20px;top:20px;width:200px;height:100px}</style>
<textarea id="t"></textarea><p id="p">words to select</p>
<script>
window.__events = [];
for (const type of ['mousedown', 'paste', 'auxclick']) document.addEventListener(type, e => window.__events.push([type, e.button || 0]), true);
</script>"""

#: The same page with nothing to scroll: on a page that scrolls, the autoscroll opens its panel under the pointer and the page does not hear the `auxclick`.
_STILL_PAGE = _PAGE.replace("height:5000px", "height:auto")

#: The centre of the textarea, CSS pixels of the viewport.
_FIELD = (120, 70)


def test_a_middle_click_in_an_empty_field_pastes_nothing(browser):
    page = browser.new_page()
    try:
        page.set_content(_STILL_PAGE)
        page.click("#p", click_count=3)
        selected = page.evaluate("() => getSelection().toString().trim()")
        assert selected == "words to select", "the control needs a selection made by the mouse, got %r" % (selected,)
        page.mouse.click(*_FIELD, button="middle")
        # The paste of a middle click is the default action of the `auxclick`: once the page has heard it, a paste has happened or will not.
        page.wait_for_function("() => window.__events.some(e => e[0] === 'auxclick' && e[1] === 1)", timeout=DEADLINE_S * 1000)
        got = page.evaluate("() => ({events: window.__events, value: document.getElementById('t').value})")
    finally:
        page.close()
    assert not [e for e in got["events"] if e[0] == "paste"] and got["value"] == "", (
        "a middle click in an empty field pasted: value %r, events %r" % (got["value"], got["events"]))


def test_a_middle_click_in_an_empty_field_starts_the_autoscroll(browser):
    page = browser.new_page()
    try:
        page.set_content(_PAGE)
        assert page.evaluate("() => scrollY") == 0
        page.mouse.move(*_FIELD)
        page.mouse.down(button="middle")
        page.mouse.up(button="middle")
        moves = []

        def scrolled():
            return page.evaluate("() => scrollY") > 0

        def pump():
            # The autoscroll begins to listen to the mouse after an answer of the parent process that a page cannot see, so the pointer moves on until the page has scrolled.
            moves.append(None)
            page.mouse.move(_FIELD[0], 400 + len(moves) % 2)
            page.wait_for_timeout(50)

        assert wait_until(scrolled, DEADLINE_S, pump), (
            "the page did not scroll after a middle click and the mouse moved below it: events %r" % (page.evaluate("() => window.__events"),))
    finally:
        page.close()
