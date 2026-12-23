"""Two pages driven together each get the release of their own key and of their own button.

The client presses in page A, then in page B (which comes to the front), then lets go in A and in B: two tasks driving two pages do this all the time. The release of A was asked for after the
client had brought B to the front, so it brings A back and reaches it. A release that brings no page to the front at all leaves A with a key pressed and never let go, and with a click that never
happens: the listeners of ``keyup`` and ``mouseup`` of the page get nothing.

The release that stays behind is the one of a gesture that put something else in front itself (a popup its press opened):
``test_the_release_of_a_gesture_leaves_the_popup_in_front_e2e.py``.

Red on an automation whose release never activates its page.
"""
from __future__ import annotations

import asyncio

import pytest
from _window_origin import CASES

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><title>%s</title>
<style>html,body{margin:0}button{position:absolute;left:30px;top:20px;width:160px;height:28px}</style>
<body><button id=b>press</button>
<script>
window.__events = [];
for (const type of ['keydown', 'keyup']) window.addEventListener(type, e => window.__events.push(type + ':' + e.key));
for (const type of ['mousedown', 'mouseup', 'click']) window.addEventListener(type, () => window.__events.push(type));
</script>"""

KEYS = {"a": ["keydown:a", "keyup:a"], "b": ["keydown:b", "keyup:b"]}
CLICK = ["mousedown", "mouseup", "click"]


def test_each_page_gets_its_own_release(firefox_binary):
    asyncio.run(_drive(firefox_binary))


async def _drive(firefox_binary):
    from invisible_playwright.async_api import InvisiblePlaywright

    dpr, panel = CASES["1920x1080-dpr1.0"]
    pin = {"screen.width": panel[0], "screen.height": panel[1], "screen.dpr": dpr}
    async with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        pages = {}
        for name in ("a", "b"):
            pages[name] = await browser.new_page()
            await pages[name].set_content(PAGE % name)
        a, b = pages["a"], pages["b"]

        async def taken():
            out = {}
            for name, page in pages.items():
                out[name] = await page.evaluate("() => window.__events.splice(0)")
            return out

        # One after the other, in the order that leaves the other page in front at each release.
        await a.keyboard.down("a")
        await b.keyboard.down("b")
        await a.keyboard.up("a")
        await b.keyboard.up("b")
        assert await taken() == KEYS

        for page in (a, b):
            await page.mouse.move(110, 34)
        await taken()
        await a.mouse.down()
        await b.mouse.down()
        await a.mouse.up()
        await b.mouse.up()
        assert await taken() == {"a": CLICK, "b": CLICK}

        # Together: the delay between the press and the release puts the two releases after the two presses.
        await asyncio.gather(a.keyboard.press("a", delay=200), b.keyboard.press("b", delay=200))
        assert await taken() == KEYS
        await asyncio.gather(a.mouse.click(110, 34, delay=200), b.mouse.click(110, 34, delay=200))
        assert await taken() == {"a": CLICK, "b": CLICK}

        # A page the client opens between the press and the release is one it brought to the front.
        await a.keyboard.down("a")
        await browser.new_page()
        await a.keyboard.up("a")
        assert (await taken())["a"] == KEYS["a"]
