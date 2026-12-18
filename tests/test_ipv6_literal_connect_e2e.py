"""An IPv6 literal a page asks for is judged by the exit of the road it takes: the declared network with no proxy, the exit of the proxy behind SOCKS.

What this fixes in place (characterisation of the engine firefox-75; the engine hook is `nsSocketTransport::InitiateSocket` in
`netwerk/base/nsSocketTransport2.cpp`, the decision is `StealthConnect` / `StealthConnectError` in `netwerk/base/StealthIPv6Literal.cpp`, series folder
`network/ipv6-literal`; the fact "the exit has IPv6" is `StealthContextHasIPv6` in `netwerk/base/StealthExitFamily.cpp`):

* The session declares its host network in `STEALTHFOX_WEBRTC_NETWORK` (`v6=0`: no IPv6). A hostname then never resolves to AAAA, but a LITERAL
  (`http://[2001:db8::1]/`) is handed to the socket by Firefox without any lookup, and the route table of the machine under the browser would decide.
  The engine decides instead: a direct connection to a routable IPv6 literal fails before `connect()` is called, the way a Windows machine that has the
  IPv6 stack and no IPv6 route fails it, and nothing is sent. The client reads it as `NS_ERROR_CONNECTION_REFUSED` (a failed `fetch` is a `TypeError`,
  and `requestfailed` carries that text). A page reads this: whether `fetch("http://[<global IPv6>]/")` fails at once or hangs, and with which error, is
  the first thing that tells a machine with an IPv6 route from one without.
* An IPv4-mapped literal (`::ffff:127.0.0.1`) is refused on every system and whatever the declaration says: Windows refuses `connect()` to a mapped
  address on a socket that is IPv6-only (Firefox's are), and a dual-stack Linux socket would connect over IPv4. The listener below never sees it.
* Behind a SOCKS5 proxy the destination is judged by the same route rule, with the exit of the PROXY as the fact: the session proxy's exit is the one the core
  measured when it launched (an echo that answered over IPv6 or did not) and declared as `v6=1` or `v6=0` in the variable above, which the engine reads for a
  context that has no proxy of its own. So, behind a proxy whose exit has no IPv6, the same literal that a page cannot reach on a Windows with no IPv6 route
  fails here at once, locally (the error is set the way Mozilla's SOCKS layer reports a destination its proxy rejects, so it stays
  `NS_ERROR_CONNECTION_REFUSED` and no failover to another proxy starts), and NOTHING is sent to the proxy for it. Behind a proxy whose exit has IPv6 the literal
  is the proxy's to reach: it arrives as a CONNECT whose destination is that address and port, as an IPv6 address (SOCKS5 address type 4), never as a name.
  How many times the browser tries it (Mozilla retries a connection that did not answer at once) is Mozilla's code and is not fixed here: every CONNECT of the
  navigation to the documentation destination has that shape, and there is at least one.

The source of the first rule behind a proxy is a measured cell, not a sentence. In the dual-stack lab of this repository (`tests/_dualstack_matrix.py`) the
retail reference `retail-cli4_standard` (network `cli4`: IPv4 only, no IPv6 leg in `CLIENTS` of `_dualstack_lab.py`; the run is named by `run_name`, `_dualstack_matrix.py:737`) visits
the IPv6 literal of the lab (`default/lit6/1`): retail Firefox 159 reads `error:connectionFailure` (the error page of `NS_ERROR_CONNECTION_REFUSED`), and the visit ends
in about 0.1 s (phase file: 2.2 -> 2.3), not in a timeout. Candidate run 49951965644, `dualstack.linux` parts 5, 6 and 7 (`runs/retail-cli4_standard.out.json` and
`.phase.txt`). That run is the family reference the matrix compares the cells of a SOCKS5 proxy whose exit has IPv4 only with: `proxy-socks5-none-v4`,
`proxy-socks5-v4-v4`, `proxy-socks5-both-v4` (made by `_proxy_cells` from `ROAD_KINDS`, line 388, and the policy `v4`, as `"proxy-" + r.name` at line 433; `road_references`,
line 333, gives them `cli4`), `proxy-socks5-strict-v4` (line 467) and `proxy-socks5-extra-v4` (line 469); and the lab itself requires it: retail on `cli4` that reaches
the literal is a problem of the lab (`control_problems` in `_dualstack_matrix.py`). Here the same reference is read from a page, in a hermetic network of one gateway and one listener.

Not clocks: "refused by the engine" and "timed out" are told apart by the error (`TypeError` with the failure text `NS_ERROR_CONNECTION_REFUSED`, against a
`TimeoutError` of the 30 s deadline of the fetch), and by the listener having heard nothing; no duration is read anywhere (the 0.1 s of the cell above is the
matrix's reading of retail, not an assertion of this test).

Three tests, one verdict each (a red of one does not hide the others):

* `test_a_direct_ipv6_literal_is_refused_by_the_declared_network`: no proxy, the network declared off and on, and the controls below;
* `test_an_ipv6_literal_behind_socks_is_refused_locally_when_the_exit_has_no_ipv6`: a SOCKS5 gateway whose exit has IPv4 only, the TRUE state of that exit (it has no
  route to IPv6: it would not carry the documentation address to the listener, and it maps nothing for it). The page's fetch of the literal fails as a refusal, the
  gateway records no request for it, the listener hears nothing; a fetch of an IPv4 destination through the same proxy IS carried, so the refusal is the
  literal's and not a proxy that does not work;
* `test_an_ipv6_literal_behind_socks_is_carried_when_the_exit_has_ipv6`: a SOCKS5 gateway whose exit has IPv4 and IPv6, and that really carries the documentation
  IPv6 address to the listener. The declaration is the core's, never the test's: `STEALTHFOX_WEBRTC_NETWORK` is NOT set in these two launches (a value already set
  there wins over the core's, so setting it would decide in place of the exit), and the test reads back what the core declared (a spy on
  `_session.declared_network`, which delegates) and requires `v6=0` for the exit with no IPv6 and `v6=1` for the dual one. A declared state must be what the
  network does (issue 651): the page proves both families of the exit, its fetch of the IPv6 literal is carried and its fetch of an IPv4 destination through the same
  proxy is carried too.

Negative controls, in the same tests:

* the listener is real: the same address by its IPv4 literal (`127.0.0.1`) reaches it, once, in the launches where the mapped literal does not;
* the mapped literal is refused with IPv6 declared on as well as off (a rule of its own: the declaration decides the other literals, not this one);
* an engine that kept the old exemption of a destination behind SOCKS would send the CONNECT for the literal to the gateway whose exit has no IPv6 (the gateway
  records it) and the fetch would not be refused locally; an engine that refused it behind the dual exit would make the gateway record no CONNECT and the fetch fail;
  and an engine that handed the proxy the literal in another shape (a name, an IPv4 address) fails the shape assertion.

What these tests cannot tell, by design: with IPv6 declared on and no proxy, a global IPv6 literal goes to the OS, whose answer depends on the machine (a runner with
no IPv6 route answers `ENETUNREACH`, the same `NS_ERROR_CONNECTION_REFUSED` as the engine's), so the documentation-prefix fetch is judged only in the declared-off
launch and behind the proxies. The port is 80: Firefox bans port 9 (discard) before any connect, so a fetch to it never reaches the gate.

Hermetic: a local listener, a local SOCKS5 gateway of `tests/_socks_servers.py` that maps what the lab says it can reach to the listener and forwards
NOTHING else: the browser's own background traffic also arrives at the gateway, and every CONNECT that is not the one carried to the listener is refused
(reply 2) and recorded. Every gateway of that module is hermetic the same way (it carries only the lab's, see its docstring); this one is narrower still:
the lab for it is the listener alone. The exit each gateway declares (`declare_exit`, with `exit_ip6` for the dual one) is what the lab answers the core's question
of the exit with (`tests/_lab_egress.py`). Every request, refused or carried, is recorded with its time since the launch, its SOCKS5 address type, its destination
as received and its port. The refused list is written, always, when the gateway is closed, under `$RUNNER_TEMP/invpw-evidence/` (the folder the e2e jobs
upload), so that a reader sees what the browser asked for besides the literal.
"""
from __future__ import annotations

