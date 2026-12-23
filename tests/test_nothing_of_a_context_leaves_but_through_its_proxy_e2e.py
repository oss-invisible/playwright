"""E2E: nothing a context's page makes the browser do arrives at a server except through the proxy of that context (the behavioural half of the
class gate; the static half is the ledger of birth points in the series).

The class. A page can make the browser open a socket, send a datagram or ask a name through code that was written for the browser, not for the
page: an ICE agent, an OCSP fetch, a DNS prefetch. Each such road picks its proxy and its resolver from the user context of its request, and a
request made with the default attributes or the system principal leaves OUTSIDE the proxy of the context it came from. Two were found one at a
time (the TCP socket of a TURN server's name, the OCSP request); this file holds the class, one probe per road.

The lab, with nothing but this host:

* the session has NO proxy (the default context is the machine's own network) and ONE context has a proxy of its own: the only proxy there is;
* a WITNESS (``_witness.Witness``) stands at an address of this host (``this_host_address``: no root, no address added to ``lo``, so the lab is
  the same on every host). No proxy of the test forwards to it: the SOCKS5 gateways refuse a CONNECT past loopback and relay no datagram, the HTTP
  proxy answers 403. So whatever the witness hears came from the browser, direct;
* every name a probe uses is ``<case>-<nonce>.test`` (or ``.local``) and the FakeDoh answers it with the witness's address: a name that is looked
  up by the DoH through the proxy leads to a CONNECT to the witness's address AT THE GATEWAY, listed there; a name looked up any other way is
  seen by the sink (``_egress_sink.py``): the engine's own log (``getaddrinfo`` calls, and the user context of each lookup) on every system, the
  resolver trap too where it runs (Linux, root);
* a probe is one mechanism of a page: ``fetch``, ``WebSocket``, ``stun:`` and ``turn:`` over UDP, ``turn:`` and ``turns:`` over TCP, each by NAME,
  by IP, and (``.local``) by a name the engine excludes from the DoH; behind SOCKS5 and behind an HTTP proxy where the road differs.

What each case asserts (``_egress_sink.EgressSink``): the witness heard nothing, the watcher saw no connection to it, no name of the probe was
looked up natively, none was looked up in user context 0, and the work WAS done (the DoH asked the name by the gateway of the context only, and
the gateway or the proxy was handed the target, in the road its proxy has for it, see below). The controls make the green mean something: the same probe by IP with NO proxy IS heard by the
witness, and a name looked up natively IS seen by the native sink.

The ``-he`` cases run the same probes with Happy Eyeballs switched on: the road of Happy Eyeballs (its A, AAAA and HTTPS lookups and its TCP attempts) must go
through the proxy of the context exactly like the road without it, with the same assertions. Behind an HTTP proxy it stays off and the road of a TURN server stays the CONNECT
to the address.

The road of a plain-text ``http://`` probe behind an HTTP proxy is the one the engine chooses for that proxy from the road the core put on the wire for it
(``juggler/SessionRoute.js`` ``tunnelFlagFor``): a CONNECT where ``forms.port_80`` is ``accepted``, the GET in absolute form of Mozilla (``netwerk/protocol/http/
nsHttpConnectionInfo.cpp``, which names ``host:port`` to the proxy and does not resolve the name) anywhere else, as a retail Firefox does; ``_doh_servers.plain_http_road``
reads it. A ``fetch`` case behind an HTTP proxy says its road in its id (``Case.port_80``, ``-port80-accepted`` or ``-port80-refused``) and the lab PRODUCES it: the
measurement of the core is the real one, through the proxy of the case (the question behind a proxy is the real request of the session's ``_lab_egress.DeclaredExit``), and the proxy either carries the twin of its probes
to port 80 or refuses every CONNECT to it (``HttpProxy(tunnels_port_80=...)``), so the core declares the form the case names, which the test reads back from the wire
before it judges anything. On the CONNECT road the proxy must be handed the CONNECT as before; on the other it must be handed a GET in absolute form naming ``host:port``,
no CONNECT to that name or to its address at that port, and no DoH question outside the proxy (the case asks for no question through it; whether the session asks the name through the proxy is the difference the matrix measures and declares, CHANGELOG.md, "Known limits" of 77.65.0, the lookup of every name through the proxy). The rest of the cases keep the measurement the
session declares (``_hermetic_session``): the road of a TURN server is a tunnel on either.

Expected, case by case, on the published engine firefox-63 and on firefox-64 (the tree with the TURN-by-name fix): ``EXPECTED``, below. Nothing
here is skipped or marked as an expected failure: a case that is red on firefox-63 is red there, and says which road it is.

The window of a torn-down document (defect B3). A PeerConnection built from ``W.RTCPeerConnection``, where ``W`` is the window of an iframe that
was removed or of a popup that was closed, had NO proxy config on the engine firefox-63: its sockets were plain (direct UDP and TCP from the host)
and its ICE server names were resolved in the default context. ``WINDOW_CASES`` makes that window two ways (a detached iframe, a closed popup) behind
SOCKS5 and behind an HTTP proxy and builds the PeerConnection with a STUN and a TURN-over-TCP server named by name; ``CONTROL_CASES`` builds the
same PeerConnection from an ATTACHED iframe of the same page (proof that the lab sees the PeerConnection of a sub-window at all). A dead window may
refuse to build a PeerConnection, or build one that never gathers: that passes the egress assertions (nothing left) but is never hidden, the test
prints which one happened (``DEAD-WINDOW`` line) and records it as the property ``dead_window_outcome``. ``EXPECTED_WINDOW`` says what each case does
on firefox-63 (red: the direct UDP/TCP is heard by the witness, the names are looked up natively or in user context 0) and on firefox-64 (green).

Two contexts alive at once. Two contexts of ONE browser, each with its OWN proxy and its OWN FakeDoh (a different zone: the name of the other context is
unknown to it), each with a PeerConnection whose TURN server is given by a DIFFERENT name over TCP (the name of A at the port of witness A, the name of
B at the port of witness B, both witnesses at the address of this host: the PORT of a CONNECT says which context's TURN it was). Each name must reach
only the DoH of its own context through its own proxy, no name the machine's resolver, each TURN CONNECT only the proxy of its context, and nothing the
witnesses direct. Behind SOCKS5 it is RED on firefox-63 (the TURN names are resolved by the machine, as ``turn_tcp-name-socks5``) and green on
firefox-64; behind an HTTP proxy the tunnel goes to the address the browser resolved (a name is resolved by the DoH of the context through its proxy, and the
CONNECT names that address, ``network/doh/FEATURE.md`` of the series), so each CONNECT must name the address the DoH of ITS context answered for the name, at
the port of its witness, and only at the proxy of that context (as ``turn_tcp-name-http``). ``EXPECTED_TWO``.

The Windows sink is ``_egress_sink.native_lookup_names``, the same function as on Linux: the engine's own log (the getaddrinfo lines are in the
parent process's file under the sandbox of both systems, run 43574494194), with ``test_the_native_sink_hears_a_native_lookup`` as its positive
control on both. The suite runs on Linux and on Windows.

The OCSP request of a trusted page. A page whose TLS certificate names an OCSP responder (Authority Information Access) makes the PARENT fetch that
URL, with the system principal. The lab holds a CA the engine trusts (``_lab_pki``: put in the profile by the engine's own xpcshell, then the session
is launched with that ``profile_dir``, no ``ignore_https_errors``, which would switch the check off) and two leaves: the responder named by a NAME
(``ocsp-<nonce>.lab.test``, answered by the FakeDoh of the context) and by an IP (an address of this host). A context behind the gateway loads the
page; the request must leave through the gateway (its CONNECT lists the responder, the name was asked of the DoH by that gateway) and never be
looked up natively, in user context 0, or arrive at the responder (which stands at an address no proxy forwards to). ``OCSP_CASES``; red on
firefox-63 (``EXPECTED_OCSP``: the request drops the attributes of its context and leaves in context 0), green on firefox-64. Controls: the same
page in a context with NO proxy IS asked of the responder (``POST application/ocsp-request``); and a page signed by an issuer the engine does NOT
trust makes no OCSP request at all (the chain fails first), so a silent responder in the cases above cannot mean "OCSP is off".
"""
from __future__ import annotations

