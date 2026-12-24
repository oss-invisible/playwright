"""A window a viewport restored comes back restored from fullscreen.

What it fixes: ``set_viewport_size`` leaves the maximized mode. Where no window manager answers, the widget has to leave it itself; if Mozilla still
believes the window maximized, leaving fullscreen puts it back maximized, and the page reads the sizes and the position of a maximized window instead of
those it had a moment before. Retail Firefox returns to the window it was in.

Why a page reads it: ``outerWidth``, ``innerWidth`` and ``screenX`` before ``requestFullscreen()`` and after ``exitFullscreen()``.
"""
from __future__ import annotations

import pytest
from _fission_frames import Sites
from _window_origin import DEADLINE_S, settled, wait_for

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><title>window</title><body style=margin:0><button id=go style="width:300px;height:100px">full</button><script>
window.__heard = [];
document.addEventListener('fullscreenchange', () => __heard.push('fullscreenchange'));
go.addEventListener('click', () => document.documentElement.requestFullscreen());
</script>"""

READ = """() => ({iw: innerWidth, ih: innerHeight, ow: outerWidth, oh: outerHeight, sx: screenX, sy: screenY})"""


def test_the_window_after_fullscreen_is_the_restored_one(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    pin = {"screen.width": 1920, "screen.height": 1080, "screen.dpr": 1.0}
    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        with InvisiblePlaywright(seed=42, pin=pin, binary_path=firefox_binary, headless=True, humanize=False) as browser:
            page = browser.new_page()
            page.goto(sites.url("A", "/page"), wait_until="load", timeout=30000)
            settled(page, lambda: page.evaluate(READ))
            page.set_viewport_size({"width": 900, "height": 550})
            before = settled(page, lambda: page.evaluate(READ))
            page.mouse.click(100, 40)
            assert wait_for(page, lambda: page.evaluate("() => !!document.fullscreenElement"), DEADLINE_S), "the page never went fullscreen"
            settled(page, lambda: page.evaluate(READ))
            page.evaluate("() => document.exitFullscreen()")
            assert wait_for(page, lambda: page.evaluate("() => __heard.length === 2 && !document.fullscreenElement"), DEADLINE_S), "fullscreen was never left"
            after = settled(page, lambda: page.evaluate(READ))
            assert after == before, "the window after fullscreen differs; read %r, before fullscreen %r" % (after, before)
