"""The load of a document written with `document.open()` reaches the client.

`document.open()` removes every event listener of the window, and the engine's automation layer told the client
about a load from a listener it had on that window: after `page.set_content`, the client never saw the `load`
event of the page.

A page's own `document.open()` says no second `load` to the client, as stock Playwright 1.61.0: in
`driver/package/lib/coreBundle.js`, `Frame.onLifecycleEvent` drops a state the frame has already told; only
`Frame._onClearLifecycle` forgets them, which `setContent` and the commit of a new document call.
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


def test_the_pages_own_document_open_tells_no_second_load(page):
    loads = []
    page.on("load", lambda _: loads.append(page.url))
    page.goto("data:text/html,<p>before</p>")
    # The page logs from the load of the reopened document: the client hears it after that load has happened.
    with page.expect_console_message(lambda message: message.text == "the reopened document loaded"):
        page.evaluate(
            "() => requestAnimationFrame(() => { document.open();"
            " addEventListener('load', () => console.log('the reopened document loaded'));"
            " document.write('<p>after</p>'); document.close(); })"
        )
    page.evaluate("1")  # one round trip: every event the browser sent before this answer has reached the client
    assert loads == ["data:text/html,<p>before</p>"]
