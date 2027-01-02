"""The site of the downloads measure, in a process of its own: ``site.py <log>`` prints its port, and writes to ``log``
when each request arrived and when its answer was written."""
import http.server
import sys
import time

PAGE = (b"<!doctype html><title>p</title><img src=\"/img.svg\"><a id=\"open\" href=\"/popup\" target=\"_blank\">open</a>\n"
        b"<a id=\"dl\" href=\"/file%s\">file</a><script>fetch('/data').then(r => r.text()).then(t => document.body.dataset.data = t)</script>")

LOG = open(sys.argv[1], "a", buffering=1)


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        arrived = time.time()
        path, _, query = self.path.partition("?")
        headers = {"Cache-Control": "no-store"}
        if path == "/img.svg":
            body, kind = b'<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"/>', "image/svg+xml"
        elif path == "/data":
            body, kind = b"x" * 4096, "text/plain"
        elif path == "/file":
            body, kind = b"y" * 65536, "application/octet-stream"
            headers["Content-Disposition"] = 'attachment; filename="f.bin"'
        elif path == "/popup":
            body, kind = b"<!doctype html><title>popup</title>popup", "text/html"
        else:
            body, kind = PAGE % ((b"?" + query.encode()) if query else b""), "text/html"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)
        if path == "/file":
            LOG.write("%.3f %.3f %s\n" % (arrived, time.time(), query))


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128

    def handle_error(self, request, client_address):
        pass


server = Server(("127.0.0.1", 0), Site)
print(server.server_address[1], flush=True)
server.serve_forever()
