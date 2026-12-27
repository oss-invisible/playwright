"""E2E: when the exit of a proxy changes while a session is open, the IPv6 host a page gathers follows the new exit when the exit keeps its families, and stays the one of the launch when the exit gains or loses a family; retail Firefox behind the same gateway goes on.

The decision is wrapper-08: the check that finds a new exit with the families of the launch (IPv4 only, or IPv4 and IPv6) sends the engine the road of that exit again (``Browser.setBrowserProxy`` repeated with
``road.exit.v6`` the IPv6 address of the new exit) and measures the UDP of the new exit again; the engine takes the IPv6 host WebRTC gathers from that road. When the exit changes FAMILY the road is not sent (the families are the engine's,
read once): the known limit of this version. This test is the proof from a page, with the retail browser behind the same double as the reference of the outcome. The zone and the position are in
tests/test_the_zone_follows_the_exit_against_retail_e2e.py, the same double; here they are read again only to say that the exit did change (a case that the check never saw proves nothing about the road).

What a site can read. ``RTCPeerConnection`` with no ICE server, a data channel, ``setLocalDescription``, and the candidates until ``iceGatheringState`` says ``complete``: the host candidates, and the IPv6 ones among them. A page reads a host
address in the clear only when the browser does not hide it behind an mDNS name. In Firefox the hiding follows ``media.peerconnection.ice.obfuscate_host_addresses`` (True in the prefs of the core, as in retail Firefox) and is lifted for a
window that is capturing or has a camera or microphone permission granted, and for a host named in the ``.blocklist`` pref (``PeerConnectionImpl::GetPrefObfuscateHostAddresses`` in dom/media/webrtc/jsapi/PeerConnectionImpl.cpp, which asks
``MediaManager::IsActivelyCapturingOrHasAPermission``; the same permission also lifts the gathering of the default address only, ``GetPrefDefaultAddressOnly``). So, with the prefs as the core sets them, a page reads the address in the /64 of the
exit from a gathering made while a ``getUserMedia`` stream is on or after the camera or the microphone was allowed, and does not otherwise. This cell grants no permission: its launch sets the pref to False (``CLEAR_HOST_ADDRESSES``), which
the other launches of the tests of this wrapper do not (they leave it True; ``test_a_host_with_ipv6_addresses_gathers_through_an_ipv4_relay`` of tests/test_webrtc_realness.py is the other that sets it False), so that the address read is the one
the engine would have put behind the name.

The double. A SOCKS5 gateway of ``_socks_servers`` (``coherent``). Case A, the same families: the exit is IPv4 ``EXIT`` and IPv6 ``V6_EXIT`` (3fff::/20, the documentation range the engine accepts as the network of a home: 2001:db8::/32 is refused
by it), and the change is ``declare_exit(server, SECOND_EXIT, V6_OTHER_EXIT)``, another /64. Case B, the family change: the exit is IPv4 only, and the change is ``declare_exit(server, SECOND_EXIT, V6_OTHER_EXIT)``, an exit that gained IPv6: the IPv6 of the new exit is the one of the pair of ``SECOND_EXIT`` in the GeoIP database of the lab (``FAKE_PROXY_EXITS6`` of scripts/ci_lab_geoip.py: London, as ``SECOND_EXIT``), so the two families of the exit say one zone.
Case C, the family change the other way: the exit is IPv4 and IPv6 (``V6_EXIT``), and the change leaves IPv4 only. ``declare_exit(server, v4, None)`` does not forget the IPv6 exit a gateway declared (tests/_socks_servers.py), so when the new
IPv6 is None ``change_the_exit`` calls ``forget_exit`` first and then declares the IPv4 exit alone. The relay is coherent with the exit it declares: the fake STUN servers of the gateway answer the new addresses (``change_the_exit``), so the UDP verdict
of the new exit is a coherent one, as it is for a proxy whose exit really changed. The exit is asked THROUGH the gateway by the core, as in a launch (``_lab_egress.DeclaredExit``), nothing is stubbed. After the change the instance makes the check
due (``_ultimo_controllo_uscita = time.monotonic() - _INTERVALLO_CONTROLLO_USCITA_S - 1``: the 120 s between two checks are the cost limit of the product and not the behaviour under proof: that limit is proven where the product is tested alone, ``tests/test_the_zone_follows_the_exit.py::test_until_the_interval_has_gone_by_a_new_context_keeps_the_zone_of_the_old_exit_and_then_takes_the_new_one``,
and it is the known limit of the CHANGELOG ("until then a page sees the address of the new exit with the zone of the old one"); the time of the last check is set back from the monotonic
clock because 0.0 is due only once the clock has run for more than 120 s) and ``context.new_page()`` in the same context starts it.

What each case reads:

* A, ours: before the change the IPv6 host is in the /64 of the first exit; after it, on the SAME page and on a page opened after the change, each gather held until its IPv6 host is in the /64 of the second exit (the engine reads the road at each
  command, so the wait is for the condition, never for a time); the zone follows (Europe/London) and the position is a fix of London.
* B, ours: before the change the page has host candidates and none is IPv6; after the exit gained IPv6, on the same page and on a new page, still none (the road of the launch stays), while the zone and the position follow.
* C, ours: before the change the page has an IPv6 host in the /64 of the first exit; after the exit lost IPv6, on the same page and on a new page, it still has one in that /64 (no road was sent, the road of the launch stays), while the zone and
  the position follow.
* D, ours: as said above, for each of ``refuse``, ``hold`` and ``drop``.
* retail Firefox 162 (``INVPW_RETAIL_FIREFOX``; a missing reference is red, never a skip), behind the same gateway by its prefs, in the three cases (and in the three modes of D): the launch succeeds, the page loads before and after ``declare_exit``, and a page loaded after it loads.
  Its host candidates are those of the machine, not of the exit, so retail is judged on the outcome only.

The declared difference, B: ``IPV6_HOST_AFTER_A_FAMILY_CHANGE``. It is the known limit of this version (CHANGELOG, "Known limit: when the exit changes family (it gains or loses IPv6), the road and the network WebRTC declares stay those of the launch";
decision wrapper-08). The test is red if an IPv6 host appears where the limit says none (the limit changed and the declaration did not), and it is red if the declaration says there is one and none appears.
stock-test: tests/test_the_road_follows_the_exit_against_retail_e2e.py::test_the_known_limit_an_exit_that_gains_ipv6_leaves_the_page_without_an_ipv6_host

The declared difference, C: ``LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6``. The same limit the other way: the page gathers an IPv6 host in the /64 of the FIRST exit after the exit lost IPv6. The test is red if the declaration says it does and the page
gathers none, or one outside that /64, and red if the declaration says it does not and the page gathers one.
stock-test: tests/test_the_road_follows_the_exit_against_retail_e2e.py::test_the_known_limit_an_exit_that_loses_ipv6_leaves_the_road_of_the_launch_to_the_page

Case D, the same families and a proxy that does not carry the second UDP ASSOCIATE. After a change of exit with the same families the product measures the UDP of the new exit again, which is one UDP ASSOCIATE more at the proxy. A real proxy can
refuse it, keep it waiting or accept it and drop the datagrams, and the gateway can be told to do each of them for the associations that come from then on (``udp_from_now`` of tests/_socks_servers.py: ``refuse``, ``hold``, ``drop``; the one that is open stays). A measurement that
meets one of them is not a failed measurement: the UDP of the new exit is not carried by that proxy, the session declares the road of a launch behind the new exit with the same proxy (UDP ``none``), and what the page gathers is what a launch of that kind gathers. So each mode has a
REFERENCE: ours launched afresh behind a gateway already on the SECOND exit (``SECOND_EXIT``, ``V6_OTHER_EXIT``) with ``udp_from_now(mode)`` called before the launch, so that its first measurement meets the mode, and one page that gathers once. Ours, with the exit IPv4 and IPv6 (``V6_EXIT``
to ``V6_OTHER_EXIT``) as in A and the gateway set to the mode just before the change, reads: the gateway did receive an ASSOCIATE after the switch (without it the cell judges nothing: that red is "stuck", named, and it is not an outcome; it prints what the gateway saw), the page opens,
the zone and the position are those of the new exit, a page opened after the change gathers as the reference does (the class of its IPv6 hosts is the reference's: none, all in the /64 of the second exit, all in the /64 of the first, or other; held until the product says it, with the guard), and no IPv6 host is in
the /64 of the FIRST exit (the old exit is not left declared). Retail Firefox 162 behind the same gateway, with the same switch and the same change, is judged on the outcome only (the launch succeeds and the pages load): it sends no ASSOCIATE, so there is no counter to wait for in its case,
and the number the gateway counted is printed for information.

Prediction of the red (a reasoning, not a run): on a wrapper without the road that follows the exit, an engine that takes the IPv6 host from the road it is sent is never told the second road and reads the IPv6 host from the road of the launch, so the two "after" tests of A read the /64 of the
first exit on every gather, of the same page and of the new page; on an engine that observes the IPv6 host from the STUN servers of the launch, whether the gather follows the relay of the gateway there is not known from here. Cases B and C and the retail
tests do not change: B and C are the limit, which stays. For D, a wrapper without the road that follows the exit measures nothing again, so no ASSOCIATE reaches the gateway after the switch and the precondition is red ("stuck").

A wait that reaches its guard is not an outcome. ``gather_until``, ``zone_until`` and ``position_until`` record a block when ``DEADLINE_S`` expires (the page and the reading, what it waited for, the limit, what it read at each look) and return the last look, which the record keeps; each test
looks at the blocks of the readings it judges BEFORE it compares anything, and a block is the red ``BLOCKED, no finding about the product`` with the name of every blocked reading; a test never fails for the block of a reading it does not judge. The ``stuck`` of a gathering that does not complete
and the ``STUCK`` of the gateway that receives no ASSOCIATE are named reds of their own and stay as they are.

Where it runs. The row ``wrapper.e2e.doh`` of ci/required-suites.json (Linux and Windows, the legs that install retail).
"""
from __future__ import annotations

