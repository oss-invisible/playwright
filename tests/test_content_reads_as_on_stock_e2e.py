"""page.content() gives the same text as Playwright's own Firefox, character for character.

Ours lost the ``<html>`` element of the document, and with it its attributes (``lang``, ``class``, ``data-*``).
The whole text is compared on documents with no shadow root: ours writes the shadow roots, stock Playwright does not.
A second page counts the constructor of its own ``<html>`` element, which a call of content() must not run.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from _stock_twin import both, run_twin

pytestmark = pytest.mark.e2e

DOCUMENTS = {
    "with_a_doctype": '<!DOCTYPE html><html lang="it" class="a b" data-x="1 &amp; &quot;2&quot;"><head><title>t</title></head><body class="c"><p>x</p></body></html>',
    "without_a_doctype": '<html lang="en" class="q" data-y="2"><body><p>y</p></body></html>',
    "with_a_public_doctype": '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN"><html data-z=""><body></body></html>',
}


CUSTOM_ROOT = '''<!DOCTYPE html><html is="x-html" lang="it" data-x="1"><head></head><body><div id="h"></div><script>
window.built = 0;
customElements.define("x-html", class extends HTMLHtmlElement { constructor() { super(); window.built += 1; } }, {extends: "html"});
document.getElementById("h").attachShadow({mode: "open"}).innerHTML = "<p>s</p>";
</script></body></html>'''


def _measure(page: Any, chrome: Any) -> Dict[str, Any]:
    out = {}
    for name, markup in DOCUMENTS.items():
        page.set_content(markup)
        out[name] = page.content()
    page.set_content(CUSTOM_ROOT)
    before = page.evaluate("window.built")
    texts = [page.content() for _ in range(2)]
    out["custom_root_constructed_by_content"] = page.evaluate("window.built") - before
    out["custom_root_tag"] = [t[t.index("<html"):t.index(">", t.index("<html")) + 1] for t in texts]
    return out


def test_content_reads_as_on_stock(firefox_binary, monkeypatch):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    case = "1920x1080-dpr1.0"
    stock, ours = run_twin(case, firefox_binary, _measure)
    assert ours == stock, both(case, stock, ours)
