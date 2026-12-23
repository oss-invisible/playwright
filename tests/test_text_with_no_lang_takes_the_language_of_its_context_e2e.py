"""Text that declares no language is drawn in the language of its context.

Gecko picks the generic fonts of a text with no `lang` from the language of its document, which it derives from the document's encoding; for
an encoding with no language of its own (UTF-8) Mozilla takes the language of the process. The engine takes the context's: a page of
`new_context(locale="ja-JP")` in an `en-US` session lays out `serif` text with no `lang` as `lang="ja"` text, in a loaded page and in an
`about:blank` frame (hooks `Document::RecomputeLanguageFromCharset` and `Document::SetContainer`).

Control: `lang="ja"` and `lang="en"` give different widths, so the measure tells the two languages apart.
"""
from __future__ import annotations

import http.server
import threading

import pytest

pytestmark = pytest.mark.e2e

PAGE = b"<!doctype html><meta charset=utf-8><body><iframe></iframe></body>"

PROBE = """() => {
  const widths = (doc) => Object.fromEntries([null, 'ja', 'en'].map((lang) => {
    const span = doc.createElement('span');
    span.style.font = '40px serif';
    if (lang) span.lang = lang;
    span.textContent = 'mmmmmmmmmm iiiiiiiiii 1234567890';
    doc.body.appendChild(span);
    const width = span.getBoundingClientRect().width;
    span.remove();
    return [lang || 'none', width];
  }));
  return {page: widths(document), blank: widths(document.querySelector('iframe').contentDocument)};
}"""


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


@pytest.fixture
def page_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d/" % server.server_address[1]
    server.shutdown()
    server.server_close()


def test_text_with_no_lang_takes_the_language_of_its_context(firefox_binary, page_url):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US") as browser:
        context = browser.new_context(locale="ja-JP")
        page = context.new_page()
        page.goto(page_url)
        got = page.evaluate(PROBE)
    for where, widths in got.items():
        assert widths["ja"] != widths["en"], (where, got)
        assert widths["none"] == widths["ja"], (where, got)