import ipaddress
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_cells as cells
import _retail_reference as retail
from _fission_frames import Sites, launch
from _ipv6_documentation import V6_EXIT, V6_OTHER_EXIT, V6_OTHER_PREFIX, V6_PREFIX
from _proxy_lab import RETAIL_PREFS
from _socks_servers import EXIT, SECOND_EXIT, coherent, declare_exit, forget_exit
from _udp_line import measure_servers
from _waits import wait_until
from test_the_zone_follows_the_exit_against_retail_e2e import LONDON, LONDON_POINT, NEW_YORK, NEW_YORK_POINT, make_the_check_due, problems_of_position
from test_webrtc_realness import candidates, host_candidates

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: The guard against a hang of a wait for a condition, never a measure: a healthy run is far inside it. At the deadline ``wait_until`` stops and returns False, and the waits of the test (``gather_until``, ``zone_until``, ``position_until``)
#: record a block (``block``) and return the last look: the red is the BLOCKED that each test raises before it compares, never an outcome of the comparison.
DEADLINE_S = 60.0
#: The readings the zone and the position of a record are judged on (``the_zone_and_the_position_of``): a test that judges them is stopped by a block of any of these and of no other.
ZONE_AND_POSITION = ("same page zone", "same page position", "new page zone")
#: THE DECLARED DIFFERENCE (the known limit of this version, CHANGELOG and decision wrapper-08): whether a page gathers an IPv6 host after the exit GAINED IPv6 (the road of the launch, with no IPv6, stays).
#: stock-test: tests/test_the_road_follows_the_exit_against_retail_e2e.py::test_the_known_limit_an_exit_that_gains_ipv6_leaves_the_page_without_an_ipv6_host
IPV6_HOST_AFTER_A_FAMILY_CHANGE = False
#: THE DECLARED DIFFERENCE, the same limit the other way (CHANGELOG and decision wrapper-08): whether a page gathers an IPv6 host in the /64 of the FIRST exit after the exit LOST IPv6 (the road of the launch, with that IPv6, stays).
#: stock-test: tests/test_the_road_follows_the_exit_against_retail_e2e.py::test_the_known_limit_an_exit_that_loses_ipv6_leaves_the_road_of_the_launch_to_the_page
LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6 = True

