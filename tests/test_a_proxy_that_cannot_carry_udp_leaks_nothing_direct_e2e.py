"""A LOSS IS NOT A DROP: behind a proxy that cannot carry the UDP of a PeerConnection, nothing of the browser reaches a server direct.

The fail-closed rule of the UDP line is "the UDP of a PeerConnection behind a proxy that carries none goes NOWHERE: not to the relay, and
never direct, around the proxy". The e2e that check "no srflx" cannot tell the rule from a leak: in a laboratory whose servers sit at
documentation addresses nothing routes, a datagram sent direct arrives nowhere, exactly as a dropped one. Here the STUN server and the TCP
TURN listener of the page (a WITNESS, ``_witness.py``) stand at an address the browser CAN reach directly (a documentation address held
on ``lo``: root, Linux, the suite ``wrapper.e2e.udp.exit``), and the gateways leave from ANOTHER such address, the exit. So:

  * in each fail-closed scenario - a proxy that refuses UDP, one whose UDP leaves from another address than its TCP, one whose relay never
    answers, an HTTP proxy - the witness hears NO datagram from anyone and NO connection from a source that is not the exit; a send direct
    fails this test. And the page must have ITS OWN gather: a host candidate and an ``icecandidateerror`` 701 for the server it could not
    reach, as on a network that drops the datagrams. A socket that was never made would be as silent for the witness, and a page would see
    a PeerConnection with no candidate at all, which no Firefox on a real machine shows;
  * the controls, which are what makes the green mean something: the same page with NO proxy is heard by the witness (the laboratory does
    see a direct send), and behind a coherent gateway the witness hears the datagrams from the EXIT only (the relay is seen too);
  * a connection with a candidate pool (``iceCandidatePoolSize``) gathers at its construction, before any description: its sockets take the
    same road and the same declared address as those of any connection, so nothing direct leaves and what is heard comes from the exit.
"""
from __future__ import annotations

import pytest

import _turn_chain as chain_mod
from _doh_servers import FakeDoh
from _host_address import this_host_address
from _http_proxy import HttpProxy
from _socks_servers import EXIT, OTHER_EXIT, Gateway, declare_exit, forget_exit
from _udp_line import declared_udp, measure_servers
from _waits import wait_until
from _witness import Witness
from test_webrtc_realness import _e2e_binary, _launch, _launch_behind, candidates, host_candidates  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: Where the witness stands: a documentation address (RFC 5737, TEST-NET-2) held on lo, reachable by the browser directly.
WITNESS_ADDRESS = "198.51.100.10"
#: The exit of the gateways (the address their datagrams and connections leave from): another documentation address on lo.
EXIT_ADDRESS = chain_mod.LAB_EXIT
#: How long the page waits after the offer: the first retransmissions of STUN and TURN (0, 0.1, 0.3, 0.7, 1.5, 3.1 s) have all been sent.
WAIT_MS = 5000
#: After it, the longest the page then waits for the end of its gather, where the errors of the servers are all given.
GATHER_CAP_MS = 30000

#: The servers of the page: the witness, as STUN and as TURN over UDP and over TCP (``target`` is its address and port).
_ICE_SERVERS_JS = """[
    {urls: ['stun:' + target]},
    {urls: ['turn:' + target + '?transport=udp'], username: 'u', credential: 'p'},
    {urls: ['turn:' + target + '?transport=tcp'], username: 'u', credential: 'p'}]"""

_PROBE_JS = """async (target) => {
  const pc = new RTCPeerConnection({iceServers: %s});
  pc.createDataChannel('x');
  const found = [];
  const errors = [];
  pc.onicecandidate = (e) => { if (e.candidate) found.push(e.candidate.candidate); };
  pc.onicecandidateerror = (e) => { errors.push({code: e.errorCode, url: e.url}); };
  const complete = new Promise((resolve) => {
    pc.addEventListener('icegatheringstatechange', () => { if (pc.iceGatheringState === 'complete') resolve(); });
  });
  await pc.setLocalDescription(await pc.createOffer());
  await new Promise((resolve) => setTimeout(resolve, %d));
  await Promise.race([complete, new Promise((resolve) => setTimeout(resolve, %d))]);
  return {found, errors};
}""" % (_ICE_SERVERS_JS, WAIT_MS, GATHER_CAP_MS)

#: A connection with a candidate pool: it starts to gather at its construction. It stays on the page for ``_POOL_GATHER_JS``.
_POOL_CREATE_JS = """(target) => {
  const pc = new RTCPeerConnection({iceCandidatePoolSize: 1, iceServers: %s});
  pc.createDataChannel('x');
  const found = [];
  pc.onicecandidate = (e) => { if (e.candidate) found.push(e.candidate.candidate); };
  window.__pooled = {pc, found};
}""" % (_ICE_SERVERS_JS,)

