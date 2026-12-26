"""`-p plugin_ports`: the suite's HTTP and HTTPS servers listen on ports no connection of the machine can have taken.

Upstream picks a free port when `tests.server` is imported (bind on 0, close) and listens on it when the session starts. A port picked
that way is in the range the system gives to outgoing connections (Linux 32768-60999, Windows 49152-65535), and in between a connection
of the browser can get it: the listen then fails with "Address already in use". Both sides of the suite load this.
"""
import os
import re
import sys

#: Below the range of outgoing connections of both systems, and with no port Firefox refuses to load.
FIRST, SPAN = 20000, 200


def stretch(worker: str) -> range:
    """The ports of one worker of pytest-xdist ("gw3"); "" when the tests run in one process."""
    found = re.fullmatch(r"gw(\d+)", worker)
    start = FIRST + SPAN * (int(found.group(1)) if found else 0)
    return range(start, start + SPAN)


def listen_on(server_class, ports) -> None:
    """Make `server_class.listen` take the next port of `ports`, and the one after it for as long as the bind is refused."""
    listen = server_class.listen

    def listen_on_the_next(self, factory):
        for port in ports:
            self.PORT = port
            self.EMPTY_PAGE = f"{self.protocol}://localhost:{port}/empty.html"
            self.PREFIX = f"{self.protocol}://localhost:{port}"
            self.CROSS_PROCESS_PREFIX = f"{self.protocol}://127.0.0.1:{port}"
            try:
                return listen(self, factory)
            except Exception as refused:
                # Twisted's CannotListenError carries the error of the bind.
                if not isinstance(getattr(refused, "socketError", None), OSError):
                    raise
                last = refused
        raise RuntimeError("no port of this worker could be listened on") from last

    server_class.listen = listen_on_the_next


def pytest_collection_modifyitems(session, config, items):
    # The servers exist (their module is imported by the conftest) and none listens yet: a session fixture starts them.
    server = sys.modules["tests.server"]
    ports = iter(stretch(os.environ.get("PYTEST_XDIST_WORKER", "")))
    listen_on(server.HTTPServer, ports)
    listen_on(server.HTTPSServer, ports)
