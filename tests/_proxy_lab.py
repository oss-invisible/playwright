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
import ipaddress
import json
import os
import secrets
import socket
import ssl
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Set, Tuple
from unittest import mock

import pytest
from invisible_core.prefs.network import ROLLOUTS

import _dualstack_cells as cells
import _dualstack_proxies as dsp
import _lab_pki
import _retail_reference as retail
from _lab_echoes import Echoes
from _doh_servers import CONNECTIVITY_CHECK_NAME, CONNECTIVITY_CHECK_RDATA, DOH_BOOTSTRAP, DOH_HOST, QTYPE_HTTPS, FakeDoh
from _lab_echo import NoRoute, route
from _socks_servers import EXIT, declare_exit, declared_exit_of, echo_source_of, forget_exit
from _servers import LocalServer
from _session_end import EndingPlaywright
from _tcp_nodelay import no_delay
from _waits import wait_until

ZONE = "dns-timing.test"
#: The path the h1 site of the lab answers with ``Connection: close``, after holding the request ``Lab.closing_hold_s``.
CLOSING_PATH = "/close"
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
    # The rollouts of Mozilla that reach the whole release channel: a user's Firefox has them on, the retail of the lab does not (no Nimbus, ``services.settings.server``). The list is the core's, never typed here.
    **{rollout.pref: rollout.value for rollout in ROLLOUTS},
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
    """The state of one arming of :meth:`LabProxy.answer_after`: the port, the two latencies, the rule of the burst, ``armed_at``, the ``time.perf_counter()`` of the arming (taken under the lock of the proxy, the
    same lock under which a CONNECT takes its ``arrival`` and the arming it belongs to, so a CONNECT whose ``arrival`` is after ``armed_at`` belongs to this arming or a later one), and ``first_answer_at``, the
    ``time.perf_counter()`` at which the proxy sent its first answer to a CONNECT of THIS arming (None before). A CONNECT is bound to the arming current at its arrival and its answer sets that arming's
    ``first_answer_at`` only, so a late answer to a CONNECT of an earlier arming never closes the burst of a later one."""

    def __init__(self, port: int, accept_s: float, refuse_s: float, refuse_until_first_answer: bool) -> None:
        self.port, self.accept_s, self.refuse_s = port, accept_s, refuse_s
        self.refuse_until_first_answer = refuse_until_first_answer
        self.armed_at = time.perf_counter()
        self.first_answer_at: Optional[float] = None


