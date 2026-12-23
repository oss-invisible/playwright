"""E2E: behind a gateway that DECLARES its exit, every value a page can read says that exit and nothing says this machine.

This replaces a check that was made by hand through a paid proxy against pages on the internet. No test here needs a real proxy
or a site on the internet: the proxy is a local SOCKS5 gateway (``ExitGateway``, a ``coherent`` UDP road) that answers "what is my
address" with the exit it declares, the names of the pages are resolved by a FakeDoh through that gateway (its certificate is one of
a lab CA that the profile of the launch trusts, so the whole browser accepts it, as a real DoH), and the pages are a
local site that reads the same values a page on the internet reads. The truth for the zone and the country of an exit is the
core's own offline geo database (``ip_to_timezone`` and ``ip_to_country``, asked at test time), not a second service: the tests
ask whether the pages say what the path ``prepare_session_geo`` takes says, for six exits in six countries. The session geo is
NOT stubbed and neither is the measurement of the exit: the gateway declares its exit (``_socks_servers.declare_exit``) and carries the HTTPS question "what is my address"
to the echo of the lab, which answers that exit; the zone, the language and the srflx are decided by the core from that answer.

One launch per exit (``observed``, six of them) is read by the tests below; each test judges one thing:

* the address a site sees, and that nothing reached the site, or the network, past the gateway;
* WebRTC: the candidates and the SDP carry nothing of this machine;
* DNS: the names of the pages reach the gateway (as DoH) and are not asked of the system resolver;
* the time zone of the page, of its offsets read two ways, and of a worker;
* the language of the page, of a worker and of the Accept-Language the site receives, and that it fits the exit's country;
* while the session is open, the whole browser, its own services too and not only the context of the test, accepts the certificate of
  the lab DoH.

Each exit is launched twice: as a plain session whose page is in a new context (``observed``), and as a persistent session whose page is in the DEFAULT
context (``observed_in_the_default_context``, ``profile_dir=``); both run under the resolver trap and judge the same two things (the exit a site sees, the
names reaching the gateway and not the system resolver).

The four states of the gateway (coherent, TCP only, mismatched, silent) are tested by ``test_webrtc_realness.py``; here only the
"nothing of the host" part of a coherent gather is added.

Hermetic on a real binary; the resolver trap runs where it can (Linux, root; ``INVPW_REQUIRE_TRAP=1`` makes a trap that cannot
run a failure, as in the DoH suite), and the other assertions do not depend on it. On Windows the trap does not exist, and the
Watcher still sees a connection to a DNS port.
"""
from __future__ import annotations

import contextlib
import ipaddress
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import pytest

from _session_end import EndingPlaywright

import _realness_support as rs
import _trap_policy
from _doh_servers import DOH_HOST, QTYPE_A, FakeDoh, provider_prefs_confirmed_under_any_load
from _dualstack_cells import copy_trust_model
from _host_address import this_host_address
from _lab_pki import LabCa, add_ca_to_profile, launch_on_profile
from _leaks import ResolverTrap, Watcher
from _socks_servers import STUN_NUMBER, STUN_PORT, declare_exit
from _udp_line import measure_servers
from _waits import wait_until
from test_webrtc_realness import _RELAY_PROBE_JS

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: Loopback goes through the gateway too (the site is on loopback), and the DoH provider is the FakeDoh's (a preloaded host's
#: certificate cannot be overridden): the same two things the DoH suite declares.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **provider_prefs_confirmed_under_any_load(),
         "media.peerconnection.ice.obfuscate_host_addresses": True}
STUN = "stun:%s:%d" % (STUN_NUMBER, STUN_PORT)


def _start_trap():
    """The resolver trap, or None where it cannot run and the gate does not require it (see the ``trap`` fixture)."""
    if not ResolverTrap.available:
        why = _trap_policy.failure(None, False, ResolverTrap.reason)
        if why:
            pytest.fail(why)
        return None
    trap = ResolverTrap()
    try:
        trap.__enter__()
    except OSError as exc:
        why = _trap_policy.failure(None, True, bind_error=exc)
        if why:
            pytest.fail(why)
        return None
    return trap


def _truth_of(exit_ip):
    """The zone and the country the core's geo database gives the exit: the truth of these tests."""
    from invisible_core._geo import ip_to_country, ip_to_timezone
    from invisible_core import ensure_geoip_mmdb

    database = ensure_geoip_mmdb()
    return ip_to_timezone(exit_ip, database), ip_to_country(exit_ip, database)