#: What the gateway does to the UDP ASSOCIATEs that arrive after the exit changes (``Gateway.udp_from_now``), the three classes of a proxy that does not carry the second one.
SECOND_ASSOCIATE_MODES = ("refuse", "hold", "drop")

#: The prefs of the launch of ours that let a page read the host addresses it gathers (retail hides them behind mDNS names, and so does ours by default).
CLEAR_HOST_ADDRESSES = {"media.peerconnection.ice.obfuscate_host_addresses": False}

#: The gathering of a page, in two parts so that no clock is in the page: ``START_GATHER_JS`` starts it and returns at once, the candidate lines and ``complete`` arrive in ``window.__gather``, and the test polls it with a deadline of its own
#: (a gathering that never completes is a red named "stuck", with what it had).
START_GATHER_JS = r"""() => {
  const g = window.__gather = {complete: false, candidates: []};
  const pc = new RTCPeerConnection({iceServers: []});
  pc.createDataChannel('');
  pc.addEventListener('icecandidate', e => { if (e.candidate && e.candidate.candidate) g.candidates.push(e.candidate.candidate); });
  pc.addEventListener('icegatheringstatechange', () => { if (pc.iceGatheringState === 'complete') { g.complete = true; try { pc.close(); } catch (e) {} } });
  pc.setLocalDescription().catch((e) => { g.error = String(e); g.complete = true; });
  return true;
}"""
READ_GATHER_JS = "window.__gather.complete ? window.__gather : null"
#: The zone a page reads is read in the realm of the PAGE, the one a site's script runs in: an inline script of the page defines ``window.__zone`` and the test calls it. ``page.evaluate`` of the client runs in a
#: sandbox of its own (the "caller" world, ``FrameTree._createGlobal`` of Juggler) whose zone is the one its context had when it was born: a zone that moves while the page is open moves the realm of the page
#: (``BrowsingContext::DidSet(TimezoneOverride)``) and not that sandbox, so ``page.evaluate("Intl...")`` on a page that was open before the change reads the old zone for as long as the page lives, while a page opened after
#: it reads the new one. No site can read that sandbox, so a zone read through it says nothing about what a site reads (the cell of the zone, which reads through a function of the page, passes on the same engine).
ZONE_JS = "window.__zone()"
#: The page of the cells (``%s`` is its title): the function a test calls to read the zone in the realm of the page.
PAGE = "<!doctype html><meta charset=utf-8><title>%s</title><script>window.__zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;</script>"
POSITION_JS = """() => new Promise((resolve) => navigator.geolocation.getCurrentPosition(
  (p) => resolve({lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy}), (e) => resolve({error: e.code, message: e.message})))"""


def serve(sites: Sites) -> None:
    sites.route("A", "/", PAGE % "road")
    sites.route("A", "/again", PAGE % "road again")


def change_the_exit(gateway: Any, v4: str, v6: Optional[str]) -> None:
    """The gateway's exit is ``v4`` (and ``v6``) from now on: what the lab answers to the question of the exit, and what its relay's STUN servers map (``FakeStun.mapped_ip``), so that the UDP verdict of the new exit is a coherent one."""
    if v6 is None:
        # ``declare_exit`` with no IPv6 leaves the IPv6 exit an earlier call declared: an exit that LOST IPv6 forgets it first.
        forget_exit(gateway.server)
    declare_exit(gateway.server, v4, v6)
    gateway.stun.mapped_ip = v4
    if gateway.stun6 is not None and v6 is not None:
        gateway.stun6.mapped_ip = v6


def in_prefix(address: str, prefix: str) -> bool:
    try:
        return ipaddress.ip_address(address) in ipaddress.ip_network(prefix)
    except ValueError:
        return False


def gather(page: Any) -> Dict[str, Any]:
    """One gathering on ``page``: whether it completed (a guard that expires says it did not: stuck, with the lines it had), the host addresses, and the IPv6 ones among them."""
    page.evaluate(START_GATHER_JS)
    done = wait_until(lambda: page.evaluate(READ_GATHER_JS) is not None, DEADLINE_S, lambda: page.wait_for_timeout(50))
    state = page.evaluate("window.__gather")
    hosts = [c["address"] for c in host_candidates(candidates(state["candidates"]))]
    return {"complete": done, "hosts": hosts, "v6": [a for a in hosts if ":" in a]}


def says_prefix(prefix: str):
    """The condition on a gathering: it completed and every IPv6 host it has is in ``prefix`` (and there is one)."""
    return lambda look: look["complete"] and bool(look["v6"]) and all(in_prefix(a, prefix) for a in look["v6"])


def block(blocked: List[Dict[str, Any]], reading: str, waiting_for: str, looks: List[Any]) -> None:
    """A wait on ``reading`` (the page and what is read of it) reached its guard: what it waited for, the limit, and what it read at each look (a repeated look once)."""
    blocked.append({"reading": reading, "waiting_for": waiting_for, "limit_s": DEADLINE_S, "looks": list(looks)})


