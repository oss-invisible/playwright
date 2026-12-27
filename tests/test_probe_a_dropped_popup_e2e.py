"""PROBE, never merged: what stock Playwright and ours read of a popup whose connection is dropped."""
import json

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client
from _waits import GESTURE_NEVER_EXPIRES, round_trip, wait_until
from test_what_the_client_has_when_a_page_is_born_e2e import _Site

pytestmark = pytest.mark.e2e


def _read(browser):
    site = _Site()
    context = browser.new_context()
    try:
        page = context.new_page()
        page.goto(site.url("/main"), wait_until="load", timeout=30000)
        reported, navigated = [], []

        def on_page(popup):
            reported.append((popup, popup.url))
            popup.on("framenavigated", lambda frame: navigated.append(site.rel(frame.url)))

        context.on("page", on_page)
        page.click("#drop")
        assert site.arrived("drop").wait(30)
        wait_until(lambda: reported, 30, round_trip(context))
        popup, at_event = reported[0]
        at_once = (site.rel(popup.url), popup.is_closed())
        wait_until(lambda: site.rel(popup.url) == "/drop", 15, round_trip(context))
        return {"at the page event": site.rel(at_event), "read at once": at_once, "after /drop or 15 s": site.rel(popup.url),
                "framenavigated": navigated, "pages": len(context.pages)}
    finally:
        context.close()
        site.close()


def test_probe(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def stock():
        with stock_client()() as p:
            browser = p.firefox.launch(headless=True, firefox_user_prefs=GESTURE_NEVER_EXPIRES)
            try:
                return [_read(browser) for _ in range(4)]
            finally:
                browser.close()

    seen = {"stock": in_a_thread_of_its_own(stock)}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, extra_prefs=GESTURE_NEVER_EXPIRES) as browser:
        seen["ours"] = [_read(browser) for _ in range(4)]
    pytest.fail("PROBE " + json.dumps(seen))
