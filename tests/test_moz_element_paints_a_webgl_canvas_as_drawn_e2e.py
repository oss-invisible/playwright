"""``-moz-element()`` paints a WebGL canvas as it was drawn, not as a page reads it (e2e, every OS; written on firefox-68, which the engine of the series must keep).

The engine's canvas noise is in the drawing of a canvas (``fingerprint/webgl/interpolator-noise``), so the canvas holds one image: the browser's
own readers that SHOW a canvas (``-moz-element``, the drag image, the taskbar preview) and the page's reads see the same pixels, as on a real
Firefox. A page that paints a canvas with ``-moz-element`` and reads it back through a screenshot finds no difference from its own read. The drag
image and the taskbar preview are not visible to a page: no test covers them.

What the page does: a WebGL2 canvas drawn with the scene of ``tests/_canvas_readers.py`` (ten triangles with random vertex colours, which the
noise touches; a flat clear it would not), and a ``div`` of the same size with ``background: -moz-element(#c)``. The test takes a screenshot at a
device pixel ratio of 1, cuts the div's box out of it, and compares it, pixel for pixel, with

* the canvas read by the page's own ``readPixels`` in the same launch: they must be equal, with the noise on and with it declared off;
* the two launches' reads (``zoom.stealth.webgl.interpolator_noise`` true and false, every other declaration the same): they must differ, the
  control that fails on an engine without the noise.

The noise seed (12345) is one no runner has.
Run: pytest tests/test_moz_element_paints_a_webgl_canvas_as_drawn_e2e.py -m e2e -v
"""
from __future__ import annotations

import pytest

import _canvas_readers as cr
import _page_bytes as pb
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: A device pixel ratio of 1 and a window that holds the canvas and the div whole, at integer positions.
PIN = {"screen.dpr": 1.0}
VIEWPORT = {"width": 300, "height": 300}

PAGE_JS = r"""
async function paint() {
  const c = document.getElementById('c');
  const gl = drawGL(c, 'webgl2');
  // one frame after the drawing, so that what the painters hold is what was drawn
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  const box = id => { const r = document.getElementById(id).getBoundingClientRect();
                      return {x: r.x, y: r.y, width: r.width, height: r.height, dpr: window.devicePixelRatio}; };
  return {direct: b64(readGL(gl)), div: box('d'), canvas: box('c')};
}
"""

HTML = cr.page_html(PAGE_JS).replace(
    "<body>",
    '<style>html, body { margin: 0; background: #fff; }'
    ' #c { position: absolute; left: 10px; top: 10px; width: 128px; height: 128px; }'
    ' #d { position: absolute; left: 10px; top: 150px; width: 128px; height: 128px; background: -moz-element(#c) no-repeat 0 0; }</style>'
    '<body><canvas id="c" width="128" height="128"></canvas><div id="d"></div>')


def _div_pixels(shot, box):
    """The RGBA bytes of the div's box in a screenshot (the box must be on whole device pixels)."""
    for key in ("x", "y", "width", "height"):
        assert box[key] == int(box[key]), "the div is not on whole device pixels (%s = %r)" % (key, box[key])
    assert box["dpr"] == 1, "the device pixel ratio is %r, not 1: the box would be resampled" % box["dpr"]
    whole = pb.unfiltered(shot)
    cut = pb.crop(whole, int(box["x"]), int(box["y"]), int(box["width"]), int(box["height"]))
    assert (cut["w"], cut["h"]) == (cr.SIZE, cr.SIZE), cut
    return cr.rgba_of_image(cut)


def _paint_and_shoot(firefox_binary, noised):
    """(what the page reads with readPixels, the div's box of a screenshot taken once the painter has drawn the canvas)."""
    with cr.launched(firefox_binary, HTML, noised=noised, pin=PIN, viewport=VIEWPORT) as page:
        measured = cr.run(page, "paint()")
        direct = cr.rgba("direct", measured["direct"])
        seen = {}

        def painted():
            seen["pixels"] = _div_pixels(page.screenshot(type="png"), measured["div"])
            # a div that has not painted the canvas yet is one flat colour: the scene has hundreds
            return cr.distinct_colours(seen["pixels"]) > 100

        assert wait_until(painted, 120, lambda: page.wait_for_timeout(200)), (
            "-moz-element(#c) never painted the canvas into the div: its box holds %d colours" % cr.distinct_colours(seen["pixels"]))
        return direct, seen["pixels"]


@pytest.mark.timeout(300, method="thread")
def test_moz_element_paints_a_webgl_canvas_as_drawn(firefox_binary):
    page_on, shot_on = _paint_and_shoot(firefox_binary, True)
    page_off, shot_off = _paint_and_shoot(firefox_binary, False)

    # the control: the noise is in the drawing, so the engine is active in this launch
    assert cr.differing_pixels(page_on, page_off) > 0, (
        "readPixels reads the canvas byte for byte the same with the canvas noise declared on and off: no noise reaches the drawing, so "
        "this test would pass on an engine that rewrites the painter's read and nothing else")
    # the canvas holds one image: what the painter shows is what the page reads, noised or not
    assert shot_on == page_on, (
        "the div painted by -moz-element is not what readPixels reads with the noise on: %d pixels differ" % cr.differing_pixels(shot_on, page_on))
    assert shot_off == page_off, (
        "the div painted by -moz-element is not what readPixels reads with the noise off: %d pixels differ" % cr.differing_pixels(shot_off, page_off))
