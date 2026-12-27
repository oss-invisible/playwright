"""The tracking server of the tests, on 127.0.0.1: the endpoints of the contract that a client and an engine use (the key and
the diary), and what arrived, for a test to read.

No signature is verified here: the client never verifies one and the engine verifies the key it was given. The key the server
hands out is a laboratory key for its own address (``invisible_core.testing.tracking``).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import socket
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from typing import Any, Dict, List

from _servers import LocalServer

ZEROS = "0" * 64


@dataclass
class Diary:
    """One diary as it arrived: the headers of the request (lower case, the key held back), the bytes sent, the first line and the others."""

    headers: Dict[str, str]
    body: bytes
    text: str
    header: Dict[str, Any]
    entries: List[Dict[str, Any]]
    arrived: float

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.body).hexdigest()


def _as_kept(headers: Any) -> Dict[str, str]:
    """The headers of a request as a test may read them, names in lower case. Of ``Authorization`` only that a key is there, never
    its text: a failed assert would print it in a log anyone reads."""
    kept = {name.lower(): value for name, value in headers.items()}
    if "authorization" in kept:
        kept["authorization"] = "Bearer tk1.<held back>" if kept["authorization"].startswith("Bearer tk1.") else "not a key"
    return kept


def closed_address() -> str:
    """An address of this machine nothing listens on: a server that is off."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return "http://127.0.0.1:%d" % probe.getsockname()[1]


#: A server that holds its answers gives them by itself after this long: only so that a close which waits for an answer
#: ends and the test can say so. Far past a close of Firefox alone, which now and then takes 30 s.
HELD_AT_MOST_S = 120.0


class TrackingServer:
    """A context manager. With ``held`` it takes each diary and answers only at ``release()`` (a slow server, with no time
    in it); ``answered`` counts the diaries it answered and ``arrived`` is set by the first. ``diaries`` is every diary that
    arrived, in order, ``refused`` why one was not a diary, ``notices`` the versions of the first-run text the sign-ins named."""

    def __init__(self, held: bool = False):
        self.answered = 0
        self.arrived = threading.Event()
        self._released = threading.Event()
        if not held:
            self._released.set()
        self.diaries: List[Diary] = []
        self.refused: List[str] = []
        self.notices: List[str] = []
        self.paths: List[str] = []
        self._pending = 1
        self._stored: set = set()
        self._server: Any = None

    @property
    def url(self) -> str:
        return "http://127.0.0.1:%d" % self._server.server_address[1]

    def __enter__(self) -> "TrackingServer":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.paths.append(self.path)
                status, answer = outer._answer(self.path, _as_kept(self.headers), body)
                data = json.dumps(answer).encode("ascii")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (ConnectionError, BrokenPipeError):
                    pass    # the caller gave up on a slow answer

            def log_message(self, *args: Any) -> None:
                pass

        self._server = LocalServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def release(self) -> None:
        self._released.set()

    def __exit__(self, *exc: Any) -> None:
        self._released.set()
        self._server.shutdown()
        self._server.server_close()

    def _key(self) -> str:
        from invisible_core.testing.tracking import lab_key

        return lab_key(self.url).text

    def _answer(self, path: str, headers: Dict[str, str], body: bytes):
        if path == "/v1/keys/start":
            self.notices.append(str(json.loads(body.decode("utf-8")).get("notice")))
            return 200, {"session": "one", "user_code": "ABCD-1234",
                         "verification_uri": self.url + "/device", "interval": 0, "expires_in": 60}
        if path == "/v1/keys/finish":
            if self._pending:
                self._pending -= 1
                return 202, {"pending": True, "interval": 0}
            return 200, {"key": self._key()}
        if path == "/v1/keys/renew":
            return 403, {"error": "no_diaries"}
        if path == "/v1/diary":
            return self._diary(headers, body)
        return 404, {"error": "unknown"}

    def _diary(self, headers: Dict[str, str], body: bytes):
        why = None
        if not headers.get("authorization", "").startswith("Bearer tk1."):
            why = "no key in Authorization"
        elif headers.get("content-type") != "application/gzip" or "content-encoding" in headers:
            why = "not sent as application/gzip"
        elif headers.get("x-body-sha256") != hashlib.sha256(body).hexdigest():
            why = "X-Body-SHA256 is not the hash of the body"
        elif len(headers.get("x-prev-sha256", "")) != 64:
            why = "no X-Prev-SHA256"
        if why is None:
            try:
                text = gzip.decompress(body).decode("utf-8")
                lines = [json.loads(line) for line in text.splitlines() if line]
                header, entries = lines[0], lines[1:]
                session = header["session"]
            except (OSError, ValueError, IndexError, KeyError) as exc:
                why = "not gzip of NDJSON with a header: %r" % exc
            else:
                if "key" in header or not re.fullmatch("[0-9a-f]{64}", str(header.get("key_sha256"))):
                    why = "the header does not name the key by its sha256 alone"
        if why is not None:
            self.refused.append(why)
            return 400, {"error": "bad_body"}
        self.diaries.append(Diary(headers, body, text, header, entries, time.monotonic()))
        self.arrived.set()
        self._released.wait(HELD_AT_MOST_S)
        self.answered += 1
        if session in self._stored:
            return 409, {"error": "stored"}
        self._stored.add(session)
        return 200, {"key": None, "images": False}
