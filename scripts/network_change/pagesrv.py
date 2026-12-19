"""The page server of the network-change measure: one server that the browser reaches (directly in cases B and C, behind the relay in case A) and that writes down what it sees of every connection.

    server = PageServer(events, address, certificate, key, pages, names, rtc=None, quic_certificate=None, quic_key=None)
    server.start()                       # TLS on ``server.tcp_port`` (HTTP/1.1 only, keep-alive), QUIC on ``server.h3_port``, STUN on ``server.stun_port``
    server.config = {...}                # the object the page reads as ``CFG`` (``__CONFIG__`` in a page)
    server.stop()

WHAT IT SERVES (one TLS certificate for every name of the measure for the TCP server, signed by the lab authority of the case, ALPN ``http/1.1``; the QUIC endpoint has a leaf of its own for the HTTP/3 name only when the case gives one):
  * ``/page.html``, ``/page_c.html``, ``/frame.html``, ``/worker.js``: the files of ``pages`` (``no-store``; ``__CONFIG__`` replaced by ``server.config`` as JSON).
  * ``/ping``: a JSON body with the connection number, the request's number on it, the peer address the connection came from and the host asked; ``?close=1`` ends the connection after the answer. The answer for the HTTP/3 names
    carries ``Alt-Svc`` (``alt_port`` for ``names["h3"]``, ``server.closed_port`` for ``names["h3b"]``: a UDP port that nothing listens on, so that the browser's attempt fails at once).
  * ``/stream``: a chunked answer, one line every ``STREAM_PERIOD_S``, until the server stops or a write fails (a stream is never ended by a timer of the server).
  * ``/ws``: a WebSocket. Every frame in and out is an event (``srv_ws_frame``: ping, pong, text, close); a text frame is echoed, a ping is answered with a pong, a close with a close.
  * ``/rtc/offer`` (POST): the signalling of the WebRTC peer, handed to ``rtc(tag, offer_sdp)``; the answer ends the connection.
  * ``/log`` (POST): a JSON object the page sends, written as a ``page_log`` event with the time the server read it.
  * HTTP/3 (``/ping`` only): per QUIC connection the peer address of each path (``h3_path``), the handshake and each request.
  * STUN (UDP): a Binding answer that names the REAL source of the request (no declared exit), and an event with it.

EVERY EVENT is in ``events`` with its time. The TLS handshake of a connection says whether the session was resumed (``srv_accept.resumed``) and the name the client asked for.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import itertools
import json
import socket
import ssl
import struct
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple
from urllib.parse import parse_qs

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))

from events import Events, now_ms  # noqa: E402

#: The cadence of the lines of ``/stream``, and the guards that only end a hang: the TLS handshake of a connection that says nothing, and a connection that is silent for this long.
STREAM_PERIOD_S = 0.5
HANDSHAKE_GUARD_S = 60.0
CONNECTION_GUARD_S = 900.0
JOIN_GUARD_S = 10.0
WEBSOCKET_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OPCODES = {0: "continuation", 1: "text", 2: "binary", 8: "close", 9: "ping", 10: "pong"}
REASONS = {101: "Switching Protocols", 200: "OK", 204: "No Content", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed", 500: "Internal Server Error", 503: "Service Unavailable"}
CORS = [("access-control-allow-origin", "*"), ("timing-allow-origin", "*"), ("access-control-allow-headers", "*")]
PAGE_FILES = ("/page.html", "/page_c.html", "/frame.html", "/worker.js")


def free_udp_port(address: str) -> int:
    """A UDP port number nothing holds now (bound to port 0 and closed again): the port an Alt-Svc names so that the attempt of the browser meets a closed port."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((address, 0))
        return sock.getsockname()[1]
    finally:
        sock.close()


def _udp(address: str, port: int) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if hasattr(socket, "SIO_UDP_CONNRESET"):
        sock.ioctl(socket.SIO_UDP_CONNRESET, False)
    sock.bind((address, port))
    return sock


def _recv_exact(tls: ssl.SSLSocket, count: int) -> bytes:
    data = b""
    while len(data) < count:
        chunk = tls.recv(count - len(data))
        if not chunk:
            raise EOFError("the peer closed the connection")
        data += chunk
    return data


