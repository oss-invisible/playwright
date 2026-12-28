"""A viewport the client chooses leaves the browser window restored, and the page reads what retail reads in a restored window.

What it fixes: a page with a viewport of the client's own stayed in a window that read as maximized, so ``outerWidth - innerWidth``, ``screenX`` and
``mozInnerScreenX`` were those of a maximized window around a page that does not fill it, which no Windows browser shows. A window that is smaller than
the work area is a restored one: it sits where Windows cascades the first window, it has the invisible resize border on the left, right and bottom,
and its bar takes the density of its own height.

``outerWidth``/``outerHeight`` at a fractional scale depend on the content in device pixels, which the CSS size does not fix (986 CSS px at 125% is
1232 or 1233 pixels) and ``visualViewport`` does: they must be what the content the page reads there gives with the frame of the capture
(``_restored_window_sizes.py``).

NO NUMBER OF RETAIL IS TYPED HERE: ``ci/retail-restored-window.json`` is read from the retail capture by ``scripts/extract_retail_restored_window.py``
(retail Firefox 159 on a 1920x1080 panel at 100, 125, 150 and 175%). Each size the capture has is asked for as a viewport, at the start of a context and
with ``set_viewport_size``, and the page reads the same inner size, outer size, ``screenX``/``screenY`` and ``mozInnerScreenX``/``Y``. A change of
viewport is one ``resize`` and then one ``visualViewport.resize``, as on retail, also when the bar changes density.

A change of bar also moves the content of the window, and every document of the tab reads it, a frame of another site too: in its ``mozInnerScreenX``/``Y``
and in the screen coordinates of its events. The last resize of such a change does not move the ``<browser>`` inside the chrome window, so the frames kept
the origin of the bar before it (88 where retail reads 76 at 125%).

Why a page reads it: these are one line of script each.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from _fission_frames import Sites, assert_other_process, wait_frame
from _restored_window_sizes import outer_sizes, round_half_up
from _window_origin import DEADLINE_S, settled, wait_for

pytestmark = pytest.mark.e2e

RETAIL = json.loads((Path(__file__).resolve().parent.parent / "ci" / "retail-restored-window.json").read_text(encoding="utf-8"))
SCALES = sorted(RETAIL["scales"])
EXACT = ("iw", "ih", "sx", "sy")
#: ``mozInnerScreenX``/``Y`` are fractions of a CSS pixel at a fractional scale.
NEAR = ("mx", "my")

PAGE = """<!doctype html><meta charset=utf-8><title>window</title><body style=margin:0>x<script>
window.__events = [];
addEventListener('resize', () => __events.push('resize'));
visualViewport.addEventListener('resize', () => __events.push('visualViewport.resize'));
</script>"""

READ = """() => ({iw: innerWidth, ih: innerHeight, ow: outerWidth, oh: outerHeight, sx: screenX, sy: screenY,
                  mx: mozInnerScreenX, my: mozInnerScreenY, vw: visualViewport.width, vh: visualViewport.height,
                  events: window.__events.slice()})"""


def _rows(scale):
    """The sizes of one scale, in the order of the capture, without ``first`` (the same window as ``restore``)."""
    return {step: row for step, row in RETAIL["scales"][scale].items() if step != "first"}


#: At 150% and above the largest window of the capture (``resize_to_small``, 700 CSS px high) is taller than the work area of the panel of the capture,
#: and a viewport that does not fit the usable area of the declared screen is refused. That row is read on a larger declared screen: what the page reads in
#: a restored window (inner and outer size, its place, the origin of its content) is that of the window, not of the screen, so the expectations are the same.
#: Every other row stays on the panel of the capture.
TALLEST = "resize_to_small"
LARGER_PANEL = (2560, 1440)


def _walks(scale):
    """The browsers one scale is read with, each as ``(panel, rows)``: the panel of the capture, and above 125% the larger one for the row it cannot
    hold. The larger one walks every row in the order of the capture, so the row is reached from the same window as there."""
    rows, panel = _rows(scale), RETAIL["capture"]["panel"]
    if float(scale) < 1.5:
        return [(panel, rows)]
    return [(panel, {step: row for step, row in rows.items() if step != TALLEST}), (LARGER_PANEL, rows)]


def _launch(firefox_binary, scale, panel=None):
    from invisible_playwright import InvisiblePlaywright

    width, height = panel or RETAIL["capture"]["panel"]
    pin = {"screen.width": width, "screen.height": height, "screen.dpr": float(scale)}
    return InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False)


def _check(reading, rows, row, label):
    shown = EXACT + ("ow", "oh") + NEAR
    seen = "; read %r, retail %r" % ({k: reading[k] for k in shown}, {k: row[k] for k in shown})
    for name in EXACT:
        assert reading[name] == row[name], "%s: %s differs%s" % (label, name, seen)
    assert (round_half_up(reading["vw"]), round_half_up(reading["vh"])) == (reading["iw"], reading["ih"]), "%s: visualViewport %r x %r%s" % (
        label, reading["vw"], reading["vh"], seen)
    widths, heights = outer_sizes(rows, row, content=(reading["vw"], reading["vh"]))
    assert reading["ow"] in widths, "%s: ow is none of %r%s" % (label, sorted(widths), seen)
    assert reading["oh"] in heights, "%s: oh is none of %r%s" % (label, sorted(heights), seen)
    for name in NEAR:
        assert reading[name] == pytest.approx(row[name], abs=0.01), "%s: %s differs%s" % (label, name, seen)


@pytest.mark.parametrize("scale", SCALES)
def test_a_context_with_a_viewport_opens_a_restored_window(firefox_binary, scale):
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        for panel, rows in _walks(scale):
            with _launch(firefox_binary, scale, panel) as browser:
                for step, row in rows.items():
                    context = browser.new_context(viewport={"width": row["iw"], "height": row["ih"]})
                    try:
                        page = context.new_page()
                        page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
                        reading = settled(page, lambda page=page: page.evaluate(READ))
                        _check(reading, RETAIL["scales"][scale], row, "scale %s on %r, new_context(viewport=%sx%s)" % (scale, panel, row["iw"], row["ih"]))
                    finally:
                        context.close()


@pytest.mark.parametrize("scale", SCALES)
def test_set_viewport_size_restores_the_window_with_one_resize(firefox_binary, scale):
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        for panel, rows in _walks(scale):
            with _launch(firefox_binary, scale, panel) as browser:
                page = browser.new_page()
                page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
                settled(page, lambda page=page: page.evaluate(READ))
                for step, row in rows.items():
                    page.evaluate("() => { window.__events.length = 0; }")
                    page.set_viewport_size({"width": row["iw"], "height": row["ih"]})
                    wait_for(page, lambda page=page: page.evaluate("() => window.__events.includes('visualViewport.resize')"), DEADLINE_S)
                    reading = settled(page, lambda page=page: page.evaluate(READ))
                    label = "scale %s on %r, set_viewport_size %sx%s (%s)" % (scale, panel, row["iw"], row["ih"], step)
                    _check(reading, RETAIL["scales"][scale], row, label)
                    retail = [kind for kind in row["events"] if not kind.startswith("media.")]
                    assert reading["events"] == retail, "%s: the page saw %r, retail sees %r" % (label, reading["events"], retail)


@pytest.mark.parametrize("scale", SCALES)
def test_a_client_viewport_restores_only_its_own_windows(firefox_binary, scale):
    """A context that keeps the declared viewport stays maximized after another one chose its own; a second tab of that one is restored at once."""
    row = _rows(scale)["restore"]
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        with _launch(firefox_binary, scale) as browser:

            def declared():
                context = browser.new_context()
                try:
                    page = context.new_page()
                    page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
                    reading = settled(page, lambda: page.evaluate(READ))
                    return {name: reading[name] for name in EXACT + ("ow", "oh") + NEAR}
                finally:
                    context.close()

            before = declared()
            assert before["ow"] != row["ow"], "scale %s: the declared viewport opened a window of the restored width: %r" % (scale, before)
            context = browser.new_context(viewport={"width": row["iw"], "height": row["ih"]})
            try:
                for tab in ("first", "second"):
                    page = context.new_page()
                    page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
                    _check(page.evaluate(READ), RETAIL["scales"][scale], row, "scale %s, %s tab of a context with a viewport" % (scale, tab))
                after = declared()
                assert after == before, "scale %s: the declared viewport reads %r after a client viewport, %r before" % (scale, after, before)
            finally:
                context.close()


#: A content height in CSS px that fits both bars: a window 720 CSS px high or more has the normal bar (browser.js gUIDensity), and 640 plus the
#: compact bar is below it, 640 plus the normal one above. Only the scales whose declared screen holds such a window.
BOTH_BARS = 640


@pytest.mark.parametrize("scale", ["1.0", "1.25"])
def test_a_window_keeps_its_bar_where_both_fit_the_viewport(firefox_binary, scale):
    """Firefox picks the bar from the height the window has: one that shows the compact bar keeps it on growing to where both would fit, and the page
    reads that window, not the one a resize from the normal bar would give."""
    restore = _rows(scale)["restore"]
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        with _launch(firefox_binary, scale) as browser:

            def resized(page, height):
                page.set_viewport_size({"width": restore["iw"], "height": height})
                assert wait_for(page, lambda: page.evaluate("h => innerHeight === h", height), DEADLINE_S), "the resize to %d did not reach the page" % height
                reading = settled(page, lambda: page.evaluate(READ))
                return reading["oh"] - reading["ih"], reading["my"]

            def opened():
                page = browser.new_page()
                page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
                settled(page, lambda: page.evaluate(READ))
                return page

            normal = resized(opened(), BOTH_BARS)
            assert normal[0] == restore["oh"] - restore["ih"], "scale %s: from the normal bar the page reads %r" % (scale, normal)
            page = opened()
            compact = resized(page, BOTH_BARS - 40)
            assert compact[0] < normal[0], "scale %s: a short window has the bar %r, a tall one %r" % (scale, compact, normal)
            grown = resized(page, BOTH_BARS)
            assert grown == compact, "scale %s: grown from a compact window the page reads bar and content origin %r, before %r" % (scale, grown, compact)


#: Over the height where Firefox changes the bar, both ways: ``restore`` has the normal bar, ``bigger`` and ``smaller`` have the compact one.
OVER_THE_BAR = ("restore", "bigger", "restore", "smaller", "restore", "bigger")

#: Where the frame of the other site stands in the page, in CSS px that are whole device pixels at 125%.
FRAME_LEFT, FRAME_TOP = 100, 48

CLICKS = """<script>
window.__click = null;
addEventListener('click', e => __click = [e.screenX - e.clientX, e.screenY - e.clientY]);
</script>"""

ORIGIN = "() => ({mx: mozInnerScreenX, my: mozInnerScreenY})"


def _click_origin(page, document, x, y):
    """``[screenX - clientX, screenY - clientY]`` of a real click at (x, y) of the page, read by the document that takes it."""
    document.evaluate("() => { window.__click = null; }")
    page.mouse.click(x, y)
    assert wait_for(page, lambda: document.evaluate("() => window.__click !== null"), DEADLINE_S), "the click at %r never reached %s" % ((x, y), document.url)
    return document.evaluate("() => window.__click")


def test_a_change_of_bar_moves_the_content_origin_of_every_frame(firefox_binary):
    """From the normal bar to the compact one and back at 125%, the page and a frame of another site read the content origin that retail reads, in
    ``mozInnerScreenX``/``Y`` and in the screen coordinates of a click. The expectations are those of the retail capture for the top document, and for the
    frame that origin plus its place in the page, which is Firefox's own relation between a document and its frame."""
    scale = "1.25"
    rows = RETAIL["scales"][scale]
    with Sites() as sites:
        sites.route("B", "/frame", PAGE + CLICKS)
        sites.route("A", "/page", PAGE + CLICKS + '<iframe src="%s" style="position:absolute;left:%dpx;top:%dpx;width:300px;height:200px;border:0">'
                    '</iframe>' % (sites.url("B", "/frame"), FRAME_LEFT, FRAME_TOP))
        with _launch(firefox_binary, scale) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
            frame = wait_frame(page, sites.origin["B"], "/frame")
            assert_other_process(page.main_frame, frame)
            settled(page, lambda: page.evaluate(READ))
            for turn, step in enumerate(OVER_THE_BAR):
                row = rows[step]
                label = "scale %s, step %d of %r (%s)" % (scale, turn, OVER_THE_BAR, step)
                page.evaluate("() => { window.__events.length = 0; }")
                page.set_viewport_size({"width": row["iw"], "height": row["ih"]})
                wait_for(page, lambda: page.evaluate("() => window.__events.includes('visualViewport.resize')"), DEADLINE_S)
                reading = settled(page, lambda: page.evaluate(READ))
                _check(reading, rows, row, label)
                inner = {"mx": row["mx"] + FRAME_LEFT, "my": row["my"] + FRAME_TOP}
                # the frame has no event of its own for this: it is read until it holds the origin, and the last read is what the assert names
                wait_for(page, lambda inner=inner: frame.evaluate(ORIGIN) == pytest.approx(inner, abs=0.01), DEADLINE_S)
                assert frame.evaluate(ORIGIN) == pytest.approx(inner, abs=0.01), "%s: the frame of the other site" % label
                # screenX and clientX of a click are whole CSS px each, the origin is a fraction of one at 125%
                top_click = _click_origin(page, page.main_frame, 20, 20)
                assert top_click == pytest.approx([row["mx"], row["my"]], abs=1), "%s: a click on the page reads %r" % (label, top_click)
                frame_click = _click_origin(page, frame, FRAME_LEFT + 20, FRAME_TOP + 20)
                assert frame_click == pytest.approx([inner["mx"], inner["my"]], abs=1), "%s: a click on the frame reads %r" % (label, frame_click)
