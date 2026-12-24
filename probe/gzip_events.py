"""Diagnostic only: what the client is told for a document with a damaged gzip body, stock and ours."""
import sys, time
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import OwnDisplay, stock_client
from test_a_broken_gzip_body_ends_as_on_stock_e2e import _site


def read(browser, site, who):
    site.fresh()
    page = browser.new_context().new_page()
    if who.startswith("same"):
        page.goto("http://127.0.0.1:%d/other" % site.server_address[1])
        site.fresh()
    start = time.monotonic()

    def say(what):
        print("%s %7.3f %s rest_sent=%s" % (who, time.monotonic() - start, what, site.rest_sent.is_set()), flush=True)

    page.on("load", lambda p: say("load %s" % p.url))
    page.on("domcontentloaded", lambda p: say("domcontentloaded %s" % p.url))
    page.on("framenavigated", lambda f: say("framenavigated %s" % f.url))
    page.on("request", lambda r: say("request %s" % r.url))
    page.on("response", lambda r: say("response %s %s" % (r.status, r.url)))
    page.on("requestfinished", lambda r: say("requestfinished %s" % r.url))
    page.on("requestfailed", lambda r: say("requestfailed %s %s" % (r.url, r.failure)))
    try:
        say("goto ok %s" % page.goto("http://127.0.0.1:%d/document" % site.server_address[1], timeout=45000).status)
    except Exception as error:
        say("goto error %s" % str(error)[:600].replace("\n", " | "))
    page.wait_for_timeout(5000)
    say("page.url %s" % page.url)
    try:
        say("document %r" % page.evaluate("() => [location.href, document.documentURI.slice(0, 120), document.readyState, (document.body ? document.body.innerText : '').slice(0, 120)]"))
    except Exception as error:
        say("evaluate error %s" % str(error)[:200])
    site.release.set()


from invisible_playwright import InvisiblePlaywright

with _site() as site:
    def on_stock():
        with stock_client()() as p, OwnDisplay() as display:
            browser = p.firefox.launch(headless=False, env=display.environ())
            try:
                read(browser, site, "stock")
            finally:
                browser.close()

    in_a_thread_of_its_own(on_stock)
    with InvisiblePlaywright(seed=42, binary_path=sys.argv[1], headless=True) as browser:
        read(browser, site, "ours ")
        read(browser, site, "same ")
