"""The first key sent to a page after another page was opened in its context finds the page focused, clicks its button and opens its popup, as on Playwright's own Firefox.

``context.new_page()`` shows the new page's window, so the page before it has lost the focus; a key sent to it gives its window the focus first. An engine that sends the key before the window is
active delivers ``keydown`` and ``keypress`` to a document whose ``document.hasFocus()`` is false, and the button is not clicked: nothing opens. The page reads it in the three values below.

The events before the key differ from stock and are not compared: Playwright's Firefox tells every page it has the focus and the pages read no ``blur``.
The ``blur`` and the focus a new page takes are compared with retail Firefox:
stock-test: tests/test_a_new_page_takes_the_focus_as_on_retail_e2e.py::test_a_new_page_of_the_context_takes_the_focus_and_the_close_gives_it_back

Red on an engine that answers ``SetFocus`` before the window is active (GTK).
"""
from __future__ import annotations

import pytest
from _popup_geometry import in_a_thread_of_its_own
from _stock_twin import stock_client
from _waits import open_by_key

pytestmark = pytest.mark.e2e

PAGE = """<!doctype html><button id=open>open</button><script>
window.__seen = {focusAtKeydown: [], clicks: 0, opened: 0};
const b = document.getElementById('open');
b.addEventListener('keydown', () => window.__seen.focusAtKeydown.push(document.hasFocus()));
b.onclick = () => { window.__seen.clicks++; if (window.open('about:blank')) window.__seen.opened++; };
</script>"""
EXPECTED = {"focusAtKeydown": [True], "clicks": 1, "opened": 1}


def _seen(browser):
    context = browser.new_context()
    try:
        page = context.new_page()
        page.set_content(PAGE)
        context.new_page()
        open_by_key(page, "#open")
        return page.evaluate("window.__seen")
    finally:
        context.close()


def test_enter_on_the_page_before_a_new_page_clicks_and_opens_as_on_stock(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    def on_stock():
        with stock_client()() as p:
            browser = p.firefox.launch()
            try:
                return _seen(browser)
            finally:
                browser.close()

    stock = in_a_thread_of_its_own(on_stock)
    assert stock == EXPECTED, "the control did not click and open: %r" % stock
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
        ours = _seen(browser)
    assert ours == stock, "the key sent to the page before the new one: ours %r, stock %r" % (ours, stock)
