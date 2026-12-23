"""Probe: what a page reads when a command goes to the page of another window. Asserts nothing; prints one JSON line per variant."""
from __future__ import annotations

import json

import pytest
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _stock_twin import MARIONETTE_ARGS
from _window_origin import launch_case

pytestmark = pytest.mark.e2e

CHANGES = 6
PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<button id=b style="position:absolute;left:30px;top:20px;width:160px;height:28px">go</button>
<script>
window.__log = [];
const note = (type, t) => window.__log.push([Math.round(performance.timeOrigin + performance.now()), type, t && (t.id || t.nodeName || 'window'),
  document.hasFocus(), document.activeElement && (document.activeElement.id || document.activeElement.nodeName), document.visibilityState]);
for (const type of ['focus', 'blur', 'focusin', 'focusout']) window.addEventListener(type, e => note(type, e.target), true);
for (const type of ['keydown', 'keyup', 'pointerdown', 'mousedown', 'mouseup', 'click']) window.addEventListener(type, e => note(type, e.target), true);
document.addEventListener('visibilitychange', e => note('visibilitychange', e.target), true);
</script>"""
TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


def short(log):
    # Without the times: one token an event, "type:target:hasFocus:visibility".
    return " ".join("%s:%s:%d:%s" % (e[1], e[2], e[3], e[5][0]) for e in log)


@pytest.mark.parametrize("variant", ["press", "click", "front-then-press", "press-twice"])
def test_probe(firefox_binary, monkeypatch, variant):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites, launch_case(firefox_binary, "1920x1080-dpr1.0", extra_args=MARIONETTE_ARGS, extra_prefs={"marionette.port": 0}) as browser:
        pages = []
        for name in ("first", "second"):
            sites.route("A", "/" + name, PAGE % name)
            page = browser.new_page()
            page.goto(sites.url("A", "/" + name))
            page.focus("#b")
            pages.append(page)
        for page in pages:
            page.keyboard.press("Enter")
        for page in pages:
            page.evaluate(TRIP)
            page.evaluate("() => { window.__log = []; }")
        for change in range(CHANGES):
            page = pages[change % 2]
            if variant == "front-then-press":
                page.bring_to_front()
                page.evaluate(TRIP)
            if variant == "click":
                page.mouse.click(110, 34)
            else:
                page.keyboard.press("Enter")
            if variant == "press-twice":
                page.keyboard.press("Enter")
        for page in pages:
            page.evaluate(TRIP)
        for name, page in zip(("first", "second"), pages):
            print("ORDER ours", variant, name, short(page.evaluate("() => window.__log")))


KEY = [{"type": "key", "id": "k", "actions": [{"type": "keyDown", "value": "\ue007"}, {"type": "keyUp", "value": "\ue007"}]}]
CLICK = [{"type": "pointer", "id": "m", "parameters": {"pointerType": "mouse"}, "actions": [
    {"type": "pointerMove", "x": 110, "y": 34, "origin": "viewport"}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}]}]


def test_probe_retail():
    """The same trip on retail: Marionette switches window (it waits for the activation, as a person who alt-tabs does), then keys or clicks."""
    with Sites() as sites, RetailSession(retail_executable(), 1.0) as retail:
        def call(command, **params):
            return retail.call("content", command, params)

        handles = [call("WebDriver:GetWindowHandle")["value"]]
        handles.append(call("WebDriver:NewWindow", type="window", focus=True)["handle"])
        for handle, name in zip(handles, ("first", "second")):
            sites.route("A", "/" + name, PAGE % name)
            call("WebDriver:SwitchToWindow", handle=handle, focus=True)
            call("WebDriver:Navigate", url=sites.url("A", "/" + name))
            call("WebDriver:ExecuteScript", script="document.getElementById('b').focus()", args=[])
        for variant in ("press", "click"):
            for handle in handles:
                call("WebDriver:SwitchToWindow", handle=handle, focus=True)
                call("WebDriver:PerformActions", actions=KEY)
            for handle in handles:
                call("WebDriver:SwitchToWindow", handle=handle, focus=False)
                call("WebDriver:ExecuteScript", script="(window.wrappedJSObject || window).__log.length = 0", args=[])
            for change in range(CHANGES):
                call("WebDriver:SwitchToWindow", handle=handles[change % 2], focus=True)
                call("WebDriver:PerformActions", actions=KEY if variant == "press" else CLICK)
            for handle, name in zip(handles, ("first", "second")):
                call("WebDriver:SwitchToWindow", handle=handle, focus=False)
                log = call("WebDriver:ExecuteScript", script="return JSON.stringify((window.wrappedJSObject || window).__log)", args=[])["value"]
                print("ORDER retail", variant, name, short(json.loads(log)))
