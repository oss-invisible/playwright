"""The two cases of D that the first run did not reach, with the downloads of the line and with those of the form: a
network that really drops in the middle of a file (the first server spoke HTTP/1.0, where a short body is a whole one),
and a ``blob:`` opened in a new tab.

    python probe/d1/d.py <arm>

INVPW_BINARY_PATH and INVISIBLE_SEAL_FILE name the arm's engine. Only lines that begin with ROW are meant for the log.
"""
from __future__ import annotations

import http.server
import socket
import struct
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cd  # noqa: E402

PAGE = b"""<!doctype html><title>lab</title><body>
<a id="short" href="/short">short</a> <a id="chunked" href="/chunked">chunked</a> <a id="reset" href="/reset">reset</a>
<a id="anchor" target="_blank">anchor</a><button id="open" onclick="window.open(url)">open</button>
<script>var url = URL.createObjectURL(new Blob([new Uint8Array(4096)], {type: 'application/octet-stream'}));
document.getElementById('anchor').href = url;</script>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):  # noqa: N802
        self.close_connection = True
        self.send_response(200)
        if self.path == "/page":
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
            return
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", 'attachment; filename="drop.bin"')
        part = b"x" * 262144
        if self.path == "/chunked":
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"%x\r\n%s\r\n" % (len(part), part))
        else:
            self.send_header("Content-Length", str(4 * len(part)))
            self.end_headers()
            self.wfile.write(part)
        self.wfile.flush()
        time.sleep(1)
        if self.path == "/reset":
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER,
                                       struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
            self.connection.close()
        else:
            self.connection.shutdown(socket.SHUT_RDWR)

    def log_message(self, *args):
        pass


def main(arm):
    server = cd.Server(("127.0.0.1", 0), Handler)
    cd.threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d/" % server.server_address[1]
    session, browser = cd.start()
    try:
        for name, press in [("D-drop-short", "#short"), ("D-drop-chunked", "#chunked"), ("D-drop-reset", "#reset"),
                            ("D-blob-anchor", "#anchor"), ("D-blob-open", "#open")]:
            def run(press=press):
                context = browser.new_context(accept_downloads=True)
                try:
                    page = context.new_page()
                    heard, downloads = cd.watch(context, page)
                    page.goto(base + "page")
                    got = cd.ask(page, downloads, lambda: page.click(press))
                    return cd.describe(context, heard, got)
                finally:
                    context.close()

            cd.case(arm, name, run)
    finally:
        session.__exit__(None, None, None)


if __name__ == "__main__":
    main(sys.argv[1])
