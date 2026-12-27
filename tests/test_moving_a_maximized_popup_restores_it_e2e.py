"""A popup opened maximized and then moved by its own script is a restored window, as on Windows.

``window.open(url, '', 'popup')`` from a maximized main window opens a maximized popup (retail's sizes: ``ci/retail-popup-sizes.json``, the ``popup`` row);
``moveTo(100, 100)`` in the popup leaves the maximized state first (``nsWindow::Move`` of the Windows widget), and the inner and outer sizes become the normal ones of retail
(``ci/retail-popup-sizes.json``, the ``left=100,top=100`` row): a window that keeps the maximized outer size around a restored content is not restored. The position after the
move is read against retail by ``test_moving_or_resizing_a_maximized_window_reads_as_retail_e2e.py``.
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


def test_a_moved_maximized_popup_is_restored(firefox_binary):
    maximized = tuple(RETAIL[CASE]["popup"]["outer"])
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
            popup.evaluate("() => moveTo(100, 100)")
            wait_for(popup, lambda: popup.evaluate(READ) != before, DEADLINE_S)
            after = settled(popup, lambda: popup.evaluate(READ))
    seen = "before %r, after %r" % (before, after)
    assert (before["ow"], before["oh"]) == maximized, "the popup did not open maximized: %s" % seen
    assert (after["iw"], after["ih"]) == tuple(RETAIL[CASE]["left=100,top=100"]["inner"]), "inner size after moveTo differs; read %s" % seen
    assert (after["ow"], after["oh"]) == tuple(RETAIL[CASE]["left=100,top=100"]["outer"]), "outer size after moveTo differs; read %s" % seen
