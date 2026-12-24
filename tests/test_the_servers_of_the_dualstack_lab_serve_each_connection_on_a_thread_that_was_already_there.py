"""A server of the dual-stack lab serves a connection, a request or a held answer on a thread that was already running, and no thread is born for it (no browser, loopback only).

The servers of the lab are separate processes that the browser under test connects to, and a real server does not start a thread while a client waits: creating a thread was measured at 33 to 84 ms after the
accept in first visits (up to 313 ms) while the browser starts its own processes, and a thread that already runs is not delayed. So every service, proxy, DNS server and echo server starts its workers
(``_dualstack_lab.Workers``) before it accepts, hands each connection to an idle one, and creates a worker only when every one is busy, saying so (``born``). What is held:

* a connection of a TCP service, of a proxy, of the DNS (and a UDP answer it holds) and a request of the echo server run on a thread that was in ``threading.enumerate()`` before the client connected;
* when every worker is busy the connection is still served at once, by a worker created for it, and the birth is noted; when they are idle again no worker is born;
* a thread is born in a server of the lab only where the code allows it (an explicit list: the threads a server starts with itself, and the pool's own workers): a new birth fails with its place and what to do.
"""
from __future__ import annotations

import ast
import http.client
import socket
import struct
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pytest

import _dualstack_dns as dns
import _dualstack_echo as echo
import _dualstack_lab as lab
import _dualstack_proxies as px
import _dualstack_services as services
from _doh_servers import QTYPE_A, encode_query
from _dualstack_latency import Profile, write_profile
from _servers import LISTEN_QUEUE

pytestmark = pytest.mark.unit

LOOP4 = services.LOOPBACK4
#: A wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 30.0
ROOT = Path(__file__).resolve().parents[1]


def _listener() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind((LOOP4, 0))
    listener.listen(LISTEN_QUEUE)
    return listener


def _said_where(thread: Optional[threading.Thread], before: Set[threading.Thread], what: str) -> str:
    return "%s was served by the thread %r, which was born after the server had started and the client had not yet connected: a worker that was there was expected (%d threads before)" % (
        what, thread.name if thread is not None else None, len(before))


# ---------------------------------------------------------------------------------------------------------------------------------------------- a connection of a TCP service

def test_a_connection_of_a_lab_service_is_served_by_a_thread_that_lived_before_it():
    served, seen, names = threading.Event(), [], []

    def handle(_connection: socket.socket, _peer: Tuple[Any, ...], _track: Any, _token: Any) -> None:
        seen.append(threading.current_thread())
        names.append(threading.current_thread().name)      # read while the job runs: the worker has its idle name again after
        served.set()

    listener = _listener()
    service = services._TcpService("unit", listener, handle, lambda name, failure: seen.append(failure))
    service.start()
    try:
        before = set(threading.enumerate())
        with socket.create_connection(listener.getsockname(), timeout=DEAD_MAN) as client:
            client.sendall(b"x")
            assert served.wait(DEAD_MAN), "the connection was not served in %.0f s" % DEAD_MAN
        thread = seen[0]
        assert thread in before, _said_where(thread, before, "a connection of a service")
        assert names == ["dsrv-unit-connection"], "the thread that runs a connection must carry the name the per-connection thread had, not %s" % names
    finally:
        survivors = service.stop()
    assert survivors == [], "threads of the service outlived its stop: %s" % survivors


