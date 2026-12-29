"""The echo of the lab: the service the question "where do I leave from" reaches THROUGH a proxy double, and the table that says what it answers.

The product asks its exit with HTTPS requests to echo services (``invisible_core._geo``: ``_NAME_ECHOES`` by name, ``_LITERAL_ECHOES`` by address, and the twin of
each on port 80). Behind a proxy the request is a tunnel: ``CONNECT <echo host>:443`` (a name or an address, the form of the road), then TLS, then the GET. No
double can answer that as the service, and none may send it to the internet. So the lab holds ONE echo, on loopback, and the doubles that declared an exit
(``_socks_servers.declare_exit``) carry the question to it, after their own rules, from a source address of their own:

* THE ECHO (:class:`LabEcho`): one per process. An HTTPS listener whose certificate (a leaf of ``_lab_pki.LabCa``, valid for every name and every address the
  installed core asks, read from ``_lab_egress.echo_tables()``) is trusted through ``REQUESTS_CA_BUNDLE`` (:attr:`LabEcho.bundle`: the CA of the lab joined
  to the bundle of ``certifi``, because the core hands the same variable to the TLS to an HTTPS proxy), and a plain HTTP listener for the twin of the probe (port 80).
  It answers by the ``Host`` the request names, in the shape of ``_lab_egress.answer`` (the address as text for a name, ``ip=`` lines for ``/cdn-cgi/trace``),
  and records every request (:attr:`LabEcho.requests`: the source, the host, the path, whether it was TLS).
* THE TABLE OF THE NAT (:func:`declare`): the SOURCE address of a connection (``127.0.0.N``) -> the exit, ``(v4, v6)``, of the double that owns that address. The
  address the echo answers is a property declared by the double, read from the source of the connection: the double bound ``127.0.0.N`` before it connected, as a
  gateway whose exit is behind a NAT has the address of the NAT for source. The family of the answer is the family of the question: an echo whose name or
  address is IPv6 answers the IPv6 exit, and a double with no IPv6 exit has no route to it (:class:`NoRoute`).
* THE SOURCES (:func:`allocate`): ``127.0.0.N`` for N from 2 to 254, one for each double that declares an exit, from an allocator of the lab, given back when the
  double forgets its exit. Any address of 127.0.0.0/8 is loopback on Linux and on Windows, so binding one before the connect needs nothing of the host.

What the doubles do with it (``_socks_servers.Gateway``, ``Socks5TcpOnly``, ``_http_proxy.HttpProxy``): the CONNECT to a destination of the echo is judged by the rules
the double applies to any destination (the lab's guard and the narrowing of a subclass, judged on where it would really go: the echo), and when it is accepted it
is carried to the echo from the source of the double (:func:`route`, :func:`connect`). A double that declared no exit has no row: :func:`route` says nothing and
its refusal of the question stays what it was. The module imports nothing of the core, of ``cryptography`` or of ``requests`` when it is loaded.
"""
from __future__ import annotations

import http.server
import socket
import ssl
import tempfile
import threading
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

#: The sources of the doubles: ``127.0.0.N`` for N in this range.
SOURCE_RANGE = range(2, 255)
#: The ports the question goes to on the echo hosts, and what the lab answers each with: HTTPS on 443, plain HTTP on 80 (the twin of the probe).
TLS_PORT, PLAIN_PORT = 443, 80


class NoRoute(Exception):
    """The destination is an echo of a family the exit of the double does not have (an IPv6 echo behind an exit with IPv4 only): the double answers 'host unreachable'."""


class EchoRequest(NamedTuple):
    """What the echo read: its number in the order of the requests of the process, the source address of the connection, the ``Host`` it named (lower case, no
    brackets), the path, whether it came over TLS, and what it answered."""

    seq: int
    source: str
    host: str
    path: str
    tls: bool
    answered: Optional[str]


# ----------------------------------------------------------------------------------------------------------------
#  The sources and the table of the NAT: plain state, shared by the doubles and the echo; no server is started to declare an exit.
# ----------------------------------------------------------------------------------------------------------------
_LOCK = threading.Lock()
#: ``127.0.0.N`` -> ``(v4, v6)``: the exit of the double that owns the source.
_NAT: Dict[str, Tuple[str, Optional[str]]] = {}
_TAKEN: List[str] = []
#: ``127.0.0.N`` -> the number of the last request the echo had read when the source was declared: a source goes back to the allocator when its double is closed, and
#: the next double that takes it has none of the requests of the one before.
_SINCE: Dict[str, int] = {}
_SEQUENCE = [0]