def _route_key(host: str) -> str:
    """The form a host is kept in by :meth:`LabProxy.serve_hosts`: a name in lower case with no final dot, an IP literal compressed with no brackets and no zone."""
    text = host.strip().strip("[]").split("%", 1)[0].lower().rstrip(".")
    try:
        return ipaddress.ip_address(text).compressed
    except ValueError:
        return text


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
        #: The hosts :meth:`serve_hosts` ends at a server of the lab: ``{host: ((address, port) of the server, the destination port it serves)}``. Empty by default: no host is routed.
        self._routes: Dict[str, Tuple[Tuple[str, int], int]] = {}
        #: The last number given to a record once :meth:`number_records` was called (None: the records carry no ``seq``, the default).
        self._record_seq: Optional[int] = None
        self._record_seq_lock = threading.Lock()
        #: The ``scheme://127.0.0.1:port`` this proxy declared its exit under (:meth:`declare_exit`), None while it has declared none.
        self._declared_at: Optional[str] = None

    def answer_after(self, port: int, accept_s: float, refuse_s: float, refuse_until_first_answer: bool = False) -> _Field:
        """The latencies of a real proxy, for the CONNECTs to ``port`` that arrive from now on (SOCKS5: the reply follows the record). A CONNECT the proxy serves is answered ``accept_s`` after it arrived
        and one it refuses (SOCKS5 reply 1) ``refuse_s`` after it arrived. With ``refuse_until_first_answer`` the proxy refuses every CONNECT to ``port`` that arrives before it has sent its first answer to a
        CONNECT to ``port`` (an event, never a time window: the answer that opens the burst is the refusal of the first CONNECT, ``refuse_s`` after it); a CONNECT that arrives after it is served. Every record of
        such a CONNECT carries ``arrival`` and ``answered`` (``time.perf_counter()``), and the returned object has ``first_answer_at``. No call, no change: the lab proxy answers at once."""
        with self._guard:
            self._field = _Field(port, accept_s, refuse_s, refuse_until_first_answer)
            return self._field

    @property
    def server(self) -> str:
        """The proxy as the core is given it: ``<scheme>://127.0.0.1:<port>`` (the proxy must be started)."""
        return "%s://127.0.0.1:%d" % (self.config.kind, self.port)

    def declare_exit(self, exit_ip: str = EXIT, exit_ip6: Optional[str] = None) -> None:
        """This proxy leaves from ``exit_ip`` (and ``exit_ip6`` over IPv6, when it has that family too), as ``_socks_servers.declare_exit`` writes it for every proxy of the lab that relays CONNECTs: a row of the NAT of
        the lab with a source address of its own. From then on a CONNECT (and a request of an HTTP proxy) to an echo of the core, on 443 or on 80, is carried to the echo of the lab (``_lab_echo``) from that source, which
        answers this exit, after the rules this proxy applies to any destination (a proxy that takes names only still refuses the literal of an echo; a family its policy lacks is refused). A destination that is no echo
        of the core, or an echo at another port, is what it was: refused as outside the lab, or a name the lab does not know. A host of :meth:`serve_hosts` is served as it asks. The proxy must be started. No call, no
        exit: the question of the exit is refused as any other destination outside the lab."""
        declare_exit(self.server, exit_ip, exit_ip6)
        self._declared_at = self.server

    #: As ``_socks_servers.Gateway.exit_when_closed``: the exit this proxy had declared when it was stopped.
    exit_when_closed: Optional[str] = None

    def stop(self) -> List[str]:
        if self._declared_at is not None:
            self.exit_when_closed = declared_exit_of(self._declared_at)
            forget_exit(self._declared_at)
            self._declared_at = None
        return super().stop()

    def serve_hosts(self, hosts: Iterable[str], at: Tuple[str, int], port: int) -> None:
        """From now on a CONNECT (and a request of an HTTP proxy) to ``port`` of each of ``hosts``, names and IP literals, is served by dialling ``at`` (the address and port of a server of the lab, on loopback) in place of the host, and
        is recorded as a request to the host. A literal is made a destination the proxy may serve (``networks``) and nothing else of its network is: a request to the literal at another port is refused (``refused_outside_lab``) and
        never dialled; a name at another port is a name the lab does not know. A proxy that takes names only still refuses a literal before it dials (``names_only``). No call, no host routed."""
        for host in hosts:
            key = _route_key(host)
            with self._guard:
                self._routes[key] = (at, port)
            if dsp.address_of(key) is not None:
                self.networks = self.networks + (ipaddress.ip_network(key),)

    def number_records(self) -> None:
        """From now on every record carries ``seq``, a whole number that grows by one with each record and each :meth:`mark`, as ``_proxy_requests_beyond_stock`` reads the birth of a run. No call, no ``seq``."""
        with self._record_seq_lock:
            if self._record_seq is None:
                self._record_seq = 0

    def mark(self, name: str) -> None:
        """Write the ``MARK`` record ``name`` (``{"command": "MARK", "mark": name, "seq": n}``) into the records: the records with a lower ``seq`` came before it. Needs :meth:`number_records`."""
        self.log({"proxy": self.config.name, "command": "MARK", "mark": name, "seq": self._next_record_seq(), "at": time.perf_counter()})

    def _next_record_seq(self) -> int:
        with self._record_seq_lock:
            assert self._record_seq is not None, "number_records() was not called: a record has no seq to be given"
            self._record_seq += 1
            return self._record_seq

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
        sees it, with ``hold_ms``, and the measured ``held_ms`` is added to that record when the hold ends. ``upstream_port`` is the port the connection to the destination left from, by which a server of the lab says
        which tunnel it answered."""
        if dial.upstream is not None:
            extra["upstream_port"] = dial.upstream.getsockname()[1]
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
        if self._record_seq is not None:
            kwargs["seq"] = self._next_record_seq()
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
        routed = self._routes.get(_route_key(host))
        if routed is not None:
            dial = self._dial_routed(host, port, declared_name, *routed)
        else:
            dial = self._dial_echo(host, port, declared_name) or super()._dial(host, port, declared_name)
        if dial.outcome == dsp.OK:
            with self._guard:
                self._next_id += 1
                self._open.setdefault(port, set()).add(self._next_id)
                self._local.tunnels.append((port, self._next_id))
        return dial

    def _dial_echo(self, host: str, port: int, declared_name: bool) -> Optional[dsp.Dial]:
        """The Dial of the question of the exit (a destination of the echo of the core, ``_lab_echo.is_destination``) when this proxy declared its exit (:meth:`declare_exit`), None for any other request (the proxy
        judges it as it always did). The destination is judged as a host of :meth:`serve_hosts` is, and the connection goes to the echo of the lab from the source address of this proxy, so that the echo reads the exit it declared. An
        echo of a family the exit has not is a name without an address (SOCKS5 reply 4, HTTP 502)."""
        source = echo_source_of(self.server) if self._declared_at is not None else None
        if source is None:
            return None
        try:
            target = route(source, host, port)
        except NoRoute:
            literal = dsp.address_of(host)
            return dsp.Dial(dsp.KIND_NAME if literal is None or declared_name else dsp.kind_of(literal[0]), host, dsp.NO_ADDRESS)
        return None if target is None else self._dial_routed(host, port, declared_name, target, port, source)

    def _dial_routed(self, host: str, port: int, declared_name: bool, at: Tuple[str, int], served: int, source: Optional[str] = None) -> dsp.Dial:
        """The Dial of a host of :meth:`serve_hosts`: the destination is named as the request names it (a name, or an address; an address in an ATYP 3 is a name, as in ``Proxy._candidates``), and the connection goes to ``at``, loopback, when the
        request is for the port the server serves, bound to ``source`` (an address of 127.0.0.0/8) when it is given. The literal of the request is never dialled."""
        literal = dsp.address_of(host)
        kind = dsp.KIND_NAME if literal is None or declared_name else dsp.kind_of(literal[0])
        if port != served:
            return dsp.Dial(kind, host, dsp.OUTSIDE_LAB if literal is not None and not declared_name else dsp.NO_ADDRESS)
        if literal is not None and not declared_name and literal[0] not in dsp.preference(self.config.policy):
            return dsp.Dial(kind, host, dsp.FAMILY_NOT_ALLOWED)
        sock = socket.socket(socket.AF_INET)
        try:
            no_delay(sock)
            sock.settimeout(dsp.CONNECT_SECONDS)
            if source is not None:
                sock.bind((source, 0))      # the echo reads who asks from the source of the connection (``_lab_echo``)
            sock.connect(at)
            sock.settimeout(None)
            with self._lock:
                self._upstream_peers.add(tuple(sock.getsockname()[:2]))
        except OSError as failure:
            sock.close()
            return dsp.Dial(kind, host, dsp.CONNECT_FAILED, detail=type(failure).__name__)
        return dsp.Dial(kind, host, dsp.OK, family=4, upstream=sock)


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

    def streams_on(self, number: int) -> List[Dict[str, Any]]:
        """The streams the site recorded on connection ``number``, in the order they arrived."""
        with self._lock:
            return [dict(stream) for stream in self.streams if stream["conn"] == number]

    def streams_of(self, host: str) -> List[Dict[str, Any]]:
        with self._lock:
            return [dict(stream) for stream in self.streams if stream["host"] == host]

    def accepted_time(self, number: int) -> Optional[float]:
        """The ``time.perf_counter()`` at which the accept loop took connection ``number``, None for a number it never took."""
        with self._lock:
            return self.accepted_at.get(number)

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
        # PROBE: with ``settings_delay_ms`` set, the SETTINGS of the server go out that long after the first bytes of the client (the event), else at once, as before.
        # ``h2_trace[number]``: the frames of the client, each with the moment its bytes were read; ``h2_sent[number]``: the moment the SETTINGS of the server went out.
        import time
        from _wire_capture import FrameTap
        born = time.perf_counter()
        tap = FrameTap()
        trace = self.__dict__.setdefault("h2_trace", {}).setdefault(number, [])
        sent = self.__dict__.setdefault("h2_sent", {})
        delay = getattr(self, "settings_delay_ms", None)
        if delay is None:
            tls.sendall(connection.data_to_send())
            sent[number] = (time.perf_counter() - born) * 1000
        while True:
            data = tls.recv(65536)
            if not data:
                return
            now = (time.perf_counter() - born) * 1000
            for record in tap.feed(data):
                trace.append((record["type"], tuple(record["flags"]), now))
            if number not in sent:
                time.sleep(delay / 1000.0)
                tls.sendall(connection.data_to_send())
                sent[number] = (time.perf_counter() - born) * 1000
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
                    # PROBE: the answer to /go/<pre-preface|pre-ack>/<last connection> is the EVENT the page starts its request on: it goes out when a newer connection has sent its preface (or its ACK).
                    if request.get(":path", "").startswith("/go/"):
                        import time
                        _, _, kind, last = request[":path"].split("/")
                        end = time.monotonic() + 5.0
                        found = None
                        while found is None and time.monotonic() < end:
                            for other, frames in list(self.h2_trace.items()):
                                if other > int(last) and any(f[0] == "SETTINGS" and (kind == "pre-preface" or "ACK" in f[1]) for f in list(frames)):
                                    found = other
                                    break
                            time.sleep(0.0005)
                        self.__dict__.setdefault("h2_go", {})[int(last)] = found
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
        self.closing_hold_s = 0.0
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
                closing = self.path.startswith(CLOSING_PATH)
                if closing:
                    time.sleep(outer.closing_hold_s)          # a named delay of the site: how long it keeps the connection before the answer that ends it
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8" if self.path == "/" else "text/plain")
                self.send_header("Content-Length", str(len(body)))
                if closing:
                    self.send_header("Connection", "close")          # the handler of the standard library closes the connection after this answer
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

    def echo_trust(self) -> Path:
        """The file ``REQUESTS_CA_BUNDLE`` names for a launch of ours behind a lab proxy: what the core verifies its own requests against, the echo of the lab (the question of the exit, which the proxy carries to
        ``_lab_echo``) and, for an HTTPS proxy, the proxy itself, whose certificate is a leaf of the CA of this lab. It holds the bundle of the echo (the CA of the echo joined to ``certifi``) and the CA of this lab; made once."""
        import _lab_echo

        path = self.directory / "lab-echo-trust.pem"
        if not path.exists():
            path.write_bytes(_lab_echo.current().bundle.read_bytes() + b"\n" + self.ca.ca_pem.read_bytes())
        return path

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

    Returns ``{"name", "fetches": [one per top-level page, in order], "problems": [what the lab did not see]}``; a fetch is ``{"path", "gap", "dns", "connect", "conn", "streams", "accepted_ms", "earlier_streams",
    "proxy"}`` (``conn``: the number of the connection of the h2 site the stream came on, None when the site recorded none; ``streams``: how many streams the site recorded for the path), or has ``error`` (the page's)
    instead of the three numbers. The last three say whether the connection was open before the page asked for the fetch, on the one clock of the lab (``time.perf_counter()``, the one of ``H2SiteServer.accepted_at``
    and of the ``at`` of the records of the lab proxies), taken as ``visit_at`` just before the page is told to fetch: ``accepted_ms`` is ``(accepted_at[conn] - visit_at)`` in ms, negative when the site had already
    accepted the connection before the request of the fetch (None when the site recorded no stream); ``earlier_streams`` is the ``"host path"`` of every stream the site recorded on that connection before the stream of the
    fetch; ``proxy`` is one ``{"ms", "command", "target", "outcome"}`` for every CONNECT a lab proxy recorded to the port of the h2 site since the round began (none in the arm with no proxy), ``ms`` being its ``at`` (the
    moment the record was written, after the proxy dialed) minus ``visit_at``. A record of the proxy with no time is a problem of the lab.
    A fetch that fails is in ``problems``, never raised. Fails the test when a fetch neither ends nor fails within the deadline."""
    base = lab.new_url(lab.h2_site.port)
    host = host_of(base)
    fetches: List[Dict[str, Any]] = []
    problems: List[str] = []
    begun = len(lab.proxy_log)
    for index, top in enumerate(tops):
        goto(top)
        url = "%s?%d" % (base, index + 1)
        visit_at = time.perf_counter()
        evaluate("window.__visit(%s)" % json.dumps(url))
        seen: List[Any] = []

        def done(*, url=url, seen=seen) -> bool:
            seen[:] = [evaluate("window.__read(%s)" % json.dumps(url))]
            return seen[0] is not None

        if not wait_until(done, FETCH_DEADLINE_S, pause):
            pytest.fail("the fetch of %s from the page %s did not end within %s s (the site recorded: %s)" % (url, top, FETCH_DEADLINE_S, lab.h2_site.streams_of(host)), pytrace=False)
        streams = [s for s in lab.h2_site.streams_of(host) if s["path"] == "/x?%d" % (index + 1)]
        fetch: Dict[str, Any] = {"path": "/x?%d" % (index + 1), "conn": streams[0]["conn"] if streams else None, "streams": len(streams)}
        accepted = lab.h2_site.accepted_time(fetch["conn"]) if streams else None
        fetch["accepted_ms"] = None if accepted is None else (accepted - visit_at) * 1000
        fetch["earlier_streams"] = ["%s %s" % (s["host"], s["path"]) for s in lab.h2_site.streams_on(fetch["conn"]) if s["order"] < streams[0]["order"]] if streams else []
        fetch["proxy"] = []
        for record in list(lab.proxy_log[begun:]):
            if record.get("command") == "CONNECT" and record.get("port") == lab.h2_site.port:
                if record.get("at") is None:
                    problems.append("a record of a lab proxy to the h2 site has no time (its CONNECT to %s)" % record.get("target"))
                    continue
                fetch["proxy"].append({"ms": (record["at"] - visit_at) * 1000, "command": record.get("command"), "target": record.get("target"), "outcome": record.get("outcome")})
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
def _retail_driver(lab: Lab, native: bool = False, prefs: Optional[Dict[str, Any]] = None, profile_model: Optional[Path] = None) -> Iterator[Tuple[Any, Callable[[], Any]]]:
    """Retail Firefox 159, directly connected, resolving by DoH to the FakeDoh, on its first page: ``(driver, pause)``. With ``native`` it is given no TRR pref at all (``network.trr.mode`` stays at its
    default, and the provider is not named), so every lookup goes to the resolver of the machine, as it does for a retail user who has not turned DoH on. ``prefs`` are put on top of all of those (a test
    that restores a pref of a retail user's Firefox, or gives a timeout): none by default.

    It starts on a profile that already trusts the CA of the lab (``Lab.trust_model``), never on one that imports the CA after the start: with DoH the browser connects to the FakeDoh at start, and an import made
    meanwhile can lose against the trust cache (see ``cells.CellRetailSession``), which leaves the CA refused for the whole session.

    ``profile_model`` (none by default: the profile is new, from the trust model of the lab) is the copy of a profile that a retail browser of this lab has already run and left by a clean quit: it is copied into the profile of
    this launch, so the browser comes back as a user's does, with what the first run saved (a login). It holds the files that trust the CA (the first run started from the trust model), and the trust model is NOT copied over it: its
    ``key4.db`` would replace the one whose key encrypts the saved logins."""
    given = dict(RETAIL_PREFS) if native else dict(RETAIL_PREFS, **{"network.trr.mode": 3}, **lab.provider_prefs())
    given.update(prefs or {})
    if profile_model is None:
        session = cells.CellRetailSession(retail.retail_executable(), given, {}, trust_model=lab.trust_model(), marionette_recommended=True)
    else:
        session = cells.CellRetailSession(retail.retail_executable(), given, {}, profile_model=profile_model, marionette_recommended=True)
    with session as session:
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
def stock_page(lab: Lab, kind: str) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy]]:
    """Retail Firefox 159 with its default prefs behind a lab proxy of ``kind``, the reference for the outcome of a cell of ours behind the same proxy: ``(evaluate, pause, proxy)``, on the page of the lab. The proxy is
    started for it (UDP both, as :func:`_start_proxy` makes it) and stopped after the browser ended; the browser is given :data:`RETAIL_PREFS`, no TRR pref (its lookups are the resolver's, as for a user who has not turned DoH on) and
    the prefs of the road a user's proxy settings write (``cells.retail_road_prefs``)."""
    proxy = _start_proxy(lab, kind, "stock-" + kind)
    try:
        road = cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port})
        with _retail_driver(lab, native=True, prefs=road) as (driver, pause):
            driver.goto(lab.page_url())
            yield driver.eval, pause, proxy
    finally:
        proxy.stop()


