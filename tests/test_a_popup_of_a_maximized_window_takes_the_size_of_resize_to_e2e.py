"""A popup opened maximized and then resized by its own script is a restored window of the size asked for.

``window.open(url, '', 'popup')`` from a maximized main window opens a popup the size of the main window; ``resizeTo(800, 600)`` in the popup restores it and gives
it that outer size. The inner size is the outer size less the frame retail's normal popup has (``ci/retail-popup-sizes.json``, the ``width=500,height=400`` row).
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _window_origin import DEADLINE_S, launch_case, settled, wait_for
from _waits import open_by_key

from test_a_popup_reads_the_retail_sizes_of_a_maximized_main_window_e2e import POPUP, RETAIL, TOP

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
READ = ("() => ({ow: outerWidth, oh: outerHeight, iw: innerWidth, ih: innerHeight, sx: screenX, sy: screenY,"
        " aw: screen.availWidth, ah: screen.availHeight})")


def test_a_popup_resized_from_maximized_reads_the_asked_size(firefox_binary):
    sized = RETAIL[CASE]["width=500,height=400"]
    frame = (sized["outer"][0] - sized["inner"][0], sized["outer"][1] - sized["inner"][1])
    with Sites() as sites:
        sites.route("A", "/page", TOP)
        sites.route("A", "/popup", POPUP)
        with launch_case(firefox_binary, CASE) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
            page.evaluate("([url, features]) => { window.__popupUrl = url; window.__popupFeatures = features; }", [sites.url("A", "/popup"), "popup"])
            with page.expect_popup(timeout=30000) as opened:
                open_by_key(page, "#open")
            popup = opened.value
            popup.wait_for_load_state("load", timeout=30000)
            before = settled(popup, lambda: popup.evaluate(READ))
            popup.evaluate("() => resizeTo(800, 600)")
            wait_for(popup, lambda: popup.evaluate(READ) != before, DEADLINE_S)
            after = settled(popup, lambda: popup.evaluate(READ))
    seen = "before %r, after %r" % (before, after)
    assert (after["ow"], after["oh"]) == (800, 600), "outer size after resizeTo differs; read %s" % seen
    assert (after["iw"], after["ih"]) == (800 - frame[0], 600 - frame[1]), "inner size after resizeTo differs; read %s" % seen
