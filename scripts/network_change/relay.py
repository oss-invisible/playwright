"""A user-space relay that stands for a home router whose public address changes (case A of the network-change measure).

    relay = Relay(events, listen="<relay address>", exit1="<public address 1>", exit2="<public address 2>", mode="reset")
    port = relay.add_tcp("web", (server_address, server_port))        # the browser connects to <relay address>:port; the relay connects to the server FROM exit 1
    port = relay.add_udp("quic", (server_address, server_port))       # datagrams in both directions, FROM exit 1
    t_cmd = relay.command()                                           # the control command: new flows leave from exit 2, old flows are treated as the router treats them
    relay.stop()

The relay only moves bytes (TLS stays end to end). Both exits are addresses of the lab's adapter before the browser starts and are never touched during the run, so the machine's interfaces never change. The browser has no proxy.

THE COMMAND is a call, never a timer. From then on a flow born before it is OLD:
  * TCP, ``mode="reset"`` (A1): the next payload the browser sends on an old flow is answered with a reset (the browser side is closed with ``SO_LINGER`` 0); what the server sends on it is read and thrown away, never delivered; the
    server side of the flow is left open, as a router that forgot the mapping leaves the server's side of the old address. A user-space relay sees payload and FIN only, not a bare ACK: a segment with no payload is not answered.
  * TCP, ``mode="silence"`` (A2): the browser's packets are dropped at the IP layer by the driver (``windivert.py``), so nothing arrives here; the relay still throws away what the server sends (as in A1: the server's side of the two cases
    is the same), and counts any payload that does arrive from the browser on an old flow (``silence_bytes``): a count above 0 says the drop did not apply.
  * UDP (both modes): the next datagram of an old flow is sent to the server from a socket bound to exit 2 (a rebinding: the old socket is closed, so what the server sends to the old address is lost); the server sees the same
    client from another address and port.

Every event is written to ``events`` with its time; the totals of each flow are written when the relay stops (``relay_tcp_stats``, ``relay_udp_stats``).
"""
from __future__ import annotations

import socket
import struct
import sys
import threading
from typing import Any, Dict, List, Optional, Tuple

from events import Events, now_ms

#: Hang guards, never a pace: the connection to the server must come in this long, and a reader thread is joined this long at the stop.
CONNECT_GUARD_S = 15.0
JOIN_GUARD_S = 10.0
CHUNK = 65536
Address = Tuple[str, int]


def _udp_socket(bind: Address) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if hasattr(socket, "SIO_UDP_CONNRESET"):
        sock.ioctl(socket.SIO_UDP_CONNRESET, False)      # an ICMP "port unreachable" must not make the next recvfrom raise
    sock.bind(bind)
    return sock


class _TcpFlow:
    def __init__(self, number: int, route: str, down: socket.socket, client: Address, listen: Address, up: socket.socket, born_ms: float) -> None:
        self.number, self.route, self.down, self.client, self.listen, self.up, self.born_ms = number, route, down, client, listen, up, born_ms
        self.up_local: Address = up.getsockname()
        self.client_done = False
        self.server_done = False
        self.bytes_up = 0
        self.bytes_down = 0
        self.discarded_down = 0
        self.silence_bytes = 0
        self.reset_sent_ms: Optional[float] = None


class _UdpFlow:
    def __init__(self, route: str, client: Address, sock: socket.socket, exit_address: str, born_ms: float) -> None:
        self.route, self.client, self.sock, self.exit, self.born_ms = route, client, sock, exit_address, born_ms
        self.local: Address = sock.getsockname()
        self.out = 0
        self.back = 0