def fail_if_blocked(record: Dict[str, Any], *readings: str) -> None:
    """BEFORE any comparison: a wait that reached its guard on one of ``readings`` is a red ``BLOCKED``, with the name of each reading, what it waited for, the limit and what it read at each look, and never an outcome of the comparison."""
    found = [b for b in record["blocked"] if b["reading"] in readings]
    if found:
        pytest.fail("BLOCKED, no finding about the product: a wait reached its limit before the page said what it waited for:\n  " + "\n  ".join(
            "%s: waited for %s, limit %s s; read at each look: %r" % (b["reading"], b["waiting_for"], b["limit_s"], b["looks"]) for b in found), pytrace=False)


def gather_until(page: Any, good, trail: List[Any], name: str, blocked: List[Dict[str, Any]], waiting_for: str) -> Dict[str, Any]:
    """The gathering that says what the product promises (``good``, said in words by ``waiting_for``), taken again while it does not, with the browser going on; ``trail`` keeps what each look held. With ``good`` None it is one gathering. When the guard expires the wait is blocked (``blocked``, reading ``name gather``) and the last gathering is returned."""
    seen: List[Dict[str, Any]] = []
    looks: List[Any] = []

    def done() -> bool:
        seen[:] = [gather(page)]
        look = "%s%s" % (seen[0]["hosts"], "" if seen[0]["complete"] else " (the gathering did not complete: stuck)")
        trail.append("%s: %s" % (name, look))
        if not looks or looks[-1] != look:
            looks.append(look)
        return good is None or good(seen[0])

    if not wait_until(done, DEADLINE_S, lambda: page.wait_for_timeout(50)):
        block(blocked, "%s gather" % name, waiting_for, looks)
    return seen[0]


def zone_until(page: Any, zone: Optional[str], trail: List[Any], name: str, blocked: List[Dict[str, Any]]) -> Any:
    """The zone a page reads, taken again until it is ``zone`` (None: once). When the guard expires the wait is blocked (reading ``name zone``) and the last zone is returned."""
    seen: List[Any] = []
    looks: List[Any] = []

    def done() -> bool:
        seen[:] = [page.evaluate(ZONE_JS)]
        trail.append("%s zone: %s" % (name, seen[0]))
        if not looks or looks[-1] != seen[0]:
            looks.append(seen[0])
        return zone is None or seen[0] == zone

    if not wait_until(done, DEADLINE_S, lambda: page.wait_for_timeout(50)):
        block(blocked, "%s zone" % name, "the zone %s" % zone, looks)
    return seen[0]


def position_until(page: Any, point, trail: List[Any], name: str, blocked: List[Dict[str, Any]]) -> Any:
    """The position a page is given, taken again until it is a fix of ``point`` within its accuracy (None: once). When the guard expires the wait is blocked (reading ``name position``) and the last position is returned."""
    seen: List[Any] = []
    looks: List[Any] = []

    def done() -> bool:
        seen[:] = [page.evaluate(POSITION_JS)]
        trail.append("%s position: %s" % (name, seen[0]))
        if not looks or looks[-1] != seen[0]:
            looks.append(seen[0])
        return point is None or not problems_of_position(seen[0], point)

    if not wait_until(done, DEADLINE_S, lambda: page.wait_for_timeout(50)):
        block(blocked, "%s position" % name, "a fix of %s within the accuracy it declares" % (point,), looks)
    return seen[0]


def ours_through_a_change(firefox_binary: str, declared: Any, v6_before: Optional[str], v6_after: Optional[str], follows: Optional[str]):
    """Ours behind the gateway, read before and after the exit changes (and on a page opened after it). ``follows`` is the /64 the IPv6 host must come to say after the change (None: the gathering is read once, after the zone has
    followed: it is the case where nothing is sent and there is nothing to wait for)."""
    with Sites() as sites, coherent(exit_ip=EXIT, exit_ip6=v6_before) as gateway:
        serve(sites)
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto", extra_prefs=CLEAR_HOST_ADDRESSES)
        with session as browser:
            context = browser.new_context()
            context.grant_permissions(["geolocation"])
            page = context.new_page()
            page.goto(sites.url("A", "/"), wait_until="load")
            trail: List[Any] = []
            blocked: List[Dict[str, Any]] = []
            record: Dict[str, Any] = {"trail": trail, "blocked": blocked}
            record["before"] = {"gather": gather(page), "zone": page.evaluate(ZONE_JS), "position": page.evaluate(POSITION_JS)}
            asked = len(declared.proxied_questions)
            change_the_exit(gateway, SECOND_EXIT, v6_after)
            # The check is DUE (the 120 s between two checks are the cost limit of the product, not the behaviour under proof; that limit is proven alone in
            # tests/test_the_zone_follows_the_exit.py::test_until_the_interval_has_gone_by_a_new_context_keeps_the_zone_of_the_old_exit_and_then_takes_the_new_one
            # and is the known limit of the CHANGELOG); a new page in the same context starts it.
            make_the_check_due(session)
            second = context.new_page()
            record["asked_after_change"] = len(declared.proxied_questions) - asked
            good = None if follows is None else says_prefix(follows)
            # The zone first: it says the check found the new exit, so that a gathering that must NOT change is read after the product has had its say.
            record["after"] = {"zone": zone_until(page, LONDON["zone"], trail, "same page", blocked), "position": position_until(page, LONDON_POINT, trail, "same page", blocked)}
            waiting = "" if follows is None else "a completed gathering with an IPv6 host and every one in %s" % follows
            record["after"]["gather"] = gather_until(page, good, trail, "same page", blocked, waiting)
            second.goto(sites.url("A", "/again"), wait_until="load")
            record["fresh"] = {"zone": zone_until(second, LONDON["zone"], trail, "new page", blocked), "gather": gather_until(second, good, trail, "new page", blocked, waiting)}
            return record


