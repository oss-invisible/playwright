"""The lab of the e2e tests that fetch a name nobody resolved through a proxy of the lab, on retail Firefox 159 and on ours (no pytest in here, no fixture).

One lab, loopback only: a FakeDoh (the DoH provider of both browsers), the CA of the lab and its leaves, a plain page and a TLS site whose names are a zone of the FakeDoh, and the lab proxies
of ``_dualstack_proxies`` (HTTP, HTTPS, SOCKS5). The proxies refuse every address outside the lab, the names resolve at the FakeDoh and nowhere else, and nothing of the machine's network or hosts
file is touched.

A visit is one fetch, from the page, of ``https://<a new random label>.<zone>:<port>/x``; the page answers what Resource Timing says of it (``gap``, ``dns``, ``connect``) or why it failed.
Retail is driven by Marionette (``_dualstack_cells.CellRetailSession``), connected directly with DoH (TRR mode 3) to the FakeDoh; ours is launched as the product launches it, with the proxy given
to the core and the provider of the FakeDoh in ``extra_prefs``, on a profile whose database of roots trusts the CA of the lab.

Ours with no proxy (``DIRECT``) is launched with no proxy and no pref of the lab; with retail given no TRR pref (``retail_page(lab, native=True)``) it resolves with the resolver of the machine, and the lab that holds
those answers is the resolver trap of ``test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py`` (``DohTripwire`` says whether any DoH request was made meanwhile).

A round (``top_level_round``) is the other measure of the lab: one browser loads two top-level pages of two sites of their own (``Lab.new_top_level_url``, names ``t<hex>.test``, each a site by the public suffix list)
and fetches the same new third-party name from each; the h2 site says on which connection of its own each fetch came, so a test can tell whether the browser kept a connection per top-level site.
"""
from __future__ import annotations

import contextlib
import http.server
import json
import os
import secrets
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple

import pytest

import _dualstack_cells as cells
import _dualstack_proxies as dsp
import _lab_pki
import _retail_reference as retail
from _doh_servers import CONNECTIVITY_CHECK_NAME, CONNECTIVITY_CHECK_RDATA, DOH_BOOTSTRAP, DOH_HOST, QTYPE_HTTPS, FakeDoh
from _servers import LocalServer
from _session_end import EndingPlaywright
from _waits import wait_until

ZONE = "dns-timing.test"
#: The deadline of a fetch, in seconds: the time a healthy run is allowed, never a measure.
FETCH_DEADLINE_S = 60
KINDS = ("http", "https", "socks5")
#: The arm of ours that has no proxy: the product's own state, which resolves every lookup with the resolver of the machine (``_ours``, ``ours_page``); it is no member of :data:`KINDS`.
DIRECT = "direct"
#: The suffix of the top-level names of ``Lab.new_top_level_url``: ``test`` has no public-suffix rule, so every ``<label>.test`` is a site of its own, and none is in :data:`ZONE`.
TOP_LEVEL_SUFFIX = "test"
PROXY_KINDS = {"http": dsp.HTTP, "https": dsp.HTTPS, "socks5": dsp.SOCKS5}
#: The outcome the lab proxy records (and answers, 502 or SOCKS5 reply 1) for the connection it was told to refuse.
REFUSED = "refused_by_the_lab"
#: How long a lab hold waits for the event it is bound to (the second CONNECT of a visit at the proxy, the first answer of a pair at the h2 site): the deadline of a failure path, never a measure. A
#: healthy run ends the wait at the event, in a fraction of it.
HOLD_GUARD_S = 30


#: The page of every arm, served over plain HTTP from the lab. ``__visit`` starts the fetch of a URL; ``__read`` answers null while it runs, ``{timing}`` when it ended and the entry of that URL is
#: in the page's Resource Timing, ``{error, timing}`` when it failed (``timing`` null when the page has no entry for it), so the test polls instead of waiting a time. ``__pair`` starts two fetches in one task.
PAGE = """<!doctype html><meta charset=utf-8><link rel=icon href="data:,"><title>dns timing</title><script>
window.__done = {}; window.__failed = {};
window.__visit = (u) => {
  fetch(u).then((r) => r.text()).then(() => { window.__done[u] = true; }, (e) => { window.__failed[u] = String(e); });
  return true;
};
window.__pair = (a, b) => { window.__visit(a); window.__visit(b); return true; };
window.__read = (u) => {
  const e = performance.getEntriesByName(u)[0];
  const timing = e ? {gap: e.domainLookupStart - e.startTime, dns: e.domainLookupEnd - e.domainLookupStart, connect: e.connectEnd - e.connectStart} : null;
  if (window.__failed[u]) return {error: window.__failed[u], timing};
  if (!window.__done[u] || !e) return null;
  return {timing};
};
</script>"""

#: What the retail browser is given besides the TRR provider: the pages that start the first run, the updater and the background services are off, as in
#: every retail reference of the lab, and nothing of the browser asks the machine's network for what the test does not make it ask.
RETAIL_PREFS = {
    "network.proxy.type": 0, "dom.security.https_first": False, "network.lna.enabled": False,
    "network.captive-portal-service.enabled": False, "network.connectivity-service.enabled": False,
    "services.settings.server": "data:,", "datareporting.policy.dataSubmissionEnabled": False, "datareporting.healthreport.uploadEnabled": False,
    "toolkit.telemetry.enabled": False, "app.normandy.enabled": False, "extensions.update.enabled": False, "app.update.enabled": False,
    "browser.safebrowsing.downloads.remote.enabled": False, "browser.region.network.url": "", "browser.search.update": False,
    "security.OCSP.enabled": 0, "browser.startup.windowsLaunchOnLogin.enabled": False,
    "browser.startup.windowsLaunchOnLogin.disableLaunchOnLoginPrompt": True,
}


#: The hosts a browser resolves to ask a DoH provider: the FakeDoh's own and the one Firefox is given by default.
DOH_PROVIDER_HOSTS = (DOH_HOST, "mozilla.cloudflare-dns.com")
#: The addresses of a DoH provider outside the lab: the bootstrap address the lab declares for its own provider elsewhere, and the one of the default provider of the core.
DOH_OUTSIDE_ADDRESSES = (DOH_BOOTSTRAP, "162.159.61.4")