def _launch(binary, gateway, **extra):
    return EndingPlaywright(seed=42, headless=True, binary_path=binary, proxy=gateway.proxy,
                            udp_stun_servers=measure_servers(gateway), extra_prefs=dict(PREFS), **extra)


@contextlib.contextmanager
def _launch_on(binary, gateway, profile):
    """``_launch`` (a NON-persistent session) that starts on ``profile``: the patch of ``launch_on_profile`` is open only around the start of the
    session, and the exit of the session still gets what the body raised."""
    with contextlib.ExitStack() as stack:
        with launch_on_profile(profile):
            browser = stack.enter_context(_launch(binary, gateway))
        yield browser


def _request_event(events, perf0, kind):
    """A handler of the context that writes down what a request or a response did, on the clock of the launch. It never raises."""
    def handler(subject):
        try:
            request = subject.request if kind == "response" else subject
            failure = None
            if kind == "requestfailed":
                failure = request.failure
                failure = failure() if callable(failure) else failure
            events.append({"t": round(time.perf_counter() - perf0, 4), "event": kind, "url": request.url, "method": request.method,
                           "resource_type": request.resource_type, "status": subject.status if kind == "response" else None,
                           "failure": failure})
        except Exception as exc:  # noqa: BLE001 - a record must never change the run
            try:
                events.append({"t": round(time.perf_counter() - perf0, 4), "event": kind, "url": None, "method": None,
                               "resource_type": None, "status": None, "failure": "handler error: %r" % (exc,)})
            except Exception:  # noqa: BLE001
                pass
    return handler


@pytest.fixture(scope="module")
def lab_ca(firefox_binary):
    """A lab CA, a leaf of it for the lab DoH, and a model of a profile whose NSS database trusts the CA (made once, with the engine's own
    xpcshell): ``(leaf, model)``, ``leaf`` being the (certificate, key) of the DoH. Each launch of ``observed`` starts on a copy of the model."""
    directory = Path(tempfile.mkdtemp(prefix="invpw-realness-ca-"))
    try:
        ca = LabCa(directory)
        leaf = ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None)
        model = directory / "trust-model"
        for line in add_ca_to_profile(firefox_binary, model, ca.ca_b64, directory / "xpcshell"):
            print("LAB-CA %s" % line)
        yield leaf, model
    finally:
        shutil.rmtree(directory, ignore_errors=True)