class PageServer:
    def __init__(self, events: Events, address: str, certificate: Path, key: Path, pages: Path, names: Dict[str, str], rtc: Optional[Callable[[str, str], str]] = None, alt_port: Optional[int] = None,
                 quic_certificate: Optional[Path] = None, quic_key: Optional[Path] = None) -> None:
        self.events, self.address, self.pages, self.names, self.rtc = events, address, Path(pages), dict(names), rtc
        #: The UDP port the HTTP/3 name's ``Alt-Svc`` names: the port of the QUIC endpoint, or the one the relay listens at when the server is behind it (set by the case before the page loads).
        self.alt_port = alt_port
        self.config: Dict[str, Any] = {}
        self.tcp_port = 0
        self.h3_port = 0
        self.stun_port = 0
        self.closed_port = free_udp_port(address)
        self.h3_error: Optional[str] = None
        #: The QUIC endpoint has its own leaf when the case gives one (for the HTTP/3 name only: no other name can join that connection); else it uses the shared leaf, as the TCP server always does.
        self._certificate, self._key = (quic_certificate or certificate), (quic_key or key)
        self._context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self._context.load_cert_chain(str(certificate), str(key))
        self._context.set_alpn_protocols(["http/1.1"])
        self._context.sni_callback = self._server_name_seen
        self._stopping = threading.Event()
        self._lock = threading.Lock()
        self._live: Set[Any] = set()
        self._threads: List[threading.Thread] = []
        self._ids = itertools.count(1)
        self._ws_ids = itertools.count(1)
        self._listener: Optional[socket.socket] = None
        self._udp_sockets: List[socket.socket] = []
        self._h3_loop: Optional[asyncio.AbstractEventLoop] = None
        self._h3_thread: Optional[threading.Thread] = None

    # ----------------------------------------------------------------------------------------------------------------------------------- start and stop
    @staticmethod
    def _server_name_seen(tls: Any, server_name: Optional[str], _context: Any) -> None:
        tls.lab_server_name = server_name or ""

    def _spawn(self, name: str, target: Callable[..., None], *args: Any) -> None:
        thread = threading.Thread(target=target, args=args, name="pagesrv-%s" % name, daemon=True)
        with self._lock:
            self._threads.append(thread)
        thread.start()

    def start(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind((self.address, 0))
        listener.listen(64)
        self._listener = listener
        self.tcp_port = listener.getsockname()[1]
        stun = _udp(self.address, 0)
        self._udp_sockets.append(stun)
        self.stun_port = stun.getsockname()[1]
        self._spawn("accept", self._accept_loop, listener)
        self._spawn("stun", self._stun_loop, stun)
        self._start_h3()
        self.events.add("srv_started", address=self.address, tcp_port=self.tcp_port, h3_port=self.h3_port, stun_port=self.stun_port, closed_port=self.closed_port, h3_error=self.h3_error)

    def stop(self) -> None:
        self._stopping.set()
        if self._listener is not None:
            try:
                self._listener.close()
            except OSError:
                pass
        with self._lock:
            live, threads = list(self._live), list(self._threads)
        for item in live:
            for action in (lambda s=item: s.shutdown(socket.SHUT_RDWR), item.close):
                try:
                    action()
                except (OSError, ValueError):
                    pass
        if self._h3_loop is not None and not self._h3_loop.is_closed():
            try:
                self._h3_loop.call_soon_threadsafe(self._h3_loop.stop)
            except RuntimeError:      # the loop closed between the look and the call: it is stopped
                pass
        if self._h3_thread is not None:
            self._h3_thread.join(30)      # the QUIC endpoint closes its own socket on this thread, before the others are closed here
        for sock in self._udp_sockets:
            try:
                sock.close()
            except OSError:
                pass
        for thread in threads:
            thread.join(JOIN_GUARD_S)

    # ----------------------------------------------------------------------------------------------------------------------------------- TCP and TLS
    def _accept_loop(self, listener: socket.socket) -> None:
        while not self._stopping.is_set():
            try:
                raw, peer = listener.accept()
            except OSError:
                return
            self._spawn("conn", self._serve, raw, "%s:%d" % peer)

    def _serve(self, raw: socket.socket, peer: str) -> None:
        conn = next(self._ids)
        try:
            raw.settimeout(HANDSHAKE_GUARD_S)
            tls = self._context.wrap_socket(raw, server_side=True)
            tls.settimeout(CONNECTION_GUARD_S)
        except (ssl.SSLError, OSError) as failure:
            self.events.add("srv_handshake_failed", conn=conn, peer=peer, error="%s: %s" % (type(failure).__name__, str(failure)[:160]))
            raw.close()
            return
        host = getattr(tls, "lab_server_name", "")
        with self._lock:
            self._live.add(tls)
        self.events.add("srv_accept", conn=conn, peer=peer, host=host, resumed=bool(tls.session_reused), alpn=tls.selected_alpn_protocol(), tls_version=tls.version())
        how = "eof"
        try:
            how = self._requests(tls, conn, peer, host)
        except EOFError:
            how = "eof"
        except socket.timeout:
            how = "guard_timeout"
        except ConnectionResetError:
            how = "reset"
        except (ssl.SSLError, OSError) as failure:
            how = "error:%s" % type(failure).__name__
        if self._stopping.is_set():
            how = "server_stopped(%s)" % how
        self.events.add("srv_conn_end", conn=conn, peer=peer, how=how)
        with self._lock:
            self._live.discard(tls)
        try:
            tls.close()
        except OSError:
            pass

    def _read_head(self, tls: ssl.SSLSocket, buffer: bytes) -> Tuple[Optional[bytes], bytes]:
        while b"\r\n\r\n" not in buffer:
            chunk = tls.recv(4096)
            if not chunk:
                return None, buffer
            buffer += chunk
            if len(buffer) > 65536:
                return None, b""
        head, _, rest = buffer.partition(b"\r\n\r\n")
        return head, rest

    def _requests(self, tls: ssl.SSLSocket, conn: int, peer: str, host_sni: str) -> str:
        buffer = b""
        number = 0
        while not self._stopping.is_set():
            head, buffer = self._read_head(tls, buffer)
            if head is None:
                return "eof"
            number += 1
            lines = head.decode("latin-1").split("\r\n")
            parts = lines[0].split(" ")
            method, target = parts[0], parts[1] if len(parts) > 1 else "/"
            headers = {key.strip().lower(): value.strip() for key, _, value in (line.partition(":") for line in lines[1:])}
            length = int(headers.get("content-length", "0") or 0)
            while len(buffer) < length:
                chunk = tls.recv(length - len(buffer))
                if not chunk:
                    return "eof"
                buffer += chunk
            body, buffer = buffer[:length], buffer[length:]
            path, _, query = target.partition("?")
            params = parse_qs(query)
            host = headers.get("host", "")
            self.events.add("srv_request", conn=conn, n=number, method=method, path=path, query=query, host=host, sni=host_sni, id=(params.get("id") or [""])[0], peer=peer)
            if path == "/ws" and headers.get("upgrade", "").lower() == "websocket":
                return self._websocket(tls, conn, headers, params, peer)
            if path == "/stream":
                self._stream(tls, conn, (params.get("id") or [""])[0])
                return "stream_ended"
            # Every answer for the names that carry an Alt-Svc ends its connection: the browser's next request to the name opens a new one and meets the mapping it validated (a keep-alive connection that left before the header would be reused for ever).
            tls.lab_force_close = host.split(":")[0] in (self.names.get("h3"), self.names.get("h3b"))
            if self._answer(tls, conn, number, method, path, params, host, body, peer) or tls.lab_force_close:
                return "server_close"
        return "server_stopped"

    def _send(self, tls: ssl.SSLSocket, status: int, headers: List[Tuple[str, str]], body: bytes = b"", close: bool = False) -> None:
        close = close or bool(getattr(tls, "lab_force_close", False))
        lines = ["HTTP/1.1 %d %s" % (status, REASONS.get(status, "OK"))] + ["%s: %s" % item for item in headers] + ["Content-Length: %d" % len(body)] + (["Connection: close"] if close else [])
        tls.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body)

    def _alt_svc(self, host: str) -> List[Tuple[str, str]]:
        name = host.split(":")[0]
        if name == self.names.get("h3") and self.alt_port:
            return [("alt-svc", 'h3=":%d"' % self.alt_port)]
        if name == self.names.get("h3b"):
            return [("alt-svc", 'h3=":%d"' % self.closed_port)]
        return []

    def _page_text(self, path: str) -> Optional[bytes]:
        file = self.pages / path.lstrip("/")
        if not file.is_file():
            return None
        return file.read_text(encoding="utf-8").replace("__CONFIG__", json.dumps(self.config)).encode("utf-8")

    def _answer(self, tls: ssl.SSLSocket, conn: int, number: int, method: str, path: str, params: Dict[str, List[str]], host: str, body: bytes, peer: str) -> bool:
        """The answer to one request; True when the connection is to be closed after it."""
        base = CORS + [("cache-control", "no-store")]
        if method == "OPTIONS":
            self._send(tls, 204, base + [("access-control-allow-methods", "GET, POST")])
            return False
        if path in PAGE_FILES:
            text = self._page_text(path)
            if text is None:
                self._send(tls, 404, base)
                return False
            kind = "application/javascript" if path.endswith(".js") else "text/html; charset=utf-8"
            self._send(tls, 200, base + [("content-type", kind)], text)
            return False
        if path == "/ping":
            close = (params.get("close") or [""])[0] == "1"
            payload = json.dumps({"conn": conn, "n": number, "peer": peer, "host": host, "t": now_ms()}).encode("utf-8")
            self._send(tls, 200, base + [("content-type", "application/json")] + self._alt_svc(host), payload, close)
            return close
        if path == "/log" and method == "POST":
            try:
                self.events.add("page_log", **json.loads(body.decode("utf-8")))
            except (ValueError, TypeError):
                self.events.add("page_log", error="not JSON", bytes=len(body))
            self._send(tls, 204, base)
            return False
        if path == "/rtc/offer" and method == "POST":
            return self._signal(tls, base, params, body)
        self._send(tls, 404, base)
        return False

    def _signal(self, tls: ssl.SSLSocket, base: List[Tuple[str, str]], params: Dict[str, List[str]], body: bytes) -> bool:
        tag = (params.get("tag") or [""])[0]
        if self.rtc is None:
            self._send(tls, 503, base + [("content-type", "application/json")], json.dumps({"error": "no WebRTC peer in this case"}).encode("utf-8"), True)
            return True
        try:
            offer = json.loads(body.decode("utf-8"))["sdp"]
            answer = self.rtc(tag, offer)
            self.events.add("srv_signal", tag=tag, ok=True)
            self._send(tls, 200, base + [("content-type", "application/json")], json.dumps({"sdp": answer}).encode("utf-8"), True)
        except Exception as failure:      # noqa: BLE001 - the peer's failure is the page's answer and an event
            self.events.add("srv_signal", tag=tag, ok=False, error="%s: %s" % (type(failure).__name__, str(failure)[:300]))
            self._send(tls, 500, base + [("content-type", "application/json")], json.dumps({"error": str(failure)[:300]}).encode("utf-8"), True)
        return True

    def _stream(self, tls: ssl.SSLSocket, conn: int, identifier: str) -> None:
        self._send_stream_head(tls)
        self.events.add("srv_stream_start", conn=conn, id=identifier)
        chunks = 0
        how = "server_stopped"
        try:
            while not self._stopping.is_set():
                chunks += 1
                line = ("chunk %d %d\n" % (chunks, now_ms())).encode("ascii")
                tls.sendall(("%x\r\n" % len(line)).encode("ascii") + line + b"\r\n")
                if chunks <= 5 or chunks % 10 == 0:
                    self.events.add("srv_stream_chunk", conn=conn, id=identifier, seq=chunks)
                if self._stopping.wait(STREAM_PERIOD_S):
                    break
        except OSError as failure:
            how = "write_%s" % type(failure).__name__
        self.events.add("srv_stream_end", conn=conn, id=identifier, chunks=chunks, how=how)

    def _send_stream_head(self, tls: ssl.SSLSocket) -> None:
        head = ["HTTP/1.1 200 OK", "Content-Type: text/plain", "Cache-Control: no-store", "Transfer-Encoding: chunked"] + ["%s: %s" % item for item in CORS]
        tls.sendall(("\r\n".join(head) + "\r\n\r\n").encode("latin-1"))

    # ----------------------------------------------------------------------------------------------------------------------------------- WebSocket
    def _ws_frame(self, tls: ssl.SSLSocket) -> Tuple[int, bytes]:
        first, second = _recv_exact(tls, 2)
        opcode, length = first & 15, second & 127
        if length == 126:
            length = struct.unpack(">H", _recv_exact(tls, 2))[0]
        elif length == 127:
            length = struct.unpack(">Q", _recv_exact(tls, 8))[0]
        mask = _recv_exact(tls, 4) if second & 128 else b""
        payload = _recv_exact(tls, length) if length else b""
        if mask:
            payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
        return opcode, payload

    @staticmethod
    def _ws_send(tls: ssl.SSLSocket, opcode: int, payload: bytes) -> None:
        size = len(payload)
        head = bytes([0x80 | opcode]) + (bytes([size]) if size < 126 else b"\x7e" + struct.pack(">H", size) if size < 65536 else b"\x7f" + struct.pack(">Q", size))
        tls.sendall(head + payload)

    def _websocket(self, tls: ssl.SSLSocket, conn: int, headers: Dict[str, str], params: Dict[str, List[str]], peer: str) -> str:
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + WEBSOCKET_GUID).encode("ascii")).digest()).decode("ascii")
        tls.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % accept).encode("ascii"))
        socket_id, kind = next(self._ws_ids), (params.get("k") or [""])[0]
        self.events.add("srv_ws_open", ws=socket_id, conn=conn, ws_kind=kind, peer=peer)
        how = "eof"
        try:
            while not self._stopping.is_set():
                opcode, payload = self._ws_frame(tls)
                self.events.add("srv_ws_frame", ws=socket_id, ws_kind=kind, direction="in", opcode=OPCODES.get(opcode, str(opcode)), bytes=len(payload))
                if opcode == 8:
                    self._ws_send(tls, 8, payload[:2])
                    self.events.add("srv_ws_frame", ws=socket_id, ws_kind=kind, direction="out", opcode="close", bytes=len(payload[:2]))
                    how = "close_received"
                    break
                if opcode == 9:
                    self._ws_send(tls, 10, payload)
                    self.events.add("srv_ws_frame", ws=socket_id, ws_kind=kind, direction="out", opcode="pong", bytes=len(payload))
                elif opcode in (1, 2):
                    echo = b"echo:" + payload
                    self._ws_send(tls, 1, echo)
                    self.events.add("srv_ws_frame", ws=socket_id, ws_kind=kind, direction="out", opcode="text", bytes=len(echo))
        except EOFError:
            how = "eof"
        except socket.timeout:
            how = "guard_timeout"
        except ConnectionResetError:
            how = "reset"
        except (ssl.SSLError, OSError) as failure:
            how = "error:%s" % type(failure).__name__
        self.events.add("srv_ws_end", ws=socket_id, ws_kind=kind, how="server_stopped(%s)" % how if self._stopping.is_set() else how)
        return "ws_%s" % how

    # ----------------------------------------------------------------------------------------------------------------------------------- STUN
    def _stun_loop(self, sock: socket.socket) -> None:
        from _dualstack_services import binding_response

        while not self._stopping.is_set():
            try:
                data, source = sock.recvfrom(2048)
            except OSError:
                return
            response = binding_response(data, (source[0], source[1]))
            if response is None:
                continue
            self.events.add("stun_binding", src="%s:%d" % (source[0], source[1]), via=sock.getsockname()[0])
            try:
                sock.sendto(response, source)
            except OSError:
                continue

    # ----------------------------------------------------------------------------------------------------------------------------------- the UDP port nothing answers
    def open_hole(self, port: int) -> bool:
        """Binds the UDP port ``port`` (the one ``closed_port`` names) and records every datagram that reaches it, answering none. False (and an event) when it cannot be bound."""
        try:
            sock = _udp(self.address, port)
        except OSError as failure:
            self.events.add("hole_refused", port=port, error="%s: %s" % (type(failure).__name__, failure))
            return False
        self._udp_sockets.append(sock)
        self.events.add("hole_open", port=port)
        self._spawn("hole", self._hole_loop, sock)
        return True

    def _hole_loop(self, sock: socket.socket) -> None:
        while not self._stopping.is_set():
            try:
                data, source = sock.recvfrom(2048)
            except OSError:
                return
            self.events.add("hole_datagram", src="%s:%d" % (source[0], source[1]), bytes=len(data), quic_long_header=bool(data and data[0] & 0x80))

    # ----------------------------------------------------------------------------------------------------------------------------------- HTTP/3
    def _start_h3(self) -> None:
        try:
            from aioquic.asyncio.protocol import QuicConnectionProtocol
            from aioquic.asyncio.server import QuicServer
            from aioquic.h3.connection import H3_ALPN, H3Connection
            from aioquic.h3.events import HeadersReceived
            from aioquic.quic.configuration import QuicConfiguration
            from aioquic.quic.events import HandshakeCompleted, ProtocolNegotiated
        except ImportError as failure:
            self.h3_error = "aioquic cannot be imported: %s" % failure
            return
        server, events, ids = self, self.events, itertools.count(1)

        class Protocol(QuicConnectionProtocol):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self._http: Any = None
                self._cid = next(ids)
                self._last: Optional[str] = None

            def datagram_received(self, data: bytes, addr: Any) -> None:
                peer = "%s:%d" % (addr[0], addr[1])
                if peer != self._last:
                    events.add("h3_path", cid=self._cid, peer=peer, previous=self._last)
                    self._last = peer
                super().datagram_received(data, addr)

            def quic_event_received(self, event: Any) -> None:
                if isinstance(event, HandshakeCompleted):
                    events.add("h3_handshake", cid=self._cid, peer=self._last)
                if isinstance(event, ProtocolNegotiated):
                    self._http = H3Connection(self._quic)
                if self._http is None:
                    return
                for item in self._http.handle_event(event):
                    if isinstance(item, HeadersReceived):
                        request = dict(item.headers)
                        target = request.get(b":path", b"/").decode("latin-1")
                        path, _, query = target.partition("?")
                        identifier = (parse_qs(query).get("id") or [""])[0]
                        events.add("h3_request", cid=self._cid, path=path, id=identifier, peer=self._last, host=request.get(b":authority", b"").decode("latin-1"))
                        payload = json.dumps({"conn": "h3-%d" % self._cid, "peer": self._last, "t": now_ms()}).encode("utf-8")
                        self._http.send_headers(item.stream_id, [(b":status", b"200"), (b"content-type", b"application/json"), (b"cache-control", b"no-store"),
                                                                 (b"access-control-allow-origin", b"*"), (b"timing-allow-origin", b"*")])
                        self._http.send_data(item.stream_id, payload, end_stream=True)
                        self.transmit()

        class Endpoint(QuicServer):
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                self.lost = asyncio.Event()

            def connection_lost(self, exc: Optional[BaseException]) -> None:
                self.lost.set()

        sock = _udp(self.address, 0)
        self._udp_sockets.append(sock)
        self.h3_port = sock.getsockname()[1]
        started = threading.Event()
        failures: List[BaseException] = []

        def run() -> None:
            loop = asyncio.new_event_loop()
            server._h3_loop = loop
            asyncio.set_event_loop(loop)
            endpoint = None
            try:
                configuration = QuicConfiguration(is_client=False, alpn_protocols=H3_ALPN)
                configuration.load_cert_chain(str(server._certificate), str(server._key))
                _transport, endpoint = loop.run_until_complete(loop.create_datagram_endpoint(lambda: Endpoint(configuration=configuration, create_protocol=Protocol), sock=sock))
            except BaseException as failure:      # noqa: BLE001 - handed to the thread that started this one
                failures.append(failure)
            started.set()
            try:
                if not failures:
                    loop.run_forever()
            finally:
                if endpoint is not None:
                    endpoint.close()

                    async def gone() -> None:
                        await asyncio.wait_for(endpoint.lost.wait(), 30)

                    try:
                        loop.run_until_complete(gone())
                    except Exception:      # noqa: BLE001 - a transport that does not end in 30 s is left; the loop is closed anyway
                        pass
                loop.close()

        self._h3_thread = threading.Thread(target=run, name="pagesrv-h3", daemon=True)
        self._h3_thread.start()
        if not started.wait(30) or failures:
            self.h3_error = "the QUIC endpoint did not start: %s" % (failures[0] if failures else "no answer in 30 s")
            self.h3_port = 0