def what_the_gateway_saw(gateway: Any) -> str:
    """What the gateway counted of the UDP ASSOCIATEs it met after the switch, one entry per association, for the message of a red."""
    seen = [(a.mode, "arrived" if a.arrived.is_set() else "not arrived", "datagrams discarded %d" % a.datagrams_discarded if a.mode == "drop" else "", "released" if a.released.is_set() else "open")
            for a in list(gateway.associates_after_switch)]
    return "%d association(s) after the switch: %r" % (gateway.udp_associates_after_switch, seen)


def class_of_the_ipv6_hosts(look: Optional[Dict[str, Any]]) -> str:
    """Which kind of IPv6 hosts a gathering has: ``stuck`` (it did not complete), ``none``, ``second`` (all in the /64 of the second exit), ``first`` (all in the /64 of the first) or ``other``."""
    if look is None or not look["complete"]:
        return "stuck"
    if not look["v6"]:
        return "none"
    for name, prefix in (("second", V6_OTHER_PREFIX), ("first", V6_PREFIX)):
        if all(in_prefix(a, prefix) for a in look["v6"]):
            return name
    return "other"


def reference_launch(firefox_binary: str, sites: Sites, mode: str) -> Dict[str, Any]:
    """Ours launched afresh behind a gateway that is already on the SECOND exit and meets every UDP ASSOCIATE, the first measurement of the launch included, with ``mode``: the page it gathers is what a launch behind the new exit with that proxy declares."""
    with coherent(exit_ip=SECOND_EXIT, exit_ip6=V6_OTHER_EXIT) as gateway:
        gateway.udp_from_now(mode)
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto", extra_prefs=CLEAR_HOST_ADDRESSES)
        with session as browser:
            context = browser.new_context()
            page = context.new_page()
            page.goto(sites.url("A", "/"), wait_until="load")
            look = gather(page)
            # The ASSOCIATEs the gateway met in ``mode`` (the gateway records the mode it applied to each one): the precondition of the comparison, read by the test.
            in_mode = sum(1 for a in list(gateway.associates_after_switch) if a.mode == mode)
            return {"gather": look, "class": class_of_the_ipv6_hosts(look), "gateway_saw": what_the_gateway_saw(gateway), "associates_in_mode": in_mode}


def ours_through_a_second_associate(firefox_binary: str, declared: Any, mode: str) -> Dict[str, Any]:
    """Ours behind the gateway with the IPv6 exit changing to another /64 (the same families), the gateway set to ``mode`` for the UDP ASSOCIATEs from just before the change. The check is made due and a page opened after the change starts it
    (it measures the UDP of the new exit again: one ASSOCIATE more). The record has the reads of the page that was open and of the page opened after, and whether the gateway received an ASSOCIATE after the switch (the guard of ``wait_until`` ends the wait, never a time)."""
    with Sites() as sites:
        serve(sites)
        reference = reference_launch(firefox_binary, sites, mode)
        return ours_behind_the_exit_that_changes(firefox_binary, declared, mode, sites, reference)


def ours_behind_the_exit_that_changes(firefox_binary: str, declared: Any, mode: str, sites: Sites, reference: Dict[str, Any]) -> Dict[str, Any]:
    """The launch of D itself (see ``ours_through_a_second_associate``), read against ``reference``."""
    with coherent(exit_ip=EXIT, exit_ip6=V6_EXIT) as gateway:
        session = launch(firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway), timezone="auto", extra_prefs=CLEAR_HOST_ADDRESSES)
        with session as browser:
            context = browser.new_context()
            context.grant_permissions(["geolocation"])
            page = context.new_page()
            page.goto(sites.url("A", "/"), wait_until="load")
            trail: List[Any] = []
            blocked: List[Dict[str, Any]] = []
            record: Dict[str, Any] = {"trail": trail, "blocked": blocked, "mode": mode, "reference": reference}
            record["before"] = {"gather": gather(page), "zone": page.evaluate(ZONE_JS), "position": page.evaluate(POSITION_JS)}
            gateway.udp_from_now(mode)
            change_the_exit(gateway, SECOND_EXIT, V6_OTHER_EXIT)
            make_the_check_due(session)
            second = None
            record["opened"] = None
            try:
                second = context.new_page()
                second.goto(sites.url("A", "/again"), wait_until="load")
                record["opened"] = second.evaluate("document.title")
            except Exception as error:  # noqa: BLE001 - the page that does not open is the finding, with what the browser said
                record["opened_error"] = "%s: %s" % (type(error).__name__, error)
            record["reached"] = wait_until(lambda: gateway.udp_associates_after_switch >= 1, DEADLINE_S, lambda: page.wait_for_timeout(50))
            record["gateway_saw"] = what_the_gateway_saw(gateway)
            record["after"] = {"zone": zone_until(page, LONDON["zone"], trail, "same page", blocked), "position": position_until(page, LONDON_POINT, trail, "same page", blocked)}
            if record["opened"] is not None:
                record["fresh"] = {"zone": zone_until(second, LONDON["zone"], trail, "new page", blocked), "position": position_until(second, LONDON_POINT, trail, "new page", blocked),
                                   "gather": gather_until(second, lambda look: look["complete"] and class_of_the_ipv6_hosts(look) == reference["class"], trail, "new page", blocked,
                                                          "a completed gathering whose IPv6 hosts are of the class %r, the class of the reference launch" % (reference["class"],))}
            else:
                record["fresh"] = {"zone": None, "position": None, "gather": None}
            return record