@pytest.fixture(scope="module", params=list(rs.EXITS), ids=list(rs.EXITS))
def observed(request, firefox_binary, lab_ca):
    """One launch behind the exit ``request.param``, read once: the plain data of everything it showed (the browser and the
    servers are closed before this returns).

    When the launch fails (or ``INVPW_REALNESS_EVIDENCE=always``) one JSON record of it is written under ``$RUNNER_TEMP`` (see
    ``rs.launch_evidence``): the instants of each step, the requests the context saw, and what the gateway, the DoH and the site recorded."""
    perf0, mono0, wall0 = time.perf_counter(), time.monotonic(), time.time()
    instants = {}
    events = []
    step = "launch"
    failure = None
    failed_step = None
    cut = None

    def mark(name):
        instants[name] = round(time.perf_counter() - perf0, 4)

    label = request.param
    exit_ip = rs.EXITS[label]
    zone, country = _truth_of(exit_ip)
    relay_host = this_host_address()          # before any server: a host with no route skips with nothing left listening
    seen = rs.Observation(label=label, exit_ip=exit_ip, zone=zone, country=country, host=rs.host_addresses() | {relay_host})
    leaf, model = lab_ca
    doh = FakeDoh(rs.ZONE_NAMES)
    doh.use_certificate(*leaf)
    profile = Path(tempfile.mkdtemp(prefix="invpw-realness-profile-"))
    copy_trust_model(model, profile)
    gateway = rs.ExitGateway("exit", doh, udp="relay", tcp_exit=exit_ip, udp_exit=exit_ip, relay_host=relay_host)
    declare_exit(gateway.server, exit_ip)      # the question of the exit crosses the gateway to the echo of the lab, which answers this exit
    site = rs.Site(gateway)
    trap = None
    watcher = Watcher(match=("firefox", Path(firefox_binary).stem.lower()))
    try:
        trap = _start_trap()
        watcher.start()
        mark("launch_start")
        with _launch_on(firefox_binary, gateway, profile) as browser:
            mark("launch_ready")
            page = None
            try:
                step = "new_context"
                context = browser.new_context()
                for kind in ("request", "response", "requestfinished", "requestfailed"):
                    context.on(kind, _request_event(events, perf0, kind))
                mark("context_ready")
                step = "new_page"
                page = context.new_page()
                step = "goto"
                mark("goto_start")
                page.goto(site.url(), wait_until="load", timeout=60000)
                mark("goto_end")
                step = "evaluate_page"
                mark("evaluate_start")
                result = page.evaluate(rs.PAGE_JS)
                mark("evaluate_end")
                step = "evaluate_probe"
                seen.probe = page.evaluate(_RELAY_PROBE_JS, STUN)
                mark("probe_end")
                step = "close"
                context.close()
            except BaseException as exc:
                failure, failed_step = exc, step
                mark("failure")
                if page is not None:
                    try:
                        # only on the failure path: lets a pending ``requestfailed`` arrive (returns at once when it is recorded)
                        wait_until(lambda: any(e.get("event") == "requestfailed" for e in events), 2,
                                   lambda: page.wait_for_timeout(100))
                    except Exception:  # noqa: BLE001
                        pass
                raise
            # The last step of the session, before the browser closes: from its close on, the background tasks of its pings run on
            # profiles of their own that do not know the lab CA (test 6).
            cut = len(doh.tls_failures)
            seen.certificate_refusals = list(doh.certificate_refusals())
        mark("browser_closed")
        watcher.stop()
        seen.ip_seen, seen.reads = result["ip"], {"page": result["page"], "worker": result["worker"]}
        seen.arrivals = list(site.arrivals)
        seen.headers = site.headers_of("/", "/fetch", "/worker-fetch")
        seen.connects, seen.site_port = list(gateway.connects), site.port
        # The relay of the gateway is on this host's address (the ICE sockets cannot send to loopback on Windows): the UDP
        # that goes to it is the road, not a leak.
        seen.direct = [c.remote for c in watcher.direct if not (c.protocol == "udp" and c.remote.rsplit(":", 1)[0] == relay_host)]
        seen.watched = len(watcher.watched_pids)
        seen.doh_vias = {name: set(doh.vias_of(name, QTYPE_A)) for name in rs.ZONE_NAMES}
        seen.doh_connects = list(gateway.doh_connects())
        seen.doh_handshakes = len(doh.connections)
        seen.gateway_name = gateway.name
        seen.trap_ran = trap is not None
        seen.trap_queries = [q.name for q in trap.queries] if trap is not None else []
        seen.datagrams = [(h, p) for h, p, _payload in gateway.datagrams]
    except BaseException as exc:
        if failure is None:
            failure, failed_step = exc, step
            mark("failure")
        raise
    finally:
        if failure is not None or os.environ.get("INVPW_REALNESS_EVIDENCE") == "always":
            try:
                written = rs.write_launch_evidence(rs.launch_evidence(
                    label=label, exit_ip=exit_ip, outcome="failed" if failure is not None else "passed", failed_step=failed_step,
                    error=None if failure is None else rs.describe_error(failure), perf0=perf0, mono0=mono0, wall0=wall0,
                    instants=instants, requests=events, gateway=gateway, doh=doh, site=site, cut=cut))
                if written is not None:
                    print("realness launch evidence: %s" % written, file=sys.stderr)
            except Exception as problem:  # noqa: BLE001 - the record never masks the outcome of the launch
                print("realness launch evidence not written: %r" % (problem,), file=sys.stderr)
        watcher.stop()
        if trap is not None:
            trap.__exit__(None, None, None)
        site.close()
        gateway.close()
        doh.close()
        shutil.rmtree(profile, ignore_errors=True)
    return seen