import socketserver
import threading
import time

import pytest

from _ipv6_documentation import V6_EXIT
from _servers import LocalServer
from _socks_servers import EXIT, Gateway, _REQUEST
from _udp_line import measure_servers
from _waits import wait_until
from test_declared_host_network_e2e import DUAL, NETWORK_ENV, V4_ONLY

pytestmark = pytest.mark.e2e

#: A global-unicast-looking address that no host routes (RFC 3849 documentation prefix): the gate answers for it, whatever the machine has.
DOCUMENTATION = "2001:db8::1"
DOCUMENTATION_HTTP = 80
#: An IPv4 destination of the documentation range (RFC 5737 TEST-NET-1, not the exit's address) that a gateway maps to its listener: the control that the proxy
#: carries what it is asked to carry, so that a refused literal is the literal's and not a proxy that does not work.
IPV4_DESTINATION = "192.0.2.50"
#: What a failed connect of the engine is called by the browser (NSPR's PR_NETWORK_UNREACHABLE_ERROR and PR_ADDRESS_NOT_AVAILABLE_ERROR both end here).
REFUSED = "NS_ERROR_CONNECTION_REFUSED"
#: SOCKS5 address type of an IPv6 address (RFC 1928); 1 is IPv4, 3 a domain name.
ATYP_IPV6 = 4
#: The deadline of a fetch that must END (refused, or carried): far beyond a healthy run; what the page reads on a timeout is a `TimeoutError`, never a verdict.
FETCH_SECONDS = 30