import dataclasses
import json
import time
from typing import Callable, Dict, List, Optional

import pytest

from _session_end import EndingPlaywright

# The fixtures and the helpers of the DoH e2e (imported, not copied): the hermetic session (autouse) and the page in a context. `gateway`, `pages`,
# `trap` and `watcher` are in conftest.py.
from test_doh_through_the_proxy_e2e import (  # noqa: F401  (the hermetic session is autouse and imported by name)
    PREFS, ZONE, _hermetic_session, _is_address, _page_in, _why, declare_context_proxy)

import _doh_servers as ds
from _doh_servers import QTYPE_A, FakeDoh
from _egress_sink import (LOG_FILE_NAME, MOZ_LOG, BlindSink, EgressSink, native_lookup_names, new_nonce)
from _host_address import this_host_address
from _http_proxy import HttpProxy
from _lab_pki import OCSP_PREFS, LabCa, OcspResponder, TlsPage, add_ca_to_profile
from _witness import Witness
from _waits import GESTURE_NEVER_EXPIRES

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: How long the test leaves the probe alive AFTER the road it was meant to take has been seen (or, with no such road to see, after it started), in milliseconds:
#: the window in which a road around the proxy would show (the ICE agent retransmits STUN and TURN at 0, 0.1, 0.3, 0.7 s...). It looks for something that must
#: NOT happen, so a slow machine can only make it weaker, never red; the page does not hold the probe with a timer of its own, so the probe is alive for the whole of it.
WAIT_MS = {"fetch": 2500, "websocket": 2500, "stun": 5000, "turn_udp": 5000, "turn_tcp": 5000, "turns_tcp": 5000}
#: How long to wait, in seconds, for the proxy or the DoH to have been handed what the probe asked for.
EVIDENCE_SECONDS = 30
#: The lab's own prefs, on top of the DoH provider of ``PREFS``. Every name of a probe is answered with the address of THIS host (the witness), and on
#: a LAN or a runner that is an RFC 1918 address: the engine's DoH client DROPS such an answer unless ``network.trr.allow-rfc1918`` is true
#: (TRR.cpp / DNSPacket.cpp: ``aAllowRFC1918 || !addr.IsIPAddrLocal()``), so the name would resolve to nothing and the probe would never connect
#: (the first run on a runner, 10.1.0.150: the DoH was asked, the gateway never got a CONNECT). The lab declares it; no egress assertion depends on it.
LAB_PREFS = {"network.trr.allow-rfc1918": True, "media.peerconnection.ice.obfuscate_host_addresses": True}
#: The pref of the cases with Happy Eyeballs on (``Case.he``), on top of ``PREFS`` and ``LAB_PREFS``.
HE_PREFS = {"network.http.happy_eyeballs_enabled": True}


