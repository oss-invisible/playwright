"""Probe, not for merge (F278): what response.body() answers for a no-cors response the engine sniffs, ours against stock."""
from __future__ import annotations

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client
from test_a_fetch_of_another_site_that_the_engine_sniffs_settles_as_on_stock_e2e import BODIES, FETCH, _server

pytestmark = pytest.mark.e2e


def _said(browser, port):
    page = browser.new_context().new_page()
    page.goto("http://127.0.0.1:%d/" % port)
    told = {}
    for path in sorted(BODIES):
        url = "http://localhost:%d%s" % (port, path)
        events = []
        for name in ("requestfinished", "requestfailed"):
            page.on(name, lambda request, name=name, url=url, events=events: request.url == url and events.append(name))
        try:
            with page.expect_response(url, timeout=20000) as info:
                fetched = page.evaluate(FETCH, url)
            response = info.value
            try:
                body = response.body()
            except Exception as error:
                body = str(error)[:160]
        except Exception as error:
            fetched, body = None, str(error)[:160]
        told[path] = [fetched, body, events]
    page.context.close()
    return told


def test_probe_orb_body(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with _server() as port:
        def on_stock():
            with stock_client()() as p:
                browser = p.firefox.launch()
                try:
                    return _said(browser, port)
                finally:
                    browser.close()

        stock = in_a_thread_of_its_own(on_stock)
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            ours = _said(browser, port)
    pytest.fail("PROBE ours %r stock %r" % (ours, stock))
