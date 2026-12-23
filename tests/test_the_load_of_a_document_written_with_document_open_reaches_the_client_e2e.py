"""The load of a document written with `document.open()` reaches the client.

`document.open()` removes every event listener of the window, and the engine's automation layer told the client
about a load from a listener it had on that window: after `page.set_content`, or after a page's own
`document.open(); document.write(); document.close()`, the client never saw the `load` event of the page.
"""
import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e


@pytest.fixture
def page(firefox_binary):
    with InvisiblePlaywright(seed=42, headless=True, binary_path=firefox_binary) as browser:
        yield browser.new_page()


def test_set_content_tells_the_load_of_the_new_document(page):
    page.goto("data:text/html,<p>before</p>")
    with page.expect_event("load", timeout=30000):
        page.set_content("<p>after</p>")


def test_the_pages_own_document_open_tells_its_load(page):
    page.goto("data:text/html,<p>before</p>")
    with page.expect_event("load", timeout=30000):
        page.evaluate(
            "() => requestAnimationFrame(() => { document.open(); document.write('<p>after</p>'); document.close(); })"
        )