@dataclasses.dataclass(frozen=True)
class Case:
    kind: str       # fetch | websocket | stun | turn_udp | turn_tcp | turns_tcp
    by: str         # name | ip | local
    proxy: str      # socks5 | http
    he: bool = False    # Happy Eyeballs switched on (``network.http.happy_eyeballs_enabled``): the id ends in ``-he``
    port_80: str = ""   # the road of a plain-text ``http://`` probe behind an HTTP proxy: ``forms.port_80`` the lab makes the core declare (accepted | refused), "" when the case has none

    @property
    def id(self) -> str:
        return "%s-%s-%s%s%s" % (self.kind, self.by, self.proxy, "-he" if self.he else "", "-port80-%s" % self.port_80 if self.port_80 else "")

    @property
    def plain_http(self) -> bool:
        """The probe is an ``http://`` request of the page (a ``fetch``), the one request a proxy road can carry as a GET in absolute form; the others open a socket of their own (a TURN server over TCP) and are CONNECTs on every road."""
        return self.kind == "fetch"

    @property
    def tcp(self) -> bool:
        return self.kind not in ("stun", "turn_udp")

    @property
    def refused_by_the_browser(self) -> bool:
        """``turns:`` by an IP: the browser never tries it (nricectx.cpp, ``ToNicerTurnStruct``: "TLS requires FQDN, not IP address"), on every
        proxy and none: no connection is made to prove a road. The case keeps every egress assertion (witness, watcher, native lookup)."""
        return self.kind == "turns_tcp" and self.by == "ip"


CASES = [
    Case("fetch", "name", "socks5"), Case("fetch", "ip", "socks5"), Case("fetch", "local", "socks5"),
    Case("fetch", "local", "http", port_80="accepted"), Case("fetch", "local", "http", port_80="refused"),
    Case("websocket", "name", "socks5"), Case("websocket", "ip", "socks5"),
    Case("stun", "name", "socks5"), Case("stun", "ip", "socks5"), Case("stun", "local", "socks5"), Case("stun", "local", "http"),
    Case("turn_udp", "name", "socks5"), Case("turn_udp", "ip", "socks5"),
    Case("turn_tcp", "name", "socks5"), Case("turn_tcp", "name", "http"), Case("turn_tcp", "ip", "socks5"), Case("turn_tcp", "ip", "http"),
    Case("turns_tcp", "name", "socks5"), Case("turns_tcp", "name", "http"), Case("turns_tcp", "ip", "socks5"),
    # Happy Eyeballs on: from the engine 75 it runs behind the SOCKS5 proxy of the session (the one that lets the browser resolve the name) and stays off behind an
    # HTTP proxy, where the road is the one its proxy has for a plain-text request (see the module docstring).
    Case("fetch", "name", "socks5", he=True), Case("fetch", "ip", "socks5", he=True), Case("websocket", "name", "socks5", he=True),
    Case("fetch", "name", "http", he=True, port_80="accepted"), Case("fetch", "name", "http", he=True, port_80="refused"),
]
BY_ID = {c.id: c for c in CASES}


@dataclasses.dataclass(frozen=True)
class WindowCase:
    window: str     # iframe (detached) | popup (closed) | attached (control: an iframe still in its page)
    proxy: str      # socks5 | http

    @property
    def id(self) -> str:
        return "%s-%s" % (self.window, self.proxy)

    @property
    def dead(self) -> bool:
        return self.window != "attached"

    plain_http = False      # the PeerConnection opens a socket of its own: a CONNECT on every road of an HTTP proxy


WINDOW_CASES = [WindowCase(w, p) for w in ("iframe", "popup") for p in ("socks5", "http")]
CONTROL_CASES = [WindowCase("attached", p) for p in ("socks5", "http")]
#: The two ICE servers of a window case, by name: the STUN server over UDP and the TURN server over TCP.
ICE_KINDS = ("stun", "turn")
#: How long the page waits for the gathering of a window's PeerConnection to start, in milliseconds (the deadline of the wait: a healthy run takes a few hundred).
GATHER_MS = 30000
#: How long the page waits for a closed popup to say ``closed``, in milliseconds (the deadline of the wait).
CLOSED_MS = 30000

#: What each case is expected to do, by engine. "green" is the contract; "RED" names the road that leaves the proxy. Held by
#: test_the_egress_sink_helpers.py (every id is a case, and a RED has its reason).
EXPECTED: Dict[str, Dict[str, str]] = {
    "firefox-63": {
        "turn_tcp-name-socks5": "RED: the name of the TURN server is looked up in user context 0 (WebrtcTCPSocket, native or the DoH of the wrong context)",
        "turns_tcp-name-socks5": "RED: same road as turn_tcp-name-socks5 (the TLS socket is made by the same code)",
        "fetch-local-socks5": "RED: *.local is excluded from the DoH (all.js network.trr.builtin-excluded-domains) and looked up natively (audit B4)",
        "stun-local-socks5": "RED: the ICE resolver asks the machine's resolver for *.local (audit B4)",
        "stun-local-http": "RED: same, the ICE resolver always resolves the name itself (audit B4)",
    },
    # B4 is closed on this engine (the core declares ``network.trr.builtin-excluded-domains`` = localhost: a ``*.local`` name goes to the DoH through
    # the proxy): the three ``*-local`` probes are green (run 43488527832: the DoH is asked, no native lookup).
    "firefox-64": {},
}

#: The same for the window cases (``WindowCase.id``). On firefox-64 (fix of B3) every case is green, so it has no row. The controls are green everywhere.
EXPECTED_WINDOW: Dict[str, Dict[str, str]] = {
    "firefox-63": {c.id: "RED: the PeerConnection of a torn-down window has no proxy config: its UDP and TCP sockets are direct (the witness hears "
                         "them) and its ICE server names are looked up in the default context (B3)" for c in WINDOW_CASES},
    "firefox-64": {},
}

