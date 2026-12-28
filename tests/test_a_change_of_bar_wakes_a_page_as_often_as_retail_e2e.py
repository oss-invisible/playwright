"""While the window goes from the normal bar to the compact one and back, and while it is only made narrower, a page and its frames of other sites hear as many
``resize`` and ``IntersectionObserver`` callbacks as in retail Firefox, and their content origin moves together.

The change of bar moves where every document of the tab stands on the screen, also a frame that neither moved nor changed size. Telling a frame where it stands is a
message to its process, and each one wakes its observers: a browser that sends it at every step of every resize does what retail does not. Each document counts its
own events: ``resize``, ``visualViewport.resize`` and the callbacks of one observer with a threshold every 2% on a box that the bottom of the viewport cuts, so that
a change of the height of the viewport is a callback and a change of its width is none.

The verdict is "the same as retail" (``tests/_retail_reference.py``): no expected count is typed here. The sizes are those of ``ci/retail-restored-window.json``
at 125%: ``restore`` has the normal bar, ``bigger`` the compact one. Ours goes first, with ``set_viewport_size``; the retail window is then given the content area
ours had at each step.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

from _fission_frames import Sites, assert_other_process, wait_frame
from _retail_reference import Driver, run_retail_twin, size_by_content
from _stock_twin import both
from _window_origin import DEADLINE_S, wait_for

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.25"
ROWS = json.loads((Path(__file__).resolve().parent.parent / "ci" / "retail-restored-window.json").read_text(encoding="utf-8"))["scales"]["1.25"]

#: ``(name, size of the viewport, whether the bar changes)``. The first one only restores the window: ours leaves the maximized one there, the retail window
#: of the comparison is never maximized, so nothing of it is counted.
START = {"width": ROWS["restore"]["iw"], "height": ROWS["restore"]["ih"]}
STEPS = (
    ("normal to compact", {"width": ROWS["bigger"]["iw"], "height": ROWS["bigger"]["ih"]}, True),
    ("compact to normal", START, True),
    ("narrower, the same bar", {"width": ROWS["bigger"]["iw"], "height": ROWS["restore"]["ih"]}, False),
)
DOCUMENTS = ("top", "b", "c")
COUNTS = ("resize", "visual", "seen")

#: Frames with the same record before the page counts as still (every frame reports to the top as it changes).
STILL_FRAMES = 60

#: In every document: what it hears, and where it says its content starts, told to the top. A variable of the page is not visible to the retail's driver,
#: so the top keeps the record and the count of still frames in its DOM, where the driver also sets the count back.
REPORT = """
<div id=box style="%s;width:300px;height:300px"></div>
<script>
var heard = {resize: 0, visual: 0, seen: 0};
addEventListener('resize', () => heard.resize++);
visualViewport.addEventListener('resize', () => heard.visual++);
new IntersectionObserver(() => heard.seen++, {threshold: Array.from({length: 51}, (_, i) => i / 50)}).observe(document.getElementById('box'));
let said = '';
function tell() {
  const now = JSON.stringify([NAME, {...heard, y: mozInnerScreenY - screenY}]);
  if (now !== said) {
    said = now;
    top.postMessage(now, '*');
  }
  requestAnimationFrame(tell);
}
requestAnimationFrame(tell);
</script>"""

TOP = """<!doctype html><meta charset=utf-8><title>bar</title><body style="margin:0">
<script>
var NAME = 'top', record = {};
const data = document.documentElement.dataset;
addEventListener('message', event => {
  const [name, value] = JSON.parse(event.data);
  record[name] = value;
  data.quiet = 0;
  data.record = JSON.stringify(record);
});
(function count() { data.quiet = Number(data.quiet || 0) + 1; requestAnimationFrame(count); })();
</script>
<iframe src="%s" style="position:absolute;left:340px;top:500px;width:300px;height:300px;border:0"></iframe>
<iframe src="%s" style="position:absolute;left:660px;top:500px;width:300px;height:300px;border:0"></iframe>
""" + REPORT % "position:absolute;left:20px;top:500px"

FRAME = """<!doctype html><meta charset=utf-8><title>frame</title><body style="margin:0">
<script>var NAME = '%s';</script>""" + REPORT % "position:relative"

_RECORD = "document.documentElement.dataset.record"
_QUIET = "Number(document.documentElement.dataset.quiet || 0)"

SIZE_JS = """
const win = Services.wm.getMostRecentWindow("navigator:browser");
return JSON.stringify({chrome_inner: [win.innerWidth, win.innerHeight], chrome_outer: [win.outerWidth, win.outerHeight]});
"""


def _still(driver: Driver) -> Dict[str, Any]:
    """The record of the three documents once it has been the same for ``STILL_FRAMES`` frames of the top."""
    def quiet() -> bool:
        return driver.eval(_QUIET) >= STILL_FRAMES and set(json.loads(driver.eval(_RECORD) or "{}")) == set(DOCUMENTS)

    assert wait_for(driver, quiet, DEADLINE_S), "%s: the page never held still: %r" % (driver.kind, driver.eval(_RECORD))
    return json.loads(driver.eval(_RECORD))


def _step(driver: Driver, act) -> Dict[str, Any]:
    """What each document hears over ``act()``, and how far down its content origin goes."""
    before = _still(driver)
    size = driver.eval("[innerWidth, innerHeight]")
    act()
    assert wait_for(driver, lambda: driver.eval("[innerWidth, innerHeight]") != size, DEADLINE_S), "%s: the window kept the size %r" % (driver.kind, size)
    driver.eval("(document.documentElement.dataset.quiet = 0)")
    after = _still(driver)
    return {name: {**{count: after[name][count] - before[name][count] for count in COUNTS}, "moved": after[name]["y"] - before[name]["y"]} for name in DOCUMENTS}


def _measure(sites, sized: List[list], driver: Driver) -> Dict[str, Any]:
    """The steps of one browser. ``sized`` carries the content area ours had at each step to the retail, which goes second."""
    ours = driver.kind == "ours"
    driver.goto(sites.url("A", "/page"))
    if ours:
        for site in ("B", "C"):
            assert_other_process(driver.page.main_frame, wait_frame(driver.page, sites.origin[site], "/frame"))
    record: Dict[str, Any] = {"scales": driver.chrome.script(SIZE_JS)}
    _still(driver)

    def resize(index: int, viewport: Dict[str, int]):
        if ours:
            return lambda: driver.page.set_viewport_size(viewport)
        return lambda: size_by_content(driver.session, sized[index])

    for index, (name, viewport, _) in enumerate((("restore", START, False),) + STEPS):
        heard = _step(driver, resize(index, viewport))
        if ours:
            sized.append(driver.chrome.script(SIZE_JS)["chrome_inner"])
        if index:
            record[name] = heard
    return record


def test_a_change_of_bar_wakes_a_page_as_often_as_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    sized: List[list] = []
    with Sites() as sites:
        sites.route("A", "/page", TOP % (sites.url("B", "/frame?b"), sites.url("C", "/frame?c")))
        sites.route("B", "/frame", FRAME % "b")
        sites.route("C", "/frame", FRAME % "c")
        retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(sites, sized, driver))
    print("retail %r\nours   %r" % (retail, ours))
    said = both(CASE, retail, ours, "retail")
    for name, _, bar in STEPS:
        moved = retail[name]["top"]["moved"]
        assert (abs(moved) > 1) == bar, "BROKEN CONTROL, no finding about ours: %s moved the content of the retail by %r%s" % (name, moved, said)
        for document in DOCUMENTS:
            there, here = retail[name][document], ours[name][document]
            for count in COUNTS:
                assert here[count] == there[count], "%s, %s: ours hears %d %s, retail %d%s" % (name, document, here[count], count, there[count], said)
            assert here["moved"] == pytest.approx(ours[name]["top"]["moved"], abs=0.01), (
                "%s, %s: its content origin does not move with the top's%s" % (name, document, said))
        if sys.platform == "win32":      # the retail of the declared system: its toolbars have the heights ours declares
            assert ours[name]["top"]["moved"] == pytest.approx(moved, abs=1), "%s: the content moved by another height than the retail's%s" % (name, said)