class DohTripwire:
    """What a browser that must resolve with the resolver of the machine did that a browser that asks a DoH provider does, read since the tripwire was made.

    Made just before the arm starts; ``seen`` is read after it ended and lists, in words, every sign of a DoH request that the lab can observe: a query, a TLS connection, a failed handshake or a malformed request
    that reached the FakeDoh of the lab (nothing is told its address, so none may come); a question put to the resolver trap for the name of a DoH provider (a browser that resolves the host of its provider is about
    to ask it); and, when a ``Watcher`` of the connections of the browser's processes is given, a connection from them to an address of a DoH provider outside the lab or to port 53. The watcher samples, so a connection that
    opens and closes between two samples is not seen; a connection to the FakeDoh's own port on the loopback is not seen unless it gets as far as a TLS handshake, because the watcher skips every loopback address."""

    def __init__(self, lab: "Lab", trap: Any = None) -> None:
        self.lab, self.trap = lab, trap
        doh = lab.doh
        self._marks = (len(doh.queries), len(doh.connections), len(doh.tls_failures), len(doh.bad_requests))
        self._asked = len(trap.queries) if trap is not None else 0

    def seen(self, watcher: Any = None) -> List[str]:
        doh = self.lab.doh
        queries, connections, failures, bad = doh.queries[self._marks[0]:], doh.connections[self._marks[1]:], doh.tls_failures[self._marks[2]:], doh.bad_requests[self._marks[3]:]
        found = ["the FakeDoh of the lab received the DoH query %s/%d" % (q.name, q.qtype) for q in queries]
        found += ["the FakeDoh of the lab served a TLS connection (%s, %s)" % c for c in connections]
        found += ["the FakeDoh of the lab failed a TLS handshake (%s, %s)" % c for c in failures]
        found += ["the FakeDoh of the lab received a request that is no DoH query (%s %s %s %d)" % c for c in bad]
        if self.trap is not None:
            found += ["the resolver of the machine was asked the host of a DoH provider, %s/%d" % (q.name, q.qtype) for q in self.trap.queries[self._asked:]
                      if q.name in DOH_PROVIDER_HOSTS]
        if watcher is not None:
            found += ["the browser connected to %s (%s, %s) from %s" % (c.remote, c.protocol, c.status, c.process) for c in watcher.direct
                      if c.remote.rsplit(":", 1)[0] in DOH_OUTSIDE_ADDRESSES or c.remote.endswith(":53")]
        return found


class _Hold:
    """The state of one arming of :meth:`LabProxy.hold_first_accepted`: the accept numbers of the CONNECTs registered so far (at most two), whether the arming ended without a second one, and ``recorded``,
    the event that is set when the records of both CONNECTs of the pair are written (``written`` counts them)."""

    def __init__(self, port: int, hold_s: float) -> None:
        self.port, self.hold_s = port, hold_s
        self.registered: List[Optional[int]] = []
        self.closed = False
        self.written = 0
        self.recorded = threading.Event()


class _Field:
    """The state of one arming of :meth:`LabProxy.answer_after`: the port, the two latencies, the rule of the burst, and ``first_answer_at``, the ``time.perf_counter()`` at which the proxy sent its first answer
    to a CONNECT to that port (None before)."""

    def __init__(self, port: int, accept_s: float, refuse_s: float, refuse_until_first_answer: bool) -> None:
        self.port, self.accept_s, self.refuse_s = port, accept_s, refuse_s
        self.refuse_until_first_answer = refuse_until_first_answer
        self.first_answer_at: Optional[float] = None


