"""The site of the bench, in a process of its own: it serves the page of a scene with the recorder in front of it, notes
the headers of the requests for those pages and appends what a page sends back to a file. It prints its port on the first
line.

    python tests/bench/server.py <folder of the records>
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import scene as scenes

RECORDER = (Path(__file__).parent / "record.js").read_text("utf-8")


def page_of(module, text: str) -> str:
    recorder = RECORDER.replace("__HEAR__", json.dumps(module.HEAR)).replace("__READ__", json.dumps(module.READ))
    head, mark, rest = text.partition("<style>")
    return head + "<script>" + recorder + "</script>" + mark + rest


def main() -> None:
    folder = Path(sys.argv[1])
    wanted = scenes.load()
    # A left page sends two beacons in a row; on Windows two threads appending at once write over each other.
    writing = threading.Lock()

    served = {"key": None}  # the last scene asked for: a request with no key of its own belongs to it

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self, status: int, body: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

        def _append(self, name: str, row: dict) -> None:
            with writing, (folder / name).open("a", encoding="utf-8") as file:
                file.write(json.dumps(row) + "\n")

        def do_GET(self):
            address = urlsplit(self.path)
            query = {key: values[0] for key, values in parse_qs(address.query).items()}
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if address.path == "/heard":
                self._append("heard.jsonl", {"key": query.get("key"), "events": json.loads(body)})
                self._answer(204, b"")
                return
            module = wanted.get(address.path[7:]) if address.path.startswith("/scene/") else None
            if module is not None:
                served["key"] = query.get("key")
            key, port = query.get("key") or served["key"], str(self.server.server_address[1])
            # every request the browser makes is written, but the one by which the bench leaves a page
            if key and address.path != "/end":
                names = "&".join(name for name in sorted(query) if name != "key")
                self._append("requests.jsonl", {
                    "key": key, "at": time.time() * 1000, "method": self.command,
                    "path": address.path + ("?" + names if names else ""),
                    "headers": [[name, value.replace(port, "PORT").replace(key, "KEY")]
                                for name, value in self.headers.items()]})
            if module is not None:
                text = module.INNER if "inner" in query else module.PAGE
                page = page_of(module, text).replace("__SELF__", self.path).replace("__OTHER__", "http://localhost:" + port)
                self._answer(200, page.encode("utf-8"))
            elif address.path == "/end":
                self._answer(200, b"<!doctype html><title>end</title>")
            else:
                self._answer(404, b"")

        do_POST = do_HEAD = do_OPTIONS = do_GET

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    print(server.server_address[1], flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
