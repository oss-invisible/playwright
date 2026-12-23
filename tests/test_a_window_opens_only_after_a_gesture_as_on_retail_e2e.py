"""When a page's ``window.open`` opens a window and when the popup blocker answers null: ours against retail Firefox.

The same page runs on both, ours first. It calls ``window.open`` with no gesture of the user (in ``onload``, in a ``setTimeout``, from a script
the client evaluates), clicks a ``target=_blank`` link from a script, and then is pressed by real clicks: the handler opens at once (twice), in
a ``setTimeout`` within the activation of the click, and in one after it has expired. The verdict is "the same as the reference"
(``tests/_stock_twin.py``, ``tests/_retail_reference.py``), so a client that gives a script the gesture it does not have, or takes one
away from a click, is red. Every window a case opens closes itself before the next step.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from _fission_frames import Sites
from _retail_reference import Driver, run_retail_twin
from _stock_twin import both, differences
from _window_origin import CASES, DEADLINE_S, wait_for

pytestmark = pytest.mark.e2e

#: The blocker does not read the scale of the screen: one case of the retail runs.
CASE = sorted(CASES)[0]

#: Past ``dom.user_activation.transient.timeout`` (5 s by default); the page waits it, with its own timer.
AFTER_THE_ACTIVATION_MS = 7000

#: name -> the centre of its button, CSS pixels of the page.
BUTTONS = {"click": (100, 60), "soon": (100, 120), "late": (100, 180)}

PAGE = """<!doctype html><meta charset=utf-8><title>popup blocker</title>
<style>html,body{margin:0;padding:0} button,a{position:absolute;left:40px;width:120px;height:40px}
#click{top:40px} #soon{top:100px} #late{top:160px} a{top:220px}</style>
<body><button id=click>click</button><button id=soon>soon</button><button id=late>late</button>
<a id=link href="/opened?from=link" target=_blank>link</a>
<script>
window.r = {};
function opens(from) {
  const w = window.open("/opened?from=" + from, "_blank", "popup,width=200,height=200");
  if (w) w.close();
  return w !== null;
}
onload = () => {
  r.onload = opens("onload");
  setTimeout(() => { r.timeout = opens("timeout"); }, 0);
  document.getElementById("link").click();
};
document.getElementById("click").onclick = () => { r.second = [opens("click"), opens("second")]; };
document.getElementById("soon").onclick = () => setTimeout(() => { r.soon = opens("soon"); }, 100);
document.getElementById("late").onclick = () => setTimeout(() => { r.late = opens("late"); }, %d);
</script>""" % AFTER_THE_ACTIVATION_MS

WINDOWS_JS = """
return JSON.stringify({windows: [...Services.wm.getEnumerator("navigator:browser")].length});
"""


def _one_window(driver: Driver) -> None:
    wait_for(driver, lambda: driver.chrome.script(WINDOWS_JS)["windows"] == 1, DEADLINE_S)
    assert driver.chrome.script(WINDOWS_JS)["windows"] == 1, "a window a case opened did not close"


def _read(driver: Driver, name: str) -> Any:
    wait_for(driver, lambda: driver.eval("%r in window.r" % name), DEADLINE_S)
    assert driver.eval("%r in window.r" % name), "the page never ran the case %r" % name
    return driver.eval("window.r[%r]" % name)


def _steps(sites, driver: Driver) -> Dict[str, Any]:
    """What one browser does. {"scales": ..., "opened": {case: whether window.open answered a window}}."""
    driver.goto(sites.url("A", "/page"))
    scales = driver.scales()
    opened = {name: _read(driver, name) for name in ("onload", "timeout")}
    opened["script_of_the_client"] = driver.eval("opens('script')")
    _one_window(driver)
    for button, result in (("click", "second"), ("soon", "soon"), ("late", "late")):
        driver.click(*BUTTONS[button])
        opened[result] = _read(driver, result)
        _one_window(driver)
    return {"scales": scales, "opened": opened}


def test_a_window_opens_only_after_a_gesture_as_on_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    asked = []
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        sites.route("A", "/opened", "<!doctype html><title>opened</title>")

        def run(driver: Driver) -> Dict[str, Any]:
            before = len(sites.seen("A", "/opened"))
            record = _steps(sites, driver)
            # the script's click on the link has no handle to ask: what the server was asked for says whether it opened
            record["opened"]["link_clicked_by_a_script"] = any("from=link" in str(r["query"]) for r in sites.seen("A", "/opened")[before:])
            asked.append(record["opened"])
            return record

        retail, ours = run_retail_twin(CASE, firefox_binary, run)
    # the control of the reference: without it a retail that opens nothing, or everything, would make the two equal for nothing
    assert retail["opened"]["second"][0] is True and retail["opened"]["onload"] is False, "BROKEN CONTROL, no finding about ours: %r" % (retail["opened"],)
    differing = differences(retail["opened"], ours["opened"], path="opened")
    assert not differing, (
        "%s: ours opens a window where retail does not, or the other way round:\n  %s%s"
        % (CASE, "\n  ".join(differing), both(CASE, retail, ours, "retail")))
