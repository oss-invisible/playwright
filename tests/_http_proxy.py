"""An HTTP proxy on 127.0.0.1 (or on an IPv6 address the host holds, ``host=``) that asks for credentials, and carries the DoH road to a :class:`FakeDoh`.

The counterpart of :class:`_doh_servers.DohGateway` for the ``http`` scheme:

* a request without a valid ``Proxy-Authorization: Basic`` gets ``407`` with ``Proxy-Authenticate: Basic`` (the
  connection is closed, as many real proxies do); the right credentials get through;
* ``CONNECT`` to the DoH address (``192.0.2.53:443`` or ``doh.gateway.test:443``) is answered ``200``
  and handed to the FakeDoh with ``via=name``; ``CONNECT`` to a loopback address is relayed for real; ``CONNECT`` to a
  NAME is resolved with the zone of the FakeDoh (``doh.address_of``, the one table of names of the lab, never another
  resolver), like the GET below: a name that maps to a loopback address is relayed to it (the request is recorded with the
  name as it was received), a name the zone does not know answers ``502`` (what a real proxy answers when it cannot
  resolve), any other CONNECT is refused (``403``) and recorded; the question of the exit (a CONNECT to an echo of the core, on 443 or 80) is carried to the echo of
  the lab (``_lab_echo``) from the source address of the proxy when a test declared its exit (``_socks_servers.declare_exit``), and refused as any other when it did not;
* a plain ``GET http://host:port/path`` (the form of a proxy that resolves the name itself: the NAME travels to the
  proxy) is forwarded for real to a loopback address. The proxy "resolves" the name with the zone of the FakeDoh
  and never asks any other resolver; a name that is not in the zone answers ``502``. It is the road the engine takes for a plain-text
  ``http://`` request where the road the core declared for the proxy does not say ``forms.port_80`` ``accepted`` (``juggler/SessionRoute.js``
  ``tunnelFlagFor``: no flag, and necko sends the absolute form of Mozilla, as a retail Firefox does); where it does say it, the request is a CONNECT
  (``ALWAYS_TUNNEL_VIA_PROXY``): to the ADDRESS the DoH answered where the lab answered the exit echoes of the proxy, to the NAME, after its own DoH lookup
  of it through the proxy, where it did not (:func:`_doh_servers.plain_http_road`, :func:`page_road_problems`);
* ``tunnels_port_80=False`` makes the proxy refuse (``403``) every CONNECT to port 80, as a proxy that allows the CONNECT only to 443 does: the twin of
  a probe of the core's measurement of its exit (``invisible_core._geo._connect_to_port_80``) is then refused, and the core declares ``forms.port_80``
  ``refused`` for it. With the default the twin is carried to the echo of the lab and the core declares it ``accepted``;
* every request is recorded in :attr:`seen` with the ``Proxy-Authorization`` header it carried and the status given, and every
  CONNECT in :attr:`connect_events` with its :func:`_doh_servers.lab_event`, taken as soon as its head is parsed.

Hermetic: nothing leaves the loopback and no name is resolved by the operating system.
"""
from __future__ import annotations

import base64
import ipaddress
import socket
import threading
from typing import Dict, List, NamedTuple, Optional, Tuple
from urllib.parse import urlsplit

from _doh_servers import (DOH_TARGETS, QTYPE_A, FakeDoh, declared_forms_problems, declared_port_80, expected_form, is_loopback, lab_event,
                          plain_http_road, relay, zone_name_problems)
from _lab_echo import NoRoute, connect, route
from _servers import LISTEN_QUEUE, taken_or_reset
from _socks_servers import echo_source_of

_REASONS = {200: "Connection Established", 403: "Forbidden", 405: "Method Not Allowed",
            407: "Proxy Authentication Required", 502: "Bad Gateway"}


def basic(user: str, password: str) -> str:
    """The ``Proxy-Authorization`` value of Basic credentials (UTF-8, RFC 7617)."""
    return "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode("utf-8")).decode("ascii")


class Seen(NamedTuple):
    method: str
    host: str
    port: int
    #: The Proxy-Authorization header as it came, None when the request had none.
    authorization: Optional[str]
    status: int