def allocate() -> str:
    """The lowest free ``127.0.0.N`` (N from 2 to 254), now taken by the caller until :func:`release`."""
    with _LOCK:
        for n in SOURCE_RANGE:
            source = "127.0.0.%d" % n
            if source not in _TAKEN:
                _TAKEN.append(source)
                return source
    raise RuntimeError("the lab has no free source address for a double (127.0.0.2 to 127.0.0.254 are all taken): a test did not close its proxy")


def release(source: str) -> None:
    """Give ``source`` back and drop its row."""
    with _LOCK:
        _NAT.pop(source, None)
        _SINCE.pop(source, None)
        if source in _TAKEN:
            _TAKEN.remove(source)


def declare(source: str, v4: str, v6: Optional[str] = None) -> None:
    """The exit of the double that owns ``source``: what the echo answers a connection that came from it."""
    with _LOCK:
        _NAT[source] = (v4, v6)
        _SINCE[source] = _SEQUENCE[0]


def exit_of(source: str) -> Optional[Tuple[str, Optional[str]]]:
    """``(v4, v6)`` the double that owns ``source`` declared, or None."""
    with _LOCK:
        return _NAT.get(source)


# ----------------------------------------------------------------------------------------------------------------
#  The destinations of the echo: read from the installed core when asked, never kept (a test may put its own echoes in their place).
# ----------------------------------------------------------------------------------------------------------------
def _is_loopback(host: str) -> bool:
    return host == "localhost" or host == "::1" or host.startswith("127.")


def _urls_by_host() -> Dict[str, str]:
    """``{host: one echo URL of that host}`` for every echo the installed core asks, by name and by address (without brackets, lower case)."""
    from urllib.parse import urlsplit

    from _lab_egress import echo_tables

    found: Dict[str, str] = {}
    for table in echo_tables():
        for urls in table.values():
            for url in urls:
                host = (urlsplit(url).hostname or "").lower()
                if host and not _is_loopback(host):
                    found.setdefault(host, url)
    return found


def _normal(host: str) -> str:
    return host.strip().strip("[]").split("%", 1)[0].rstrip(".").lower()


def _host_of(authority: str) -> str:
    """The host of a ``Host`` header (``name``, ``name:port``, ``198.51.100.3``, ``[v6]``, ``[v6]:port``): lower case, no brackets, no port."""
    if authority.startswith("["):
        return _normal(authority[1:].partition("]")[0])
    return _normal(authority.partition(":")[0] if authority.count(":") == 1 else authority)


def is_destination(host: str, port: int) -> bool:
    """Whether ``host``:``port`` is where the question of the exit goes: an echo of the core (a name or an address) on port 443, or its twin on port 80."""
    return port in (TLS_PORT, PLAIN_PORT) and _normal(host) in _urls_by_host()


def route(source: str, host: str, port: int) -> Optional[Tuple[str, int]]:
    """Where a CONNECT to ``host``:``port`` goes when ``source`` is the address of a double that declared its exit: the echo, ``("127.0.0.1", port)``, or None when it
    is not a destination of the echo or the double declared no exit (the double's refusal stays what it was). Raises :class:`NoRoute` when the echo is of a family
    the exit does not have. Starts the echo the first time."""
    if not is_destination(host, port):
        return None
    row = exit_of(source)
    if row is None:
        return None
    url = _urls_by_host()[_normal(host)]
    question = _question(url)
    if question == "v6" and row[1] is None:
        raise NoRoute("%s is an echo of IPv6 and the exit of this double has no IPv6" % host)
    echo = current()
    return "127.0.0.1", echo.tls_port if port == TLS_PORT else echo.plain_port