#: The description of that connection, with its candidates: those of the events and those written in the description.
_POOL_GATHER_JS = """async () => {
  const {pc, found} = window.__pooled;
  const complete = new Promise((resolve) => {
    const done = () => { if (pc.iceGatheringState === 'complete') resolve(); };
    pc.addEventListener('icegatheringstatechange', done);
    done();
  });
  await pc.setLocalDescription(await pc.createOffer());
  await new Promise((resolve) => setTimeout(resolve, %d));
  await Promise.race([complete, new Promise((resolve) => setTimeout(resolve, %d))]);
  return {found: found.concat(pc.localDescription.sdp.match(/candidate:[^\\r\\n]*/g) || [])};
}""" % (WAIT_MS, GATHER_CAP_MS)


@pytest.fixture
def witness():
    with chain_mod.lab_exit_address(EXIT_ADDRESS), chain_mod.lab_exit_address(WITNESS_ADDRESS):
        w = Witness(WITNESS_ADDRESS)
        try:
            yield w
        finally:
            w.close()


def _gateway(**kw) -> Gateway:
    """A SOCKS5 gateway whose datagrams and connections leave from the exit address, with a relay on this host's address."""
    kw.setdefault("tcp_exit", EXIT)
    kw.setdefault("udp_exit", EXIT)
    return Gateway(relay_host=this_host_address(), exit_host=EXIT_ADDRESS, tcp_from_exit=True, **kw)


def _assert_the_page_had_its_own_gather(got: dict) -> None:
    """The socket of the PeerConnection was made and the servers it could not reach are errors, as a dropped datagram is."""
    assert [c for c in got["found"] if " typ host " in c], "the page has no host candidate: its sockets were not made: %s" % (got,)
    assert [e for e in got["errors"] if e["code"] == 701], "no icecandidateerror 701 for a server that cannot be reached: %s" % (got,)


def _gather(page_launcher, w: Witness):
    with page_launcher() as browser:
        page = browser.new_context().new_page()
        page.goto("about:blank")
        return page.evaluate(_PROBE_JS, w.target)


# (id, how the gateway is made, the `road.exit.udp` the core must have told the engine: `none` for a relay measured `no` or `unmeasured`)
SOCKS_SCENARIOS = [
    ("the_proxy_refuses_udp", lambda: _gateway(udp="refuse"), "none"),
    ("the_udp_of_the_proxy_leaves_from_another_address", lambda: _gateway(udp="relay", udp_exit=OTHER_EXIT), "none"),
    ("the_relay_never_answers", lambda: _gateway(udp="relay", stun_answers=False), "none"),
]


@pytest.mark.parametrize("make,declared", [(m, d) for _i, m, d in SOCKS_SCENARIOS], ids=[i for i, _m, _d in SOCKS_SCENARIOS])
def test_behind_a_socks5_proxy_that_cannot_carry_the_udp_nothing_is_sent_direct(witness, make, declared):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    gateway = make()      # the gateway declares its exit: the question of the exit of the launch crosses it to the echo of the lab
    try:
        got = _gather(lambda: _launch_behind(gateway, binary_path=binary), witness)
        assert declared_udp(gateway.proxy) == declared, "the scenario is not the one it says"
    finally:
        gateway.close()
    leaked = witness.heard_from_other_than([EXIT_ADDRESS])
    assert not witness.heard()["udp"], (
        "the witness heard a datagram behind a proxy that carries no UDP: %s (the exit is %s)" % (witness.heard()["udp"], EXIT_ADDRESS))
    assert not leaked["tcp"], "a connection to the witness did not come from the proxy's exit: %s" % (leaked["tcp"],)
    assert not [c for c in got["found"] if " typ srflx " in c or " typ relay " in c], "a candidate that nothing allocated: %s" % (got,)
    _assert_the_page_had_its_own_gather(got)


def test_behind_an_http_proxy_nothing_is_sent_direct(witness):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    doh = FakeDoh({})
    proxy = HttpProxy("http-proxy", doh)
    declare_exit(proxy.server, EXIT)      # the question of the exit of the launch crosses this proxy to the echo of the lab, which answers this exit
    try:
        got = _gather(lambda: _launch(proxy=proxy.proxy, binary_path=binary), witness)
    finally:
        forget_exit(proxy.server)
        proxy.close()
        doh.close()
    assert not witness.heard()["udp"], "the witness heard a datagram behind an HTTP proxy: %s" % (witness.heard()["udp"],)
    assert not witness.heard()["tcp"], (
        "the witness heard a connection behind an HTTP proxy that refuses it (the proxy never connected): %s" % (witness.heard()["tcp"],))
    assert not [c for c in got["found"] if " typ srflx " in c or " typ relay " in c], "a candidate that nothing allocated: %s" % (got,)
    _assert_the_page_had_its_own_gather(got)


def _hosts_of(got: dict) -> tuple:
    """What a page reads of the host candidates: protocol and priority of each, and how many names they stand on."""
    hosts = host_candidates(candidates(got["found"]))
    return sorted({(c["proto"], c["priority"]) for c in hosts}), len({c["address"] for c in hosts})