@pytest.fixture(scope="module", params=list(rs.EXITS), ids=list(rs.EXITS))
def observed_in_the_default_context(request, firefox_binary, lab_ca):
    """One launch of a PERSISTENT session behind the exit ``request.param`` (``profile_dir=`` on a copy of the model that trusts the lab CA), the page in the
    DEFAULT context it gives back, read once: the plain data of what it showed (the browser and the servers are closed before this returns).

    The trap is started FIRST: where the gate requires it and it cannot run, the fixture fails with the reason before anything else is made."""
    trap = _start_trap()
    watcher = Watcher(match=("firefox", Path(firefox_binary).stem.lower()))
    doh = gateway = site = profile = None
    try:
        label = request.param
        exit_ip = rs.EXITS[label]
        zone, country = _truth_of(exit_ip)
        relay_host = this_host_address()
        seen = rs.Observation(label=label, exit_ip=exit_ip, zone=zone, country=country, host=rs.host_addresses() | {relay_host})
        leaf, model = lab_ca
        doh = FakeDoh(rs.ZONE_NAMES)
        doh.use_certificate(*leaf)
        profile = Path(tempfile.mkdtemp(prefix="invpw-realness-default-"))
        copy_trust_model(model, profile)
        gateway = rs.ExitGateway("exit", doh, udp="relay", tcp_exit=exit_ip, udp_exit=exit_ip, relay_host=relay_host)
        declare_exit(gateway.server, exit_ip)      # the question of the exit crosses the gateway to the echo of the lab, which answers this exit
        site = rs.Site(gateway)
        watcher.start()
        with EndingPlaywright(seed=42, headless=True, binary_path=firefox_binary, proxy=gateway.proxy, udp_stun_servers=measure_servers(gateway),
                              extra_prefs=dict(PREFS), profile_dir=profile) as session:
            page = session.pages[0] if session.pages else session.new_page()
            page.goto(site.url(), wait_until="load", timeout=60000)
            seen.ip_seen = page.evaluate(rs.PAGE_JS)["ip"]
        watcher.stop()
        seen.arrivals = list(site.arrivals)
        seen.connects, seen.site_port = list(gateway.connects), site.port
        seen.direct = [c.remote for c in watcher.direct if not (c.protocol == "udp" and c.remote.rsplit(":", 1)[0] == relay_host)]
        seen.watched = len(watcher.watched_pids)
        seen.doh_vias = {name: set(doh.vias_of(name, QTYPE_A)) for name in rs.ZONE_NAMES}
        seen.doh_connects = list(gateway.doh_connects())
        seen.gateway_name = gateway.name
        seen.trap_ran = trap is not None
        seen.trap_queries = [q.name for q in trap.queries] if trap is not None else []
    finally:
        watcher.stop()
        if trap is not None:
            trap.__exit__(None, None, None)
        for server in (site, gateway, doh):
            if server is not None:
                server.close()
        if profile is not None:
            shutil.rmtree(profile, ignore_errors=True)
    return seen


# ============================================================================================================ the tests
def _assert_the_exit_is_seen_and_nothing_went_past_the_gateway(observed):
    assert observed.watched, "the watcher never saw a browser process: it proves nothing"
    problems = rs.ip_problems(observed.ip_seen, observed.arrivals, observed.direct, observed.exit_ip, observed.connects,
                              observed.site_port)
    assert problems == [], "exit %s (%s): %s" % (observed.exit_ip, observed.label, problems)


def _assert_the_names_went_by_the_gateway_and_not_to_the_system_resolver(observed):
    assert observed.doh_vias[rs.SITE_NAME] == {observed.gateway_name}, (
        "%s was asked of the DoH by %s, not by the gateway only" % (rs.SITE_NAME, observed.doh_vias[rs.SITE_NAME]))
    assert observed.doh_connects, "no DoH CONNECT reached the gateway"
    assert [h for h, _p in observed.connects if h.lower() in rs.ZONE_NAMES] == [], (
        "a CONNECT carried the NAME of a page instead of its address: %s" % observed.connects)
    assert [c for c in observed.direct if c.endswith(":53")] == [], "a connection to a DNS port: %s" % observed.direct
    assert [q for q in observed.trap_queries if q.endswith(".test")] == [], (
        "the browser asked the resolver of the machine for %s" % observed.trap_queries)
    if observed.trap_ran:
        assert observed.trap_queries == [], "the browser asked the resolver of the machine: %s" % observed.trap_queries


def test_a_site_sees_the_declared_exit_and_nothing_reaches_it_past_the_gateway(observed):
    """1. A page asks a local "what is my address" endpoint, through the gateway, and is told the exit the gateway declares.
    The site tells a connection the gateway opened from one it did not (``ExitGateway.upstream_ports``): any request on the
    second kind is a direct connection. The watcher, which samples the connections of every browser process from before the
    launch, sees none to a non-loopback address either (other than the gateway's own UDP relay)."""
    _assert_the_exit_is_seen_and_nothing_went_past_the_gateway(observed)


def test_a_coherent_gather_shows_nothing_of_this_machine(observed):
    """2. The candidates and the SDP of a gather behind a coherent gateway: host candidates are mDNS names, there is no IPv6
    candidate behind an IPv4 exit, the server-reflexive candidate (if one is born) is the exit, and neither the SDP nor the
    candidates write a private address, a loopback one, or any address of this machine's interfaces."""
    problems = rs.webrtc_problems(observed.probe, observed.exit_ip, observed.host)
    assert problems == [], "exit %s (%s): %s; candidates: %s; sdp: %r" % (
        observed.exit_ip, observed.label, problems, observed.probe.get("candidates"), observed.probe.get("sdp"))


