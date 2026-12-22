"""`selectors.set_test_id_attribute` is honoured: the client writes the attribute's name into every `get_by_test_id` selector.

The server answers nothing to the `setTestIdAttributeName` the client sends each context without asking for a reply, and needs nothing from it: the
selector itself says which attribute to read. So the call works before a page exists, on a page made before it, and inside a frame.
"""
from __future__ import annotations

import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

HTML = ('<button data-testid="go">default</button><button data-qa="go">chosen</button>'
        '<iframe srcdoc="&lt;button data-qa=&quot;in&quot;&gt;framed&lt;/button&gt;"></iframe>')


def test_get_by_test_id_reads_the_attribute_the_client_set(firefox_binary):
    launcher = InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, timezone="America/New_York", locale="en-US")
    with launcher as browser:
        before = browser.new_page()
        before.set_content(HTML)
        assert before.get_by_test_id("go").inner_text() == "default"
        # The client keeps the name for the whole process, so it is put back whatever happens.
        launcher._pw.selectors.set_test_id_attribute("data-qa")
        try:
            after = browser.new_page()
            after.set_content(HTML)
            for page in (before, after):
                assert page.get_by_test_id("go").inner_text() == "chosen"
                assert page.frame_locator("iframe").get_by_test_id("in").inner_text() == "framed"
        finally:
            launcher._pw.selectors.set_test_id_attribute("data-testid")