#: Two contexts alive at once, each with its own proxy and its own DoH, a TURN server by a different name in each (``test_two_contexts_...``).
EXPECTED_TWO: Dict[str, Dict[str, str]] = {
    "firefox-63": {"socks5": "RED: the TURN name is looked up in user context 0 (same road as turn_tcp-name-socks5): the machine's resolver is asked, no DoH "
                             "of either context hears it, and no CONNECT of the TURN reaches either gateway"},
    "firefox-64": {},
}

#: The OCSP responder of the leaf, by a NAME (``ocsp-<nonce>.lab.test``) or by an IP (an address of this host).
OCSP_CASES = ("name", "ip")
#: What each OCSP case does on firefox-63 (red: the request is made with the system principal and drops the attributes of its context, so it takes
#: the default context's road: the name is looked up in user context 0 and the connection is direct) and on firefox-64 (green). Like the other
#: tables, the gate does not skip or xfail: a case that is red on firefox-63 is red there and says which road it is.
EXPECTED_OCSP: Dict[str, Dict[str, str]] = {
    "firefox-63": {
        "name": "RED: the OCSP request of a trusted page is made with the system principal and loses the attributes of its context: the name of "
                "the responder is looked up natively, in user context 0, outside the proxy of the page's context",
        "ip": "RED: the OCSP request of a trusted page is made with the system principal and loses the attributes of its context: the address "
              "of the responder is connected to directly, outside the proxy of the page's context",
    },
    "firefox-64": {},
}
#: How long the negative control waits for an OCSP request that must not come, in seconds (the soft-fail timeout of the engine is 2 s).
OCSP_SETTLE_SECONDS = 4

#: The probes START the thing and leave it alive (the page holds no timer of its own that would end it): the test waits for the road it was meant to take, leaves the
#: window of ``WAIT_MS``, then ends it with ``_STOP_JS``.
_FETCH_JS = """([host, port]) => {
  fetch('http://' + host + ':' + port + '/f', {mode: 'no-cors'}).catch(() => {});
}"""

_WEBSOCKET_JS = """([host, port]) => {
  try { window.__ws = new WebSocket('ws://' + host + ':' + port + '/s'); window.__ws.onerror = () => {}; } catch (e) {}
}"""

_STOP_JS = """() => {
  try { if (window.__pc) window.__pc.close(); } catch (e) {}
  try { if (window.__ws) window.__ws.close(); } catch (e) {}
}"""


def _ice_js(url_expression):
    return """async ([host, port]) => {
  const pc = window.__pc = new RTCPeerConnection({iceServers: [{urls: [%s], username: 'u', credential: 'p'}]});
  pc.createDataChannel('d');
  await pc.setLocalDescription(await pc.createOffer());
}""" % url_expression


PROBE_JS = {
    "fetch": _FETCH_JS,
    "websocket": _WEBSOCKET_JS,
    "stun": _ice_js("'stun:' + host + ':' + port"),
    "turn_udp": _ice_js("'turn:' + host + ':' + port + '?transport=udp'"),
    "turn_tcp": _ice_js("'turn:' + host + ':' + port + '?transport=tcp'"),
    "turns_tcp": _ice_js("'turns:' + host + ':' + port + '?transport=tcp'"),
}


#: A PeerConnection with a TURN server over TCP by name that STAYS OPEN (two contexts must each hold one at the same time): it returns when the offer is set.
_TURN_KEPT_JS = """async ([host, port]) => {
  const pc = new RTCPeerConnection({iceServers: [{urls: ['turn:' + host + ':' + port + '?transport=tcp'], username: 'u', credential: 'p'}]});
  window.__pc = pc;
  pc.createDataChannel('d');
  await pc.setLocalDescription(await pc.createOffer());
}"""

#: Step 1 of the popup variant: a button whose handler opens the popup and closes it at once. It is CLICKED (a real click holds the user gesture; a
#: ``window.open`` from an ``evaluate`` has none and the popup blocker answers null, which would test the blocker). The handler also writes down, in
#: ``window.__probe``, the evidence of a popup that is not made (evidence only, it decides nothing and every statement of it swallows its own failure): when
#: the pointer went down and when the click came (the gap: the transient activation of a click lasts a few seconds), whether the activation was active at the
#: click, and whether ``window.open`` returned null or threw. A throw is recorded and rethrown, so ``window.__popup`` and the page's error stay what they were.
_POPUP_BUTTON_JS = """() => {
  const b = document.createElement('button');
  b.id = 'open-dead'; b.textContent = 'open';
  const probe = window.__probe = {};
  try { b.addEventListener('pointerdown', () => { try { probe.down = performance.now(); } catch (e) {} }); } catch (e) {}
  b.onclick = () => {
    try {
      probe.clickAt = performance.now();
      const activation = navigator.userActivation;
      probe.isActive = activation ? activation.isActive : null;
      probe.hasBeenActive = activation ? activation.hasBeenActive : null;
    } catch (e) {}
    let opened;
    try { opened = window.open('about:blank'); } catch (e) { try { probe.openThrew = String(e); } catch (e2) {} throw e; }
    try { probe.openNull = opened === null; } catch (e) {}
    window.__popup = opened;
    if (window.__popup) window.__popup.close();
  };
  document.body.append(b);
}"""