_FETCH_JS = """async (url) => {
  try {
    const response = await fetch(url, {mode: 'no-cors', cache: 'no-store', signal: AbortSignal.timeout(%d)});
    return {ok: true, type: response.type};
  } catch (e) {
    return {ok: false, name: e.name, message: String(e.message)};
  }
}""" % (FETCH_SECONDS * 1000)


class _Listener:
    """A local HTTP-ish listener that remembers every connection it accepted and answers each with a tiny 200."""

    def __init__(self) -> None:
        self.connections: list = []
        outer = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                outer.connections.append(self.client_address)
                self.request.settimeout(FETCH_SECONDS)
                try:
                    self.request.recv(65536)
                    self.request.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
                except OSError:
                    pass

        self.server = LocalServer(("127.0.0.1", 0), Handler)
        self.port: int = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def __enter__(self) -> "_Listener":
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()


class _GatewayToALocalListener(Gateway):
    """The SOCKS5 gateway of the tests (UDP refused) that carries the destinations of ``carried`` to a local listener and forwards nothing else: the destination
    it is asked for is what it records in ``connects`` (with its SOCKS5 address type in ``addresses``), what the listener hears is what it carried, and
    every CONNECT that is not carried to the listener is refused (the base gateway refuses what is not the lab's; here the lab is the listener alone) and
    recorded in ``refused``. ``exit_ip6`` makes the exit of the gateway a dual-stack one (``Gateway`` declares it with the IPv4 exit, and the lab answers the
    core's question of the exit with both); the gateway of an exit with IPv4 only has no route to IPv6, so it is given no destination in that family."""

    evidence_name = "ipv6-literal-refused-connects"

    def __init__(self, carried: dict, exit_ip6=None) -> None:
        self._carried = dict(carried)
        #: Every address of a request the gateway read, as (host, port, address type), in order.
        self.addresses: list = []
        #: Every request, as a dict, for the evidence file: ``t`` (seconds, monotonic, since ``launch_started``), ``atyp`` (SOCKS5 address type: 1 IPv4,
        #: 3 domain name, 4 IPv6), ``destination`` (as received: the NAME when the type is 3), ``port``, ``outcome``.
        self.records: list = []
        self._launch_t0 = time.monotonic()
        self._current = threading.local()
        super().__init__(udp="refuse", tcp_exit=EXIT, udp_exit=EXIT, exit_ip6=exit_ip6)

    @property
    def refused(self) -> list:
        """Every CONNECT that was refused, as (destination as received, port), in order."""
        return self.guard.refused("tcp")

    def launch_started(self) -> None:
        """Call just before the launch of the browser behind this gateway: the origin of the times of ``records``."""
        self._launch_t0 = time.monotonic()

    def _read_address(self, c):
        host, port = super()._read_address(c)
        atyp = _REQUEST.atyp
        self.addresses.append((host, port, atyp))
        record = {"t": round(time.monotonic() - self._launch_t0, 3), "atyp": atyp, "destination": host, "port": port,
                  "outcome": "answered by the lab (or not a CONNECT)"}
        self.records.append(record)
        self._current.record = record
        return host, port

    def _target(self, host: str, port: int):
        return self._carried.get((host, port), (host, port))

    def _admits(self, host, port, atyp, protocol, target=None):
        if (target or (host, port)) not in self._carried.values():
            self.guard.refuse(host, port, atyp, protocol, reason="not the listener of the lab this gateway maps a destination to")
            self._current.record["outcome"] = "refused"
            return False
        self._current.record["outcome"] = "carried to the listener of the lab"
        return super()._admits(host, port, atyp, protocol, target)

    def _evidence(self) -> dict:
        """The refusals are written by the base gateway at the close, with every request of the launch, so that a reader sees what the browser asked for."""
        return {"requests": self.records}

    def documentation_connects(self) -> list:
        """Every request of the navigation to the documentation destination, in whatever shape it arrived: the host is told by its digits."""
        return [(host, port, atyp) for host, port, atyp in self.addresses if "2001:db8" in host.lower()]

    def summary(self) -> str:
        """What the gateway was asked for, for the message of a verdict: the requests for the destinations of the test as they arrived (with their outcome), and the
        number of the others (the browser's own background traffic, all of it in the evidence file written at the close)."""
        wanted = [record for record in self.records if "2001:db8" in record["destination"].lower() or record["destination"] == IPV4_DESTINATION]
        return "%s and %d other requests (in the evidence file)" % (
            [(r["destination"], r["port"], "atyp %d" % r["atyp"], r["outcome"]) for r in wanted], len(self.records) - len(wanted))

    def requests_for(self, destination: str) -> list:
        """Every request for ``destination`` (an IPv4 literal, as it arrived), as (host, port, address type), in order."""
        return [(host, port, atyp) for host, port, atyp in self.addresses if host == destination]