class LabProxy(dsp.Proxy):
    """A proxy of the lab that counts the connections it accepted and can be told to refuse the next connections to one port (``arm``): HTTP 502 for the HTTP and HTTPS proxies, SOCKS5 reply 1
    (general failure) for the SOCKS5 one. Every other connection is served as the lab proxy serves it; the refusal is in the record (``outcome`` :data:`REFUSED`). Every record carries ``at``,
    the ``time.perf_counter()`` of the moment it was written, and is kept in ``records`` as well (besides the log the proxy was given), so that the records of two proxies of one lab are read
    apart. Every tunnel that dialed its target gets an id; ``open_ids`` says which tunnels to a port have not ended."""

    _REPLY = {**dsp.Proxy._REPLY, REFUSED: 0x01}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        #: The records of this proxy only, in the order they were written (``proxy.records[n:]`` is what it recorded after the ``n``-th).
        self.records: List[Dict[str, Any]] = []
        shared = self.log

        def both(record: Dict[str, Any]) -> None:
            self.records.append(record)
            self._local.record = record     # the thread that wrote a record finds it again (the held CONNECT adds its ``held_ms`` to it)
            if shared is not None:
                shared(record)

        self.log = both
        self.accepted = 0
        self._guard = threading.Lock()
        self._refuse_port: Optional[int] = None
        self._refuse_left = 0
        self._local = threading.local()
        self._next_id = 0
        self._open: Dict[int, Set[int]] = {}
        #: The accept number of every connection (1, 2, ... in the order the accept loop took them), kept from its hand-over to a worker to the start of ``_serve``.
        self._accepted_as: Dict[Any, int] = {}
        self._accept_count = 0
        self._hold_cv = threading.Condition()
        self._hold: Optional[_Hold] = None
        #: The latest arming, kept after ``disarm_hold`` so that the count of its visit can still wait for the records of its pair.
        self._last_hold: Optional[_Hold] = None
        #: The latest arming of ``answer_after`` (None: no latency, the default).
        self._field: Optional[_Field] = None

    def answer_after(self, port: int, accept_s: float, refuse_s: float, refuse_until_first_answer: bool = False) -> _Field:
        """The latencies of a real proxy, for the CONNECTs to ``port`` that arrive from now on (SOCKS5: the reply follows the record). A CONNECT the proxy serves is answered ``accept_s`` after it arrived
        and one it refuses (SOCKS5 reply 1) ``refuse_s`` after it arrived. With ``refuse_until_first_answer`` the proxy refuses every CONNECT to ``port`` that arrives before it has sent its first answer to a
        CONNECT to ``port`` (an event, never a time window: the answer that opens the burst is the refusal of the first CONNECT, ``refuse_s`` after it); a CONNECT that arrives after it is served. Every record of
        such a CONNECT carries ``arrival`` and ``answered`` (``time.perf_counter()``), and the returned object has ``first_answer_at``. No call, no change: the lab proxy answers at once."""
        with self._guard:
            self._field = _Field(port, accept_s, refuse_s, refuse_until_first_answer)
            return self._field

    def hold_first_accepted(self, port: int, hold_s: float) -> None:
        """From now on, of the first two successful CONNECTs to ``port`` the one of the connection accepted FIRST is held ``hold_s`` seconds before its reply, and only when the second one has
        arrived (the event the hold is bound to): the first of the two to register waits for the other, at most :data:`HOLD_GUARD_S`. The record of the held CONNECT is written BEFORE its hold and carries
        ``hold_ms`` (the planned hold) from then on, and ``held_ms`` (the measured one) once the hold ended; the records of the two carry ``accept_no``, and the one that found no partner in the guard says ``hold="alone"``
        and is not held. Later CONNECTs of the arming pass untouched. ``wait_for_both_connects_recorded`` says when the records of the two are written; ``disarm_hold`` ends the arming."""
        with self._hold_cv:
            self._hold = self._last_hold = _Hold(port, hold_s)

    def disarm_hold(self) -> None:
        """End the hold (a CONNECT that waits for its partner goes on, with ``hold="disarmed"``)."""
        with self._hold_cv:
            self._hold = None
            self._hold_cv.notify_all()

    def _hand_over(self, target: Callable[..., None], *args: Any) -> None:
        if target == self._serve:
            with self._guard:
                self._accept_count += 1
                self._accepted_as[args[0]] = self._accept_count
        super()._hand_over(target, *args)

    def _hold_for(self, seconds: float) -> None:
        """The hold itself: the stimulus of the lab (a connection that is slow on purpose)."""
        time.sleep(seconds)

    def _hold_here(self, port: int) -> Tuple[Dict[str, Any], Optional[_Hold], Optional[float]]:
        """What a successful CONNECT to ``port`` adds to its record, the arming it is one of the pair of (None when it is not part of one), and the seconds its thread must hold after its record is written
        (None when it is not the held one): see :meth:`hold_first_accepted`. The wait of the first to register for its partner is here."""
        number = getattr(self._local, "number", None)
        with self._hold_cv:
            hold = self._hold
            if hold is None or hold.port != port or hold.closed or len(hold.registered) >= 2:
                return {}, None, None
            hold.registered.append(number)
            if len(hold.registered) == 1:
                self._hold_cv.wait_for(lambda: len(hold.registered) >= 2 or self._hold is not hold, HOLD_GUARD_S)
                if len(hold.registered) < 2:
                    hold.closed = True
                    return {"accept_no": number, "hold": "alone" if self._hold is hold else "disarmed"}, None, None
            else:
                self._hold_cv.notify_all()
            held, seconds = min(hold.registered), hold.hold_s
        if number == held:
            return {"accept_no": number, "hold_ms": seconds * 1000}, hold, seconds
        return {"accept_no": number}, hold, None

    def _record_dial(self, command: str, dial: dsp.Dial, port: int, atyp: Optional[int] = None, **extra: Any) -> None:
        """The record is written first (before the reply of a SOCKS5 CONNECT, which this runs ahead of), then the hold of the held CONNECT: a count of the proxy's records that is made while the hold runs already
        sees it, with ``hold_ms``, and the measured ``held_ms`` is added to that record when the hold ends."""
        hold: Optional[_Hold] = None
        seconds: Optional[float] = None
        if command == "CONNECT" and dial.outcome == dsp.OK:
            more, hold, seconds = self._hold_here(port)
            extra.update(more)
        super()._record_dial(command, dial, port, atyp, **extra)
        if hold is not None:
            with self._hold_cv:
                hold.written += 1
                if hold.written >= 2:
                    hold.recorded.set()
        if seconds is not None:
            began = time.perf_counter()
            self._hold_for(seconds)
            self._local.record["held_ms"] = (time.perf_counter() - began) * 1000
        field, arrival = getattr(self._local, "field", None), getattr(self._local, "arrival", None)
        self._local.field = None
        if command == "CONNECT" and field is not None:
            self._answer_at_the_field_latency(field, arrival, dial.outcome == REFUSED)

    def _answer_at_the_field_latency(self, field: _Field, arrival: float, refused: bool) -> None:
        """Hold the reply of a CONNECT of the arming of ``answer_after`` until its latency has passed since it arrived; the first answer of the burst sets ``field.first_answer_at`` as it is sent."""
        record = self._local.record
        record["arrival"] = arrival
        self._hold_for(max(0.0, (field.refuse_s if refused else field.accept_s) - (time.perf_counter() - arrival)))
        with self._guard:
            record["answered"] = time.perf_counter()
            if field.first_answer_at is None:
                field.first_answer_at = record["answered"]

    def wait_for_both_connects_recorded(self) -> bool:
        """Wait, at most :data:`HOLD_GUARD_S`, for the event that the records of both CONNECTs of the latest arming are written (the held one writes its record before its hold, but only after the second CONNECT has
        registered, and it races with the end of the fetch on the other tunnel). True when it happened; False when it did not (the arming found no second CONNECT, or none was armed). Works after ``disarm_hold``."""
        hold = self._last_hold
        return hold is not None and hold.recorded.wait(HOLD_GUARD_S)

    def arm(self, port: int, times: int = 1) -> None:
        """From now on the next ``times`` CONNECTs to ``port`` are refused, and every later one is served."""
        with self._guard:
            self._refuse_port = port
            self._refuse_left = times

    def open_ids(self, port: int) -> Set[int]:
        """A copy of the ids of the tunnels to ``port`` this proxy opened (a dial that worked) whose connection has not ended yet. A tunnel ends with the connection that carried it, once both ends closed, so an id that left the set after the DoH
        server closed its side means the browser closed its side too."""
        with self._guard:
            return set(self._open.get(port, ()))

    def _record(self, command: str, outcome: str, **kwargs: Any) -> None:
        super()._record(command, outcome, at=time.perf_counter(), **kwargs)

    def _serve(self, conn: Any) -> None:
        with self._guard:
            self.accepted += 1
            self._local.number = self._accepted_as.pop(conn, None)
        self._local.tunnels = []
        self._local.field = None      # a worker serves many connections: what the last one left in the thread-local state is not this one's
        try:
            super()._serve(conn)
        finally:
            with self._guard:
                for port, tunnel in self._local.tunnels:
                    self._open[port].discard(tunnel)

    def _dial(self, host: str, port: int, declared_name: bool = False) -> dsp.Dial:
        with self._guard:
            field = self._field if self._field is not None and port == self._field.port else None
            self._local.field, self._local.arrival = field, time.perf_counter()
            # the burst of the field is decided at the arrival, under the lock that the first answer takes to set its moment
            burst = field is not None and field.refuse_until_first_answer and field.first_answer_at is None
            refuse = burst or (self._refuse_port is not None and port == self._refuse_port and self._refuse_left > 0)
            if refuse and not burst:
                self._refuse_left -= 1
                if self._refuse_left == 0:
                    self._refuse_port = None
        if refuse:
            return dsp.Dial(dsp.KIND_LIT4 if dsp.address_of(host) else dsp.KIND_NAME, host, REFUSED)
        dial = super()._dial(host, port, declared_name)
        if dial.outcome == dsp.OK:
            with self._guard:
                self._next_id += 1
                self._open.setdefault(port, set()).add(self._next_id)
                self._local.tunnels.append((port, self._next_id))
        return dial