class HttpProxy:
    """See the module docstring. ``user=None`` means no authentication is asked."""

    def __init__(self, name: str, doh: FakeDoh, *, user: Optional[str] = None, password: Optional[str] = None, tunnels_port_80: bool = True,
                 host: str = "127.0.0.1"):
        self.name = name
        self.doh = doh
        self.user, self.password = user, password
        #: False: a CONNECT to port 80 is refused (403), whatever it names (a proxy that allows the CONNECT only to 443).
        self.tunnels_port_80 = tunnels_port_80
        #: Every request, in order.
        self.seen: List[Seen] = []
        #: ``(event, host, port)`` of every CONNECT, accepted or not, in the order the heads were parsed: the event is
        #: :func:`_doh_servers.lab_event`, taken before the credentials check and any answer.
        self.connect_events: List[Tuple[int, str, int]] = []
        self._lock = threading.Lock()
        #: The address it listens on: 127.0.0.1, or an IPv6 address the host holds.
        self.host = host
        self._listener = socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind((host, 0))
        self._listener.listen(LISTEN_QUEUE)
        self.port: int = self._listener.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    # --- what the test hands to the product ---------------------------------------------------------------------
    @property
    def server(self) -> str:
        return "http://%s:%d" % ("[%s]" % self.host if ":" in self.host else self.host, self.port)

    @property
    def proxy(self) -> dict:
        """The endpoint dict the core takes: ``{"server": ..., [username, password]}``."""
        out = {"server": self.server}
        if self.user is not None:
            out.update(username=self.user, password=self.password)
        return out

    @property
    def expected_authorization(self) -> Optional[str]:
        return basic(self.user, self.password) if self.user is not None else None

    # --- what the test reads ------------------------------------------------------------------------------------
    @property
    def connects(self) -> List[Tuple[str, int]]:
        """The targets of the CONNECTs that were accepted, in order."""
        with self._lock:
            return [(s.host, s.port) for s in self.seen if s.method == "CONNECT" and s.status == 200]

    @property
    def refused_for_credentials(self) -> List[Seen]:
        with self._lock:
            return [s for s in self.seen if s.status == 407]

    def authorizations_for(self, host: str, port: int) -> List[Optional[str]]:
        """The Proxy-Authorization of every CONNECT to ``host:port`` (the DoH address, for instance)."""
        with self._lock:
            return [s.authorization for s in self.seen if s.method == "CONNECT" and (s.host, s.port) == (host, port)]

    def doh_authorizations(self) -> List[Optional[str]]:
        with self._lock:
            return [s.authorization for s in self.seen if s.method == "CONNECT" and (s.host, s.port) in DOH_TARGETS]

    def doh_connects(self) -> List[Tuple[str, int]]:
        return [t for t in self.connects if t in DOH_TARGETS]

    # --- serving ------------------------------------------------------------------------------------------------
    def close(self) -> None:
        self._closed = True
        try:
            self._listener.close()
        except OSError:
            pass

    def __enter__(self) -> "HttpProxy":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _accept(self) -> None:
        while not self._closed:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _answer(conn: socket.socket, status: int, extra: str = "") -> None:
        conn.sendall(("HTTP/1.1 %d %s\r\n%sContent-Length: 0\r\n%s\r\n" % (
            status, _REASONS.get(status, "Status"), extra,
            "Connection: close\r\n" if status != 200 else "")).encode("latin-1"))

    def _record(self, method: str, host: str, port: int, authorization: Optional[str], status: int) -> None:
        with self._lock:
            self.seen.append(Seen(method, host, port, authorization, status))

    def _handle(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(30)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                data += chunk
            head, _, rest = data.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            method, target, _version = lines[0].split(" ", 2)
            headers: Dict[str, str] = {}
            for line in lines[1:]:
                key, _, value = line.partition(":")
                headers[key.strip().lower()] = value.strip()
            authorization = headers.get("proxy-authorization")
            if method == "CONNECT":
                host, _, port_text = target.rpartition(":")
                host, port = host.strip("[]"), int(port_text)
                with self._lock:
                    self.connect_events.append((lab_event(), host, port))
            else:
                split = urlsplit(target)
                host, port = split.hostname or "", split.port or 80
            if self.user is not None and authorization != self.expected_authorization:
                self._record(method, host, port, authorization, 407)
                self._answer(conn, 407, 'Proxy-Authenticate: Basic realm="invisible"\r\n')
                return
            if method == "CONNECT":
                self._connect(conn, host, port, authorization)
            elif method == "GET":
                self._forward(conn, host, port, authorization, split, headers, rest)
            else:
                self._record(method, host, port, authorization, 405)
                self._answer(conn, 405)
        except (OSError, ValueError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _connect(self, conn: socket.socket, host: str, port: int, authorization: Optional[str]) -> None:
        if (host, port) in DOH_TARGETS:
            self._record("CONNECT", host, port, authorization, 200)
            self._answer(conn, 200)
            self.doh.serve(conn, self.name)
            return
        if port == 80 and not self.tunnels_port_80:
            self._record("CONNECT", host, port, authorization, 403)
            self._answer(conn, 403)
            return
        source = echo_source_of(self.server)
        try:
            echo = route(source, host, port) if source is not None else None   # the question of the exit, when this proxy declared its exit
        except NoRoute:
            self._record("CONNECT", host, port, authorization, 502)             # no route: an echo of IPv6 and the exit has no IPv6
            self._answer(conn, 502)
            return
        target = host
        if echo is None and not is_loopback(host) and not _is_address(host):    # a name: resolved with the zone of the FakeDoh and nothing else
            target = self.doh.address_of(host)
            if target is None:
                self._record("CONNECT", host, port, authorization, 502)
                self._answer(conn, 502)
                return
        if echo is None and not is_loopback(target):
            self._record("CONNECT", host, port, authorization, 403)
            self._answer(conn, 403)
            return
        try:
            upstream = taken_or_reset(connect, source, echo) if echo is not None else taken_or_reset(socket.create_connection, (target, port), timeout=30)
        except OSError:
            self._record("CONNECT", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        self._record("CONNECT", host, port, authorization, 200)
        self._answer(conn, 200)
        if upstream is None:
            return
        try:
            relay(conn, upstream)
        finally:
            upstream.close()

    def _forward(self, conn: socket.socket, host: str, port: int, authorization: Optional[str], split,
                 headers: Dict[str, str], rest: bytes) -> None:
        """A plain GET, in the absolute form: resolved by the zone of the FakeDoh, then fetched for real."""
        address = host if is_loopback(host) else (self.doh.address_of(host) or "")
        if not address or not is_loopback(address):
            self._record("GET", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        try:
            upstream = socket.create_connection((address, port), timeout=30)
        except OSError:
            self._record("GET", host, port, authorization, 502)
            self._answer(conn, 502)
            return
        self._record("GET", host, port, authorization, 200)
        try:
            path = (split.path or "/") + ("?" + split.query if split.query else "")
            passed = "".join("%s: %s\r\n" % (k, v) for k, v in headers.items()
                             if not k.startswith("proxy-") and k not in ("connection", "keep-alive"))
            upstream.sendall(("GET %s HTTP/1.1\r\n%sConnection: close\r\n\r\n" % (path, passed)).encode("latin-1"))
            conn.settimeout(None)
            upstream.settimeout(None)
            while True:
                data = upstream.recv(65536)
                if not data:
                    break
                conn.sendall(data)
        finally:
            upstream.close()


def _is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def road_evidence(proxy: HttpProxy, doh: FakeDoh) -> str:
    """What the FakeDoh was asked and every request the proxy saw with its status, for the message of an assertion.

    The credentials are shown as what they are for the proxy (the configured ones, none, other), never as the header.
    """
    def offered(s: Seen) -> str:
        if s.authorization is None:
            return "no credentials"
        return "the configured credentials" if s.authorization == proxy.expected_authorization else "other credentials"

    with proxy._lock:
        requests = [(s.method, s.host, s.port, s.status, offered(s)) for s in proxy.seen]
    return "FakeDoh queries: %s; %s requests: %s" % ([tuple(q) for q in list(doh.queries)], proxy.name, requests)


def page_road_problems(proxy: HttpProxy, doh: FakeDoh, host: str, port: int, text: str, road: Optional[str] = None) -> List[str]:
    """One sentence per missing proof that the page of ``host:port`` went through ``proxy``; ``[]`` when all hold.

    The road of a plain-text ``http://`` page is the one the engine chooses for this proxy from what the core put on the wire for it
    (:func:`_doh_servers.plain_http_road`, the rule of ``juggler/SessionRoute.js`` ``tunnelFlagFor``): a TUNNEL where ``forms.port_80`` is ``accepted``, the
    absolute form of Mozilla anywhere else.

    A TUNNEL: the browser resolves the name itself with the DoH THROUGH the proxy, and the form it then gives the proxy is the form of the road
    (:func:`_doh_servers.expected_form`: ``address`` where the lab answered the exit echoes of this proxy, ``name`` where it did not, as a retail
    Firefox names the origin). Five facts, the first three for both:

    * the page the browser displays is the one served at ``host:port`` (``HOST=host:port`` in ``text``, the answer of
      ``_doh_support.Pages``);
    * the FakeDoh was asked the A record of ``host`` by this proxy and by no other road;
    * a DoH CONNECT reached the proxy;
    * by ADDRESS: the proxy was asked a CONNECT to the ADDRESS of the page (``127.0.0.1``, what the DoH answered) and ``port``, and the
      NAME never reached it, as a CONNECT target or as the host of a GET. By NAME: the proxy accepted a CONNECT to ``host:port``,
      every CONNECT naming ``host`` came after the FakeDoh's A answer for ``host`` by this proxy (the events of the lab, never a clock),
      no CONNECT went to ``127.0.0.1:port`` (the address, where the road gives the name) and no GET in absolute form named ``host``;
    * what the core put on the wire for this proxy says the same form as the lab (:func:`_doh_servers.declared_forms_problems`).

    ABSOLUTE: the browser does not resolve the name, the proxy does (the lab's proxy, with the zone of the FakeDoh). Three facts: the page is the one served at
    ``host:port``; a GET in absolute form that names ``host:port`` reached the proxy and was accepted; no CONNECT named ``host`` or its address at ``port``,
    and the name was not asked to the DoH outside the proxy. The check asks for no DoH question and says nothing of one
    the session may ask through the proxy: it only requires that none left without the proxy. Whether the session asks the name through the proxy is the difference
    the matrix measures against retail and declares (CHANGELOG.md, "Known limits" of 77.65.0: "Behind a proxy the session does its own DNS-over-HTTPS lookup of every name, through the proxy"); the wire check is the same.

    ``road`` (``"tunnel"`` or ``"absolute"``) is the road the TEST says its proxy has, which the lab must have produced: where the core put another on the wire the
    answer is that one problem, and nothing else is judged (the page would be judged by a road nobody asked for). The proxy of a launch is not measured here
    (its road is the declared one, ``forms`` not measured: ``absolute``); the proxy of a context whose exit the lab declared is measured for real, and carries the twin
    of the probes to port 80 (``tunnel``).

    With credentials on the proxy, besides: every accepted request for the page (the CONNECT to the target of its form, or the GET of the absolute form) carries
    them, and they were offered. A 407 followed by the 200 is the round of a retail Firefox.
    """
    problems: List[str] = []
    if road is not None and plain_http_road(proxy) != road:
        return ["the road of the proxy for a plain-text page is %s on the wire (forms.port_80 %r), and the test says %s: the lab did not produce the road it names"
                % (plain_http_road(proxy), declared_port_80(proxy), road)]
    marker = "HOST=%s:%d" % (host, port)
    if marker not in text:
        problems.append("the page did not load through the proxy: %r not in %r" % (marker, text[:200]))
    with proxy._lock:
        seen = list(proxy.seen)
    if plain_http_road(proxy) == "absolute":
        accepted = [s for s in seen if s.method == "GET" and s.host.lower() == host.lower() and s.port == port and s.status == 200]
        problems.extend(_absolute_road_problems(proxy, doh, seen, host, port, accepted))
    else:
        target = ("127.0.0.1", port) if expected_form(proxy) == "address" else (host, port)
        accepted = [s for s in seen if s.method == "CONNECT" and (s.host, s.port) == target and s.status == 200]
        problems.extend(_tunnel_road_problems(proxy, doh, seen, host, port))
    if proxy.user is not None:
        if not accepted or any(s.authorization != proxy.expected_authorization for s in accepted):
            problems.append("the %s to the page was not accepted with the configured credentials: %s"
                            % ("GET" if plain_http_road(proxy) == "absolute" else "CONNECT",
                               [(s.status, s.authorization == proxy.expected_authorization) for s in accepted]))
        if proxy.expected_authorization not in {s.authorization for s in seen}:
            problems.append("the configured credentials were never offered to the proxy")
    return problems + declared_forms_problems(proxy)


def _tunnel_road_problems(proxy: HttpProxy, doh: FakeDoh, seen: List[Seen], host: str, port: int) -> List[str]:
    """The facts of a page on a road that tunnels (:func:`page_road_problems`), beyond the page itself and the credentials."""
    problems: List[str] = []
    form = expected_form(proxy)
    vias = doh.vias_of(host, QTYPE_A)
    if vias != {proxy.name}:
        problems.append("the name was not asked to the DoH through this proxy: asked by %s, expected only %r"
                        % (sorted(vias), proxy.name))
    if not proxy.doh_connects():
        problems.append("no DoH CONNECT reached the proxy")
    if form == "address":
        if ("127.0.0.1", port) not in proxy.connects:
            problems.append("the page was not reached by address through the proxy: no accepted CONNECT to 127.0.0.1:%d" % port)
        named = [s for s in seen if s.host.lower() == host.lower()]
        if named:
            problems.append("the NAME reached the proxy instead of the DoH answer: %s"
                            % [(s.method, s.host, s.port, s.status) for s in named])
    else:
        if (host, port) not in proxy.connects:
            problems.append("the page was not reached by name through the proxy: no accepted CONNECT to %s:%d" % (host, port))
        problems.extend(zone_name_problems(proxy, doh, {host.lower()}))
        if ("127.0.0.1", port) in [(s.host, s.port) for s in seen if s.method == "CONNECT"]:
            problems.append("the page was reached by address through the proxy on a road that is not measured: a CONNECT to 127.0.0.1:%d, "
                            "where the engine must name %s" % (port, host))
        gets = [s for s in seen if s.method == "GET" and s.host.lower() == host.lower()]
        if gets:
            problems.append("the NAME reached the proxy as the host of a GET in absolute form on a road that tunnels: %s" % [(s.host, s.port, s.status) for s in gets])
    return problems


def _absolute_road_problems(proxy: HttpProxy, doh: FakeDoh, seen: List[Seen], host: str, port: int, accepted: List[Seen]) -> List[str]:
    """The facts of a page on a road that is not a tunnel (:func:`page_road_problems`), beyond the page itself and the credentials."""
    problems: List[str] = []
    if not accepted:
        problems.append("the page was not reached by an absolute-form GET that names %s:%d: no accepted GET to it, and the proxy saw %s"
                        % (host, port, [(s.method, "%s:%d" % (s.host, s.port), s.status) for s in seen]))
    tunnelled = [s for s in seen if s.method == "CONNECT" and s.port == port and s.host.lower() in (host.lower(), "127.0.0.1")]
    if tunnelled:
        problems.append("the page was tunnelled on a road whose forms.port_80 the core did not declare accepted (declared: %s): %s"
                        % (declared_port_80(proxy), [(s.host, s.port, s.status) for s in tunnelled]))
    if "direct" in doh.vias_of(host, QTYPE_A):
        problems.append("the name was asked to the DoH without the proxy")
    return problems


__all__ = ["HttpProxy", "Seen", "basic", "page_road_problems", "road_evidence"]
