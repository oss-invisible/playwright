"""Probe (not a test of the product): where the scroll of a click at a point of a very large button ends."""
import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

PAGE = ("<!DOCTYPE html><html><body><button onclick=\"window.result='Clicked'\">Click target</button>"
        "</body></html>")

WHERE = """() => { const b = document.querySelector('button'); const r = b.getBoundingClientRect();
  const x = r.x + 8 + 1900, y = r.y + 8 + 1910; const hit = document.elementFromPoint(x, y);
  return {scroll: [scrollX, scrollY], rect: [r.x, r.y, r.width, r.height], inner: [innerWidth, innerHeight],
          doc: [document.documentElement.scrollWidth, document.documentElement.scrollHeight],
          point: [x, y], hit: hit && hit.tagName, result: window.result || null}; }"""


@pytest.fixture
def page(firefox_binary):
    with InvisiblePlaywright(seed=42, headless=True, binary_path=firefox_binary) as browser:
        context = browser.new_context(viewport={"width": 1280, "height": 720})
        yield context.new_page()


def _big(page):
    page.set_content(PAGE)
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