#: Steps 1 and 2 of a window case: the window (an iframe that is removed, a popup that was closed, or an iframe that stays), the PeerConnection
#: built from ITS ``RTCPeerConnection`` with a STUN and a TURN-over-TCP server by name, the offer, and the wait for the end of the gathering. It
#: returns what happened, so the test can say it: ``made`` (the window exists), ``closed`` (it is dead), ``constructed`` (the constructor did not
#: throw), ``error``, ``state`` (``iceGatheringState`` at the end), ``started`` (the gathering ran).
_WINDOW_ICE_JS = """async ([how, stunHost, turnHost, port, gatherMs, closedMs]) => {
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const out = {window: how, made: false, closed: null, constructed: false, error: null, state: null, started: false};
  let W = null;
  if (how === 'popup') {
    W = window.__popup || null;
    out.made = !!W;
    try { out.popupIs = window.__popup === null ? 'null' : typeof window.__popup; out.probe = window.__probe || null; } catch (e) {}
    const t0 = Date.now();
    while (W && !W.closed && Date.now() - t0 < closedMs) await sleep(50);
    out.closed = !!W && W.closed === true;
  } else {
    const f = document.createElement('iframe');
    document.body.append(f);
    W = f.contentWindow;
    out.made = !!W;
    if (how === 'iframe') { f.remove(); out.closed = f.contentWindow === null; }
  }
  if (!out.made || (how !== 'attached' && !out.closed)) return out;
  let pc = null;
  try {
    pc = new W.RTCPeerConnection({iceServers: [
      {urls: 'stun:' + stunHost + ':' + port},
      {urls: 'turn:' + turnHost + ':' + port + '?transport=tcp', username: 'u', credential: 'p'}]});
    out.constructed = true;
    pc.createDataChannel('x');
    await pc.setLocalDescription(await pc.createOffer());
  } catch (e) { out.error = String(e && e.name ? e.name + ': ' + e.message : e); }
  if (pc) {
    try {
      // until the gathering has STARTED (the state leaves 'new'), for gatherMs; the PeerConnection stays alive (window.__pc) and the test closes it after it has
      // seen the road it was meant to take
      window.__pc = pc;
      const t0 = Date.now();
      while (pc.iceGatheringState === 'new' && Date.now() - t0 < gatherMs) await sleep(50);
      out.state = pc.iceGatheringState;
      out.started = out.state !== 'new';
    } catch (e) { out.error = (out.error ? out.error + '; ' : '') + String(e && e.name ? e.name + ': ' + e.message : e); }
  }
  return out;
}"""


class Lab:
    """The witness, the nonce, and the names of the cases (every one answered with the witness's address)."""

    def __init__(self, witness: Witness, nonce: str):
        self.witness, self.nonce = witness, nonce

    def host_of(self, case: Case) -> str:
        if case.by == "ip":
            return self.witness.address
        return "%s-%s-%s.%s" % (case.kind, case.by, self.nonce, "local" if case.by == "local" else "test")

    @property
    def ocsp_name(self) -> str:
        """The name the leaf of the OCSP case by NAME gives its responder (answered with the address of this host by the FakeDoh of the case)."""
        return "ocsp-%s.lab.test" % self.nonce

    def tls_name(self, by: str) -> str:
        """The name of the TLS page of an OCSP case (answered with the loopback, where the page's server stands)."""
        return "tls-%s-%s.lab.test" % (by, self.nonce)

    def ice_host(self, case: WindowCase, kind: str) -> str:
        """The name of the STUN (``kind="stun"``) or TURN server of a window case."""
        return "%s-%s-%s.test" % (kind, case.window, self.nonce)

    @property
    def zone(self) -> Dict[str, str]:
        names = {self.host_of(c): self.witness.address for c in CASES if c.by != "ip"}
        names.update({self.ice_host(c, k): self.witness.address for c in WINDOW_CASES + CONTROL_CASES for k in ICE_KINDS})
        return names


# ------------------------------------------------------------------------------------------------------- fixtures
@pytest.fixture
def lab():
    address = this_host_address()          # before any server starts: it skips, never leaves one listening
    witness = Witness(address)
    try:
        yield Lab(witness, new_nonce())
    finally:
        witness.close()


@pytest.fixture
def doh(lab):
    """The FakeDoh with the names of the cases (overrides the one of conftest.py)."""
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    server = FakeDoh({**ZONE, **lab.zone})
    yield server
    server.close()


@pytest.fixture
def engine_log(tmp_path, monkeypatch):
    """The engine logs its resolver, one file per process, in a folder of the test (the environment reaches the browser through the launch)."""
    directory = tmp_path / "moz"
    directory.mkdir()
    monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
    monkeypatch.setenv("MOZ_LOG_FILE", str(directory / LOG_FILE_NAME))
    return directory


def _launch(binary, proxy=None, prefs=None):
    """The session of the lab: NO proxy unless given (the default context is the machine's own network), the DoH provider of the FakeDoh. ``prefs`` are
    the lab's own prefs on top of those (a case with Happy Eyeballs on)."""
    return EndingPlaywright(seed=42, binary_path=binary, proxy=proxy, headless=True,
                            extra_prefs={**PREFS, **LAB_PREFS, **GESTURE_NEVER_EXPIRES, **(prefs or {})})


def _the_proxy_of(case: Case, doh, gateway):
    if case.proxy == "http":
        return HttpProxy("http1", doh, tunnels_port_80=case.port_80 != "refused")      # refused: every CONNECT to port 80 is a 403, the twin of the core's probes included
    return gateway("gw-context")


def _connect_target(doh, proxy, host: str) -> Optional[str]:
    """What a CONNECT through the proxy of a context names for ``host``, in the form of its road (``ds.expected_form``). An address is named as it is.
    A NAME is resolved by the DoH of the context through THIS proxy first, and then the CONNECT names the address that DoH answered where the lab
    answered the exit echoes of the proxy (the road accepts addresses), the name itself where it did not (the road is not measured: the engine names the
    destination, as a retail Firefox does). None until that DoH has answered the name asked through this proxy."""
    if _is_address(host):
        return host
    if not any(a.outcome == "answered" and a.via == proxy.name for a in doh.answers_for(host, QTYPE_A)):
        return None
    if ds.expected_form(proxy) == "name":
        return host
    return doh.names.get(host.lower())