def connect(source: str, target: Tuple[str, int], timeout: float = 30) -> socket.socket:
    """A TCP connection to ``target`` (what :func:`route` gave) from ``source``: bound before it connects, so the echo reads who is asking."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.bind((source, 0))
        sock.connect(target)
    except OSError:
        sock.close()
        raise
    return sock


def _question(url: str) -> Optional[str]:
    from _lab_egress import question_of

    return question_of(url)[0]


# ----------------------------------------------------------------------------------------------------------------
#  The echo
# ----------------------------------------------------------------------------------------------------------------
def _handler(echo: "LabEcho", tls: Optional[ssl.SSLContext]):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        disable_nagle_algorithm = True      # headers and body are two sends: no wait for the client's ACK
        timeout = 10

        def setup(self) -> None:
            if tls is not None:
                self.request = tls.wrap_socket(self.request, server_side=True)
            super().setup()

        def do_GET(self) -> None:  # noqa: N802
            host = _host_of(self.headers.get("Host") or "")
            source = self.client_address[0]
            body, status = echo.answer(source, host)
            echo._record(source, host, self.path, tls is not None, body)
            payload = (body or "").encode("ascii")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(payload)
            self.close_connection = True

        def log_message(self, *args: object, **kwargs: object) -> None:
            pass

    return Handler


class LabEcho:
    """The echo: an HTTPS listener (:attr:`tls_port`) and a plain one (:attr:`plain_port`) on 127.0.0.1, and the file a client trusts (:attr:`bundle`)."""

    def __init__(self, directory: Path) -> None:
        from _lab_pki import LabCa
        from _servers import LocalServer

        by_host = _urls_by_host()
        names = sorted(host for host in by_host if not _is_address(host))
        addresses = sorted(host for host in by_host if _is_address(host))
        self.ca = LabCa(Path(directory), "lab echo CA")
        certificate, key = self.ca.leaf("echo", names, addresses, None)
        #: Every request the echo read, in order.
        self.requests: List[EchoRequest] = []
        self._requests_lock = threading.Lock()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(str(certificate), str(key))

        class Server(LocalServer):
            def handle_error(self, request, client_address) -> None:
                pass

        self._servers = [Server(("127.0.0.1", 0), _handler(self, context)), Server(("127.0.0.1", 0), _handler(self, None))]
        self.tls_port = self._servers[0].server_address[1]
        self.plain_port = self._servers[1].server_address[1]
        for server in self._servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        #: What a client trusts to reach the echo and anything else: the CA of the lab joined to the bundle of ``certifi`` (the core hands this file to ``requests``
        #: for the echo and reads it for the TLS to an HTTPS proxy, so it must hold both).
        import certifi

        self.bundle = Path(directory) / "lab-echo-bundle.pem"
        self.bundle.write_bytes(Path(certifi.where()).read_bytes() + b"\n" + self.ca.ca_pem.read_bytes())

    def _record(self, source: str, host: str, path: str, tls: bool, answered: Optional[str]) -> None:
        with self._requests_lock:
            _SEQUENCE[0] += 1
            self.requests.append(EchoRequest(_SEQUENCE[0], source, host, path, tls, answered))

    def requests_from(self, source: str) -> List[EchoRequest]:
        """The requests that arrived from ``source`` since the double that owns it declared its exit (a copy), in order."""
        with self._requests_lock:
            since = _SINCE.get(source, 0)
            return [r for r in self.requests if r.source == source and r.seq > since]

    def answer(self, source: str, host: str) -> Tuple[Optional[str], int]:
        """``(text, status)`` for a request that came from ``source`` naming ``host``: the exit the double that owns ``source`` declared, in the family of the echo, in the
        shape of ``_lab_egress.answer``; 404 for a host that is no echo of the core, 502 when the family of the echo is not one of the exit, 421 for a source no double owns."""
        url = _urls_by_host().get(host)
        if url is None:
            return None, 404
        row = exit_of(source)
        if row is None:
            return None, 421
        from _lab_egress import answer

        try:
            return answer(url, row).text, 200
        except ConnectionError:
            return None, 502

    def close(self) -> None:
        for server in self._servers:
            server.shutdown()
            server.server_close()


def _is_address(host: str) -> bool:
    import ipaddress

    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


_ECHO: Optional[LabEcho] = None
_DIRECTORY: Optional["tempfile.TemporaryDirectory[str]"] = None


def current() -> LabEcho:
    """The echo of this process, started on the first call. Its files are in a temporary folder that goes with the process."""
    global _ECHO, _DIRECTORY
    with _LOCK:
        if _ECHO is None:
            _DIRECTORY = tempfile.TemporaryDirectory(prefix="lab-echo-")
            _ECHO = LabEcho(Path(_DIRECTORY.name))
        return _ECHO


def trust_the_echo(patch: object) -> Path:
    """Point ``REQUESTS_CA_BUNDLE`` at the bundle of the echo for the duration of ``patch`` (a ``pytest.MonkeyPatch``): what the core reads for the TLS to the echo and to an
    HTTPS proxy. Returns the file."""
    bundle = current().bundle
    patch.setenv("REQUESTS_CA_BUNDLE", str(bundle))  # type: ignore[attr-defined]
    return bundle


__all__ = ["EchoRequest", "LabEcho", "NoRoute", "allocate", "connect", "current", "declare", "exit_of", "is_destination", "release", "route", "trust_the_echo"]
