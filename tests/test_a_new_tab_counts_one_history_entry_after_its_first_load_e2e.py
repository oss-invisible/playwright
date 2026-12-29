"""A new tab counts one history entry after its first load, as the retail Firefox does.

A tab the client makes starts on about:blank, and the history entry of that document is a passing one: the next load takes its
place. The client's first load moves the tab to another process, and that process counted its own entry on top of the passing
one before the parent had dropped it: the page read ``history.length`` 2 and, a moment later in the same document, 1. No
Firefox does that: opened from a link, it reads 1 from the first script on.

Read by the page itself, in its first script, at ``load`` and a second later.

Known-bad input: the passing entry left in place while the first load moves to its process -> ``[2, 1, 1]`` instead of
``[1, 1, 1]``.
"""
from __future__ import annotations

import http.server
import threading

import pytest

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

PAGE = b"""<!doctype html><title>h</title><script>
window.seen = [history.length];
window.done = new Promise(resolve => addEventListener('load', () => {
  seen.push(history.length);
  setTimeout(() => { seen.push(history.length); resolve(seen); }, 1000);
}));
</script>"""
#: What a new tab does before the load that is read, and the entries it leaves for ``history.length``: a first load that
#: commits nothing leaves none; a document somebody sees (``data:``, a written about:blank) is a real one and stays.
BEFORE = {"nothing": (None, 0), "data": ("data:text/html,<p>x", 1), "no content": ("/204", 0), "download": ("/dl", 0),
          "set_content": (None, 1)}
#: The old reading depended on which process spoke first: several tabs, and every one has to read the same.
TABS = 5


@pytest.fixture(scope="module")
def site():
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            path = self.path.partition("?")[0]
            if path == "/204":
                self.send_response(204)
                self.end_headers()
                return
            body = b"x" if path == "/dl" else PAGE
            self.send_response(200)
            self.send_header("content-type", "application/octet-stream" if path == "/dl" else "text/html")
            if path == "/dl":
                self.send_header("content-disposition", "attachment; filename=x.bin")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def read(page):
    return page.evaluate("window.done"), page.evaluate("[history.length, navigation.entries().length]")


def before_the_load(page, site, first):
    address, _ = BEFORE[first]
    if first == "set_content":
        page.set_content("<p>x</p>")
    elif first == "data":
        page.goto(address)
    elif address is not None:
        with pytest.raises(Exception):  # noqa: B017, PT011 -- a navigation that commits no document
            page.goto(site + address, timeout=10000)


def counts_from(page, site, first):
    kept = BEFORE[first][1]
    page.goto(site + "/a")
    assert read(page) == ([kept + 1] * 3, [kept + 1, 1])
    page.goto(site + "/b")
    assert read(page) == ([kept + 2] * 3, [kept + 2, 2])


@pytest.mark.parametrize("first", list(BEFORE))
def test_a_new_tab_counts_one_history_entry_after_its_first_load(browser, site, first):
    for _ in range(TABS):
        context = browser.new_context()
        try:
            page = context.new_page()
            before_the_load(page, site, first)
            counts_from(page, site, first)
        finally:
            context.close()


def test_the_first_tab_of_a_kept_profile_counts_one_history_entry(firefox_binary, site, tmp_path):
    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, profile_dir=str(tmp_path)) as context:
        counts_from(context.pages[0] if context.pages else context.new_page(), site, "nothing")