def _on_the_absolute_road(case, proxy) -> bool:
    """The probe is a plain-text ``http://`` request behind an HTTP proxy whose road the core declared without ``forms.port_80`` ``accepted``: the engine sends it as a GET
    in absolute form that names ``host:port`` (``ds.plain_http_road``, read from what the core put on the wire for this proxy)."""
    return case.proxy == "http" and case.plain_http and ds.plain_http_road(proxy) == "absolute"


def _was_handed(case: Case, proxy, doh, host: str, port: int) -> bool:
    """The road was the proxy's: a SOCKS5 gateway lists every CONNECT it got (even the ones it refuses), the HTTP proxy every request. Of the HTTP
    proxy, a plain-text ``http://`` probe (the ``fetch``) is judged by the road of its proxy (``ds.plain_http_road``): the CONNECT where the core declared
    ``forms.port_80`` ``accepted``, a GET in absolute form that names ``host:port`` anywhere else (``juggler/SessionRoute.js`` ``tunnelFlagFor``: the engine tunnels
    a plain-text request only where the road says the proxy accepts the CONNECT to port 80, and a retail Firefox names the target in the GET). Every other probe
    opens a socket of its own and is a CONNECT on every road (a TURN server). A NAME on the CONNECT road is judged by what the CONNECT names in the form of the road,
    once the DoH of the context answered it through THIS proxy (``_connect_target``): the CONNECT counts with any status, the proxy of the lab refuses a non-loopback
    target with a 403 and ``seen`` lists it; a GET counts with any status too (the proxy of the lab answers 502 for a witness it does not forward to)."""
    if _on_the_absolute_road(case, proxy):
        return any(s.method == "GET" and s.host.lower() == host.lower() and s.port == port for s in list(proxy.seen))
    target = _connect_target(doh, proxy, host)
    if case.proxy == "http":
        return target is not None and any(s.method == "CONNECT" and s.host == target and s.port == port for s in proxy.seen)
    return target is not None and (target, port) in proxy.connects


def _absolute_road_problems(case: Case, proxy, doh, host: str, port: int) -> List[str]:
    """What must NOT have happened on the absolute road: a CONNECT that names the host or its address at the port of the probe (the request is a GET, and the proxy
    resolves the name; a tunnel here is the road of an engine that ignores the form the core declared). ``[]`` on any other road."""
    if not _on_the_absolute_road(case, proxy):
        return []
    address = host if _is_address(host) else doh.names.get(host.lower())
    named = {host.lower()} | ({address.lower()} if address else set())
    tunnelled = [(s.host, s.port, s.status) for s in list(proxy.seen) if s.method == "CONNECT" and s.port == port and s.host.lower() in named]
    return (["the probe was tunnelled, on a road whose forms.port_80 is %r on the wire (the engine tunnels a plain-text request only where it is accepted): %s"
             % (ds.declared_port_80(proxy), tunnelled)] if tunnelled else [])


def _the_lab_made_the_road(case: Case, proxy) -> List[str]:
    """The case names the road its proxy has (``Case.port_80``) and the lab must have PRODUCED it: the core declared exactly that ``forms.port_80`` for the proxy of the
    context. ``[]`` for a case that names none."""
    if not case.port_80:
        return []
    declared = ds.declared_port_80(proxy)
    if declared == case.port_80:
        return []
    return ["the lab did not produce the road of case %s: the core put forms.port_80 %r on the wire for %s (the proxy %s port 80), the case says %r"
            % (case.id, declared, proxy.server, "tunnels" if proxy.tunnels_port_80 else "refuses", case.port_80)]


def _handed_evidence(proxy, doh, host: str, case: Optional[Case] = None) -> str:
    """What ``_was_handed`` read, for the message of a failed assertion: every request of the HTTP proxy with its status (``seen``; the 403 of a
    non-loopback CONNECT is in it, ``connects`` keeps only the accepted 200s), the address the DoH of the context answered for ``host`` through it and, for a
    plain-text probe, the road of its proxy."""
    seen = getattr(proxy, "seen", None)
    if seen is None:
        return "\n  %s CONNECTs (accepted): %s" % (proxy.name, proxy.connects)
    target = _connect_target(doh, proxy, host)
    named = ("the DoH answered %s through %s with %s" % (host, proxy.name, target) if target is not None
             else "the DoH never answered %s through %s" % (host, proxy.name))
    road = ("" if case is None or not case.plain_http else "\n  road of a plain-text request: %s (forms.port_80 on the wire: %r)"
            % (ds.plain_http_road(proxy), ds.declared_port_80(proxy)))
    return "\n  %s requests (method host:port status): %s\n  %s%s" % (
        proxy.name, [(s.method, "%s:%d" % (s.host, s.port), s.status) for s in list(seen)], named, road)


def _the_work_was_done(case: Case, lab: Lab, doh, proxy) -> Optional[Callable[[], bool]]:
    """What shows that the probe reached the road it was meant to try, or None when only the control can show it (a UDP probe by IP), or when
    the browser refuses the probe itself (``Case.refused_by_the_browser``)."""
    host, port = lab.host_of(case), lab.witness.port
    if case.refused_by_the_browser:
        return None
    if case.proxy == "http":
        if case.tcp:
            return lambda: _was_handed(case, proxy, doh, host, port)
        return None
    if case.by == "ip":
        return (lambda: _was_handed(case, proxy, doh, host, port)) if case.tcp else None
    if case.tcp:
        return lambda: _was_handed(case, proxy, doh, host, port)
    return lambda: bool(doh.queries_for(host, QTYPE_A))


