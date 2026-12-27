"""Probe, never merged: the memory-cache case with the second document asked for at once or 8 s later, with and without the
update of the Mozilla list, on ours and on stock. A case fails only when the sheet of the second document is told to the
client, so the reds per case are the result."""
from __future__ import annotations

import pytest
import test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e as case
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client

pytestmark = pytest.mark.e2e

NO_UPDATE = {"browser.safebrowsing.provider.mozilla.updateURL": ""}


def _told(browser, wait_ms):
    """case._told with a pause between the two documents."""

    class _Page:
        def __init__(self, page):
            self._page, self._seen = page, 0

        def goto(self, *args, **kwargs):
            if self._seen:
                self._page.wait_for_timeout(wait_ms)
            self._seen += 1
            return self._page.goto(*args, **kwargs)

        def evaluate(self, *args):
            return self._page.evaluate(*args)

    class _Context:
        def __init__(self, context):
            self.on, self.close, self._context = context.on, context.close, context

        def new_page(self):
            return _Page(self._context.new_page())

    class _Browser:
        def new_context(self):
            return _Context(browser.new_context())

    return case._told(_Browser())


@pytest.mark.parametrize("who,wait_ms,prefs", [
    ("ours", 0, {}), ("ours", 8000, {}), ("ours", 8000, NO_UPDATE), ("stock", 8000, {}), ("stock", 8000, NO_UPDATE),
], ids=["ours-at-once", "ours-8s", "ours-8s-no-update", "stock-8s", "stock-8s-no-update"])
def test_probe_memory_cache_update(firefox_binary, who, wait_ms, prefs):
    from invisible_playwright import InvisiblePlaywright

    if who == "ours":
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, extra_prefs=prefs) as browser:
            record = _told(browser, wait_ms)
    else:
        def on_stock():
            with stock_client()() as p, OwnDisplay() as display:
                browser = p.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=prefs)
                try:
                    return _told(browser, wait_ms)
                finally:
                    browser.close()

        record = in_a_thread_of_its_own(on_stock)
    assert "/sheet.css" not in record["/two"]["told"], "PROBELINE %r" % record["/two"]["told"]
