"""When a page's ``window.open`` opens a window and when the popup blocker answers null: ours against retail Firefox.

The same page runs on both, ours first. It calls ``window.open`` with no gesture of the user (in ``onload``, in a ``setTimeout``, from a script
the client evaluates, once with ``noopener``), clicks a ``target=_blank`` link from a script, and then has its buttons activated by the keyboard (Enter is handled on the key
press itself, so no clock runs between a press and a release): the handler opens at once (twice), in a later task, and in a timer that is due
after the activation has expired. The verdict is "the same as the reference"
(``tests/_stock_twin.py``, ``tests/_retail_reference.py``), so a client that gives a script the gesture it does not have, or takes one
away from a key, is red. Every window a case opens closes itself before the next step. Marionette's recommended prefs turn the blocker off,
so both browsers run without them and the pref of the blocker is checked in each.
"""
from __future__ import annotations

import json
from typing import Any, Dict

import pytest
import sys

from _fission_frames import Sites
from _retail_reference import Driver, run_retail_twin
from _waits import open_by_key
from _stock_twin import both, differences
from _window_origin import CASES, DEADLINE_S, wait_for

# wall_clock: a reference that reads the focus has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

#: The blocker does not read the scale of the screen: one case of the retail runs.
CASE = sorted(CASES)[0]

#: Past ``dom.user_activation.transient.timeout`` (5 s by default); the page waits it, with its own timer.
AFTER_THE_ACTIVATION_MS = 7000

PAGE = """<!doctype html><meta charset=utf-8><title>popup blocker</title>
<body><button id=now>now</button><button id=soon>soon</button><button id=late>late</button>
<a id=link href="/opened?from=link" target=_blank>link</a>
<script>
function put(name, value) { document.documentElement.setAttribute("data-r-" + name, JSON.stringify(value)); }
function opens(from) {
  const w = window.open("/opened?from=" + from, "_blank", "popup,width=200,height=200");
  if (w) w.close();
  return w !== null;
}
onload = () => {
  put("onload", opens("onload"));
  setTimeout(() => { put("timeout", opens("timeout")); }, 0);
  document.getElementById("link").click();
};
document.getElementById("now").onclick = () => { put("second", [opens("first"), opens("second")]); };
document.getElementById("soon").onclick = () => setTimeout(() => { put("soon", opens("soon")); }, 0);
document.getElementById("late").onclick = () => setTimeout(() => { put("late", opens("late")); }, %d);
</script>""" % AFTER_THE_ACTIVATION_MS

WINDOWS_JS = """
return JSON.stringify({windows: [...Services.wm.getEnumerator("navigator:browser")].length,
                       blocker: Services.prefs.getBoolPref("dom.disable_open_during_load")});
"""


def _one_window(driver: Driver) -> None:
    wait_for(driver, lambda: driver.chrome.script(WINDOWS_JS)["windows"] == 1, DEADLINE_S)
    assert driver.chrome.script(WINDOWS_JS)["windows"] == 1, "a window a case opened did not close"


def _read(driver: Driver, name: str) -> Any:
    """What the page wrote for a case, read from its DOM: a variable of the page is not visible to a script of the retail's driver."""
    expression = "document.documentElement.getAttribute('data-r-%s')" % name
    wait_for(driver, lambda: driver.eval(expression) is not None, DEADLINE_S)
    value = driver.eval(expression)
    assert value is not None, "the page never ran the case %r" % name
    return json.loads(value)


def _press_enter(driver: Driver, selector: str) -> None:
    """Enter on the focused button, a key of the user on both browsers."""
    if driver.kind == "ours":
        open_by_key(driver.page, selector)
        return
    found = driver.session.call("content", "WebDriver:FindElement", {"using": "css selector", "value": selector})["value"]
    driver.session.call("content", "WebDriver:ElementSendKeys", {"id": next(iter(found.values())), "text": "\ue007"})


def _steps(sites, driver: Driver) -> Dict[str, Any]:
    """What one browser does. {"scales": ..., "blocker": its pref, "opened": {case: whether window.open answered a window}}."""
    driver.goto(sites.url("A", "/page"))
    scales = driver.scales()
    opened = {name: _read(driver, name) for name in ("onload", "timeout")}
    # an expression of the client, run by its driver: no gesture of the user
    opened["script_of_the_client"] = driver.eval("(w => (w && w.close(), w !== null))(window.open('/opened?from=script', '_blank', 'popup'))")
    # noopener answers null whether or not a window opens: the server says, as for the link
    driver.eval("window.open('/opened?from=noopener', '_blank', 'noopener')")
    blocker = driver.chrome.script(WINDOWS_JS)["blocker"]
    for button, result in (("now", "second"), ("soon", "soon"), ("late", "late")):
        _one_window(driver)
        _press_enter(driver, "#" + button)
        opened[result] = _read(driver, result)
    return {"scales": scales, "blocker": blocker, "opened": opened}


def test_a_window_opens_only_after_a_gesture_as_on_retail(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    asked = []
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        sites.route("A", "/opened", "<!doctype html><title>opened</title>")

        def run(driver: Driver) -> Dict[str, Any]:
            before = len(sites.seen("A", "/opened"))
            record = _steps(sites, driver)
            # the script's click on the link and the noopener call have no handle to ask: what the server was asked for says whether they opened
            queries = [str(r["query"]) for r in sites.seen("A", "/opened")[before:]]
            record["opened"]["link_clicked_by_a_script"] = any("from=link" in q for q in queries)
            record["opened"]["script_with_noopener"] = any("from=noopener" in q for q in queries)
            asked.append(record["opened"])
            return record

        retail, ours = run_retail_twin(CASE, firefox_binary, run, prefs={"remote.prefs.recommended": False}, reads_focus=True)
    print("window.open answered a window: retail %r, ours %r" % (retail["opened"], ours["opened"]))
    # the control of the reference: without it a retail that opens nothing, or everything, would make the two equal for nothing
    assert retail["blocker"] is True and retail["opened"]["second"][0] is True and retail["opened"]["onload"] is False, "BROKEN CONTROL, no finding about ours: %r" % (retail,)
    assert ours["blocker"] is True, "ours runs with the popup blocker off"
    differing = differences(retail["opened"], ours["opened"], path="opened")
    assert not differing, (
        "%s: ours opens a window where retail does not, or the other way round:\n  %s%s"
        % (CASE, "\n  ".join(differing), both(CASE, retail, ours, "retail")))
