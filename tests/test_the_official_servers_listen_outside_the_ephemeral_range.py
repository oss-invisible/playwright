"""The HTTP and HTTPS servers of the upstream suite (official_suite/plugin_ports.py) listen where no outgoing connection can be.

Known-bad: upstream's own choice, a port bound on 0, closed and listened on later: a connection opened in between can have it, and the
listen fails with "Address already in use".
"""
import socket
import sys
import types
from pathlib import Path

import pytest

from _servers import LISTEN_QUEUE

HERE = Path(__file__).resolve().parents[1] / "official_suite"
sys.path.insert(0, str(HERE))

pytestmark = pytest.mark.unit

#: The ports the systems give to outgoing connections.
EPHEMERAL = (range(32768, 61000), range(49152, 65536))


class _CannotListen(Exception):
    """Twisted's CannotListenError: the error of the bind is in `socketError`."""

    def __init__(self, socket_error):
        super().__init__(str(socket_error))
        self.socketError = socket_error


def _servers():
    """`tests.server` of the suite as the plugin sees it: servers whose port is already picked, the system's way."""

    class Server:
        protocol = "http"

        def __init__(self):
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                self.PORT = probe.getsockname()[1]
            self.PREFIX = f"{self.protocol}://localhost:{self.PORT}"
            self.listener = None

        def listen(self, factory):
            listener = socket.socket()
            try:
                listener.bind(("127.0.0.1", self.PORT))
                listener.listen(LISTEN_QUEUE)
            except OSError as failure:
                listener.close()
                raise _CannotListen(failure) from failure
            self.listener = listener

    class HTTPServer(Server):
        pass

    class HTTPSServer(Server):
        protocol = "https"

    return types.SimpleNamespace(HTTPServer=HTTPServer, HTTPSServer=HTTPSServer)


@pytest.fixture
def held():
    sockets = []
    yield sockets
    for each in sockets:
        each.close()


def test_a_connection_that_takes_the_picked_port_does_not_stop_the_servers(held, monkeypatch):
    import plugin_ports

    module = _servers()
    monkeypatch.setitem(sys.modules, "tests.server", module)
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    http, https = module.HTTPServer(), module.HTTPSServer()
    taken = socket.socket()
    held.append(taken)
    taken.bind(("127.0.0.1", http.PORT))  # a connection gets the port between the choice and the listen
    plugin_ports.pytest_collection_modifyitems(None, None, [])
    for server in (http, https):
        server.listen(factory=None)
        held.append(server.listener)
        assert not any(server.PORT in ephemeral for ephemeral in EPHEMERAL), server.PORT
        assert server.PORT in plugin_ports.stretch("")
        assert server.PREFIX == f"{server.protocol}://localhost:{server.PORT}"
    assert http.PORT != https.PORT


def test_a_port_somebody_else_holds_is_passed_over_for_the_next(held):
    import plugin_ports

    holder = socket.socket()
    held.append(holder)
    holder.bind(("127.0.0.1", 0))
    holder.listen(LISTEN_QUEUE)
    taken = holder.getsockname()[1]
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free = probe.getsockname()[1]
    server = _servers().HTTPServer()
    plugin_ports.listen_on(type(server), iter([taken, free]))
    server.listen(factory=None)
    held.append(server.listener)
    assert server.PORT == free


def test_an_error_that_is_not_of_the_bind_is_not_retried():
    import plugin_ports

    calls = []

    class Broken:
        protocol = "http"

        def listen(self, factory):
            calls.append(self.PORT)
            raise ValueError("a certificate that does not load")

    plugin_ports.listen_on(Broken, iter([20000, 20001]))
    with pytest.raises(ValueError):
        Broken().listen(factory=None)
    assert calls == [20000]


def test_each_worker_has_its_own_stretch_below_the_ephemeral_ranges():
    import plugin_ports

    stretches = [plugin_ports.stretch("gw%d" % n) for n in range(32)]
    ports = [port for each in stretches for port in each]
    assert len(ports) == len(set(ports))
    assert max(ports) < min(ephemeral.start for ephemeral in EPHEMERAL)


def test_both_sides_of_the_suite_load_the_plugin():
    runner = (HERE / "run.py").read_text(encoding="utf-8")
    assert 'extra = ["-p", "plugin_log", "-p", "plugin_ports"]' in runner
