"""A response header the server sent on two lines reaches the client on two lines.

Gecko folds a repeated header into one value, so `headers_array()` told one "X-A: 1, 2" where the server had sent two
lines. From firefox-78 the engine tells the lines as they arrived; where the value in force differs from them (a 304
updating a cached response) it tells the value in force.
"""
from __future__ import annotations

import http.server
import threading

import pytest

pytestmark = pytest.mark.e2e


class _Server(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path != "/lines":
            self._send(200, [("Content-Type", "text/html")], b"<!doctype html><title>lines</title>")
        elif self.headers.get("If-None-Match") == '"1"':
            self._send(304, [("ETag", '"1"'), ("X-Rev", "b")], b"")
        else:
            self._send(200, [("Content-Type", "text/plain"), ("Cache-Control", "no-cache"), ("ETag", '"1"'),
                             ("X-A", "1"), ("X-A", "2"), ("X-C", "3, 4"), ("X-Rev", "a"),
                             ("Set-Cookie", "a=1"), ("Set-Cookie", "b=2")], b"ok")

    def _send(self, status, headers, body):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _values(rows, name):
    return [row["value"] for row in rows if row["name"].lower() == name]


def test_a_repeated_header_is_told_line_by_line_and_a_304_tells_the_value_in_force(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = "http://127.0.0.1:%d/" % server.server_address[1]
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto(url)

            def fetch():
                with page.expect_response("**/lines") as info:
                    page.evaluate("fetch('/lines', {cache: 'no-cache'}).then(r => r.text())")
                return info.value.headers_array(), info.value.all_headers()

            first_rows, first_all = fetch()
            second_rows, second_all = fetch()
    finally:
        server.shutdown()
        server.server_close()

    lines_of_x_a = ["1", "2"] if engine_reaches("firefox-78") else ["1, 2"]
    for rows, headers in ((first_rows, first_all), (second_rows, second_all)):
        assert _values(rows, "x-a") == lines_of_x_a, rows
        assert headers["x-a"] == "1, 2", headers
        # One line with a comma stays one line.
        assert _values(rows, "x-c") == ["3, 4"], rows
    assert _values(first_rows, "set-cookie") == ["a=1", "b=2"], first_rows
    assert _values(first_rows, "x-rev") == ["a"], first_rows
    # The 304 updated the cached response: the value in force is told, once.
    assert _values(second_rows, "x-rev") == ["b"], second_rows
