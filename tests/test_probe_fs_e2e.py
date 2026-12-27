"""Probe, never merged: what a click on a button that asks for fullscreen does, with no window manager.

Prints what the page heard and what the window says, per engine state, and fails on purpose so that the lines are in the log.
"""
import json

import pytest

from _window_sessions import launch
from test_probe_chrome_ui_e2e import probed_engine  # noqa: F401

PAGE = """data:text/html,<body style='margin:0'><button id=go style='position:fixed;left:20px;top:20px;width:160px;height:40px;margin:0'>fs</button><script>
window.seen = [];
const note = (what) => seen.push(Math.round(performance.now()) + ' ' + what);
for (const t of ['pointerdown','mousedown','mouseup','click'])
  addEventListener(t, e => note(t + ' ' + (e.target.id || e.target.localName) + ' ' + e.clientX + ',' + e.clientY + ' s' + e.screenX + ',' + e.screenY + ' activation=' + navigator.userActivation.isActive), true);
for (const t of ['fullscreenchange','fullscreenerror']) document.addEventListener(t, () => note(t));
addEventListener('resize', () => note('resize ' + innerWidth + 'x' + innerHeight));
document.getElementById('go').addEventListener('click', () => {
  document.documentElement.requestFullscreen().then(() => note('promise resolved'), e => note('promise rejected ' + e));
});
</script>"""

STATE = """() => ({inner: [innerWidth, innerHeight], outer: [outerWidth, outerHeight], at: [screenX, screenY],
  moz: [mozInnerScreenX, mozInnerScreenY], screen: [screen.width, screen.height], focus: document.hasFocus(),
  visible: document.visibilityState, mode: matchMedia('(display-mode: fullscreen)').matches,
  element: document.fullscreenElement !== null, seen: window.seen})"""


def _chrome(page):
    try:
        page.go_forward()
    except Exception as error:
        text = str(error)
    else:
        return "the engine did not answer the probe"
    if "PROBE " not in text:
        return text[:200]
    return text.split("PROBE ", 1)[1].split(" PROBEEND", 1)[0]


@pytest.mark.e2e
@pytest.mark.parametrize("probe", [False, True], ids=["engine-as-built", "engine-with-probe"])
@pytest.mark.parametrize("engine_on", [True, False], ids=["on", "off"])
def test_probe_fullscreen(firefox_binary, probed_engine, engine_on, probe):
    extra = None if engine_on else {"zoom.stealth.fpp.hw_seed": 0}
    pin = {"screen.width": 1600, "screen.height": 900, "screen.dpr": 1.0}
    binary = probed_engine if probe else firefox_binary
    lines = []
    with launch(binary, extra_prefs=extra, pin=pin, headless=True) as browser:
        page = browser.new_page()
        page.goto(PAGE)
        page.wait_for_timeout(1000)
        lines.append("before page=%s" % json.dumps(page.evaluate(STATE)))
        if probe:
            lines.append("before chrome=%s" % _chrome(page))
        page.mouse.move(90, 40)
        page.mouse.click(100, 40)
        for wait in (200, 2000, 8000):
            page.wait_for_timeout(wait)
            lines.append("+%dms page=%s" % (wait, json.dumps(page.evaluate(STATE))))
            if probe:
                lines.append("+%dms chrome=%s" % (wait, _chrome(page)))
    pytest.fail("\n".join("PROBEFS on=%s probe=%s %s" % (engine_on, probe, line) for line in lines))