class _Pair:
    """The state of one arming of :meth:`H2SiteServer.arm_pair`: the number of the first connection accepted after it, and the event that connection sets when it has answered its first request."""

    def __init__(self) -> None:
        self.first: Optional[int] = None
        self.released = threading.Event()


class H2SiteServer:
    """A TLS site of the lab that speaks HTTP/2 only (ALPN ``h2``) and answers every GET with ``x`` (the path ``/`` exactly with the page of the lab) and the headers of the h1 site of the lab, with ONE certificate per name (``add_name``, chosen in the SNI callback), so that
    a browser never coalesces a new name onto a connection it already has to this site (same address, one certificate for the whole zone): that would give a new name DNS time with no connect, on retail too.

    ``hold_handshakes`` makes every connection accepted from then on wait before its TLS handshake (a slow server on purpose: a client that opens a new connection reads that time as its connect time, one that
    reuses a connection reads none); it is off by default. ``arm_pair`` holds every connection accepted after the first one (the first is served at once) before its TLS handshake, until the first has answered its first request (``HOLD_GUARD_S`` at most); ``disarm_pair``
    ends it. Records: ``connections`` (``conn``: accept number, ``waited``: whether it had to wait, ``guard_expired`` when the guard ended the wait), ``streams`` (``conn``, ``host``, ``path`` with its query, ``order``: the index of the stream on its connection from 0),
    and ``events``, the order the server did things in: ``("accepted", n)``, ``("handshake", n)``, ``("answered", n)``."""

    def __init__(self, ca: _lab_pki.LabCa) -> None:
        self._ca = ca
        self._lock = threading.Lock()
        self._contexts: Dict[str, ssl.SSLContext] = {}
        self._base = self._context_of("h2-default." + ZONE)
        self._base.sni_callback = self._server_name_seen
        self._pair: Optional[_Pair] = None
        self._handshake_hold_s = 0.0
        self._count = 0
        self._streams_on: Dict[int, int] = {}
        self.connections: List[Dict[str, Any]] = []
        self.streams: List[Dict[str, Any]] = []
        self.events: List[Tuple[str, int]] = []
        #: ``{n: time}``: the ``time.perf_counter()`` at which the accept loop took connection ``n`` (the clock the FakeDoh's ``sent_at`` and the lab proxies' records read). Kept apart from ``connections`` and ``events``.
        self.accepted_at: Dict[int, float] = {}
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(128)
        self.port: int = self._listener.getsockname()[1]
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _context_of(self, name: str) -> ssl.SSLContext:
        certificate, key = self._ca.leaf("h2-" + name, [name], [], None)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.set_alpn_protocols(["h2"])
        context.load_cert_chain(str(certificate), str(key))
        return context

    def add_name(self, name: str) -> None:
        """The certificate of ``name`` (and of no other name) is served to a client that asks for it."""
        context = self._context_of(name)
        with self._lock:
            self._contexts[name.lower()] = context

    def _server_name_seen(self, tls: Any, server_name: Optional[str], _context: Any) -> None:
        with self._lock:
            context = self._contexts.get((server_name or "").lower())
        if context is not None:
            tls.context = context

    def arm_pair(self) -> None:
        """From now on the first connection accepted is served at once and every later one waits for it (see the class)."""
        with self._lock:
            self._pair = _Pair()

    def disarm_pair(self) -> None:
        """End the hold; a connection that waits goes on at once."""
        with self._lock:
            pair, self._pair = self._pair, None
        if pair is not None:
            pair.released.set()

    def hold_handshakes(self, seconds: float) -> None:
        """From now on every new connection waits ``seconds`` before its TLS handshake (0 ends the hold). The record of the connection says ``hold_ms``."""
        with self._lock:
            self._handshake_hold_s = seconds

    def _hold_handshake(self, seconds: float) -> None:
        """The hold itself: the stimulus of the lab (a server that is slow on purpose)."""
        time.sleep(seconds)

    def streams_of(self, host: str) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(stream) for stream in self.streams if stream["host"] == host]

    def first_accepted_after(self, mark: int) -> Optional[float]:
        """The ``time.perf_counter()`` at which the first connection numbered above ``mark`` was accepted (``mark`` is ``len(accepted_at)`` taken before the stimulus), None when there was none."""
        with self._lock:
            times = [at for number, at in self.accepted_at.items() if number > mark]
        return min(times) if times else None

    def _accept_loop(self) -> None:
        while True:
            try:
                connection, _peer = self._listener.accept()
            except OSError:
                return
            accepted = time.perf_counter()
            with self._lock:
                self._count += 1
                number, pair = self._count, self._pair
                self.accepted_at[number] = accepted
                if pair is not None and pair.first is None:
                    pair.first = number
                    wait = None
                else:
                    wait = pair.released if pair is not None else None
                self.events.append(("accepted", number))
            threading.Thread(target=self._serve, args=(connection, number, pair, wait), daemon=True).start()

    def _serve(self, connection: socket.socket, number: int, pair: Optional[_Pair], wait: Optional[threading.Event]) -> None:
        record: Dict[str, Any] = {"conn": number, "waited": wait is not None and not wait.is_set()}
        with self._lock:
            self.connections.append(record)
        try:
            if wait is not None and not wait.wait(HOLD_GUARD_S):
                record["guard_expired"] = True
            with self._lock:
                hold_s = self._handshake_hold_s
            if hold_s:
                record["hold_ms"] = hold_s * 1000
                self._hold_handshake(hold_s)
            try:
                tls = self._base.wrap_socket(connection, server_side=True)
            except (ssl.SSLError, OSError):
                return
            with self._lock:
                self.events.append(("handshake", number))
            try:
                self._h2(tls, number, pair)
            except (OSError, ssl.SSLError):
                pass
            finally:
                tls.close()
        finally:
            connection.close()

    def _h2(self, tls: ssl.SSLSocket, number: int, pair: Optional[_Pair]) -> None:
        import h2.config
        import h2.connection
        import h2.events
        import h2.exceptions

        connection = h2.connection.H2Connection(config=h2.config.H2Configuration(client_side=False, header_encoding="utf-8"))
        connection.initiate_connection()
        tls.sendall(connection.data_to_send())
        while True:
            data = tls.recv(65536)
            if not data:
                return
            try:
                events = connection.receive_data(data)
            except h2.exceptions.ProtocolError:
                tls.sendall(connection.data_to_send())
                return
            answered = False
            for event in events:
                if isinstance(event, h2.events.RequestReceived):
                    request = dict(event.headers)
                    with self._lock:
                        order = self._streams_on.get(number, 0)
                        self._streams_on[number] = order + 1
                        self.streams.append({"conn": number, "host": request.get(":authority", "").split(":")[0], "path": request.get(":path", "/"), "order": order})
                    page = request.get(":path") == "/"      # the page of a top-level name (``Lab.new_top_level_url``); every other path is the plain answer
                    body = PAGE.encode() if page else b"x"
                    connection.send_headers(event.stream_id, [(":status", "200"), ("content-type", "text/html; charset=utf-8" if page else "text/plain"), ("content-length", str(len(body))),
                                                              ("access-control-allow-origin", "*"), ("timing-allow-origin", "*"), ("cache-control", "no-store")])
                    connection.send_data(event.stream_id, body, end_stream=True)
                    answered = True
                elif isinstance(event, h2.events.DataReceived):
                    connection.acknowledge_received_data(event.flow_controlled_length, event.stream_id)
                elif isinstance(event, h2.events.ConnectionTerminated):
                    return
            out = connection.data_to_send()
            if out:
                tls.sendall(out)
            if answered and pair is not None and pair.first == number and not pair.released.is_set():
                with self._lock:
                    self.events.append(("answered", number))
                pair.released.set()

    def close(self) -> None:
        self.disarm_pair()
        self._listener.close()


