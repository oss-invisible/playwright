"""`position` lands where stock Playwright on stock Firefox lands it, on an element with a border and on a link on two lines.

⛔ THE VERDICT IS "THE SAME AS STOCK" (``_stock_twin``): Playwright's own Firefox, driven by the stock Playwright client, does the same clicks and drag first, on
the same page and at the same window size and scale, and ours must read what stock reads. The page reads each event against the BORDER box of its element, so an
offset counted from the border instead of the padding box shows as 20 px across and 12 px down.

The box of a link on a line comes from the metrics of its font. On Linux the two browsers do not round them alike (ours as DirectWrite, stock's as FreeType: a descent of 8.03 px is 8 for one and 9 for
the other), so the same font bytes still give two boxes 0.25 px apart. The link's line therefore uses one web font on both sides with ``ascent-override`` and ``descent-override``: whole device pixels at
every scale of the run, one box on both sides, and what differs is where the click landed. This test is about where the click lands, not about the metrics:
``test_web_font_vertical_metrics_are_directwrite_e2e.py`` holds those, on both systems.
"""
from __future__ import annotations

import base64

import pytest
import sys

from _stock_twin import both, run_twin
from webfont_probe import a_font_file
from _window_origin import CASES

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

PAGE = """<!doctype html><meta charset=utf-8><style>html,body{margin:0}
div{position:absolute;width:200px;height:120px;border-style:solid;border-width:12px 4px 4px 20px;background:#aaa}
#a{left:40px;top:40px}#b{left:400px;top:300px}
p{position:absolute;left:40px;top:220px;width:200px;margin:0;font-family:OneFont;font-size:16px;line-height:20px}p span{display:inline-block;height:10px}
</style><body><div id=a></div><div id=b></div>
<p><span style="width:120px"></span><a id=l href="#l"><span style="width:60px"></span> <span style="width:100px"></span></a></p><script>
window.log = [];
for (const t of ['click', 'dblclick', 'mousedown', 'mouseup'])
    document.addEventListener(t, e => {
        const hit = e.target.closest('[id]');
        const r = hit.getBoundingClientRect();
        window.log.push([t, hit.id, e.clientX - r.left, e.clientY - r.top]);
    });
</script>"""


def _steps(page, chrome, face):
    page.set_content(PAGE + "<style>%s</style>" % face)
    assert page.evaluate("document.fonts.load('16px OneFont').then(faces => faces.length)") == 1, "BROKEN CONTROL: the font of the link's line did not load"
    scales = chrome.scales()
    page.click("#a", position={"x": 5, "y": 7})
    page.dblclick("#b", position={"x": 150, "y": 90})
    page.hover("#a", position={"x": 33, "y": 21})
    page.drag_and_drop("#a", "#b", source_position={"x": 9, "y": 11}, target_position={"x": 161, "y": 93})
    page.click("#l", position={"x": 5, "y": 25})       # a link on two lines: the offset is from the box of both
    return {"scales": scales, "lines": page.evaluate("document.querySelector('a').getClientRects().length"),
            "link_top": page.evaluate("document.getElementById('l').getBoundingClientRect().top"),
            "measured": page.evaluate("window.log")}


def test_a_position_lands_inside_the_border_as_on_stock(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of the record
    case = sorted(CASES)[0]
    face = ("@font-face{font-family:OneFont;ascent-override:100%%;descent-override:25%%;line-gap-override:0%%;"
            "src:url(data:font/ttf;base64,%s)}" % base64.b64encode(a_font_file(firefox_binary).read_bytes()).decode("ascii"))
    stock, ours = run_twin(case, firefox_binary, lambda page, chrome: _steps(page, chrome, face), reads_focus=True)
    assert stock["measured"][0] == ["mousedown", "a", 25, 19], "BROKEN CONTROL: %r" % stock["measured"]
    assert stock["lines"] == 2 and stock["measured"][-1][1] == "l", "BROKEN CONTROL: %r" % (stock,)
    assert ours["measured"] == stock["measured"], both(case, stock, ours)
