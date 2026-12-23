"""PROBE (branch proof/78-f111-goto only): how `goto` answers while the page before replaces itself, ours and stock."""
from __future__ import annotations

import collections

import pytest

from test_a_page_that_moves_on_e2e import _browser, _on_failure, evidence, page, site  # noqa: F401 - fixtures

pytestmark = pytest.mark.e2e

ROUNDS = 250


def _rounds(page, site, error):
    seen = collections.Counter()
    for i in range(ROUNDS):
        try:
            page.goto("%s/r50?i=%d" % (site, i), wait_until="domcontentloaded", timeout=10_000)
            seen["answered"] += 1
        except error as e:
            text = str(e)
            kind = ("interrupted" if "interrupted by another" in text else
                    "aborted" if "NS_BINDING_ABORTED" in text else
                    "timeout" if "Timeout" in text or "not reached" in text else "other")
            seen[kind] += 1
            if kind in ("timeout", "other"):
                print("round %d: %s" % (i, text[:600]), flush=True)
                break
        try:
            page.locator("body").count()
            page.locator("#p").all_inner_texts()
        except error:
            seen["read-refused"] += 1
    print("ANSWERS", dict(seen), flush=True)
    return seen


def test_ours(page, site, evidence):
    from invisible_playwright.sync_api import Error

    with _on_failure(evidence):
        seen = _rounds(page, site, Error)
        assert not seen["timeout"] and not seen["other"], dict(seen)


def test_stock(site):
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as p:
        browser = p.firefox.launch()
        try:
            seen = _rounds(browser.new_page(), site, Error)
        finally:
            browser.close()
    assert not seen["timeout"] and not seen["other"], dict(seen)
