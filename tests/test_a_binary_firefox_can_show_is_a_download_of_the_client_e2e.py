"""A file Firefox can show, sent as a binary and with no Content-Disposition: Firefox asks nobody, and the client must still have it.

Known-bad input: the download told to the client only from the dialog of Firefox -> no `download`, and a tab more."""
import http.server
import threading

import pytest

from _servers import LocalServer

pytestmark = pytest.mark.e2e
FILES = {"/doc.pdf": ("binary/octet-stream", b"%PDF-1.4\n%%EOF\n"), "/pic.webp": ("application/octet-stream", b"RIFF\x04\x00\x00\x00WEBP")}


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        kind, body = FILES.get(self.path, ("text/html", b"<!doctype html><a id=pdf href=/doc.pdf>p</a> <a id=webp href=/pic.webp>w</a>"))
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.mark.parametrize("name", ["pdf", "webp"])
def test_a_binary_firefox_can_show_is_a_download_of_the_client(firefox_binary, name):
    from invisible_playwright import InvisiblePlaywright

    server = LocalServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with InvisiblePlaywright(seed=4273, binary_path=firefox_binary, headless=True) as browser:
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.goto("http://127.0.0.1:%d/" % server.server_address[1])
            # twice: the second is a download too, and it ends after whatever the end of the first one started
            for _ in range(2):
                with page.expect_download(timeout=60_000) as info:
                    page.click("#" + name)
                assert info.value.failure() is None
            assert len(context.pages) == 1
    finally:
        server.shutdown()
