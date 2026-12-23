"""Probe (not a test of the product): where the scroll of a click at a point of a very large button ends."""
import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

HELPER = ("<script>window.addEventListener('DOMContentLoaded', () => { const d = document.createElement('pw-pointer');"
          "d.style.cssText = 'pointer-events:none;position:absolute;width:20px;height:20px;';"
          "document.body.appendChild(d); document.addEventListener('mousemove', e => { d.style.left = e.pageX + 'px';"
          "d.style.top = e.pageY + 'px'; }, true); }, false);</script>")
PAGE = ("<!DOCTYPE html><html><head><title>Button test</title></head><body>" + HELPER +
        "<button onclick=\"window.result='Clicked'\">Click target</button></body></html>")

WHERE = """() => { const b = document.querySelector('button'); const r = b.getBoundingClientRect();
  const x = r.x + 8 + 1900, y = r.y + 8 + 1910; const hit = document.elementFromPoint(x, y);
  return {dpr: devicePixelRatio, screen: [screen.width, screen.height], scroll: [scrollX, scrollY], rect: [r.x, r.y, r.width, r.height], inner: [innerWidth, innerHeight],
          doc: [document.documentElement.scrollWidth, document.documentElement.scrollHeight],
          point: [x, y], hit: hit && hit.tagName, result: window.result || null}; }"""


@pytest.fixture(params=[4242, 42])
def page(request, firefox_binary):
    with InvisiblePlaywright(request.param, headless=True, timezone="UTC", locale="en-US", humanize=False,
                             binary_path=firefox_binary) as browser:
        context = browser.new_context()
        yield context.new_page()


def _big(page):
    page.route("**/probe.html", lambda route: route.fulfill(body=PAGE, content_type="text/html"))
    page.goto("https://probe.test/probe.html")
    page.eval_on_selector("button", "b => b.style.borderWidth = '8px'")
    page.eval_on_selector("button", "b => b.style.height = b.style.width = '2000px'")


def test_probe(page):
    out = {}
    _big(page)
    out["start"] = page.evaluate(WHERE)
    try:
        page.click("button", position={"x": 1900, "y": 1910}, timeout=5000)
        out["click"] = "ok"
    except Exception as error:
        out["click"] = str(error)[:1500]
    out["after"] = page.evaluate(WHERE)
    _big(page)
    page.eval_on_selector("button", "b => b.scrollIntoView({block: 'end', inline: 'end'})")
    out["end"] = page.evaluate(WHERE)
    _big(page)
    page.locator("button").scroll_into_view_if_needed()
    out["whole"] = page.evaluate(WHERE)
    print("PROBE", out)
    raise AssertionError("PROBE %r" % (out,))
