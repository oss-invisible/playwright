"""`position` lands where stock Playwright on stock Firefox lands it, on an element with a border.

⛔ THE VERDICT IS "THE SAME AS STOCK" (``_stock_twin``): Playwright's own Firefox, driven by the stock Playwright client, does the same clicks and drag first, on
the same page and at the same window size and scale, and ours must read what stock reads. The page reads each event against the BORDER box of its element, so an
offset counted from the border instead of the padding box shows as 20 px across and 12 px down.
"""
from __future__ import annotations

import pytest

from _stock_twin import both, run_twin
from _window_origin import CASES

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><style>html,body{margin:0}
div{position:absolute;width:200px;height:120px;border-style:solid;border-width:12px 4px 4px 20px;background:#aaa}
#a{left:40px;top:40px}#b{left:400px;top:300px}</style><body><div id=a></div><div id=b></div><script>
window.log = [];
for (const t of ['click', 'dblclick', 'mousedown', 'mouseup'])
    document.addEventListener(t, e => {
        const r = e.target.getBoundingClientRect();
        window.log.push([t, e.target.id, e.clientX - r.left, e.clientY - r.top]);
    });
</script>"""


def _steps(page, chrome):
    page.set_content(PAGE)
    scales = chrome.scales()
    page.click("#a", position={"x": 5, "y": 7})
    page.dblclick("#b", position={"x": 150, "y": 90})
    page.hover("#a", position={"x": 33, "y": 21})
    page.drag_and_drop("#a", "#b", source_position={"x": 9, "y": 11}, target_position={"x": 161, "y": 93})
    return {"scales": scales, "measured": page.evaluate("window.log")}


def test_a_position_lands_inside_the_border_as_on_stock(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of the record
    case = sorted(CASES)[0]
    stock, ours = run_twin(case, firefox_binary, _steps)
    assert stock["measured"][0] == ["mousedown", "a", 25, 19], "BROKEN CONTROL: %r" % stock["measured"]
    assert ours["measured"] == stock["measured"], both(case, stock, ours)