def _launch(firefox_binary, gateway=None):
    from invisible_playwright import InvisiblePlaywright

    kw = {"seed": 42, "binary_path": firefox_binary, "headless": True, "timezone": "America/New_York"}
    if gateway is not None:
        kw.update(proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway))
    return InvisiblePlaywright(**kw)


def _try(page, failures, url, needle):
    """One fetch of ``url`` from the page: what the page read, and the failure texts the client reported for the request whose URL holds ``needle``."""
    result = page.evaluate(_FETCH_JS, url)
    if not result["ok"]:
        wait_until(lambda: [text for seen, text in failures if needle in seen], FETCH_SECONDS, lambda: page.wait_for_timeout(50))
    return result, [text for seen, text in failures if needle in seen]


def _page_of(browser):
    page = browser.new_context().new_page()
    failures: list = []
    page.on("requestfailed", lambda request: failures.append((request.url, request.failure)))
    page.goto("about:blank")
    return page, failures


def _direct_launch(firefox_binary, monkeypatch, declaration, listener, with_documentation_prefix):
    """One launch with no proxy and ``declaration``: the IPv4 literal of the listener (control), the mapped literal of the same listener, and, when
    asked, the documentation-prefix literal. Returns what was read and the connections the listener heard after each step."""
    monkeypatch.setenv(NETWORK_ENV, declaration)
    seen = {}
    with _launch(firefox_binary) as browser:
        page, failures = _page_of(browser)
        before = len(listener.connections)
        seen["control"] = _try(page, failures, "http://127.0.0.1:%d/" % listener.port, "127.0.0.1")
        wait_until(lambda: len(listener.connections) > before, FETCH_SECONDS, lambda: page.wait_for_timeout(50))
        seen["after_control"] = len(listener.connections) - before
        seen["mapped"] = _try(page, failures, "http://[::ffff:127.0.0.1]:%d/" % listener.port, "[::ffff:")
        seen["after_mapped"] = len(listener.connections) - before
        if with_documentation_prefix:
            seen["documentation"] = _try(page, failures, "http://[%s]:%d/" % (DOCUMENTATION, DOCUMENTATION_HTTP), "[%s]" % DOCUMENTATION)
    return seen


