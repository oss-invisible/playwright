"""One read of the client where ours is not Playwright's own Firefox. It is not something a page can read.

``frame.url`` of an iframe of ANOTHER site, read right after ``goto(wait_until="domcontentloaded")``: stock has the url,
ours can still have none. That frame lives in another process, as in retail, and commits after the page's
DOMContentLoaded. A frame of the same site, and every frame after ``load``, read the same as stock. The difference is
declared here and measured against stock Playwright with its Firefox, in the same job: red when it shows up where it is
not declared, and red when it is gone (then the declaration goes too).

stock-test: tests/test_a_frame_of_another_site_url_at_domcontentloaded_e2e.py::test_a_frame_of_another_site_can_have_no_url_yet_at_domcontentloaded
"""
from __future__ import annotations

from typing import Any, Callable, Dict

import pytest
from _fission_frames import Sites
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

#: Loads of the framed page: enough for ours to be read before the frame's commit at least once.
ROUNDS = 30


def on_both(firefox_binary: str, measure: Callable[[Any], Dict[str, Any]]):
    """(stock's record, ours): the same ``measure(context)`` on Playwright's own Firefox first and on ours second."""
    from invisible_playwright import InvisiblePlaywright

    def stock() -> Dict[str, Any]:
        with stock_client()() as playwright:
            browser = playwright.firefox.launch(headless=True)
            try:
                return measure(browser.new_context())
            finally:
                browser.close()

    theirs = in_a_thread_of_its_own(stock)
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        return theirs, measure(browser.new_context())


def test_a_frame_of_another_site_can_have_no_url_yet_at_domcontentloaded(firefox_binary):
    with Sites() as sites:
        same, other = sites.url("A", "/same"), sites.url("B", "/other")
        sites.route("A", "/main", "<!doctype html><title>main</title><iframe src='%s'></iframe><iframe src='%s'></iframe>"
                    % (same, other))
        sites.route("A", "/same", "<!doctype html><title>same</title>")
        sites.route("B", "/other", "<!doctype html><title>other</title>")

        def measure(context) -> Dict[str, Any]:
            page = context.new_page()
            at_dcl, at_load = [], []
            for n in range(ROUNDS):
                page.goto(sites.url("A", "/main") + "?n=%d" % n, wait_until="domcontentloaded", timeout=30000)
                at_dcl.append(sorted(f.url for f in page.frames if f != page.main_frame))
                page.wait_for_load_state("load", timeout=30000)
                at_load.append(sorted(f.url for f in page.frames if f != page.main_frame))
            return {"dcl": at_dcl, "load": at_load}

        stock, ours = on_both(firefox_binary, measure)

    both_urls = sorted([same, other])
    record = "\n  stock %r\n  ours  %r" % (stock, ours)
    assert stock["dcl"] == [both_urls] * ROUNDS, "the control: stock reads both urls at domcontentloaded" + record
    assert ours["load"] == stock["load"] == [both_urls] * ROUNDS, "after load the frames read differently" + record
    for read in ours["dcl"]:
        assert read in (both_urls, sorted([same, ""]), [same]), (
            "more than the url of the other site's frame is missing at domcontentloaded: %r%s" % (read, record))
    assert any(read != both_urls for read in ours["dcl"]), (
        "the declared difference is gone: ours read the other site's url at domcontentloaded in all %d loads%s" % (ROUNDS, record))