@contextlib.contextmanager
def retail_tab(lab: Lab, prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], Callable[[str], Any]]]:
    """Retail Firefox 159 as in :func:`retail_page`, on no page of the lab yet: ``(evaluate, pause, goto)``, ``goto(url)`` loads a top-level page in the one tab."""
    with _retail_driver(lab, prefs=prefs) as (driver, pause):
        yield driver.eval, pause, driver.goto


def _start_proxy(lab: Lab, kind: str, name: str, udp: str = dsp.UDP_BOTH, names_only: bool = False, credentials: Optional[Tuple[str, str]] = None, exit_ip: Optional[str] = EXIT) -> LabProxy:
    """A started lab proxy of ``kind``, which records into the log of the lab and into its own ``records``. With ``names_only`` (``http`` and ``socks5`` only) it takes a destination by name and refuses an address
    (``ProxyConfig.names_only`` of ``_dualstack_proxies``); a caller that does not pass it gets the proxy it always got. With ``credentials`` (``(user, password)``, HTTP Basic or SOCKS5 RFC 1929) the proxy asks for them: no ``credentials``, no demand.
    It declares its exit, ``exit_ip`` (:meth:`LabProxy.declare_exit`): the question of the exit that a launch of ours puts to it crosses it to the echo of the lab, which
    answers that exit; with ``exit_ip`` None it declares none and refuses the question as any destination outside the lab."""
    config = dsp.ProxyConfig(name=name, kind=PROXY_KINDS[kind], host="127.0.0.1", udp=udp, names_only=names_only,
                             user=credentials[0] if credentials else None, password=credentials[1] if credentials else None,
                             cert=str(lab.proxy_certificate[0]) if kind == "https" else None, key=str(lab.proxy_certificate[1]) if kind == "https" else None)
    proxy = LabProxy(config, lab.resolve, lab.proxy_log.append)
    proxy.start()
    if exit_ip is not None:
        proxy.declare_exit(exit_ip)
    return proxy