def _declared_v6(declared):
    """The ``v6`` field of every declaration the core made for the launch (``v4=<address>;v6=<0|1>``), in order."""
    return [dict(field.split("=", 1) for field in value.split(";"))["v6"] for value in declared]


def _proxied_launch(firefox_binary, monkeypatch, gateway, listener):
    """One launch behind ``gateway``, the network NOT declared by the test: the core measures the exit of the proxy, declares ``v6`` from it, and the engine takes
    the fact of the exit from that declaration. A page fetches the IPv6 literal of the documentation prefix, then an IPv4 destination the gateway maps to the
    listener. Returns what the page read, what the listener had heard after each fetch, and what the core declared."""
    # A value already set in the environment wins over the core's declaration: the host's, or one a launch of this test set before, would decide in place of the exit.
    monkeypatch.delenv(NETWORK_ENV, raising=False)
    from invisible_playwright import _session

    declared: list = []
    real = _session.declared_network

    def spy(session):
        value = real(session)
        declared.append(value)
        return value

    monkeypatch.setattr(_session, "declared_network", spy)       # a spy that delegates: it records what the core declared, it changes nothing
    seen: dict = {}
    gateway.launch_started()
    with _launch(firefox_binary, gateway) as browser:
        page, failures = _page_of(browser)
        seen["ipv6"] = _try(page, failures, "http://[%s]:%d/" % (DOCUMENTATION, DOCUMENTATION_HTTP), "[%s]" % DOCUMENTATION)
        # A fetch that was answered was carried to the listener before the answer came; one that failed made no connection that is still to come.
        seen["listener_after_ipv6"] = len(listener.connections)
        seen["ipv4"] = _try(page, failures, "http://%s:%d/" % (IPV4_DESTINATION, DOCUMENTATION_HTTP), IPV4_DESTINATION)
        wait_until(lambda: len(listener.connections) > seen["listener_after_ipv6"], FETCH_SECONDS, lambda: page.wait_for_timeout(50))
        seen["listener_after_ipv4"] = len(listener.connections)
    seen["declared_v6"] = _declared_v6(declared)
    return seen