def retail_through_a_change(v6_before: Optional[str], v6_after: Optional[str], udp_mode: Optional[str] = None) -> Dict[str, Any]:
    """Retail Firefox 162 behind the gateway: the page, before the change, on the same page after it, and a page loaded after it. With ``udp_mode`` the gateway meets the UDP ASSOCIATEs that come from just before the change with that mode."""
    with Sites() as sites, coherent(exit_ip=EXIT, exit_ip6=v6_before) as gateway:
        serve(sites)
        prefs = dict(RETAIL_PREFS)
        prefs.update(cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": gateway.port}))
        # Loopback goes through the proxy too (the pages are on loopback), so the gateway carries them and the test can say so.
        prefs.update({"network.proxy.no_proxies_on": "", "network.proxy.allow_hijacking_localhost": True})
        with cells.CellRetailSession(retail.retail_executable(), prefs, {}, marionette_recommended=True) as session:
            driver = retail.RetailDriver(session)
            driver.goto(sites.url("A", "/"))
            record: Dict[str, Any] = {"before": driver.eval("document.title")}
            if udp_mode is not None:
                gateway.udp_from_now(udp_mode)
            change_the_exit(gateway, SECOND_EXIT, v6_after)
            record["after_same_page"] = driver.eval("document.title")
            driver.goto(sites.url("A", "/again"))
            record["after_new_page"] = driver.eval("document.title")
            record["associates_after_switch"] = gateway.udp_associates_after_switch
            record["carried"] = sorted(port for host, port in gateway.connects if host == "127.0.0.1")
            record["port"] = int(sites.url("A").rsplit(":", 1)[1])
            return record


# ------------------------------------------------------------------------------------------------------------ the arms
@pytest.fixture(scope="module")
def same_families(firefox_binary, _the_lab_declares_the_exit):
    """A: the exit has IPv4 and IPv6 before and after, in another /64."""
    return ours_through_a_change(firefox_binary, _the_lab_declares_the_exit, V6_EXIT, V6_OTHER_EXIT, V6_OTHER_PREFIX)


@pytest.fixture(scope="module")
def gains_ipv6(firefox_binary, _the_lab_declares_the_exit):
    """B: the exit has IPv4 only before and gains IPv6."""
    return ours_through_a_change(firefox_binary, _the_lab_declares_the_exit, None, V6_OTHER_EXIT, None)


@pytest.fixture(scope="module")
def loses_ipv6(firefox_binary, _the_lab_declares_the_exit):
    """C: the exit has IPv4 and IPv6 before and loses IPv6."""
    return ours_through_a_change(firefox_binary, _the_lab_declares_the_exit, V6_EXIT, None, None)


@pytest.fixture(scope="module")
def retail_same_families():
    return retail_through_a_change(V6_EXIT, V6_OTHER_EXIT)


@pytest.fixture(scope="module")
def retail_gains_ipv6():
    return retail_through_a_change(None, V6_OTHER_EXIT)


@pytest.fixture(scope="module")
def retail_loses_ipv6():
    return retail_through_a_change(V6_EXIT, None)


@pytest.fixture(scope="module", params=SECOND_ASSOCIATE_MODES)
def second_associate(request, firefox_binary, _the_lab_declares_the_exit):
    """D: the exit has IPv4 and IPv6 before and after, in another /64, and the proxy meets the second UDP ASSOCIATE with ``request.param``."""
    return ours_through_a_second_associate(firefox_binary, _the_lab_declares_the_exit, request.param)


@pytest.fixture(scope="module", params=SECOND_ASSOCIATE_MODES)
def retail_second_associate(request):
    return retail_through_a_change(V6_EXIT, V6_OTHER_EXIT, udp_mode=request.param)


def the_zone_and_the_position_of(record: Dict[str, Any]) -> List[str]:
    """What is wrong with the zone and the position a record read: New York and a fix of New York before, London and a fix of London after, on the page that was open and on the one opened after."""
    problems = []
    if record["before"]["zone"] != NEW_YORK["zone"]:
        problems.append("before the change the zone is %r, expected %r" % (record["before"]["zone"], NEW_YORK["zone"]))
    problems += ["before the change, " + p for p in problems_of_position(record["before"]["position"], NEW_YORK_POINT)]
    for where, read in (("the page that was open", record["after"]), ("the page opened after", record["fresh"])):
        if read["zone"] != LONDON["zone"]:
            problems.append("%s reads the zone %r after the change, expected %r" % (where, read["zone"], LONDON["zone"]))
    problems += ["after the change, " + p for p in problems_of_position(record["after"]["position"], LONDON_POINT)]
    return problems


def the_outcome_of_retail(record: Dict[str, Any]) -> List[str]:
    """What is wrong with the run of retail: the page loaded before, on the same page after, and a page loaded after the change, and the gateway carried the pages (the control)."""
    problems = []
    for when, title, expected in (("before", record["before"], "road"), ("after, same page", record["after_same_page"], "road"), ("after, new page", record["after_new_page"], "road again")):
        if title != expected:
            problems.append("%s the page reads the title %r, expected %r" % (when, title, expected))
    if record["port"] not in record["carried"]:
        problems.append("BROKEN CONTROL, no finding about ours: the gateway carried no connection to the page of the test (it carried %r, the page is at %r), so retail was not behind it" % (record["carried"], record["port"]))
    return problems


# ------------------------------------------------------------------------------------------------------------ A, the same families
def test_before_the_change_the_page_gathers_an_ipv6_host_in_the_64_of_the_exit(same_families):
    """The control of A: the page of the launch gathers an IPv6 host and every one is in the /64 of the first exit (without it the tests below judge nothing)."""
    look = same_families["before"]["gather"]
    assert says_prefix(V6_PREFIX)(look), "before the exit changes the page does not gather an IPv6 host in %s: %r\nwhat each look held: %r" % (V6_PREFIX, look, same_families["trail"])


def test_after_the_change_the_same_page_gathers_an_ipv6_host_in_the_64_of_the_new_exit(same_families):
    """The page that was open gathers again after the exit changed with the same families, and the IPv6 host is in the /64 of the second exit, none in the first."""
    fail_if_blocked(same_families, "same page gather")
    assert same_families["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    look = same_families["after"]["gather"]
    assert says_prefix(V6_OTHER_PREFIX)(look), "after the exit changed, on the page that was open, no gathering had its IPv6 host in %s (the road did not follow); the last one: %r\nwhat each look held, in order: %r" % (V6_OTHER_PREFIX, look, same_families["trail"])


def test_after_the_change_a_page_opened_after_it_gathers_an_ipv6_host_in_the_64_of_the_new_exit(same_families):
    """A page opened after the change reads the road of the second exit too."""
    fail_if_blocked(same_families, "new page gather")
    look = same_families["fresh"]["gather"]
    assert says_prefix(V6_OTHER_PREFIX)(look), "after the exit changed, on a page opened after it, no gathering had its IPv6 host in %s (the road did not follow); the last one: %r\nwhat each look held, in order: %r" % (V6_OTHER_PREFIX, look, same_families["trail"])


def test_the_zone_and_the_position_follow_the_exit_when_the_families_stay(same_families):
    """The zone and the position follow as in the cell of the zone: New York and a fix of it before, London and a fix of it after, on the page that was open and on the one opened after."""
    fail_if_blocked(same_families, *ZONE_AND_POSITION)
    problems = the_zone_and_the_position_of(same_families)
    assert not problems, "the zone and the position do not follow the exit:\n  " + "\n  ".join(problems) + "\nwhat each look held, in order: %r" % (same_families["trail"],)


# ------------------------------------------------------------------------------------------------------------ B, the family change
def test_before_the_change_an_ipv4_only_exit_gives_the_page_host_candidates_and_none_is_ipv6(gains_ipv6):
    """The control of B: the page gathers (a completed gathering with host candidates) and no host candidate is IPv6."""
    look = gains_ipv6["before"]["gather"]
    assert look["complete"] and look["hosts"] and not look["v6"], "before the exit changes the page of an IPv4-only exit does not gather IPv4 host candidates only: %r" % (look,)


def test_the_zone_and_the_position_follow_the_exit_when_it_gains_ipv6(gains_ipv6):
    """The family change is not sent to the engine as a road, and the zone and the position follow the exit anyway: London and a fix of it, on the page that was open and on the one opened after."""
    fail_if_blocked(gains_ipv6, *ZONE_AND_POSITION)
    assert gains_ipv6["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    problems = the_zone_and_the_position_of(gains_ipv6)
    assert not problems, "the zone and the position do not follow the exit that gained IPv6:\n  " + "\n  ".join(problems) + "\nwhat each look held, in order: %r" % (gains_ipv6["trail"],)


def test_the_known_limit_an_exit_that_gains_ipv6_leaves_the_page_without_an_ipv6_host(gains_ipv6):
    """The known limit of this version, measured: the exit gained IPv6, the road of the launch stays, and the page gathers no IPv6 host, on the page that was open and on a page opened after (``IPV6_HOST_AFTER_A_FAMILY_CHANGE``)."""
    fail_if_blocked(gains_ipv6, "same page gather", "new page gather", "same page zone", "new page zone")
    assert gains_ipv6["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    problems = []
    for where, look in (("the page that was open", gains_ipv6["after"]["gather"]), ("the page opened after", gains_ipv6["fresh"]["gather"])):
        if not look["complete"]:
            problems.append("%s: the gathering did not complete (stuck), nothing is known about its host: %r" % (where, look))
        elif bool(look["v6"]) != IPV6_HOST_AFTER_A_FAMILY_CHANGE:
            problems.append("%s: declared that the page %s an IPv6 host after the exit gained IPv6, it %s one: %r" % (where, "gathers" if IPV6_HOST_AFTER_A_FAMILY_CHANGE else "gathers no", "gathers" if look["v6"] else "gathers no", look))
    assert not problems, "the known limit of the family change is not the declared one (the limit changed and the declaration did not, or the other way round):\n  " + "\n  ".join(problems) + "\nwhat each look held, in order: %r" % (gains_ipv6["trail"],)


# ------------------------------------------------------------------------------------------------------------ C, the family change the other way
def test_before_the_change_an_exit_with_ipv6_gives_the_page_an_ipv6_host_in_the_64_of_the_exit_that_will_lose_it(loses_ipv6):
    """The control of C: the page of the launch gathers an IPv6 host and every one is in the /64 of the first exit (without it the tests below judge nothing)."""
    look = loses_ipv6["before"]["gather"]
    assert says_prefix(V6_PREFIX)(look), "before the exit changes the page does not gather an IPv6 host in %s: %r\nwhat each look held: %r" % (V6_PREFIX, look, loses_ipv6["trail"])


def test_the_zone_and_the_position_follow_the_exit_when_it_loses_ipv6(loses_ipv6):
    """The family change is not sent to the engine as a road, and the zone and the position follow the exit anyway: London and a fix of it, on the page that was open and on the one opened after."""
    fail_if_blocked(loses_ipv6, *ZONE_AND_POSITION)
    assert loses_ipv6["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    problems = the_zone_and_the_position_of(loses_ipv6)
    assert not problems, "the zone and the position do not follow the exit that lost IPv6:\n  " + "\n  ".join(problems) + "\nwhat each look held, in order: %r" % (loses_ipv6["trail"],)


def test_the_known_limit_an_exit_that_loses_ipv6_leaves_the_road_of_the_launch_to_the_page(loses_ipv6):
    """The known limit of this version, measured: the exit lost IPv6, no new road is sent, and the page still gathers an IPv6 host in the /64 of the FIRST exit, on the page that was open and on a page opened after (``LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6``)."""
    fail_if_blocked(loses_ipv6, "same page gather", "new page gather", "same page zone", "new page zone")
    assert loses_ipv6["asked_after_change"] > 0, "the check of the exit asked nothing through the gateway after it declared the second exit: the check did not run (the new page did not start it)"
    problems = []
    for where, look in (("the page that was open", loses_ipv6["after"]["gather"]), ("the page opened after", loses_ipv6["fresh"]["gather"])):
        if not look["complete"]:
            problems.append("%s: the gathering did not complete (stuck), nothing is known about its host: %r" % (where, look))
        elif bool(look["v6"]) != LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6:
            problems.append("%s: declared that the page %s an IPv6 host after the exit lost IPv6, it %s one: %r" % (where, "gathers" if LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6 else "gathers no", "gathers" if look["v6"] else "gathers no", look))
        elif LAUNCH_IPV6_HOST_AFTER_THE_EXIT_LOSES_IPV6 and not says_prefix(V6_PREFIX)(look):
            problems.append("%s: the IPv6 host is not in %s, the /64 of the exit of the launch: %r" % (where, V6_PREFIX, look))
    assert not problems, "the known limit of the family change is not the declared one (the limit changed and the declaration did not, or the other way round):\n  " + "\n  ".join(problems) + "\nwhat each look held, in order: %r" % (loses_ipv6["trail"],)


# ------------------------------------------------------------------------------------------------------------ D, the second UDP ASSOCIATE
def test_the_page_opens_the_zone_follows_and_the_road_is_the_one_of_a_launch_behind_the_new_exit_when_the_proxy_meets_the_second_udp_associate_with(second_associate):
    """The exit changes with the same families and the proxy refuses, holds or drops the second UDP ASSOCIATE: the page opens, the zone and the position follow the new exit, a page opened after the change gathers as a launch behind the new exit with the same proxy does (the class of its IPv6 hosts), and none of its IPv6 hosts is in the /64 of the old exit."""
    mode = second_associate["mode"]
    trail = second_associate["trail"]
    reference = second_associate["reference"]
    # The precondition, named: without an ASSOCIATE after the switch the product measured nothing again and the cell judges nothing (STUCK is not an outcome).
    assert second_associate["reached"], "STUCK, no finding about the product: the gateway received no UDP ASSOCIATE after it was set to %r and the exit changed, so the check did not measure the UDP of the new exit again; %s" % (mode, second_associate["gateway_saw"])
    assert reference["associates_in_mode"] >= 1, "STUCK, no finding about the product: the reference launch behind the new exit received no UDP ASSOCIATE in mode %r at the gateway (it counted %d in that mode), so the proxy of the reference did not meet the second ASSOCIATE in the mode the cell chose and its class says nothing; %s" % (mode, reference["associates_in_mode"], reference["gateway_saw"])
    assert reference["class"] != "stuck", "STUCK, no finding about the product: the reference launch behind the new exit with the proxy meeting %r gathered nothing that completed: %r\n%s" % (mode, reference["gather"], reference["gateway_saw"])
    fail_if_blocked(second_associate, "new page gather", *ZONE_AND_POSITION)
    problems = []
    look = second_associate["fresh"]["gather"]
    if second_associate["opened"] != "road again":
        problems.append("the page opened after the change did not open: it reads the title %r (%s)" % (second_associate["opened"], second_associate.get("opened_error", "no error")))
    else:
        if class_of_the_ipv6_hosts(look) != reference["class"]:
            problems.append("on the page opened after the change the IPv6 hosts are of the class %r, the page of the reference launch behind the new exit has the class %r\n    after the change: %r\n    reference launch: %r" % (class_of_the_ipv6_hosts(look), reference["class"], look, reference["gather"]))
        if any(in_prefix(a, V6_PREFIX) for a in look["v6"]):
            problems.append("on the page opened after the change an IPv6 host is in %s, the /64 of the old exit (the old exit stays declared): %r" % (V6_PREFIX, look))
    problems += the_zone_and_the_position_of(second_associate)
    assert not problems, "with the proxy meeting the second UDP ASSOCIATE with %r:\n  " % (mode,) + "\n  ".join(problems) + "\n%s\nwhat each look held, in order: %r" % (second_associate["gateway_saw"], trail)


# ------------------------------------------------------------------------------------------------------------ retail
def test_retail_goes_on_when_the_exit_changes_with_the_same_families(retail_same_families):
    """Retail behind the gateway of A: the page loads, the same page still answers after ``declare_exit``, and a page loaded after it loads."""
    problems = the_outcome_of_retail(retail_same_families)
    assert not problems, "retail did not go on when the exit changed with the same families:\n  " + "\n  ".join(problems)


def test_retail_goes_on_when_the_exit_gains_ipv6(retail_gains_ipv6):
    """Retail behind the gateway of B: the page loads, the same page still answers after ``declare_exit``, and a page loaded after it loads."""
    problems = the_outcome_of_retail(retail_gains_ipv6)
    assert not problems, "retail did not go on when the exit gained IPv6:\n  " + "\n  ".join(problems)


def test_retail_goes_on_when_the_exit_loses_ipv6(retail_loses_ipv6):
    """Retail behind the gateway of C: the page loads, the same page still answers after ``declare_exit``, and a page loaded after it loads."""
    problems = the_outcome_of_retail(retail_loses_ipv6)
    assert not problems, "retail did not go on when the exit lost IPv6:\n  " + "\n  ".join(problems)


def test_retail_goes_on_when_the_proxy_meets_a_new_udp_associate_with(retail_second_associate):
    """Retail behind the gateway of D (``refuse``, ``hold`` or ``drop`` from just before the change): the page loads, the same page still answers after the change, and a page loaded after it loads. Retail sends no ASSOCIATE, so there is no precondition on the counter of the gateway here; the number it counted is printed."""
    problems = the_outcome_of_retail(retail_second_associate)
    assert not problems, "retail did not go on when the proxy met a new UDP ASSOCIATE (the gateway counted %r, retail sends none):\n  " % (retail_second_associate["associates_after_switch"],) + "\n  ".join(problems)
