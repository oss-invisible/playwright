"""A page that draws a sentence on a 2D canvas, the outlines first of all (F518): ours took about 80% longer than retail on Windows to draw ``strokeText`` at sizes not drawn before.
``tests/test_the_times_of_a_long_page_e2e.py`` reads it on its new-page arm, on every browser, and ``scripts/ci_two_looks.py`` judges ``JUDGED`` on Windows, where retail draws text
as an engine that draws as on Windows does. The other readings are printed and judge nothing.

THE PAGE. A canvas of 1500 x 120, Arial, a line of 2 px, a sentence of 40 characters. Each reading is a batch of ``CALLS`` calls of the sentence, closed by the read of one pixel, so that
the drawing is done when the clock is read again: ``stroke_new`` is ``strokeText`` with a size that no call before it in the run has used, ``stroke_same`` the same with one size, and
``fill_new`` is ``fillText`` with sizes of its own not used before. Before the readings one batch of each method at one size, which is not read: it warms the script. The sizes come from
the number of the load (``?turn=``), the same for every browser in a round, and the order of the three batches turns with it. The page is cross-origin isolated, so its clock moves in
steps of 20 microseconds.

THE WINDOWS. As the other small pages: a new window of each browser, the page of the same size on every browser, and the same wait before the load (``tests/_hundred_scripts.py``).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from _hundred_scripts import SETTLE_S, size_as_page
from _retail_reference import Driver
from _waits import wait_until
from _window_origin import DEADLINE_S
from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _new_window

PATH = "/stroke"
#: What the judge of the two looks holds to retail, and all the readings of a load.
JUDGED = ("stroke_new", "stroke_same")
READINGS = JUDGED + ("fill_new",)
CALLS = 200

PAGE = """<!doctype html><meta charset=utf-8><title>stroke</title><canvas id=c width=1500 height=120></canvas>
<script>
const turn = Number(new URLSearchParams(location.search).get('turn'));
const context = document.getElementById('c').getContext('2d');
const sentence = 'The quick brown fox jumps over 13 dogs!?';
context.lineWidth = 2;
function batch(method, sizeAt) {
  context.clearRect(0, 0, 1500, 120);
  const start = performance.now();
  for (let i = 0; i < %(calls)d; i++) {
    context.font = sizeAt(i) + 'px Arial';
    context[method](sentence, 10, 80);
  }
  context.getImageData(0, 0, 1, 1);
  return performance.now() - start;
}
// no size comes twice over the loads: 0.004 px apart, the strokes from 12 px, the fills from 30 px
const sizes = from => i => from + (turn * %(calls)d + i) * 0.004;
const readings = {
  stroke_new: () => batch('strokeText', sizes(12)),
  stroke_same: () => batch('strokeText', () => 20),
  fill_new: () => batch('fillText', sizes(30)),
};
batch('strokeText', () => 20);
batch('fillText', () => 38);
const names = Object.keys(readings);
for (let k = 0; k < names.length; k++) {
  const name = names[(k + turn) %% names.length];
  document.body.dataset[name] = readings[name]();
}
document.body.dataset.done = '1';
</script>""" % {"calls": CALLS}

READY_JS = "(() => !!(document.body && document.body.dataset.done))()"
READ_JS = ("(() => ({%s, isolated: self.crossOriginIsolated, inner: [innerWidth, innerHeight]}))()"
           % ", ".join("%s: Number(document.body.dataset.%s)" % (name, name) for name in READINGS))


def load(driver: Driver, url: str, size: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """One load of the page at ``url`` (with its ``?turn=``) in a new window of ``driver``. ``size`` is given to retail alone: the size of the page of ours."""
    with _new_window(driver) as page:
        if page.kind != "ours":
            size_as_page(page, size)        # type: ignore[arg-type]
        page.wait_for_timeout(int(SETTLE_S * 1000))
        page.goto(url)
        if not wait_until(lambda: page.eval(READY_JS), DEADLINE_S, lambda: page.wait_for_timeout(100)):
            raise AssertionError("the page of the stroked sentence did not run its script within %d s on %s" % (DEADLINE_S, page.kind))
        read = page.eval(READ_JS)
    if not read["isolated"]:
        raise AssertionError("the page of the stroked sentence is not cross-origin isolated on %s: its clock moves in steps of 1 ms" % driver.kind)
    return read