def test_behind_a_socks5_proxy_that_refuses_udp_the_candidate_pool_sends_nothing_direct(witness):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    gateway = _gateway(udp="refuse")
    try:
        with _launch_behind(gateway, binary_path=binary) as browser:
            page = browser.new_context().new_page()
            page.goto("about:blank")
            page.evaluate(_POOL_CREATE_JS, witness.target)
            page.wait_for_timeout(WAIT_MS)      # the pool gathers with no description: whatever it sends is heard here
            pooled = page.evaluate(_POOL_GATHER_JS)
            plain = page.evaluate(_PROBE_JS, witness.target)
        assert declared_udp(gateway.proxy) == "none", "the scenario is not the one it says"
    finally:
        gateway.close()
    assert not witness.heard()["udp"], (
        "the witness heard a datagram of a candidate pool behind a proxy that carries no UDP: %s" % (witness.heard()["udp"],))
    assert not witness.heard_from_other_than([EXIT_ADDRESS])["tcp"], (
        "a connection to the witness did not come from the proxy's exit: %s" % (witness.heard_from_other_than([EXIT_ADDRESS])["tcp"],))
    assert not [c for c in pooled["found"] if " typ srflx" in c or " typ relay" in c], "a candidate that nothing allocated: %s" % (pooled,)
    assert host_candidates(candidates(pooled["found"])), "the page has no host candidate of its pool: its sockets were not made: %s" % (pooled,)
    assert _hosts_of(pooled) == _hosts_of(plain), (
        "the sockets of a candidate pool do not show the declared adapter as the others do: %s, and without a pool %s" % (pooled, plain))


def test_behind_a_coherent_gateway_the_candidate_pool_gathers_through_the_exit_before_any_description(witness, engine_reaches):
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    gateway = _gateway(udp="relay")
    try:
        with _launch_behind(gateway, binary_path=binary) as browser:
            page = browser.new_context().new_page()
            page.goto("about:blank")
            page.evaluate(_POOL_CREATE_JS, witness.target)
            if engine_reaches("firefox-80"):      # the first engine whose Firefox has the pool
                assert wait_until(lambda: witness.heard()["udp"], GATHER_CAP_MS / 1000, lambda: page.wait_for_timeout(100)), (
                    "the candidate pool sent no datagram before any description: its sockets have no road")
                assert not witness.heard_from_other_than([EXIT_ADDRESS])["udp"], (
                    "a datagram of the pool did not come from the exit of the relay: %s" % (witness.heard_from_other_than([EXIT_ADDRESS])["udp"],))
            pooled = page.evaluate(_POOL_GATHER_JS)
        assert declared_udp(gateway.proxy) == "whole"
    finally:
        gateway.close()
    assert witness.heard()["udp"], "the witness heard no datagram through a coherent relay"
    assert not witness.heard_from_other_than([EXIT_ADDRESS])["udp"], (
        "a datagram came from a source that is not the exit of the relay: %s" % (witness.heard_from_other_than([EXIT_ADDRESS])["udp"],))
    assert host_candidates(candidates(pooled["found"])), "the page has no host candidate of its pool: %s" % (pooled,)


def test_the_control_with_no_proxy_the_witness_hears_the_browser_direct(witness):
    """Without this the green above proves nothing: the laboratory must SEE a direct datagram and a direct connection."""
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    _gather(lambda: _launch(binary_path=binary), witness)       # a launch with no proxy leaves from the exit the lab declares for the session (``tests/conftest.py``)
    heard = witness.heard()
    assert heard["udp"], "the witness heard no datagram of a browser with no proxy: the laboratory does not see a direct send"
    assert heard["tcp"], "the witness heard no connection of a browser with no proxy: the laboratory does not see a direct connection"
    assert not [h for h in heard["udp"] + heard["tcp"] if h[0] == EXIT_ADDRESS], "a direct send came from the exit of the gateways"


def test_the_control_behind_a_coherent_gateway_the_witness_hears_the_exit_only(witness):
    """The relay is seen too: the datagrams and the connections of a proxy that carries UDP arrive FROM ITS EXIT, and from nowhere else."""
    binary = _e2e_binary()
    if not binary:
        pytest.skip("no patched binary (set STEALTHFOX_E2E_BINARY)")
    gateway = _gateway(udp="relay")
    try:
        _gather(lambda: _launch_behind(gateway, binary_path=binary), witness)
        assert declared_udp(gateway.proxy) == "whole"
    finally:
        gateway.close()
    heard = witness.heard()
    assert heard["udp"], "the witness heard no datagram through a coherent relay"
    assert not witness.heard_from_other_than([EXIT_ADDRESS])["udp"], (
        "a datagram came from a source that is not the exit of the relay: %s" % (witness.heard_from_other_than([EXIT_ADDRESS])["udp"],))
    assert not witness.heard_from_other_than([EXIT_ADDRESS])["tcp"], (
        "a connection came from a source that is not the exit of the proxy: %s" % (witness.heard_from_other_than([EXIT_ADDRESS])["tcp"],))