def test_when_every_worker_is_busy_a_connection_is_served_at_once_and_the_birth_is_noted():
    notes: List[Dict[str, Any]] = []
    failures: List[Tuple[str, BaseException]] = []

    def handle(connection: socket.socket, _peer: Tuple[Any, ...], _track: Any, _token: Any) -> None:
        connection.recv(1)      # the byte is read: a connection closed with a byte unread is reset on Windows and the answer is lost with it
        connection.sendall(b"served")

    pool = lab.Workers("unit", notes.append, size=1)
    pool.start()
    listener = _listener()
    service = services._TcpService("unit", listener, handle, lambda name, failure: failures.append((name, failure)), None, pool)
    service.start()
    address = listener.getsockname()

    def answer() -> bytes:
        with socket.create_connection(address, timeout=DEAD_MAN) as client:
            client.sendall(b"x")
            data = client.recv(16)
        return data

    try:
        assert pool.workers == 1
        busy = socket.create_connection(address, timeout=DEAD_MAN)      # sends nothing: its job waits for the first byte and holds the only worker
        try:
            assert answer() == b"served", "a connection that came while the only worker was busy was not served"
            born = [n for n in notes if n.get("event") == "born"]
            assert len(born) == 1, "exactly one worker should have been born, for the second connection: %s" % notes
            assert {k: v for k, v in born[0].items() if k != "wall_ns"} == {"service": "workers", "event": "born", "pool": "unit", "job": "dsrv-unit-connection", "workers": 2}, born[0]
            assert isinstance(born[0]["wall_ns"], int) and born[0]["wall_ns"] > 0
            assert pool.workers == 2
            jobs = list(service._threads)
        finally:
            busy.close()
        for job in jobs:
            job.join(DEAD_MAN)
        assert not [job.name for job in jobs if job.is_alive()], "the jobs of the two connections did not end in %.0f s" % DEAD_MAN
        assert answer() == b"served"
        assert len(notes) == 1 and pool.workers == 2, "a connection that came when workers were idle must not create one: %s, %d workers" % (notes, pool.workers)
    finally:
        survivors = service.stop() + pool.stop(DEAD_MAN)
    assert survivors == [] and failures == [], "survivors %s, failures %s" % (survivors, failures)


def test_the_birth_of_a_worker_is_noted_before_the_worker_takes_its_job(monkeypatch):
    """A connection that was served has its birth in the log: the note is written BEFORE the new worker is woken with the job. When the note came after, a client that was answered at once read the notes
    of the pool before the thread that makes the connection (the one that creates the worker) had written the birth: ``notes == []`` on a loaded runner (the unit legs of PR 721 on four workers).
    The order is read from the pool itself: the event a worker waits on says ``woken`` when it is set, the note says ``noted``, the job says ``job``."""
    order: List[str] = []

    class Logged(threading.Event):
        def set(self) -> None:
            order.append("woken")
            super().set()

    original = lab._Worker.__init__

    def logged_init(self: Any, pool: Any, index: int) -> None:
        original(self, pool, index)
        self.wake = Logged()      # before the thread starts: the thread reads ``worker.wake`` only when it runs

    monkeypatch.setattr(lab._Worker, "__init__", logged_init)
    pool = lab.Workers("unit", lambda _note: order.append("noted"), size=0)
    pool.start()
    try:
        job = pool.run(lambda: order.append("job"), "dsrv-unit-connection")
        job.join(DEAD_MAN)
        assert not job.is_alive(), "the job of the worker that was born for it did not end in %.0f s" % DEAD_MAN
        assert order == ["noted", "woken", "job"], "the birth must be noted, then the worker woken, then the job run: %s" % order
    finally:
        survivors = pool.stop(DEAD_MAN)
    assert survivors == [], "workers of the pool outlived its stop: %s" % survivors



# ---------------------------------------------------------------------------------------------------------------------------------------------- the DNS, a proxy, the echo server

