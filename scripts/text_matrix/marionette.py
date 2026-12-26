"""The least of the Marionette protocol: one command at a time on a Firefox started with -marionette, to read what only its chrome knows."""
from __future__ import annotations

import json
import socket
import time


class Marionette:
    def __init__(self, port: int, timeout: float = 90):
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.5)
        self.sock.settimeout(180)
        self.buffer = b""
        self.number = 0
        self.read()  # the greeting

    def receive(self) -> bytes:
        chunk = self.sock.recv(65536)
        if not chunk:
            raise OSError("marionette closed the connection")
        return chunk

    def read(self):
        while b":" not in self.buffer:
            self.buffer += self.receive()
        head, rest = self.buffer.split(b":", 1)
        size = int(head)
        while len(rest) < size:
            rest += self.receive()
        self.buffer = rest[size:]
        return json.loads(rest[:size])

    def command(self, name: str, params: dict):
        self.number += 1
        data = json.dumps([0, self.number, name, params]).encode("utf-8")
        self.sock.sendall(b"%d:%s" % (len(data), data))
        _, _, error, result = self.read()
        if error:
            raise RuntimeError("%s: %s" % (name, error))
        return result

    def chrome(self, script: str):
        """Runs `script` as the body of an async function in the chrome context; its last argument resolves."""
        self.command("WebDriver:NewSession", {})
        self.command("Marionette:SetContext", {"value": "chrome"})
        return self.command("WebDriver:ExecuteAsyncScript", {"script": script, "args": []})["value"]

    def close(self) -> None:
        self.sock.close()
