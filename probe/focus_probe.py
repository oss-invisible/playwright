"""Probe: what a page reads when a command goes to the page of another window. Asserts nothing; prints one JSON line per variant."""
from __future__ import annotations

import json

import pytest
from _fission_frames import Sites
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
for (const type of ['keydown', 'keyup', 'click']) window.addEventListener(type, e => note(type, e.target), true);
</script>"""
TRIP = "() => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)))"


@pytest.mark.parametrize("variant", ["press", "front-then-press", "press-twice"])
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
            page.keyboard.press("Enter")
            if variant == "press-twice":
                page.keyboard.press("Enter")
        for page in pages:
            page.evaluate(TRIP)
        for name, page in zip(("first", "second"), pages):
            print("PROBE", variant, name, json.dumps(page.evaluate("() => window.__log")))
