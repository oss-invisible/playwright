"""Writes tests/test_probe_stock_one_loop_e2e.py: the file of the loads with the browser of the one-loop test replaced by
stock Playwright with its own Firefox, launched the way the bench launches its stock side."""
from pathlib import Path

source = Path("tests/test_load_of_many_browsers_e2e.py").read_text(encoding="utf-8")
ours = "async with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True) as browser:"
assert source.count(ours) == 1
source = source.replace(ours, "async with _stock() as browser:")
source += '''

import contextlib as _contextlib


@_contextlib.asynccontextmanager
async def _stock():
    import importlib

    import _reference_profile
    from _stock_twin import OwnDisplay

    async_api = importlib.import_module("playwright.async_api")
    with OwnDisplay() as display:
        async with async_api.async_playwright() as playwright:
            browser = await playwright.firefox.launch(headless=False, env=display.environ(), firefox_user_prefs=_reference_profile.prefs())
            try:
                yield browser
            finally:
                await browser.close()
'''
Path("tests/test_probe_stock_one_loop_e2e.py").write_text(source, encoding="utf-8")
