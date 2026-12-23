"""The window with no viewport, the origin of the screen and of the work area, and a persona larger than any runner, read against the retail cells. Split from
``test_the_maximized_window_frames_and_popups_read_retail_e2e.py`` (its module docstring says what is measured and why) so that no single file holds one e2e part past its time.
"""
from __future__ import annotations

import contextlib
import sys

import pytest
from _fission_frames import Sites
from _os_focus import a_display_of_its_own
import _retail_maximized_cells as retail_cells
import _retail_window_formula as formula

from test_the_maximized_window_frames_and_popups_read_retail_e2e import (  # noqa: F401  (helpers and fixtures of the file this one was split from)
    FLOAT, PAGE, POINTS, ROWS, _check_probe, _check_reading, _check_screen, _event_offset, _probe, _spec, _stable)

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("row", ROWS, ids=retail_cells.case_id)
def test_the_main_window_with_no_viewport_reads_the_retail_sizes(firefox_binary, row):
    """The main (tab) window, NOT pinned to the declared viewport, reads what the maximized retail window reads.

    ``new_page(no_viewport=True)`` is Playwright's way to say the page has no emulated viewport: nothing pins ``innerWidth`` and ``innerHeight`` to the
    context's size, so they are the real window's. The engine gives the real window the declared frame and maximizes it; this test reads that window, with
    the numbers of the maximized state of retail (the row's cell of ``ci/retail-maximized-cells.json``: the window, the work area and the probe, the visual viewport and the
    media queries). No skip on any system: a host that cannot maximize the window reads other numbers and this test is red, which is what it is for. A row with no cell is red."""
    from invisible_playwright import InvisiblePlaywright

    spec = _spec(row)
    case = spec["case"]
    dpr = spec["dpr"]
    panel = spec["panel"]
    expected = spec["maximized"]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": spec["scale"]}
    with Sites() as s:
        s.route("A", "/page", PAGE)
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page(no_viewport=True)
            # a page the client was told has a viewport is a pinned one: its inner size would be the pin's, not the window's
            assert page.viewport_size is None, (
                "%s: new_page(no_viewport=True) gave a page with viewport %r: the page is pinned, the test would read the pin and not the window" % (case, page.viewport_size))
            page.goto(s.url("A", "/page"), wait_until="load", timeout=30000)
            window = _stable(page, None)
            probe = _probe(page)

    step = "the main window with no viewport (%s)" % case
    assert window["dpr"] == dpr, "%s: the page reads devicePixelRatio %r, retail reads %r: %r" % (step, window["dpr"], dpr, window)
    _check_screen(step, window, spec)
    for key, name in (("iw", "innerWidth"), ("ih", "innerHeight"), ("ow", "outerWidth"), ("oh", "outerHeight"),
                      ("sx", "screenX"), ("sy", "screenY"), ("mx", "mozInnerScreenX"), ("my", "mozInnerScreenY")):
        assert window[key] == pytest.approx(expected[key], abs=FLOAT), (
            "%s: %s reads %r, retail Firefox 159.0 on Windows reads %r (whole reading: %r)" % (step, name, window[key], expected[key], window))
    if spec["probe"] is not None:       # a formula cell gives the window, not the probe
        _check_probe(step, probe, spec["probe"], "retail Firefox 159.0 on Windows")


#: The rows of a 1920x1080 panel: the declared maximized window is larger than a 1280x1024 display at every one of their scales.
ROWS_1920 = [row for row in ROWS if (row[0], row[1]) == (1920, 1080)]