class _RecordingZone(dns.ZoneServer):
    """The zone server that records the thread each answer is sent on (a TCP answer: the thread of its connection; a held UDP answer: the thread that delivers it)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.senders: List[threading.Thread] = []
        self.sent = threading.Event()

    def _send(self, exchange: Any, response: bytes, send: Any) -> None:
        self.senders.append(threading.current_thread())
        try:
            super()._send(exchange, response, send)
        finally:
            self.sent.set()


def _read_exactly(connection: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = connection.recv(size - len(data))
        assert chunk, "the DNS closed the connection after %d of %d bytes" % (len(data), size)
        data += chunk
    return data


def test_a_tcp_query_of_the_lab_dns_is_served_by_a_thread_that_lived_before_it():
    server = _RecordingZone([LOOP4], 0, dns.build_zone(), None, "unit")
    server.start()
    try:
        before = set(threading.enumerate())
        query = encode_query(lab.NAMES["dual"], QTYPE_A)
        with socket.create_connection((LOOP4, server.ports[(LOOP4, "tcp")]), timeout=DEAD_MAN) as stream:
            stream.sendall(struct.pack(">H", len(query)) + query)
            _read_exactly(stream, struct.unpack(">H", _read_exactly(stream, 2))[0])
        assert server.senders, "no answer was sent over TCP"
        assert server.senders[0] in before, _said_where(server.senders[0], before, "a TCP connection of the DNS")
    finally:
        server.stop()


def test_a_held_udp_answer_of_the_lab_dns_is_delivered_by_a_thread_that_lived_before_it(tmp_path):
    name = lab.NAMES["dual"]
    write_profile(tmp_path / "latency.json", "A", [name], 0.05)
    server = _RecordingZone([LOOP4], 0, dns.build_zone(), None, "unit", Profile(tmp_path / "latency.json"))
    server.start()
    try:
        before = set(threading.enumerate())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(DEAD_MAN)
            client.sendto(encode_query(name, QTYPE_A), (LOOP4, server.ports[(LOOP4, "udp")]))
            client.recvfrom(4096)
        assert server.sent.wait(DEAD_MAN) and server.senders, "the held answer was not sent"
        assert server.senders[0] in before, _said_where(server.senders[0], before, "a held UDP answer of the DNS")
    finally:
        server.stop()


class _RecordingProxy(px.Proxy):
    """The proxy that records the thread that runs ``_serve`` for a connection."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.served_on: List[threading.Thread] = []
        self.served = threading.Event()

    def _serve(self, conn: socket.socket) -> None:
        self.served_on.append(threading.current_thread())
        self.served.set()
        super()._serve(conn)


def test_a_connection_of_a_lab_proxy_is_served_by_a_thread_that_lived_before_it():
    proxy = _RecordingProxy(px.ProxyConfig(name="unit", kind=px.HTTP, host=LOOP4, port=0), lambda name: [])
    proxy.start()
    try:
        before = set(threading.enumerate())
        with socket.create_connection((LOOP4, proxy.port), timeout=DEAD_MAN):
            assert proxy.served.wait(DEAD_MAN), "the proxy did not serve the connection in %.0f s" % DEAD_MAN
        assert proxy.served_on[0] in before, _said_where(proxy.served_on[0], before, "a connection of a proxy")
    finally:
        survivors = proxy.stop()
    assert survivors == [], "threads of the proxy outlived its stop: %s" % survivors


def test_a_request_of_the_lab_echo_server_is_served_by_a_thread_that_lived_before_it():
    seen: List[threading.Thread] = []
    server = echo.EchoServer(0, lambda record: seen.append(threading.current_thread()))      # type: ignore[arg-type]
    loop = threading.Thread(target=server.serve_forever, daemon=True)
    loop.start()
    try:
        before = set(threading.enumerate())
        connection = http.client.HTTPConnection(LOOP4, server.server_address[1], timeout=DEAD_MAN)
        try:
            connection.request("GET", echo.FAMILY_PATH)
            assert connection.getresponse().read(), "the echo server answered nothing"
        finally:
            connection.close()
        assert seen, "the echo server recorded no request"
        assert seen[0] in before, _said_where(seen[0], before, "a request of the echo server")
    finally:
        server.shutdown()
        server.server_close()
        loop.join(DEAD_MAN)


# ---------------------------------------------------------------------------------------------------------------------------------------------- where a thread may be born

#: The servers of the lab and the probe: the code that runs in a server process or starts one.
SCANNED = ("tests/_dualstack_services.py", "tests/_dualstack_proxies.py", "tests/_dualstack_dns.py", "tests/_dualstack_echo.py", "tests/_dualstack_trap.py", "tests/_dualstack_lab.py",
           "scripts/dualstack_probe.py")
