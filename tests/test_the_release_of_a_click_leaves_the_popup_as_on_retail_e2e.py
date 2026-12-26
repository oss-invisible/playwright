"""A click that opens a popup leaves it in front, as on retail: the same steps on RETAIL Firefox driven by Marionette and on ours (``_retail_reference``).

The pages, the reads and the expected values are those of ``test_the_release_of_a_gesture_leaves_the_popup_in_front_e2e.py`` (imported, not copied). The retail record is held to the expected
values too, so that they come from the reference.

The reference is retail Firefox on WINDOWS: under an Xvfb display with no window manager the retail popup takes no focus (run 51486927515), so the rows of Windows run this file; ours is read on both
systems by the gesture test.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest
import sys
from _fission_frames import Sites
from _retail_reference import Driver, run_retail_twin
from _window_origin import DEADLINE_S, wait_for
from test_the_release_of_a_gesture_leaves_the_popup_in_front_e2e import CASE, EXPECTED, IN_FRONT, LOADED, OPENER, POPUP, READ

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]


def _click_that_opens(url: str):
    def measure(driver: Driver) -> Dict[str, Any]:
        driver.goto(url)
        driver.eval("(window.__focus = [], true)")
        # read before the click: the chrome side reads the most recent browser window, and after it that is the popup
        scales = driver.scales()
        driver.click(110, 34)
        assert wait_for(driver, lambda: driver.eval(LOADED), DEADLINE_S), "the popup did not load on %s" % driver.kind
        assert wait_for(driver, lambda: driver.eval(IN_FRONT), DEADLINE_S), "the popup is not in front on %s: %r" % (driver.kind, driver.eval(READ))
        return {"read": driver.eval(READ), "scales": scales}

    return measure


def test_the_release_of_a_click_leaves_the_popup_in_front_as_on_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites:
        sites.route("A", "/opener", OPENER % "mousedown")
        sites.route("A", "/popup", POPUP)
        retail, ours = run_retail_twin(CASE, firefox_binary, _click_that_opens(sites.url("A", "/opener")), reads_focus=True)
    assert retail["read"] == EXPECTED, "retail does not read what this file expects: %r" % retail
    assert ours["read"] == retail["read"], "ours %r, retail %r" % (ours, retail)