@pytest.mark.parametrize("row", ROWS_1920, ids=retail_cells.case_id)
def test_a_headed_window_on_a_display_smaller_than_the_declared_screen_reads_the_retail_sizes(firefox_binary, monkeypatch, row):
    """A visible window, not pinned to the declared viewport, on a host display smaller than the declared screen, still reads the declared maximized window.

    A page never reads the host: the inner size, the outer size and the position are the ones of retail maximized on the declared screen, whatever display the
    browser is drawn on. On Linux the display is a private Xvfb of 1280x1024, smaller than the declared window; on Windows it is the desktop of the runner.
    Red on firefox-77 on Linux: ``innerWidth`` and ``innerHeight`` were the host display's while ``outerWidth`` and ``outerHeight`` were the declared ones."""
    from invisible_playwright import InvisiblePlaywright

    spec = _spec(row)
    expected = spec["maximized"]
    panel = spec["panel"]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": spec["scale"]}
    display = a_display_of_its_own(monkeypatch, "1280x1024x24") if sys.platform.startswith("linux") else contextlib.nullcontext()
    with display, Sites() as s:
        s.route("A", "/page", PAGE)
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=False, humanize=False) as browser:
            page = browser.new_page(no_viewport=True)
            assert page.viewport_size is None, "%s: new_page(no_viewport=True) gave a page with viewport %r" % (spec["case"], page.viewport_size)
            page.goto(s.url("A", "/page"), wait_until="load", timeout=30000)
            window = _stable(page, None)

    step = "a headed window with no viewport on a small display (%s)" % spec["case"]
    _check_screen(step, window, spec)
    for key, name in (("iw", "innerWidth"), ("ih", "innerHeight"), ("ow", "outerWidth"), ("oh", "outerHeight"),
                      ("sx", "screenX"), ("sy", "screenY"), ("mx", "mozInnerScreenX"), ("my", "mozInnerScreenY")):
        assert window[key] == pytest.approx(expected[key], abs=FLOAT), (
            "%s: %s reads %r, retail Firefox 159.0 on Windows reads %r (whole reading: %r)" % (step, name, window[key], expected[key], window))


@pytest.mark.parametrize("row", ROWS, ids=retail_cells.case_id)
def test_the_screen_origin_and_the_work_area_origin_read_zero(firefox_binary, row):
    """``screen.left``, ``screen.top``, ``screen.availLeft`` and ``screen.availTop`` read 0 at every scale (retail Firefox 159.0 on Windows with the taskbar at
    the bottom of the primary monitor reads 0 for all four). A page reads them in one line each; a work area that starts away from the origin is a screen
    that is not the one of a Windows desktop with the taskbar at the bottom. Linux and Windows run the same assertions."""
    from invisible_playwright import InvisiblePlaywright

    case = retail_cells.case_id(row)
    pin = {"screen.width": row[0], "screen.height": row[1], "screen.dpr": row[2]}
    with Sites() as s:
        s.route("A", "/page", PAGE)
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page()
            page.goto(s.url("A", "/page"), wait_until="load", timeout=30000)
            seen = page.evaluate("() => ({left: screen.left, top: screen.top, availLeft: screen.availLeft, availTop: screen.availTop})")
    for key in ("left", "top", "availLeft", "availTop"):
        assert seen[key] == 0, "%s: screen.%s reads %r, retail Firefox 159.0 on Windows reads 0 (whole reading: %r)" % (case, key, seen[key], seen)


@pytest.mark.parametrize("case", sorted(formula.BIG_CASES))
def test_a_persona_larger_than_any_runner_reads_the_retail_maximized_window(firefox_binary, case):
    """A persona whose screen (2560x1440, scale 1.0 and 1.25) is larger than the screen of every runner reads the maximized window retail reads on such a display.

    No retail capture exists at that size, so the expected numbers are ONE formula (``tests/_retail_window_formula.py``) of the persona's work area, which the page reads
    (``screen.availWidth``, ``screen.availHeight``), and of the retail border and chrome of the same scale, read from the 1920x1080 captures (``ci/retail-window-formula.json``); the formula gives
    the 1920x1080 captures' own numbers exactly (``tests/test_the_retail_window_formula_reproduces_the_1920x1080_captures.py``). The declared maximized window covers the host's work area on both axes
    here, which Windows answers with the host's own rectangle (``(-8, -8)`` and the host's work area plus a border) unless the engine writes the declared one: the page would read the runner's
    screen, and the test is red on every runner. Linux and Windows run the same assertions."""
    from invisible_playwright import InvisiblePlaywright

    dpr, panel = formula.BIG_CASES[case]
    frame = formula.load()["scales"][str(dpr)]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    points = iter(POINTS)
    with Sites() as s:
        s.route("A", "/page", PAGE)
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page()
            page.goto(s.url("A", "/page"), wait_until="load", timeout=30000)
            maximized = _stable(page, None)
            event = _event_offset(page, next(points))
            avail = page.evaluate("() => [screen.availWidth, screen.availHeight]")
    expected = formula.expected_window(avail, dpr, frame["border"], frame["ui"])
    assert (maximized["scw"], maximized["sch"]) == (round(panel[0] / dpr), round(panel[1] / dpr)), "%s: the page reads screen %rx%r: %r" % (case, maximized["scw"], maximized["sch"], maximized)
    _check_reading("maximized (%s, work area %r)" % (case, avail), maximized, event, expected, dpr)