def _trust_of(directory: Path, echoes: Echoes, lab: Lab) -> Path:
    """The file the core is given to trust (``REQUESTS_CA_BUNDLE``) when the question of its exit goes through the proxy to the echoes: the authority of the echoes, which signed their certificate, and the authority of the lab, which signed
    the certificate of an HTTPS proxy (the core verifies the proxy it talks to with the same file). Written in ``directory``."""
    bundle = directory / "trust-of-the-exit-question.pem"
    bundle.write_bytes(echoes.bundle.read_bytes().rstrip(b"\n") + b"\n" + Path(str(lab.ca.ca_pem)).read_bytes())
    return bundle


def ours_profile(directory: Path, kind: str) -> Path:
    """The profile directory ours is launched on behind a proxy of ``kind`` (``_ours``): the files the core wrote there (``user.js``) are read from it while the session runs."""
    return directory / ("profile-" + kind)


@contextlib.contextmanager
def _ours(lab: Lab, kind: str, model: Path, directory: Path, own_context: bool, start: bool = True, extra_prefs: Optional[Dict[str, Any]] = None, credentials: Optional[Tuple[str, str]] = None, echoes: Optional[Echoes] = None,
          routes: Optional[Callable[[LabProxy], None]] = None, before_context: Optional[Callable[[LabProxy], Any]] = None, exit_ip: Optional[str] = EXIT, udp_stun_servers: Optional[List[str]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy, Callable[[str], Any]]]:
    """Ours launched as the product launches it behind the lab proxy of ``kind`` (the proxy is the core's, the provider is the FakeDoh's), with the page of the lab open in the default context
    (``own_context`` false) or in a new context made through the product with a proxy of its own, of the same kind (true): ``(evaluate, pause, launch proxy, proxy of the page, goto)``; both proxies are
    the launch proxy when the page is in the default context. With ``start`` false the page is not taken to the page of the lab (``goto(url)`` loads a page of the test). Every proxy is stopped after the browser ended. ``extra_prefs`` are given to the core with the provider of the lab (``Lab.provider_prefs``), after it: none by default. ``credentials`` (``(user, password)``): the launch proxy asks for them and the core is given them with the proxy (the context proxy of ``own_context`` asks for none); none by default. ``echoes`` (:class:`_lab_echoes.Echoes`): the launch proxy ends the CONNECTs to port 443 of the echo names and literals at the echoes BEFORE the launch, and the core is given
    the authority of the echoes (and the one of the lab, which signed the certificate of an HTTPS proxy) as ``REQUESTS_CA_BUNDLE`` for the length of the session, so the question of the exit of the launch (``invisible_core._geo``) goes through the
    proxy and is answered by an echo, and nothing of it is replaced; with ``echoes`` the proxies declare no exit (``exit_ip`` is not used) and the launch names no zone and no language; none by default: the proxies declare ``exit_ip``, as below. ``routes`` (called with the launch proxy before the launch, as ``echoes`` is served): what a test asks of the proxy before the browser exists, such as ``LabProxy.serve_hosts`` to end the CONNECTs to the DoH provider of the test at the FakeDoh of the lab; none by default. With ``own_context``, ``before_context(proxy of the page)`` is called once the proxy of the page is started and before the context is made (None: nothing), for a test that arms the proxy from the birth of the context.

    ``kind`` :data:`DIRECT` is ours with no proxy and no pref of the lab: the product's own state, which resolves with the resolver of the machine (``netwerk/dns/StealthSessionResolver.h``: a context that has no
    proxy has no TRR, the native resolver, as in retail). It has no launch proxy and no page proxy (both are None) and no context of its own.

    ``exit_ip`` is the exit both proxies declare (:func:`_start_proxy`): the core measures it through them. None: they declare none and refuse the question of the exit, so the road is not measured.
    ``udp_stun_servers`` are the STUN servers the core measures the UDP exit of a SOCKS5 proxy with (``"ip:port"``): None, the defaults of the core, which no relay of the lab carries (the measurement of the relay ends ``unmeasured`` at the end of its schedule and the road is
    declared ``none``); a STUN server of the lab that the relay reaches (``_socks_servers.FakeStun`` on loopback, answering the exit the proxy declared) makes the road of the relay ``coherent``, and the core declares ``whole``."""
    direct = kind == DIRECT
    if direct and own_context:
        raise ValueError("ours with no proxy has no context of its own to give a proxy to")
    # With ``echoes`` the proxy declares no exit: the echoes the test passed answer the question, routed at them (``Echoes.served_by``), and the launch is as the cell that passed them always had it.
    declared_exit = None if echoes is not None else exit_ip
    launch_proxy = None if direct else _start_proxy(lab, kind, kind, credentials=credentials, exit_ip=declared_exit)
    proxies = [] if direct else [launch_proxy]
    try:
        profile = cells.copy_trust_model(model, ours_profile(directory, kind))
        if echoes is not None:
            if direct:
                raise ValueError("ours with no proxy has no launch proxy to carry the question of its exit to the echoes")
            echoes.served_by(launch_proxy)
            bundle = _trust_of(directory, echoes, lab)
        else:
            # The exit of the launch and of the context is MEASURED through the proxy (``measure_exit``): the question crosses it to the echo of the lab, and ``REQUESTS_CA_BUNDLE`` is the authority that echo and, for an HTTPS proxy,
            # the proxy itself answer under. The zone and the language are the session's own parameters, as in every launch of the tests that names them.
            bundle = lab.echo_trust()
        if routes is not None:
            if direct:
                raise ValueError("ours with no proxy has no launch proxy to route")
            routes(launch_proxy)
        measured = {} if echoes is not None else {"timezone": "America/New_York", "locale": "en-US"}
        session = EndingPlaywright(42, headless=True, proxy=None if direct else dict({"server": "%s://127.0.0.1:%d" % (kind, launch_proxy.port)}, **({"username": credentials[0], "password": credentials[1]} if credentials else {})), humanize=False, show_cursor=False,
                                   udp_stun_servers=udp_stun_servers, **measured,
                                   extra_prefs=None if direct else lab.provider_prefs(extra_prefs), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(bundle)}))
            launched = stack.enter_context(session)
            root = launched.browser
            session._patch_new_context_defaults(root)
            if own_context:
                # The proxy of the page's context refuses UDP at once (the core measures the UDP exit of a SOCKS5 proxy of a context when it is made, and a relay that never answers would make the
                # test wait for that measurement); the page of the test makes TCP only.
                page_proxy = _start_proxy(lab, kind, kind + "-context", dsp.UDP_NONE, exit_ip=declared_exit)
                proxies.append(page_proxy)
                if before_context is not None:
                    before_context(page_proxy)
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
def ours_page(lab: Lab, kind: str, model: Path, directory: Path, extra_prefs: Optional[Dict[str, Any]] = None, exit_ip: Optional[str] = EXIT) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy]]:
    """Ours behind the lab proxy of ``kind``, launched as the product launches it (the proxy is the core's, the provider is the FakeDoh's), on the page of the lab: ``(evaluate, pause, proxy)``; the proxy is None for
    :data:`DIRECT`, ours with no proxy. The proxy declares the exit ``exit_ip`` and the core measures it through the proxy (:func:`_start_proxy`); with ``exit_ip`` None the proxy declares none, refuses every echo, and the road of the
    launch is not measured (every form ``unmeasured``)."""
    with _ours(lab, kind, model, directory, own_context=False, extra_prefs=extra_prefs, exit_ip=exit_ip) as (evaluate, pause, proxy, _page_proxy, _goto):
        yield evaluate, pause, proxy