def test_the_names_of_the_pages_reach_the_gateway_and_not_the_system_resolver(observed):
    """3. The page was reached by a NAME. The browser asked the FakeDoh for it, through the gateway (a DoH CONNECT), connected
    to the answer by ADDRESS (no CONNECT carries the name), and asked the resolver of the machine nothing: the trap, where it
    can run, counted no question; where it cannot, no connection to port 53 was seen by the watcher."""
    _assert_the_names_went_by_the_gateway_and_not_to_the_system_resolver(observed)


def test_the_default_context_reaches_its_names_by_the_gateway_and_not_the_system_resolver(observed_in_the_default_context):
    """3b. The same launch behind each exit, as a PERSISTENT session (``profile_dir=``), whose page lives in the DEFAULT context (the one the browser's own
    lookups use too, not a context made by ``new_context``): the assertions of tests 1 and 3 are the same ones. Where the gate requires the resolver trap
    (``INVPW_REQUIRE_TRAP=1``) a launch that ran with none is a failure that says where and how to correct it (``_trap_policy.missing``)."""
    observed = observed_in_the_default_context
    why = _trap_policy.missing(observed.trap_ran)
    if why:
        pytest.fail(why)
    _assert_the_exit_is_seen_and_nothing_went_past_the_gateway(observed)
    _assert_the_names_went_by_the_gateway_and_not_to_the_system_resolver(observed)


def test_the_timezone_of_the_page_its_offsets_and_its_worker_are_the_exits(observed):
    """4. ``Intl.DateTimeFormat().resolvedOptions().timeZone``, the UTC offset computed two ways in the page (the clock of the
    page, ``getTimezoneOffset``, and the wall clock ``Intl`` prints for the zone the page names) at a northern-winter and a
    northern-summer instant, and the same reads inside a dedicated Worker, all equal the zone of the exit. The zone expected is
    what the core's own geo database gives the declared exit (``ip_to_timezone``): the truth here is the core's database, not a
    second service. The offsets expected come from the system tz database (``zoneinfo``)."""
    problems = rs.timezone_problems(observed.reads, observed.zone)
    assert problems == [], "exit %s (%s, %s): %s" % (observed.exit_ip, observed.label, observed.zone, problems)


def test_the_language_of_the_page_its_worker_and_the_header_agree_and_fit_the_country(observed):
    """5. ``navigator.language``, ``navigator.languages``, the ``Intl`` locale, the same inside a Worker, and the
    ``Accept-Language`` the site receives (of the navigation, of a fetch and of the fetch of a worker) agree with each other,
    and the primary language is plausible for the country of the exit (a table of this suite, ``PLAUSIBLE_PRIMARY``; a country
    that is not in it is checked for agreement only)."""
    problems = rs.language_problems(observed.reads, observed.headers, observed.country)
    assert problems == [], "exit %s (%s, %s): %s" % (observed.exit_ip, observed.label, observed.country, problems)


def test_the_whole_browser_trusts_the_certificate_of_the_lab_doh(observed):
    """6. While the session is open, every TLS connection to the lab DoH, of the context of the test and of the browser's own services in
    its default context, is accepted: the DoH serves a leaf of the lab CA and the profile of the launch trusts it, as a real profile trusts a
    real DoH. The fixture used to serve a self-signed certificate that only the context of the test accepted, so every lookup of the default
    context failed its handshake and was retried, about 200 connections a launch through the in-process gateway, which then answered a
    page's own lookup late (NS_ERROR_UNKNOWN_HOST). The refusals are read when the session ends, as its last step, before the browser
    closes: at its close the browser starts the background tasks that send its pings, which run on profiles of their own and do not know
    the lab CA; what they refuse arrives after the page is gone, is written in the record of the launch (``from_close``) and is not judged
    here. Refusals are read by their TLS alert (``certificate_refusals``): a backup connection the browser drops is not one."""
    assert observed.doh_handshakes, "exit %s (%s): no TLS connection to the lab DoH completed: this test proves nothing" % (
        observed.exit_ip, observed.label)
    assert observed.certificate_refusals == [], "exit %s (%s): while the session was open the browser refused the certificate of the lab DoH %d times (first: %s)" % (
        observed.exit_ip, observed.label, len(observed.certificate_refusals), observed.certificate_refusals[:3])


def test_the_exits_are_distinct_places():
    """The six exits are six different zones (a test of the table, with no browser: it asks the database only), so a page that
    ignored the exit and kept one zone could not pass them all."""
    zones = {label: _truth_of(ip)[0] for label, ip in rs.EXITS.items()}
    assert len(set(zones.values())) == len(zones), zones
    for ip in rs.EXITS.values():
        assert ipaddress.ip_address(ip).is_global, ip