def test_a_direct_ipv6_literal_is_refused_by_the_declared_network(firefox_binary, monkeypatch):
    with _Listener() as direct:
        off = _direct_launch(firefox_binary, monkeypatch, V4_ONLY, direct, with_documentation_prefix=True)
        on = _direct_launch(firefox_binary, monkeypatch, DUAL, direct, with_documentation_prefix=False)

    # The listener is real: its IPv4 literal reaches it, once per launch.
    for name, seen in (("declared off", off), ("declared on", on)):
        control, _failed = seen["control"]
        assert control["ok"], "%s: the IPv4 literal of the local listener was not reached: %s" % (name, seen)
        assert seen["after_control"] == 1, "%s: the listener heard %d connections for one fetch of its IPv4 literal: %s" % (name, seen["after_control"], seen)

    # An IPv4-mapped literal is refused by the engine, declared off or on, and the listener hears nothing for it.
    for name, seen in (("declared off", off), ("declared on", on)):
        result, failed = seen["mapped"]
        assert result["ok"] is False and result["name"] == "TypeError", (
            "%s: the fetch of the mapped literal did not fail as a refused connection (a TimeoutError would be a connect that was attempted): %s" % (name, seen))
        assert failed == [REFUSED], "%s: the client reported %r for the mapped literal, not the engine's refusal: %s" % (name, failed, seen)
        assert seen["after_mapped"] == seen["after_control"], "%s: the listener heard a connection through the mapped literal: %s" % (name, seen)

    # With IPv6 declared off, a direct documentation-prefix literal is refused by the engine: the same failure as a machine with no IPv6 route.
    result, failed = off["documentation"]
    assert result["ok"] is False and result["name"] == "TypeError", (
        "declared off: the direct fetch of %s did not fail as a refused connection (a TimeoutError means a connect was attempted): %s" % (DOCUMENTATION, off))
    assert failed == [REFUSED], "declared off: the client reported %r for the direct documentation-prefix literal: %s" % (failed, off)


def test_an_ipv6_literal_behind_socks_is_refused_locally_when_the_exit_has_no_ipv6(firefox_binary, monkeypatch):
    with _Listener() as behind:
        # The exit has IPv4 only: it has no route to IPv6, so the gateway maps no IPv6 destination (it would refuse a CONNECT for the documentation address) and
        # carries the IPv4 destination of the control to the listener.
        gateway = _GatewayToALocalListener({(IPV4_DESTINATION, DOCUMENTATION_HTTP): ("127.0.0.1", behind.port)})
        try:
            seen = _proxied_launch(firefox_binary, monkeypatch, gateway, behind)
            documentation = gateway.documentation_connects()
            ipv4_requests = gateway.requests_for(IPV4_DESTINATION)
            records = gateway.summary()
        finally:
            gateway.close()            # writes what it refused and every request, under $RUNNER_TEMP/invpw-evidence/

    # The core measured an exit with no IPv6 and said so: the engine's fact for the launch is the exit's (this is what the engine reads, not the host).
    assert seen["declared_v6"] and set(seen["declared_v6"]) == {"0"}, "the core declared v6=%s for an exit with IPv4 only: %s" % (seen["declared_v6"], seen)

    # The proxy works: the IPv4 destination of the same page and the same proxy is carried to the listener, so the refusal below is the literal's.
    assert seen["ipv4"][0] == {"ok": True, "type": "opaque"}, (
        "the fetch of %s behind the SOCKS5 gateway was not carried, so nothing below says anything about the literal: %s; gateway requests %s" % (
            IPV4_DESTINATION, seen, records))
    assert ipv4_requests and {(host, port) for host, port, _atyp in ipv4_requests} == {(IPV4_DESTINATION, DOCUMENTATION_HTTP)}, (
        "the gateway was not asked for %s:%d as such: %s" % (IPV4_DESTINATION, DOCUMENTATION_HTTP, records))
    assert seen["listener_after_ipv4"] > seen["listener_after_ipv6"], "the listener heard nothing for the IPv4 destination: %s" % seen

    # The IPv6 literal fails at once and locally, as it fails on a machine with no IPv6 route: a refusal (a TypeError, never a TimeoutError), the text the client
    # reports for NS_ERROR_CONNECTION_REFUSED, and nothing was sent to the proxy for it nor heard by the listener.
    result, failed = seen["ipv6"]
    assert result["ok"] is False and result["name"] == "TypeError", (
        "the fetch of %s behind a SOCKS5 gateway whose exit has no IPv6 did not fail as a refused connection (a TimeoutError means a connect was attempted): %s; gateway requests %s" % (
            DOCUMENTATION, seen, records))
    assert failed == [REFUSED], "the client reported %r for the literal behind the proxy, not the engine's local refusal: %s; gateway requests %s" % (failed, seen, records)
    assert documentation == [], (
        "the engine sent the proxy %d request(s) for %s (the exit has no IPv6: nothing should be sent): %s; gateway requests %s" % (
            len(documentation), DOCUMENTATION, documentation, records))
    assert seen["listener_after_ipv6"] == 0, "the listener heard a connection for a literal that was refused: %s; gateway requests %s" % (seen, records)