@contextlib.contextmanager
def ours_tab(lab: Lab, kind: str, model: Path, directory: Path, extra_prefs: Optional[Dict[str, Any]] = None, credentials: Optional[Tuple[str, str]] = None, echoes: Optional[Echoes] = None,
             routes: Optional[Callable[[LabProxy], None]] = None, udp_stun_servers: Optional[List[str]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], Callable[[str], Any], LabProxy]]:
    """Ours as in :func:`ours_page`, on no page of the lab yet: ``(evaluate, pause, goto, proxy)``, ``goto(url)`` loads a top-level page in the one tab. ``extra_prefs`` as in :func:`ours_page`: none by default. ``credentials``, ``echoes``, ``routes`` and ``udp_stun_servers`` as in :func:`_ours`: none by default."""
    with _ours(lab, kind, model, directory, own_context=False, start=False, extra_prefs=extra_prefs, credentials=credentials, echoes=echoes, routes=routes, udp_stun_servers=udp_stun_servers) as (evaluate, pause, proxy, _page_proxy, goto):
        yield evaluate, pause, goto, proxy


@contextlib.contextmanager
def ours_tab_in_a_context_of_its_own(lab: Lab, kind: str, model: Path, directory: Path, before_context: Optional[Callable[[LabProxy], Any]] = None) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy, Callable[[str], Any]]]:
    """Ours as in :func:`ours_page_in_a_context_of_its_own`, on no page of the lab yet: ``(evaluate, pause, P2, P1, goto)``, ``goto(url)`` loads a top-level page in the tab of the new context.
    ``before_context(P2)`` is called with P2 started and the context not yet made (None: nothing), so a test can arm P2 for everything the browser asks it from the birth of the context."""
    with _ours(lab, kind, model, directory, own_context=True, start=False, before_context=before_context) as (evaluate, pause, launch_proxy, page_proxy, goto):
        yield evaluate, pause, page_proxy, launch_proxy, goto


@contextlib.contextmanager
def ours_page_in_a_context_of_its_own(lab: Lab, kind: str, model: Path, directory: Path) -> Iterator[Tuple[Callable[[str], Any], Callable[[], Any], LabProxy, LabProxy]]:
    """Ours launched behind the lab proxy of ``kind`` (the launch proxy, P1: the browser and its background keep it), with the page of the lab in a NEW context made through the product with a lab
    proxy of the same kind of its own (P2): ``(evaluate, pause, P2, P1)``. A lookup of the page's context resolves by DoH through the proxy of that context, so P2 carries the DoH of the page's
    context and of nothing else, and what P1 carries is the browser's own."""
    with _ours(lab, kind, model, directory, own_context=True) as (evaluate, pause, launch_proxy, page_proxy, _goto):
        yield evaluate, pause, page_proxy, launch_proxy
