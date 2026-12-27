"""Probe, never merged: the memory-cache test as it is and without the Mozilla list update, many launches of each. A case
fails only when the sheet of the second document is told to the client, so the count of reds per case is the result."""
from __future__ import annotations

import pytest
from test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e import _told

pytestmark = pytest.mark.e2e


@pytest.mark.parametrize("prefs", [{}, {"browser.safebrowsing.provider.mozilla.updateURL": ""}],
                         ids=["as-is", "no-list-update"])
def test_probe_memory_cache_update(firefox_binary, prefs):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, extra_prefs=prefs) as browser:
        record = _told(browser)
    assert "/sheet.css" not in record["/two"]["told"], "PROBELINE %r" % record["/two"]["told"]