#: A thread is born in a server of the lab only here: ``(file name, function or class)`` -> why it is not a thread born for a connection, a request or a held answer.
ALLOWED: Dict[Tuple[str, str], str] = {
    ("_dualstack_services.py", "_TcpService.__init__"): "the accept thread of a service, started with the server",
    ("_dualstack_services.py", "SiteServer.start"): "the QUIC thread of a site, started with the server",
    ("_dualstack_services.py", "StunServer.__init__"): "the STUN threads, one for each socket, started with the server",
    ("_dualstack_proxies.py", "Proxy._spawn"): "the accept loop of a proxy, started with the server (the connections go to the pool)",
    ("_dualstack_proxies.py", "serve"): "the reader of the standard input of the process (the reset and mark commands of the harness, one line each), started once with the server and read until the input ends: no connection is given to it",
    ("_dualstack_dns.py", "ZoneServer.start"): "the log writer of the DNS, started with the server",
    ("_dualstack_dns.py", "ZoneServer._spawn"): "the UDP and TCP loops of the DNS, started with the server",
    ("_dualstack_echo.py", "main"): "the thread of serve_forever of the echo server, started with the server",
    ("_dualstack_lab.py", "LineReader.__init__"): "the reader of the output of a server process, started with the process (the harness side, not a server)",
    ("_dualstack_lab.py", "_Worker.__init__"): "the pool's own worker",
}
#: The callers of a ``_spawn`` (the function the allowed births above are in): the only targets it may be given, so that a connection is never given to it.
SPAWNED = {"_dualstack_proxies.py": {"self._accept_loop"}, "_dualstack_dns.py": {"self._udp_loop", "self._tcp_loop"}}
THREADING_CLASSES = {"ThreadingMixIn", "ThreadingHTTPServer", "ThreadingTCPServer", "ThreadingUDPServer"}
REMEDY = "hand the connection, request or answer to the lab Workers (_dualstack_lab.Workers.run) instead of creating a thread; if this thread is born with the server and not for a connection, add it to ALLOWED with its reason"


class _Births(ast.NodeVisitor):
    def __init__(self, name: str) -> None:
        self.name, self.found, self.spawns = name, [], []      # type: str, List[Tuple[int, str, str]], List[Tuple[int, str]]
        self._scope: List[str] = []

    def _qualified(self) -> str:
        return ".".join(self._scope)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        if any(ast.unparse(base).split(".")[-1] in THREADING_CLASSES for base in node.bases):
            self.found.append((node.lineno, ".".join(self._scope + [node.name]), "a class that serves each request on a thread of its own (%s)" % ", ".join(ast.unparse(b) for b in node.bases)))
        self._scope.append(node.name)
        self.generic_visit(node)
        self._scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._scope.append(node.name)
        self.generic_visit(node)
        self._scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef      # type: ignore[assignment]

    def visit_Call(self, node: ast.Call) -> None:
        called = ast.unparse(node.func)
        last = called.split(".")[-1]
        if last in ("Thread", "start_new_thread") or last.endswith("Executor"):
            self.found.append((node.lineno, self._qualified(), "a call of %s" % called))
        if last == "_spawn" and node.args:
            self.spawns.append((node.lineno, ast.unparse(node.args[0])))
        self.generic_visit(node)


def test_every_thread_born_in_a_server_of_the_lab_is_one_of_its_startup_threads():
    problems: List[str] = []
    for relative in SCANNED:
        path = ROOT / relative
        births = _Births(path.name)
        births.visit(ast.parse(path.read_text(encoding="utf-8"), filename=relative))
        for line, where, what in births.found:
            if (path.name, where) not in ALLOWED:
                problems.append("%s:%d in %s: %s. To fix: %s" % (relative, line, where or "the module", what, REMEDY))
        for line, target in births.spawns:
            if target not in SPAWNED.get(path.name, set()):
                problems.append("%s:%d: _spawn(%s) creates a thread for something that is not a loop of the server. To fix: %s" % (relative, line, target, REMEDY))
    assert not problems, "a thread is born where the lab must use a worker that was already there:\n" + "\n".join(problems)