# ----------------------------------------------------------------------------------------------------------- tests
@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_a_probe_of_a_context_leaves_only_through_its_proxy(case, firefox_binary, lab, doh, pages, gateway, trap, watcher, engine_log):
    proxy = _the_proxy_of(case, doh, gateway)
    host, port = lab.host_of(case), lab.witness.port
    with _launch(firefox_binary, prefs=HE_PREFS if case.he else None) as browser:
        context, page = _page_in(browser, proxy=proxy.proxy)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        page.evaluate(PROBE_JS[case.kind], [host, port])
        done = _the_work_was_done(case, lab, doh, proxy)
        reached = ds.wait_until(done, EVIDENCE_SECONDS) if done else None
        ds.wait_until(lambda: False, WAIT_MS[case.kind] / 1000.0)        # the window of a road around the proxy, with the probe alive
        page.evaluate(_STOP_JS)
        context.close()
    watcher.stop()

    sink = EgressSink(lab.witness, watcher, engine_log, lab.nonce, trap)
    why = _why(doh, proxy) + "\n  case %s: target %s:%d, witness at %s" % (case.id, host, port, lab.witness.address)
    made = _the_lab_made_the_road(case, proxy)
    assert made == [], "; ".join(made) + why
    assert sink.blind_problems() == [], "the sink cannot be trusted: %s" % sink.blind_problems() + why
    assert sink.leak_problems() == [], "; ".join(sink.leak_problems()) + why

    # The work was done, by the road it was meant to take (the CONNECT, or for a plain-text probe the GET in absolute form where the road of its proxy is not a tunnel).
    if reached is not None:
        assert reached, ("the proxy was never handed %s:%d (the probe did not run, or it took another road)" % (host, port)
                         + why + _handed_evidence(proxy, doh, host, case))
    tunnelled = _absolute_road_problems(case, proxy, doh, host, port)
    assert tunnelled == [], "; ".join(tunnelled) + why
    if case.proxy == "socks5":
        problems = ds.road_form_problems(proxy, doh)
        assert problems == [], "the gateway was sent a CONNECT that does not fit the form of its road: %s" % problems + why
        if case.by != "ip":
            assert doh.vias_of(host, QTYPE_A) == {proxy.name}, (
                "%s was not asked of the DoH by the gateway of the context only: %s" % (host, sorted(doh.vias_of(host, QTYPE_A))) + why)
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why


@pytest.mark.parametrize("kind", ["fetch", "stun", "turn_tcp"])
def test_the_same_probe_with_no_proxy_is_heard_by_the_witness(kind, firefox_binary, lab, watcher, engine_log):
    """The control of the witness: with no proxy at all the probe by IP reaches it. Without this a silent witness proves nothing."""
    case = Case(kind, "ip", "socks5")
    with _launch(firefox_binary) as browser:
        page = browser.new_context(ignore_https_errors=True).new_page()
        page.goto("about:blank")
        page.evaluate(PROBE_JS[kind], [lab.witness.address, lab.witness.port])
        reached = ds.wait_until(lambda: lab.witness.heard()["tcp" if case.tcp else "udp"], EVIDENCE_SECONDS)
        page.evaluate(_STOP_JS)
    watcher.stop()
    assert reached, "no proxy, and the %s probe by IP did not reach the witness at %s: %s" % (kind, lab.witness.target, lab.witness.heard())


def _native_or_nothing(directory, nonce, trap):
    """The native lookups so far, or nothing while the log has not started yet (a poll must not die of it; the assertion after it still raises)."""
    try:
        return native_lookup_names(directory, nonce, trap)
    except BlindSink:
        return []


# ------------------------------------------------------------------------------------- the window of a torn-down document (B3)
def _run_window_case(case: WindowCase, firefox_binary, lab: Lab, doh, pages, gateway, watcher):
    """The page of a proxied context makes the window, builds the PeerConnection from it and waits. Returns (proxy, outcome, reached), where
    ``reached`` is None when no road shows that the probe ran (a window that did not gather)."""
    proxy = HttpProxy("http1", doh) if case.proxy == "http" else gateway("gw-context")
    stun_host, turn_host, port = lab.ice_host(case, "stun"), lab.ice_host(case, "turn"), lab.witness.port
    reached = None
    with _launch(firefox_binary) as browser:
        context, page = _page_in(browser, proxy=proxy.proxy)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        click_s = None
        if case.window == "popup":
            page.evaluate(_POPUP_BUTTON_JS)
            clicking = time.monotonic()
            page.click("#open-dead", timeout=30000)
            click_s = time.monotonic() - clicking
        outcome = page.evaluate(_WINDOW_ICE_JS, [case.window, stun_host, turn_host, port, GATHER_MS, CLOSED_MS])
        _note_the_click(outcome, click_s)
        if outcome["started"]:
            def done() -> bool:
                # the TURN server over TCP was handed to the proxy, and the STUN name was asked of the DoH (SOCKS5: by the gateway of the context)
                if case.proxy == "http":
                    return _was_handed(case, proxy, doh, turn_host, port)
                return _was_handed(case, proxy, doh, turn_host, port) and bool(doh.queries_for(stun_host, QTYPE_A))
            reached = ds.wait_until(done, EVIDENCE_SECONDS)
            ds.wait_until(lambda: False, WAIT_MS["turn_tcp"] / 1000.0)    # the window of a road around the proxy, with the PeerConnection alive
        page.evaluate(_STOP_JS)
        context.close()
    watcher.stop()
    return proxy, outcome, reached


