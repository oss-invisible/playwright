"""`query_selector` and `eval_on_selector` with `strict=True` refuse a selector with several matches, as stock Playwright on stock Firefox does.

⛔ THE VERDICT IS "THE SAME AS STOCK" (``_stock_twin``): Playwright's own Firefox, driven by the stock Playwright client, makes the same calls first. The error is
read from its "strict mode violation" on, first line: the selector and the number of matches.
"""
from __future__ import annotations

import pytest

from _stock_twin import both, run_twin
from _window_origin import CASES

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><meta charset=utf-8><div id=a></div><div id=b></div><p id=one></p>"""

VIOLATION = "strict mode violation"


def _refusal(call):
    try:
        call()
    except Exception as failure:  # noqa: BLE001 - the text of the error is what is measured
        line = str(failure).split("\n")[0]
        return line[line.index(VIOLATION):] if VIOLATION in line else line
    return None


def _steps(page, chrome):
    page.set_content(PAGE)
    scales = chrome.scales()
    return {"scales": scales, "measured": {
        "query_selector": _refusal(lambda: page.query_selector("div", strict=True)),
        "eval_on_selector": _refusal(lambda: page.eval_on_selector("div", "e => e.id", strict=True)),
        "one_match": page.query_selector("p", strict=True).get_attribute("id"),
        "not_strict": page.query_selector("div").get_attribute("id"),
    }}


def test_a_strict_query_selector_is_refused_as_on_stock(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads of the record
    case = sorted(CASES)[0]
    stock, ours = run_twin(case, firefox_binary, _steps)
    assert VIOLATION in (stock["measured"]["query_selector"] or ""), "BROKEN CONTROL: %r" % stock["measured"]
    assert stock["measured"]["one_match"] == "one" and stock["measured"]["not_strict"] == "a", "BROKEN CONTROL: %r" % stock["measured"]
    assert ours["measured"] == stock["measured"], both(case, stock, ours)
