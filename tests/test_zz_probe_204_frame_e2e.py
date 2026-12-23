"""Probe (fails on purpose): what a routed 204 document of a frame tells the client, stock and ours."""
from __future__ import annotations

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client

pytestmark = pytest.mark.e2e

ADD = "url => { const f = document.createElement('iframe'); f.src = url; document.body.appendChild(f); }"


def _run(browser, host):
    context = browser.new_context()

    def serve(route):
        if route.request.url.endswith("/nothing"):
            route.fulfill(status=204, body="")
        else:
            route.fulfill(content_type="text/html", body="<!doctype html><body>x</body>")

    context.route("http://*.test/**", serve)
    page = context.new_page()
    page.goto("http://site.test/")
    told = []
    for name in ("request", "response", "requestfinished", "requestfailed"):
        page.on(name, lambda thing, name=name: told.append((name, thing.url[-20:], getattr(thing, "failure", None) if name == "requestfailed" else None)))
    page.evaluate(ADD, "http://%s/nothing" % host)
    page.wait_for_timeout(5000)
    try:
        href = page.frames[-1].evaluate("() => location.href")
    except Exception as error:  # the probe reports it
        href = str(error).splitlines()[0]
    seen = {"told": told, "href": href, "frames": len(page.frames)}
    context.close()
    return seen


@pytest.mark.parametrize("host", ["site.test", "other.test"])
def test_probe_204(firefox_binary, host):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch()
            try:
                return _run(browser, host)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=4264, binary_path=firefox_binary, headless=True) as browser:
        ours = _run(browser, host)
    pytest.fail("PROBE %s ours %r stock %r" % (host, ours, stock))