class Lab:
    """The FakeDoh, the CA, the page and the site of a test. ``delay_s`` is the time the FakeDoh holds every answer for the names of the zone (0: none). ``site_alpn`` is the list of protocols the TLS site
    (the h1 site) selects from the client's ALPN offer; by default it selects none, as it always did, and a browser that was told by an HTTPS record to connect with an ALPN needs the site to select one."""

    def __init__(self, directory: Path, delay_s: float = 0.0, site_alpn: Optional[List[str]] = None) -> None:
        self.directory = directory
        self._trust_model: Optional[Path] = None
        self.ca = _lab_pki.LabCa(directory, "dns timing CA")
        self.doh = FakeDoh({}, h2=True)
        self.doh.use_certificate(*self.ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None))
        # the HTTPS question of the connectivity check is answered with a record, as a real DoH does (see CONNECTIVITY_CHECK_NAME)
        self.doh.https_records[CONNECTIVITY_CHECK_NAME] = CONNECTIVITY_CHECK_RDATA
        if delay_s:
            # every answer for the names of the zone waits delay_s (the HTTPS-record question of a name is `_<port>._https.<name>`, which ends with the zone too)
            self.doh.delay_names[ZONE] = delay_s
        self.site_certificate = self.ca.leaf("site", ["*." + ZONE], ["127.0.0.1"], None)
        self.proxy_certificate = self.ca.leaf("proxy", [], ["127.0.0.1"], None)
        self.proxy_log: List[Dict[str, Any]] = []
        #: Every request the plain page and the TLS site of the lab answered, in order: ``{"scheme": "http" | "https", "port": the port of the server that answered, "host": the Host header, "path": the target}``.
        self.requests: List[Dict[str, Any]] = []
        self.arms: Dict[str, Dict[str, Any]] = {}
        #: The top-level names made by ``new_top_level_url`` (outside the zone), which the lab proxies resolve at the loopback.
        self._top_level: Set[str] = set()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            tls = False

            def setup(self) -> None:
                if self.tls:
                    self.request = outer.site_context.wrap_socket(self.request, server_side=True)    # the handshake is made in the thread of the connection
                super().setup()

            def do_GET(self) -> None:  # noqa: N802
                outer.requests.append({"scheme": "https" if self.tls else "http", "port": self.server.server_address[1], "host": self.headers.get("Host", ""), "path": self.path})
                body = PAGE.encode() if self.path == "/" else b"x"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8" if self.path == "/" else "text/plain")
                self.send_header("Content-Length", str(len(body)))
                for key, value in (("Access-Control-Allow-Origin", "*"), ("Timing-Allow-Origin", "*"), ("Cache-Control", "no-store")):
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        class TlsHandler(Handler):
            tls = True

        class Server(LocalServer):
            def handle_error(self, request: Any, client_address: Any) -> None:
                pass

        self.site_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.site_context.load_cert_chain(str(self.site_certificate[0]), str(self.site_certificate[1]))
        if site_alpn:
            self.site_context.set_alpn_protocols(list(site_alpn))
        self._page = Server(("127.0.0.1", 0), Handler)
        self._site = Server(("127.0.0.1", 0), TlsHandler)
        self.page_port, self.site_port = self._page.server_address[1], self._site.server_address[1]
        for server in (self._page, self._site):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        #: The h2 site of the lab (one certificate per name), at a port of its own: ``new_url(lab.h2_site.port)``.
        self.h2_site = H2SiteServer(self.ca)

    def provider_prefs(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The DoH provider of the test, for the retail browser and for ours: the FakeDoh, found at the loopback with no DNS. Loopback answers are the point of the lab, so they are allowed. ``extra`` is
        added on top (a test that gives both browsers the same TRR pref, such as a timeout); nothing is added by default."""
        prefs = {"network.trr.uri": "https://%s:%d/dns-query" % (DOH_HOST, self.doh.port), "network.trr.bootstrapAddr": "127.0.0.1", "network.trr.allow-rfc1918": True}
        prefs.update(extra or {})
        return prefs

    def trust_model(self) -> Path:
        """The files of a profile that trusts the CA of the lab (``cells.prepare_trust_model``, started with none of the prefs of the lab), made once for the lab: the retail browser of the lab and ours both start on a copy."""
        if self._trust_model is None:
            self._trust_model = cells.prepare_trust_model(retail.retail_executable(), str(self.ca.ca_pem), self.directory / "trust-model")
        return self._trust_model

    def resolve(self, name: str) -> List[Any]:
        """The names the lab proxies know: the zone, the top-level names and the DoH host, all at the loopback (the proxy of the lab never asks a resolver)."""
        name = name.lower().rstrip(".")
        return [(4, "127.0.0.1")] if name == DOH_HOST or name.endswith("." + ZONE) or name in self._top_level else []

    def page_url(self) -> str:
        return "http://127.0.0.1:%d/" % self.page_port

    def new_url(self, port: Optional[int] = None) -> str:
        """The URL of a name nobody has resolved: a new random label in the zone, which the FakeDoh answers (the A, and the HTTPS question the browser also asks for, ``_<port>._https.<name>``), at the
        h1 site of the lab or, with ``port``, at that port (the h2 site gets the certificate of the name)."""
        port = self.site_port if port is None else port
        name = "n%s.%s" % (secrets.token_hex(6), ZONE)
        for asked in (name, "_%d._https.%s" % (port, name)):
            self.doh.names[asked] = "127.0.0.1"
        if port == self.h2_site.port:
            self.h2_site.add_name(name)
        return "https://%s:%d/x" % (name, port)

    def new_top_level_url(self) -> str:
        """The URL of the page of a new site: ``https://t<hex>.test:<port of the h2 site>/``. The name is outside the zone (a site of its own by the public suffix list, as every ``<label>.test`` is), the FakeDoh
        answers it (the A, and the HTTPS question ``_<port>._https.<name>`` the browser also asks), the lab proxies resolve it, and the h2 site serves the page of the lab there with the certificate of that name."""
        port = self.h2_site.port
        name = "t%s.%s" % (secrets.token_hex(6), TOP_LEVEL_SUFFIX)
        for asked in (name, "_%d._https.%s" % (port, name)):
            self.doh.names[asked] = "127.0.0.1"
        self._top_level.add(name)
        self.h2_site.add_name(name)
        return "https://%s:%d/" % (name, port)

    def site_connects(self) -> int:
        """How many CONNECTs to the site the lab proxies served so far (the tunnels of the fetches)."""
        return len([r for r in self.proxy_log if r.get("command") == "CONNECT" and r.get("port") == self.site_port and r.get("outcome") == dsp.OK])

    def doh_records(self) -> List[Dict[str, Any]]:
        """What the lab proxies recorded for the DoH server's port: the connections of the browser's lookups, with the answer the proxy gave each."""
        return [r for r in self.proxy_log if r.get("port") == self.doh.port]

    def close(self) -> None:
        for server in (self._page, self._site):
            server.shutdown()
            server.server_close()
        self.h2_site.close()
        self.doh.close()


# ------------------------------------------------------------------------------------------------------- a visit
def visit(lab: Lab, evaluate: Callable[[str], Any], pause: Callable[[], Any], before: Optional[Callable[[], Any]] = None, proxy: Optional[LabProxy] = None) -> Dict[str, Any]:
    """One fetch of a new name. ``evaluate`` runs an expression in the page; ``pause`` is the step of the poll between two looks; ``before`` runs just before the fetch starts.

    Returns what the page read: ``{"timing": {gap, dns, connect}}`` or ``{"error": <the page's error>, "timing": <or None>}``, with ``url``, ``tunnels`` (the CONNECTs to the site this
    fetch made) and ``connections`` (the connections ``proxy`` accepted during it, None with no proxy) added. Fails the test when the fetch neither ends nor fails
    within the deadline."""
    url = lab.new_url()
    if before is not None:
        before()
    connects = lab.site_connects()
    accepted = proxy.accepted if proxy is not None else None
    evaluate("window.__visit(%s)" % json.dumps(url))
    seen: List[Any] = []

    def done() -> bool:
        seen[:] = [evaluate("window.__read(%s)" % json.dumps(url))]
        return seen[0] is not None

    if not wait_until(done, FETCH_DEADLINE_S, pause):
        pytest.fail("the fetch of %s did not end within %s s (the proxy recorded: %s)" % (url, FETCH_DEADLINE_S, seen_by_the_proxy(lab, url)), pytrace=False)
    return dict(seen[0], url=url, tunnels=lab.site_connects() - connects, connections=None if proxy is None else proxy.accepted - accepted)


def host_of(url: str) -> str:
    return url.split("://", 1)[1].rsplit(":", 1)[0]


def asked_the_https_record(lab: Lab, url: str) -> bool:
    """True when the FakeDoh received the type 65 question of the fetch of ``url``: ``_<port>._https.<name>``."""
    port = int(url.rsplit(":", 1)[1].split("/")[0])
    return bool(lab.doh.queries_for("_%d._https.%s" % (port, host_of(url)), QTYPE_HTTPS))


def pair(lab: Lab, evaluate: Callable[[str], Any], pause: Callable[[], Any]) -> Dict[str, Any]:
    """Two fetches of the same new name, started in one task of the page (``__pair``), to the h2 site of the lab, whose second connection waits for the answer of the first (``arm_pair``).

    Returns ``{"name", "urls": [u1, u2], "readings": {url: what the page read}, "streams": [the site's records of the name, in the order they arrived], "connections": [the site's records of its connections]}``.
    A fetch that failed is in ``readings`` with its ``error``. Fails the test when the two do not end within the deadline."""
    site = lab.h2_site
    base = lab.new_url(site.port)
    urls = [base + "?1", base + "?2"]
    seen: Dict[str, Any] = {}

    def done() -> bool:
        for url in urls:
            seen[url] = evaluate("window.__read(%s)" % json.dumps(url))
        return all(reading is not None for reading in seen.values())

    site.arm_pair()
    try:
        evaluate("window.__pair(%s, %s)" % (json.dumps(urls[0]), json.dumps(urls[1])))
        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the pair of fetches of %s did not end within %s s (read: %s; the site recorded: %s)" % (base, FETCH_DEADLINE_S, seen, site.streams_of(host_of(base))), pytrace=False)
    finally:
        site.disarm_pair()
    return {"name": host_of(base), "urls": urls, "readings": dict(seen), "streams": site.streams_of(host_of(base)), "connections": list(site.connections)}


def sequential_pair(lab: Lab, evaluate: Callable[[str], Any], pause: Callable[[], Any]) -> Dict[str, Any]:
    """Two fetches of the same new name to the h2 site of the lab, one after the other: the first (``?1``) is started and ends, and only then the second (``?2``) is started, so the second goes out when the
    first has opened a connection to the site and finished with it, and a browser that keeps its connections reuses that one. Nothing is held (no ``arm_pair``).

    Returns what :func:`pair` returns. A fetch that failed is in ``readings`` with its ``error``. Fails the test when a fetch does not end within the deadline."""
    site = lab.h2_site
    base = lab.new_url(site.port)
    urls = [base + "?1", base + "?2"]
    seen: Dict[str, Any] = {}
    for url in urls:
        def done(url: str = url) -> bool:
            seen[url] = evaluate("window.__read(%s)" % json.dumps(url))
            return seen[url] is not None

        evaluate("window.__visit(%s)" % json.dumps(url))
        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s did not end within %s s (the site recorded: %s)" % (url, FETCH_DEADLINE_S, site.streams_of(host_of(base))), pytrace=False)
    return {"name": host_of(base), "urls": urls, "readings": dict(seen), "streams": site.streams_of(host_of(base)), "connections": list(site.connections)}


@contextlib.contextmanager
def handshakes_held(lab: Lab, seconds: float) -> Iterator[None]:
    """The h2 site of the lab holds the TLS handshake of every new connection ``seconds`` while the block runs (see ``H2SiteServer.hold_handshakes``), and no longer after it."""
    lab.h2_site.hold_handshakes(seconds)
    try:
        yield
    finally:
        lab.h2_site.hold_handshakes(0)


def top_level_round(lab: Lab, evaluate: Callable[[str], Any], pause: Callable[[], Any], goto: Callable[[str], Any], tops: Tuple[str, str]) -> Dict[str, Any]:
    """One round of the connection-per-site measure: a new third-party name on the h2 site, fetched (``<base>?1``) from the page of the first top-level URL of ``tops`` and then (``<base>?2``) from the page of the second.

    Returns ``{"name", "fetches": [one per top-level page, in order], "problems": [what the lab did not see]}``; a fetch is ``{"path", "gap", "dns", "connect", "conn", "streams"}`` (``conn``: the number of the
    connection of the h2 site the stream came on, None when the site recorded none; ``streams``: how many streams the site recorded for the path), or has ``error`` (the page's) instead of the three numbers.
    A fetch that fails is in ``problems``, never raised. Fails the test when a fetch neither ends nor fails within the deadline."""
    base = lab.new_url(lab.h2_site.port)
    host = host_of(base)
    fetches: List[Dict[str, Any]] = []
    problems: List[str] = []
    for index, top in enumerate(tops):
        goto(top)
        url = "%s?%d" % (base, index + 1)
        evaluate("window.__visit(%s)" % json.dumps(url))
        seen: List[Any] = []

        def done(*, url=url, seen=seen) -> bool:
            seen[:] = [evaluate("window.__read(%s)" % json.dumps(url))]
            return seen[0] is not None

        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s from the page %s did not end within %s s (the site recorded: %s)" % (url, top, FETCH_DEADLINE_S, lab.h2_site.streams_of(host)), pytrace=False)
        streams = [s for s in lab.h2_site.streams_of(host) if s["path"] == "/x?%d" % (index + 1)]
        fetch: Dict[str, Any] = {"path": "/x?%d" % (index + 1), "conn": streams[0]["conn"] if streams else None, "streams": len(streams)}
        if "error" in seen[0]:
            fetch["error"] = seen[0]["error"]
            problems.append("the fetch of %s from the page %s failed: %s" % (url, top, seen[0]["error"]))
        else:
            fetch.update(seen[0]["timing"])
        if len(streams) != 1:
            problems.append("the site recorded %d stream(s) for %s, exactly one is needed" % (len(streams), fetch["path"]))
        fetches.append(fetch)
    return {"name": host, "fetches": fetches, "problems": problems}


def seen_by_the_proxy(lab: Lab, url: str) -> List[Any]:
    port = int(url.rsplit(":", 1)[1].split("/")[0])
    return [(r.get("command"), r.get("target_kind"), r.get("form"), r.get("outcome")) for r in lab.proxy_log if r.get("port") == port]


# ------------------------------------------------------------------------------------------------------- the two browsers
@contextlib.contextmanager
def _retail_driver(lab: Lab, native: bool = False, prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Any, Callable[[], Any]]]:
    """Retail Firefox 159, directly connected, resolving by DoH to the FakeDoh, on its first page: ``(driver, pause)``. With ``native`` it is given no TRR pref at all (``network.trr.mode`` stays at its
    default, and the provider is not named), so every lookup goes to the resolver of the machine, as it does for a retail user who has not turned DoH on. ``prefs`` are put on top of all of those (a test
    that restores a pref of a retail user's Firefox, or gives a timeout): none by default.

    It starts on a profile that already trusts the CA of the lab (``Lab.trust_model``), never on one that imports the CA after the start: with DoH the browser connects to the FakeDoh at start, and an import made
    meanwhile can lose against the trust cache (see ``cells.CellRetailSession``), which leaves the CA refused for the whole session."""
    given = dict(RETAIL_PREFS) if native else dict(RETAIL_PREFS, **{"network.trr.mode": 3}, **lab.provider_prefs())
    given.update(prefs or {})
    with cells.CellRetailSession(retail.retail_executable(), given, {}, trust_model=lab.trust_model(), marionette_recommended=True) as session:
        driver = retail.RetailDriver(session)

        def pause() -> None:
            driver.wait_for_timeout(50)

        yield driver, pause


@contextlib.contextmanager
def retail_page(lab: Lab, native: bool = False, prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any]]]:
    """Retail Firefox 159, directly connected, resolving by DoH to the FakeDoh (with ``native``, by the resolver of the machine: see :func:`_retail_driver`), on the page of the lab: ``(evaluate, pause)``."""
    with _retail_driver(lab, native, prefs) as (driver, pause):
        driver.goto(lab.page_url())
        yield driver.eval, pause


@contextlib.contextmanager
def retail_tab(lab: Lab, prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], Callable[[str], Any]]]:
    """Retail Firefox 159 as in :func:`retail_page`, on no page of the lab yet: ``(evaluate, pause, goto)``, ``goto(url)`` loads a top-level page in the one tab."""
    with _retail_driver(lab, prefs=prefs) as (driver, pause):
        yield driver.eval, pause, driver.goto


def _start_proxy(lab: Lab, kind: str, name: str, udp: str = dsp.UDP_BOTH) -> LabProxy:
    """A started lab proxy of ``kind``, which records into the log of the lab and into its own ``records``."""
    config = dsp.ProxyConfig(name=name, kind=PROXY_KINDS[kind], host="127.0.0.1", udp=udp,
                             cert=str(lab.proxy_certificate[0]) if kind == "https" else None, key=str(lab.proxy_certificate[1]) if kind == "https" else None)
    proxy = LabProxy(config, lab.resolve, lab.proxy_log.append)
    proxy.start()
    return proxy


@contextlib.contextmanager
def _ours(lab: Lab, kind: str, model: Path, directory: Path, own_context: bool, start: bool = True, extra_prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy, Callable[[str], Any]]]:
    """Ours launched as the product launches it behind the lab proxy of ``kind`` (the proxy is the core's, the provider is the FakeDoh's), with the page of the lab open in the default context
    (``own_context`` false) or in a new context made through the product with a proxy of its own, of the same kind (true): ``(evaluate, pause, launch proxy, proxy of the page, goto)``; both proxies are
    the launch proxy when the page is in the default context. With ``start`` false the page is not taken to the page of the lab (``goto(url)`` loads a page of the test). Every proxy is stopped after the browser ended. ``extra_prefs`` are given to the core with the provider of the lab (``Lab.provider_prefs``), after it: none by default.

    ``kind`` :data:`DIRECT` is ours with no proxy and no pref of the lab: the product's own state, which resolves with the resolver of the machine (``netwerk/dns/StealthSessionResolver.h``: a context that has no
    proxy has no TRR, the native resolver, as in retail). It has no launch proxy and no page proxy (both are None) and no context of its own."""
    direct = kind == DIRECT
    if direct and own_context:
        raise ValueError("ours with no proxy has no context of its own to give a proxy to")
    launch_proxy = None if direct else _start_proxy(lab, kind, kind)
    proxies = [] if direct else [launch_proxy]
    try:
        profile = cells.copy_trust_model(model, directory / ("profile-" + kind))
        session = EndingPlaywright(42, headless=True, proxy=None if direct else {"server": "%s://127.0.0.1:%d" % (kind, launch_proxy.port)}, humanize=False, show_cursor=False,
                                   extra_prefs=None if direct else lab.provider_prefs(extra_prefs), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
        with session as launched:
            root = launched.browser
            session._patch_new_context_defaults(root)
            if own_context:
                # The proxy of the page's context refuses UDP at once (the core measures the UDP exit of a SOCKS5 proxy of a context when it is made, and a relay that never answers would make the
                # test wait for that measurement); the page of the test makes TCP only.
                page_proxy = _start_proxy(lab, kind, kind + "-context", dsp.UDP_NONE)
                proxies.append(page_proxy)
                context = root.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, page_proxy.port)}, ignore_https_errors=True)
                page = context.new_page()
            else:
                page_proxy = launch_proxy
                page = root.new_page(ignore_https_errors=True)
            def goto(url: str) -> None:
                page.goto(url, wait_until="load", timeout=45000)

            if start:
                goto(lab.page_url())

            def pause() -> None:
                page.wait_for_timeout(50)

            yield (lambda expression: page.evaluate("() => (%s)" % expression)), pause, launch_proxy, page_proxy, goto
    finally:
        for proxy in proxies:
            proxy.stop()


@contextlib.contextmanager
def ours_page(lab: Lab, kind: str, model: Path, directory: Path, extra_prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy]]:
    """Ours behind the lab proxy of ``kind``, launched as the product launches it (the proxy is the core's, the provider is the FakeDoh's), on the page of the lab: ``(evaluate, pause, proxy)``; the proxy is None for
    :data:`DIRECT`, ours with no proxy."""
    with _ours(lab, kind, model, directory, own_context=False, extra_prefs=extra_prefs) as (evaluate, pause, proxy, _page_proxy, _goto):
        yield evaluate, pause, proxy


@contextlib.contextmanager
def ours_tab(lab: Lab, kind: str, model: Path, directory: Path, extra_prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], Callable[[str], Any], LabProxy]]:
    """Ours as in :func:`ours_page`, on no page of the lab yet: ``(evaluate, pause, goto, proxy)``, ``goto(url)`` loads a top-level page in the one tab. ``extra_prefs`` as in :func:`ours_page`: none by default."""
    with _ours(lab, kind, model, directory, own_context=False, start=False, extra_prefs=extra_prefs) as (evaluate, pause, proxy, _page_proxy, goto):
        yield evaluate, pause, goto, proxy


@contextlib.contextmanager
def ours_tab_in_a_context_of_its_own(lab: Lab, kind: str, model: Path, directory: Path) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy, Callable[[str], Any]]]:
    """Ours as in :func:`ours_page_in_a_context_of_its_own`, on no page of the lab yet: ``(evaluate, pause, P2, P1, goto)``, ``goto(url)`` loads a top-level page in the tab of the new context."""
    with _ours(lab, kind, model, directory, own_context=True, start=False) as (evaluate, pause, launch_proxy, page_proxy, goto):
        yield evaluate, pause, page_proxy, launch_proxy, goto


@contextlib.contextmanager
def ours_page_in_a_context_of_its_own(lab: Lab, kind: str, model: Path, directory: Path) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy]]:
    """Ours launched behind the lab proxy of ``kind`` (the launch proxy, P1: the browser and its background keep it), with the page of the lab in a NEW context made through the product with a lab
    proxy of the same kind of its own (P2): ``(evaluate, pause, P2, P1)``. A lookup of the page's context resolves by DoH through the proxy of that context, so P2 carries the DoH of the page's
    context and of nothing else, and what P1 carries is the browser's own."""
    with _ours(lab, kind, model, directory, own_context=True) as (evaluate, pause, launch_proxy, page_proxy, _goto):
        yield evaluate, pause, page_proxy, launch_proxy
