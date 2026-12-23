"""Probe: what a page reads when the window in front of it closes. Asserts nothing; prints one line per variant."""
from __future__ import annotations

import json

import pytest
from _fission_frames import Sites
from _retail_reference import RetailSession, retail_executable
from _stock_twin import MARIONETTE_ARGS
from _window_origin import launch_case

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><title>opener</title>
<button id=b style="position:absolute;left:30px;top:20px;width:160px;height:28px">go</button>
<script>
window.__log = [];
const note = type => window.__log.push(type + ':' + +document.hasFocus() + ':' + document.visibilityState[0]);
for (const type of ['focus', 'blur']) window.addEventListener(type, () => note(type));
document.addEventListener('visibilitychange', () => note('visibilitychange'));
document.getElementById('b').addEventListener('click', () => { if (window.__popups) window.open('/popup', 'p', 'width=300,height=200'); });
</script>"""
POPUP = "<!doctype html><meta charset=utf-8><title>popup</title><body>popup"
READ = "() => [document.hasFocus(), window.__log.join(' ')]"
TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


@pytest.mark.parametrize("variant", ["window", "popup", "popup-closes-itself"])
def test_probe_close(firefox_binary, monkeypatch, variant):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    with Sites() as sites, launch_case(firefox_binary, "1920x1080-dpr1.0") as browser:
        sites.route("A", "/opener", PAGE)
        sites.route("A", "/popup", POPUP)
        context = browser.new_context()
        first = context.new_page()
        first.goto(sites.url("A", "/opener"))
        first.bring_to_front()
        first.evaluate(TRIP)
        first.evaluate("() => { window.__log = []; }")
        if variant == "window":
            second = context.new_page()
            second.goto(sites.url("A", "/popup"))
        else:
            first.evaluate("() => { window.__popups = true; }")
            with first.expect_popup() as popup:
                first.click("#b")
            second = popup.value
            second.wait_for_load_state()
        second.bring_to_front()
        second.evaluate(TRIP)
        print("CLOSE ours", variant, "before", first.evaluate(READ), "second", second.evaluate("() => document.hasFocus()"))
        if variant == "popup-closes-itself":
            with second.expect_event("close"):
                second.evaluate("() => { setTimeout(() => window.close(), 0); }")
        else:
            second.close()
        first.evaluate(TRIP)
        first.wait_for_timeout(1000)
        print("CLOSE ours", variant, "after", first.evaluate(READ))


@pytest.mark.parametrize("variant", ["window", "popup"])
def test_probe_close_retail(variant):
    with Sites() as sites, RetailSession(retail_executable(), 1.0) as retail:
        sites.route("A", "/opener", PAGE)
        sites.route("A", "/popup", POPUP)

        def call(command, **params):
            return retail.call("content", command, params)

        def script(source):
            return call("WebDriver:ExecuteScript", script=source, args=[])["value"]

        read = "const w = window.wrappedJSObject || window; return JSON.stringify([document.hasFocus(), w.__log.join(' ')])"
        first = call("WebDriver:GetWindowHandle")["value"]
        call("WebDriver:Navigate", url=sites.url("A", "/opener"))
        script("const w = window.wrappedJSObject || window; w.__log.length = 0")
        if variant == "window":
            second = call("WebDriver:NewWindow", type="window", focus=True)["handle"]
            call("WebDriver:SwitchToWindow", handle=second, focus=True)
            call("WebDriver:Navigate", url=sites.url("A", "/popup"))
        else:
            script("(window.wrappedJSObject || window).__popups = true")
            call("WebDriver:PerformActions", actions=[{"type": "pointer", "id": "m", "parameters": {"pointerType": "mouse"}, "actions": [
                {"type": "pointerMove", "x": 110, "y": 34, "origin": "viewport"}, {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0}]}])
            script("return new Promise(done => setTimeout(done, 2000))")
            second = [h for h in call("WebDriver:GetWindowHandles") if h != first][0]
            call("WebDriver:SwitchToWindow", handle=second, focus=False)
        call("WebDriver:CloseWindow")
        call("WebDriver:SwitchToWindow", handle=first, focus=False)
        script("return new Promise(done => setTimeout(done, 1000))")
        print("CLOSE retail", variant, "after", script(read))