def test_an_ipv6_literal_behind_socks_is_carried_when_the_exit_has_ipv6(firefox_binary, monkeypatch):
    with _Listener() as behind:
        # The exit has IPv4 and IPv6, and the gateway really carries both: the documentation IPv6 address and an IPv4 destination go to the listener.
        gateway = _GatewayToALocalListener({(DOCUMENTATION, DOCUMENTATION_HTTP): ("127.0.0.1", behind.port),
                                            (IPV4_DESTINATION, DOCUMENTATION_HTTP): ("127.0.0.1", behind.port)}, exit_ip6=V6_EXIT)
        try:
            seen = _proxied_launch(firefox_binary, monkeypatch, gateway, behind)
            documentation = gateway.documentation_connects()
            ipv4_requests = gateway.requests_for(IPV4_DESTINATION)
            records = gateway.summary()
            refused = list(gateway.refused)
        finally:
            gateway.close()            # writes what it refused and every request, under $RUNNER_TEMP/invpw-evidence/

    # The core measured an exit with IPv6 and declared it: the engine's fact for the launch is the exit's, whatever the machine under the browser has.
    assert seen["declared_v6"] and set(seen["declared_v6"]) == {"1"}, "the core declared v6=%s for an exit with IPv4 and IPv6: %s" % (seen["declared_v6"], seen)

    # The declared state is what the network does (issue 651): the page proves both families of the exit through the same proxy.
    # IPv6: every CONNECT of the navigation to the documentation destination is the IPv6 literal and port, as an IPv6 address (how many the browser makes is
    # Mozilla's), and the listener behind it answered.
    assert seen["ipv6"][0] == {"ok": True, "type": "opaque"}, (
        "the fetch of %s behind a SOCKS5 gateway whose exit has IPv6 was not carried: %s; failures %s; gateway requests %s" % (DOCUMENTATION, seen["ipv6"][0], seen["ipv6"][1], records))
    assert documentation, "the gateway was asked for no CONNECT to %s:%d: %s" % (DOCUMENTATION, DOCUMENTATION_HTTP, records)
    assert set(documentation) == {(DOCUMENTATION, DOCUMENTATION_HTTP, ATYP_IPV6)}, (
        "every CONNECT to the documentation destination should carry the IPv6 literal %s port %d as an IPv6 address (type %d): %s" % (
            DOCUMENTATION, DOCUMENTATION_HTTP, ATYP_IPV6, documentation))
    assert (DOCUMENTATION, DOCUMENTATION_HTTP) not in refused, "the gateway refused the destination of the lab: %s" % refused
    assert seen["listener_after_ipv6"] >= 1, "the listener behind the gateway heard nothing for the IPv6 literal: %s; gateway requests %s" % (seen, records)
    # IPv4: the same page, the same proxy, an IPv4 destination: carried too.
    assert seen["ipv4"][0] == {"ok": True, "type": "opaque"}, (
        "the fetch of %s behind the same gateway was not carried: %s; gateway requests %s" % (IPV4_DESTINATION, seen["ipv4"], records))
    assert ipv4_requests and {(host, port) for host, port, _atyp in ipv4_requests} == {(IPV4_DESTINATION, DOCUMENTATION_HTTP)}, (
        "the gateway was not asked for %s:%d as such: %s" % (IPV4_DESTINATION, DOCUMENTATION_HTTP, records))
    assert seen["listener_after_ipv4"] > seen["listener_after_ipv6"], "the listener heard nothing for the IPv4 destination: %s" % seen