class Relay:
    def __init__(self, events: Events, listen: str, exit1: str, exit2: str, mode: str) -> None:
        if mode not in ("reset", "silence"):
            raise ValueError("the relay's mode is reset (A1) or silence (A2), not %r" % (mode,))
        self.events, self.listen, self.exit1, self.exit2, self.mode = events, listen, exit1, exit2, mode
        self.t_cmd: Optional[float] = None
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._counter = 0
        self._tcp_flows: List[_TcpFlow] = []
        self._udp_flows: List[_UdpFlow] = []
        self._listeners: List[socket.socket] = []
        self._threads: List[threading.Thread] = []
        self._udp_each: Dict[str, bool] = {}

    # ----------------------------------------------------------------------------------------------------------------------------------- the routes
    def _number(self) -> int:
        with self._lock:
            self._counter += 1
            return self._counter

    def _spawn(self, name: str, target: Any, *args: Any) -> None:
        thread = threading.Thread(target=target, args=args, name="relay-%s" % name, daemon=True)
        with self._lock:
            self._threads.append(thread)
        thread.start()

    def _exit_now(self) -> str:
        return self.exit1 if self.t_cmd is None else self.exit2

    def is_old(self, born_ms: float) -> bool:
        return self.t_cmd is not None and born_ms < self.t_cmd

    def add_tcp(self, name: str, target: Address) -> int:
        """A TCP route: the browser connects to ``listen`` at the returned port, the relay connects to ``target`` from the current exit."""
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind((self.listen, 0))
        listener.listen(64)
        self._listeners.append(listener)
        port = listener.getsockname()[1]
        self._spawn("accept-%s" % name, self._accept, name, listener, target)
        return port

    def add_udp(self, name: str, target: Address, each: bool = False) -> int:
        """A UDP route at the returned port of ``listen``; ``each`` writes an event for every datagram sent to the server (for the routes that carry few: the peer's checks), else one per socket the relay opens."""
        listener = _udp_socket((self.listen, 0))
        self._listeners.append(listener)
        self._udp_each[name] = each
        self._spawn("udp-%s" % name, self._udp_loop, name, listener, target)
        return listener.getsockname()[1]

    # ----------------------------------------------------------------------------------------------------------------------------------- the command
    def live_tcp_flows(self) -> List[Tuple[str, int, str, int]]:
        """``(client address, client port, relay address, relay port)`` of every TCP flow that is open now: the 4-tuples of the old flows when this is called at the command."""
        with self._lock:
            return [(f.client[0], f.client[1], f.listen[0], f.listen[1]) for f in self._tcp_flows if not f.client_done]

    def command(self, t_ms: Optional[float] = None) -> float:
        """The control command: from ``t_ms`` (now) on, new flows leave from exit 2 and the flows born before are old. Returns the time of the command."""
        moment = now_ms() if t_ms is None else t_ms
        with self._lock:
            self.t_cmd = moment
            live = [f.number for f in self._tcp_flows if not f.client_done]
        self.events.add("relay_command", mode=self.mode, exit_before=self.exit1, exit_after=self.exit2, old_tcp_flows=live, t_cmd=moment)
        return moment

    # ----------------------------------------------------------------------------------------------------------------------------------- TCP
    def _accept(self, route: str, listener: socket.socket, target: Address) -> None:
        while not self._stopping.is_set():
            try:
                down, client = listener.accept()
            except OSError:
                return
            self._spawn("tcp-open-%s" % route, self._open_flow, route, down, client, target)

    def _open_flow(self, route: str, down: socket.socket, client: Address, target: Address) -> None:
        up = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        born = now_ms()
        try:
            up.bind((self._exit_now(), 0))
            up.settimeout(CONNECT_GUARD_S)
            up.connect(target)
            up.settimeout(None)
        except OSError as failure:
            self.events.add("relay_tcp_refused", route=route, client="%s:%d" % client, error="%s: %s" % (type(failure).__name__, failure))
            up.close()
            down.close()
            return
        flow = _TcpFlow(self._number(), route, down, client, down.getsockname(), up, born)
        with self._lock:
            self._tcp_flows.append(flow)
        self.events.add("relay_tcp_open", flow=flow.number, route=route, client="%s:%d" % client, relay_side="%s:%d" % flow.listen, from_address="%s:%d" % flow.up_local, born_ms=born,
                        after_command=self.t_cmd is not None and born >= self.t_cmd)
        self._spawn("c2s-%d" % flow.number, self._client_to_server, flow)
        self._spawn("s2c-%d" % flow.number, self._server_to_client, flow)

    def _client_to_server(self, flow: _TcpFlow) -> None:
        how = "client_closed"
        while True:
            try:
                data = flow.down.recv(CHUNK)
            except OSError as failure:
                how = "client_%s" % type(failure).__name__
                break
            if not data:
                break
            if self.is_old(flow.born_ms):
                if self.mode == "reset":
                    flow.reset_sent_ms = now_ms()
                    self.events.add("relay_reset", flow=flow.number, route=flow.route, payload_bytes=len(data), ms_after_command=round(flow.reset_sent_ms - (self.t_cmd or 0.0), 1))
                    try:
                        flow.down.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
                    except OSError:
                        pass
                    flow.down.close()
                    how = "reset_sent"
                    break
                if flow.silence_bytes == 0:
                    self.events.add("relay_silence_payload_arrived", flow=flow.number, route=flow.route, payload_bytes=len(data), ms_after_command=round(now_ms() - (self.t_cmd or 0.0), 1))
                flow.silence_bytes += len(data)
                continue
            try:
                flow.up.sendall(data)
                flow.bytes_up += len(data)
            except OSError as failure:
                how = "server_side_%s" % type(failure).__name__
                break
        if not self.is_old(flow.born_ms):
            try:
                flow.up.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        flow.client_done = True
        self.events.add("relay_tcp_client_end", flow=flow.number, route=flow.route, how=how, old=self.is_old(flow.born_ms))

    def _server_to_client(self, flow: _TcpFlow) -> None:
        how = "server_closed"
        while True:
            try:
                data = flow.up.recv(CHUNK)
            except OSError as failure:
                how = "server_%s" % type(failure).__name__
                break
            if not data:
                break
            if self.is_old(flow.born_ms):
                if flow.discarded_down == 0:
                    self.events.add("relay_discard_first", flow=flow.number, route=flow.route, bytes=len(data), ms_after_command=round(now_ms() - (self.t_cmd or 0.0), 1))
                flow.discarded_down += len(data)
                continue
            try:
                flow.down.sendall(data)
                flow.bytes_down += len(data)
            except OSError as failure:
                how = "client_side_%s" % type(failure).__name__
                break
        old = self.is_old(flow.born_ms)
        if not old:
            try:
                flow.down.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        self.events.add("relay_tcp_server_end", flow=flow.number, route=flow.route, how=how, old=old, ms_after_command=round(now_ms() - self.t_cmd, 1) if self.t_cmd is not None else None)
        flow.server_done = True

    # ----------------------------------------------------------------------------------------------------------------------------------- UDP
    def _udp_loop(self, route: str, listener: socket.socket, target: Address) -> None:
        flows: Dict[Address, _UdpFlow] = {}
        each = self._udp_each.get(route, False)
        while not self._stopping.is_set():
            try:
                data, client = listener.recvfrom(CHUNK)
            except OSError:
                return
            flow = flows.get(client)
            wanted = self._exit_now()
            if flow is not None and flow.exit != wanted and self.is_old(flow.born_ms):
                old_local = flow.local
                flow.sock.close()
                self.events.add("relay_udp_rebind", route=route, client="%s:%d" % client, old_from="%s:%d" % old_local, new_exit=wanted, packets_out=flow.out, packets_back=flow.back)
                flow = None
            if flow is None:
                try:
                    sock = _udp_socket((wanted, 0))
                except OSError as failure:
                    self.events.add("relay_udp_refused", route=route, error="%s: %s" % (type(failure).__name__, failure))
                    continue
                flow = _UdpFlow(route, client, sock, wanted, now_ms())
                flows[client] = flow
                with self._lock:
                    self._udp_flows.append(flow)
                self.events.add("relay_udp_open", route=route, client="%s:%d" % client, from_address="%s:%d" % flow.local, after_command=self.t_cmd is not None)
                self._spawn("udp-back-%s" % route, self._udp_back, flow, listener)
            try:
                flow.sock.sendto(data, target)
                flow.out += 1
            except OSError:
                continue
            if each:
                self.events.add("relay_udp_out", route=route, client="%s:%d" % client, from_address="%s:%d" % flow.local, bytes=len(data))

    def _udp_back(self, flow: _UdpFlow, listener: socket.socket) -> None:
        while not self._stopping.is_set():
            try:
                data, _source = flow.sock.recvfrom(CHUNK)
            except OSError:
                return
            try:
                listener.sendto(data, flow.client)
                flow.back += 1
            except OSError:
                return

    def totals(self) -> Dict[str, Any]:
        """What the relay did with the flows that were old at the command, so far: how many, the resets it sent, the payload of the browser that reached it on them (a drop that did not apply), the server bytes it threw away."""
        with self._lock:
            old = [f for f in self._tcp_flows if self.is_old(f.born_ms)]
        return {"old_flows": len(old), "resets_sent": sum(1 for f in old if f.reset_sent_ms is not None), "silence_payload_bytes": sum(f.silence_bytes for f in old),
                "server_bytes_thrown_away": sum(f.discarded_down for f in old), "new_flows": sum(1 for f in self._tcp_flows if not self.is_old(f.born_ms) and self.t_cmd is not None and f.born_ms >= self.t_cmd)}

    # ----------------------------------------------------------------------------------------------------------------------------------- the end
    def stop(self) -> None:
        """Every socket closed, the totals of each flow written, the reader threads joined (each for at most ``JOIN_GUARD_S``)."""
        self._stopping.set()
        with self._lock:
            tcp, udp, threads = list(self._tcp_flows), list(self._udp_flows), list(self._threads)
        for flow in tcp:
            self.events.add("relay_tcp_stats", flow=flow.number, route=flow.route, client="%s:%d" % flow.client, from_address="%s:%d" % flow.up_local, old=self.is_old(flow.born_ms), bytes_up=flow.bytes_up,
                            bytes_down=flow.bytes_down, discarded_down=flow.discarded_down, silence_bytes=flow.silence_bytes, reset_sent=flow.reset_sent_ms is not None)
        for flow in udp:
            self.events.add("relay_udp_stats", route=flow.route, client="%s:%d" % flow.client, from_address="%s:%d" % flow.local, packets_out=flow.out, packets_back=flow.back)
        for sock in self._listeners:
            try:
                sock.close()
            except OSError:
                pass
        for flow in tcp:
            for sock in (flow.down, flow.up):
                try:
                    sock.close()
                except OSError:
                    pass
        for flow in udp:
            try:
                flow.sock.close()
            except OSError:
                pass
        for thread in threads:
            thread.join(JOIN_GUARD_S)