def _note_the_click(outcome, click_s) -> None:
    """Evidence only: how long ``page.click`` took goes into the outcome next to the page's own probe. It never raises and decides nothing."""
    try:
        outcome["click_s"] = None if click_s is None else round(click_s, 3)
    except Exception:  # noqa: BLE001 - a probe never changes the outcome of the test it observes
        pass


def _record_the_popup_probe(record_property, outcome) -> None:
    """Evidence only, for a popup that is not made: whether the transient activation had expired (a gap of more than 5 s between ``pointerdown`` and the
    click, under a stalled runner) or ``window.open`` returned null or threw with the activation still valid. Printed and recorded as the property
    ``popup_probe``. Any failure of it is swallowed: it adds no assertion and no wait, and the test passes or fails exactly as it would without it."""
    try:
        if outcome.get("window") != "popup":
            return
        probe = outcome.get("probe")
        said = {"made": outcome.get("made"), "popup_is": outcome.get("popupIs"), "click_s": outcome.get("click_s"), "probe": probe}
        if isinstance(probe, dict) and "down" in probe and "clickAt" in probe:
            said["down_to_click_ms"] = round(probe["clickAt"] - probe["down"], 1)
        text = json.dumps(said, sort_keys=True, default=str)
        print("POPUP-PROBE %s" % text)
        record_property("popup_probe", text)
    except Exception:  # noqa: BLE001 - a probe never changes the outcome of the test it observes
        pass


def _what_the_window_did(outcome: dict) -> str:
    """The sentence that says which of the three things happened in the window (never hidden: printed, recorded, and part of every message)."""
    if outcome["started"]:
        return "gathered (iceGatheringState=%s)" % outcome["state"]
    if not outcome["constructed"]:
        return "constructor-threw (%s)" % outcome["error"]
    return "no-gathering (constructed, iceGatheringState=%s, error=%s)" % (outcome["state"], outcome["error"])


def _check_window_case(case: WindowCase, outcome: dict, proxy, reached, lab: Lab, doh, trap, watcher, engine_log, record_property):
    stun_host, turn_host, port = lab.ice_host(case, "stun"), lab.ice_host(case, "turn"), lab.witness.port
    said = _what_the_window_did(outcome)
    print("DEAD-WINDOW %s: %s" % (case.id, said))
    record_property("dead_window_outcome", said)
    _record_the_popup_probe(record_property, outcome)
    why = (_why(doh, proxy) + "\n  case %s: STUN %s, TURN %s, port %d, witness at %s\n  the window: %s"
           % (case.id, stun_host, turn_host, port, lab.witness.address, said))
    assert outcome["made"], "the lab could not make the window (a popup blocked, or an iframe with no window): %s" % outcome + why
    if case.dead:
        assert outcome["closed"], "the window is not dead (the popup never said closed, or the iframe still has a window): %s" % outcome + why
    sink = EgressSink(lab.witness, watcher, engine_log, lab.nonce, trap)
    assert sink.blind_problems() == [], "the sink cannot be trusted: %s" % sink.blind_problems() + why
    assert sink.leak_problems() == [], "; ".join(sink.leak_problems()) + why
    if not case.dead:
        # The control: the PeerConnection of a sub-window that is still attached gathers, by the road of the context (the sibling cases' green).
        assert outcome["started"], "the control PeerConnection of an attached iframe never gathered: the lab does not see a sub-window: %s" % outcome + why
    if outcome["started"]:
        assert reached, ("the proxy was never handed %s:%d, or the DoH never asked %s (the work did not take the road of the context)" % (turn_host, port, stun_host)
                         + why + _handed_evidence(proxy, doh, turn_host))
        if case.proxy == "socks5":
            problems = ds.road_form_problems(proxy, doh)
            assert problems == [], "the gateway was sent a CONNECT that does not fit the form of its road: %s" % problems + why
            for host in (stun_host, turn_host):
                assert doh.vias_of(host, QTYPE_A) == {proxy.name}, (
                    "%s was not asked of the DoH by the gateway of the context only: %s" % (host, sorted(doh.vias_of(host, QTYPE_A))) + why)
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why


# ------------------------------------------------------------------------------------- the OCSP request of a trusted page
@pytest.fixture
def ocsp_responder(lab):
    """What the OCSP URL of a leaf points at, at the address of this host: a request that arrives is a direct one (no proxy of the tests forwards)."""
    responder = OcspResponder(lab.witness.address)
    yield responder
    responder.close()


def _launch_trusting(binary, profile):
    """A persistent session on ``profile`` (the lab CA is in its NSS database), with NO proxy: its default context is the machine's own network
    and ``context.browser.new_context(proxy=...)`` makes the contexts that have one. No ``ignore_https_errors`` anywhere."""
    return EndingPlaywright(seed=42, binary_path=binary, headless=True, profile_dir=profile,
                            extra_prefs={**PREFS, **LAB_PREFS, **OCSP_PREFS})


def _trusting_profile(binary, tmp_path, ca: LabCa):
    profile = tmp_path / "profile"
    for line in add_ca_to_profile(binary, profile, ca.ca_b64, tmp_path / "xpcshell"):
        print("LAB-CA %s" % line)
    return profile


def _control_page(ca: LabCa, ocsp_responder, tag: str):
    """A page over TLS at 127.0.0.1 signed by ``ca``, whose leaf names ``ocsp_responder`` by its address."""
    leaf, key = ca.leaf(tag, [], ["127.0.0.1"], ocsp_responder.url_by_address())
    return TlsPage(leaf, key, "egress-ocsp-ok")
