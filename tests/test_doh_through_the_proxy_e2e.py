"""E2E: behind a proxy every name is resolved by Firefox's DoH THROUGH the proxy, and nothing leaves the host.

Hermetic on a real binary. The tools they stand on are proven by `test_the_fake_doh_answers.py`,
`test_the_http_proxy_helper_asks_for_credentials.py` and `test_the_leak_watcher_sees_a_direct_connection.py`, and the
session declaration they start from by `test_doh_session_prefs_unit.py`. Run against an engine that keeps the contract,
they are the proof; run against one that does not, each of them fails on the thing it names.

The fake DoH is NOT `mozilla.cloudflare-dns.com`. That host is HSTS-preloaded/pinned, and Firefox refuses any
certificate override for such a host ("HSTS or pinned host - no overrides allowed", MOZILLA_PKIX_ERROR_SELF_SIGNED_CERT),
so a self-signed fake for it is rejected whatever `ignore_https_errors` says. The test declares its own provider through
the core's `extra_prefs` overlay (applied last, documented for this): `network.trr.uri` = `https://doh.gateway.test/
dns-query` (a `.test` name is on no preload list) and `network.trr.bootstrapAddr` = `192.0.2.53` (TEST-NET-1: the
address of the FakeDoh as a gateway knows it, never a real one). The gateways map a CONNECT to that address (or name) to
the FakeDoh. The core's own default provider is checked by `test_doh_session_prefs_unit.py`, not here.

The contract (core-19 and motore-18): the core declares the DoH PROVIDER for every session (`network.trr.uri` the DoH of
Mozilla, `network.trr.bootstrapAddr` an address so the DoH host is found with no DNS) and, with a proxy,
`network.proxy.allow_bypass` false; the ENGINE owns the state, so the core never writes `network.trr.mode`,
`exclude-etc-hosts` or `excluded-domains`. Each browser context is a whole situation, decided per lookup by the user
context of the lookup (the DoH service itself stays in mode 0; Juggler publishes the contexts that have a proxy):

* a context WITH a proxy - its own, or the launch proxy, which is the proxy of every context that has none of its own,
  the default one included - resolves its names ONLY by DoH, THROUGH that proxy, fail-closed: a DoH request is a channel
  like any other, so it leaves by a SOCKS5 CONNECT or an HTTP CONNECT to the DoH address, by the proxy of the context of
  the lookup, and the browser then connects to the resolved ADDRESS (SOCKS5 by address, never by name);
* a context WITHOUT a proxy resolves natively (the system resolver) and NEVER reaches the DoH.

Page hosts, ICE server names and HTTP/3 hosts of a proxied context all follow the first rule. The session proxy is the
first command on the pipe, and every proxied channel waits for it: nothing of a proxied context goes DIRECT. No UDP/53
and no direct TCP to a DoH leave the browser, and no helper process (crash reporter, default browser agent,
maintenance service, updater, pingsender) is started. The tests of a session WITH a launch proxy may therefore assert
that nothing at all goes direct and nothing asks the system resolver (the default context is proxied too); the tests of a
session WITHOUT one assert only about the DoH road, because the default context is then the machine's own network.
`test_context_proxy_only_resolves_by_doh_e2e.py` and `test_resolver_race_e2e.py` test the rule where it is sharpest.

How each test sees it, with nothing but loopback:

* `FakeDoh` answers the names (`page-a.test`...) and records every query with the gateway it arrived by (`via`);
* `DohGateway` / `HttpProxy` are the proxies; a CONNECT to the DoH address is handed to the FakeDoh, every other one to
  a loopback address is relayed, and every CONNECT is recorded (a CONNECT that carries a NAME is a defect to find);
* `Watcher` samples the connections of every browser process from before the launch: one to a non-loopback address is
  a direct connection;
* `ResolverTrap` (Linux, root) points /etc/resolv.conf at a counting resolver: one question is a leak to the resolver
  of the machine. Where it cannot run, its assertions are skipped, not the test - unless the gate sets
  INVPW_REQUIRE_TRAP=1: then a trap that cannot run, or whose port 53 cannot be bound, is a failure, and so is a leg that ran with none
  (`_trap_policy.missing`). Every leg of a session WITH a launch proxy is under it: the pages of new contexts, and the page of the default
  context of a persistent launch (`test_the_default_context_of_a_persistent_launch_resolves_by_the_launch_proxy`).

Pages are served by a local HTTP server on 127.0.0.1 and reached by NAMES only the FakeDoh can resolve. The browser must
accept the FakeDoh certificate: the pages are opened in contexts made with `ignore_https_errors=True`, which the engine
implements per user context (`Browser.setIgnoreHTTPSErrors` -> `nsICertOverrideService`, keyed by the origin attributes
of the TLS socket), and a DoH request of a lookup carries the user context of that lookup
(`StealthApplyTRRContextToChannel`). In a session WITH a launch proxy the profile also trusts the lab CA that signs the
FakeDoh's certificate (`_lab_pki.trust_on_proxied_launches`), as a real profile trusts a real provider: the road of the
launch confirms its DoH when the session starts and takes addresses, and the background lookups of the default context
(user context 0: telemetry and the like) reach the FakeDoh through the launch proxy. No assertion there treats a name of
the default context as a result (the accounting helper below counts its connections against the CONNECTs of the
gateway). In a session WITHOUT a launch proxy nothing trusts the lab CA outside the contexts that ignore certificate
errors, and the default context resolves natively and never reaches the FakeDoh: there a refused certificate at the
FakeDoh is itself the sign of the defect. Every assertion is about the names and the contexts the test itself creates.
This is why a test says "a context with no proxy of its own" where the brief says "the default context".

Assumptions that could not be verified without the engine, each one the first place to look if a test fails for no
visible reason: (1) the TRR channel of a lookup in a context honours `ignore_https_errors` of that context; (2) the
ICE resolver's lookup carries the origin attributes of its document; (3) Firefox's TRR accepts HTTP/1.1 as well as h2
(the FakeDoh offers both; `doh.alpn_of(...)` says which one was used); (4) the DoH and page connections reach a SOCKS
gateway as ADDRESSES; (5) behind an HTTP proxy an `http` page's name goes to the proxy inside the request (it is the
proxy that resolves it), so the DoH is triggered there by an ICE server name, which the browser always resolves itself.
"""
from __future__ import annotations

import base64
import http.server
import ipaddress
import threading
import time
from pathlib import Path
from unittest import mock

import pytest

from invisible_core import decide_session_locale
from _session_end import EndingPlaywright
from invisible_playwright._juggler import server as juggler_server

import _doh_servers as ds
from _lab_timeline import timeline
import _trap_policy
from _doh_servers import CONFIRMATION_TIMEOUT_PREF, DOH_BOOTSTRAP, QTYPE_A, DohGateway, FakeDoh, provider_prefs_confirmed_under_any_load
from _http_proxy import HttpProxy, basic
from _lab_echo import is_destination
from _lab_pki import LabCa, add_ca_to_profile
from _leaks import ResolverTrap, Watcher
from _socks_servers import EXIT, declare_exit, forget_exit
from _doh_support import ZONE, Pages  # noqa: F401  (Pages and ZONE are imported by name by the sibling tests)
from _servers import LocalServer  # noqa: F401

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: Loopback targets go through the proxy too (as in test_proxy_socks_auth_e2e.py), so the road of a page is observable.
#: The two `network.trr.*` entries replace the core's default provider (a preloaded host whose certificate cannot be
#: overridden) with the FakeDoh's: https://doh.gateway.test/dns-query, found at 192.0.2.53 with no DNS.
PREFS = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **provider_prefs_confirmed_under_any_load()}
#: The same session with the product's own time for the confirmation of the DoH, for the tests that judge a slow or absent DoH.
PREFS_AS_THE_PRODUCT = {k: v for k, v in PREFS.items() if k != CONFIRMATION_TIMEOUT_PREF}
#: The helper processes of Firefox that a session behind a proxy must never start (match on the executable's stem).
HELPERS = ("crashreporter", "default-browser-agent", "maintenanceservice", "updater", "pingsender")
#: The zone and the language of every session of this file (the session's own parameters, as in every launch of the tests that names them); the exit is never given: the core measures it through the proxy of the launch.
TIMEZONE, LOCALE = "America/New_York", "en-US"


# ------------------------------------------------------------------------------------------------------- fixtures
# `doh`, `gateway`, `trap`, `watcher` and `pages` are in conftest.py: the sibling files use them without importing them.
@pytest.fixture(autouse=True)
def _hermetic_session(request):
    """The exit of every gateway of the test is declared, and the core measures it for real. The question "where do I leave from" that a launch (and a context with a proxy of its own) puts to a gateway crosses it to the echo of the lab, which
    answers ``EXIT``, so the road of the gateway is measured (``_doh_servers.expected_form``: it accepts addresses) and nothing of the measurement is replaced. The files that borrow the fixtures of this one import it by name. The proxies of
    the contexts of the test that ``declare_context_proxy`` declared are forgotten when it ends."""
    if "gateway" in request.fixturenames:
        request.getfixturevalue("gateway").exit_ip = EXIT
    yield
    for server in _CONTEXT_PROXIES_DECLARED:
        forget_exit(server)
    del _CONTEXT_PROXIES_DECLARED[:]


# --------------------------------------------------------------------------------------------------------- helpers
#: The proxies of the contexts of the running test whose exit the lab declared (see `_page_in`), forgotten when the test ends.
_CONTEXT_PROXIES_DECLARED = []


def _launch(binary, proxy, prefs=None, **kwargs):
    # headless=True: a headed browser on a virtual display the wrapper starts itself, as in every other e2e (a runner has no screen).
    return EndingPlaywright(seed=42, binary_path=binary, proxy=proxy, extra_prefs=dict(PREFS if prefs is None else prefs), **{"headless": True, "timezone": TIMEZONE, "locale": LOCALE, **kwargs})


def declare_context_proxy(proxy):
    """Declare the exit of the proxy of a context made with ``browser.new_context(proxy=...)``: the core measures it through the proxy (the question crosses it to the echo of the lab, which answers ``EXIT``), so the road of
    this proxy is measured (it accepts addresses) and the lab says so (`expected_form`), so that what it expects and what the core puts on the wire agree. Forgotten when the test ends. `_page_in` does this; a test that makes its
    context by `new_context(proxy=...)` calls it."""
    declare_exit(proxy["server"], EXIT)
    _CONTEXT_PROXIES_DECLARED.append(proxy["server"])


def _page_in(browser, proxy=None):
    """A page in a new context, with its own proxy when given and the FakeDoh's certificate accepted."""
    options = {"ignore_https_errors": True}
    if proxy is not None:
        options["proxy"] = proxy
        declare_context_proxy(proxy)
    context = browser.new_context(**options)
    return context, context.new_page()


def _text(page):
    return page.evaluate("() => document.body.innerText")


def _why(doh, *proxies):
    """What every side saw, for the message of a failed assertion."""
    lines = ["FakeDoh queries: %s" % [tuple(q) for q in doh.queries],
             "FakeDoh connections (via, protocol): %s" % doh.connections,
             "FakeDoh TLS failures: %s" % doh.tls_failures]
    for p in proxies:
        lines.append("%s CONNECTs: %s" % (p.name, p.connects))
        if getattr(p, "refused", None):
            lines.append("%s refused: %s" % (p.name, p.refused))
    lines.append(timeline(doh, [p for p in proxies if hasattr(p, "connect_times") or hasattr(p, "records")]))
    return "\n  " + "\n  ".join(lines)


def _is_address(host):
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


#: The addresses a DoH request could reach by a road other than the proxy of its context: the bootstrap address of the
#: test's provider and the one of the core's default provider.
DOH_ADDRESSES = (DOH_BOOTSTRAP, "162.159.61.4")


def _direct_to_the_doh(watcher):
    """The direct connections the watcher saw to a DoH address or to a DNS port (53)."""
    return [c for c in watcher.direct
            if c.remote.rsplit(":", 1)[0] in DOH_ADDRESSES or c.remote.endswith(":53")]


def _asked_outside(doh, *zone_names, gateways=(), prefs=None):
    """The FakeDoh queries whose name is none of `zone_names` nor a name under one of them (the question of the HTTPS
    record of a name is `_<port>._https.<name>`, which ends with it). Empty when only the names of the test's own
    contexts were asked, i.e. when no background name of another context reached the DoH.

    The one question admitted besides is the confirmation of the DoH that a context behind a proxy puts to it when it is made, the same question as
    Mozilla's (TRRService.cpp:875; ordine-doh-confirm-2.md, decision 6): type NS, the name of the pref `network.trr.confirmationNS` (`prefs` when the test sets it,
    else the Firefox default, `_doh_servers.confirmation_ns`), by a gateway of `gateways` (the gateways of the test's contexts), at most twice for each gateway (the
    question and its second attempt). Any other question, that one by `direct` or by another gateway, and a third one are listed (`_doh_servers.asked_outside`)."""
    return ds.asked_outside(doh.queries, zone_names, gateways=[g if isinstance(g, str) else g.name for g in gateways], prefs=prefs)


def _assert_every_connection_went_through_the_gateway(doh, *proxies):
    """Every connection the browser made, the test's own and (in a session with a launch proxy) the background traffic
    of the default context, is accounted for at a gateway, and none reached the FakeDoh by another road.

    A launch behind a proxy trusts the lab CA (`_lab_pki.trust_on_proxied_launches`), so the background lookups of its
    default context (telemetry and the like) reach the FakeDoh as the ones of a real session reach its provider. Every
    handshake, completed or failed, is counted here:

    * the FakeDoh served no connection (successful or failed) by `direct`: each one arrived by a named gateway;
    * per gateway, the connections the FakeDoh served (completed + failed handshakes) are all tunnels of a DoH CONNECT
      that the gateway itself recorded (it records the CONNECT before it hands the socket over), so none is
      unaccounted for: served <= recorded DoH CONNECTs;
    * the form in which the browser names the page to a gateway is the form of the road (`_doh_servers.expected_form`): BY ADDRESS
      where the lab answered the exit echoes of that gateway (no CONNECT carries a name of the test's own zone), BY NAME where it
      answered none and the road is not measured, as a retail Firefox names the origin, and then only after the FakeDoh's A answer for
      that name through this gateway (the events of the lab, `zone_name_problems`); and the road the core put on the wire for the gateway
      says the same (`declared_forms_problems`). A CONNECT to some other non-loopback target is listed by the gateway in `refused`,
      i.e. it was attempted THROUGH the gateway and went no further, which is the point.
    """
    why = _why(doh, *proxies)
    names = {p.name for p in proxies}
    served = list(doh.connections) + [(via, "tls-failed") for via, _error in doh.tls_failures]
    by_road = {via for via, _what in served}
    assert by_road <= names, "the FakeDoh served a connection by a road that is no gateway of the test: %s" % (
        sorted(by_road - names)) + why
    for proxy in proxies:
        mine = [what for via, what in served if via == proxy.name]
        recorded = len(proxy.doh_connects())
        assert len(mine) <= recorded, (
            "%s: the FakeDoh served %d connection(s) (%d failed handshakes) but the gateway recorded only %d DoH "
            "CONNECT(s)" % (proxy.name, len(mine), mine.count("tls-failed"), recorded) + why)
        problems = ds.zone_name_problems(proxy, doh, ZONE) + ds.declared_forms_problems(proxy)
        assert problems == [], "%s: the form of the road is not the one of its declaration: %s" % (proxy.name, problems) + why


def _assert_stayed_home(watcher, trap=None, doh=None, *proxies):
    """Nothing went past the gateway (no direct connection), nothing asked the machine's resolver, and (when the
    FakeDoh and the proxies are given) every connection is accounted for at a gateway."""
    if doh is not None:
        _assert_every_connection_went_through_the_gateway(doh, *proxies)
    assert watcher.watched_pids, ("the watcher never saw a browser process (it saw: %s): a watcher that cannot see "
                                  "proves nothing" % watcher.process_names)
    assert watcher.direct == [], "the browser connected past the gateway: %s" % watcher.describe()
    if trap is not None:
        assert trap.queries == [], "the browser asked the resolver of the machine: %s" % trap.describe()


def _create_a_peer_connection_for(page, name):
    """An RTCPeerConnection whose ICE server is `stun:<name>:3478`, gathering started: the browser resolves the name."""
    page.evaluate("""(name) => {
        const pc = new RTCPeerConnection({iceServers: [{urls: 'stun:' + name + ':3478'}]});
        window.__pc = pc;
        pc.createDataChannel('probe');
        pc.createOffer().then(offer => pc.setLocalDescription(offer));
    }""", name)


# ============================================================================================================ tests
def test_names_resolve_through_doh_by_the_proxy(firefox_binary, doh, pages, gateway, trap, watcher):
    """A page name is asked to the DoH, by the proxy, and the page is then reached in the form of the road: by ADDRESS where the lab
    answered the exit echoes of the proxy, by NAME (after the DoH answered it) where the road is not measured. The DoH server itself is
    reached in the same way: at the bootstrap address where the road accepts addresses and its exit has IPv4, by name otherwise."""
    gw1 = gateway("gw1")
    with _launch(firefox_binary, gw1.proxy) as browser:
        context, page = _page_in(browser)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        text = _text(page)
        context.close()
    watcher.stop()

    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text
    why = _why(doh, gw1)
    assert doh.vias_of("page-a.test", QTYPE_A) == {"gw1"}, "page-a.test (A) was not asked by gw1 only" + why
    assert ds.doh_server_problems(gw1) == [], "the DoH did not reach gw1 in the form of its road: %s" % ds.doh_server_problems(gw1) + why
    problems = ds.zone_name_problems(gw1, doh, ZONE) + ds.declared_forms_problems(gw1)
    assert problems == [], "the form of the road of gw1 is not the one of its declaration: %s" % problems + why
    if ds.expected_form(gw1) == "address":
        assert [h for e, h, p in gw1.connect_events if not _is_address(h) and h != ds.doh_server_target(gw1)[0] and not is_destination(h, p)       # the question of the exit is asked by name too
                and not ds.parent_telemetry(h, p, road=gw1.server)       # the telemetry of the parent on the road of the launch: the docstring of parent_telemetry
                and not ds.background_at_close(h, p, road=gw1.server, event=e)] == [], (       # a background host after the close of the launch began: its docstring
            "a CONNECT carried a name: on a road that accepts addresses the browser must connect by address" + why)
        assert ("127.0.0.1", pages.port) in gw1.connects, "the page was not reached by address through gw1" + why
    else:
        assert ("page-a.test", pages.port) in gw1.connects, "the page was not reached by name through gw1, after the DoH answer" + why
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why
    _assert_stayed_home(watcher, trap, doh, gw1)


def test_an_ice_server_name_resolves_the_same_way(firefox_binary, doh, pages, gateway, trap, watcher):
    """A name chosen by the PAGE (a STUN server in iceServers) is resolved by the DoH through the proxy too."""
    gw1 = gateway("gw1")
    with _launch(firefox_binary, gw1.proxy) as browser:
        context, page = _page_in(browser)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        _create_a_peer_connection_for(page, "stun-a.test")
        asked = ds.wait_until(lambda: doh.queries_for("stun-a.test"), 30)
        page.evaluate("() => window.__pc.close()")
        context.close()
    watcher.stop()

    why = _why(doh, gw1)
    assert asked, "the browser never asked the DoH for the ICE server name" + why
    assert doh.vias_of("stun-a.test") == {"gw1"}, "stun-a.test was not asked by gw1 only" + why
    _assert_stayed_home(watcher, trap, doh, gw1)


def test_two_contexts_two_doh_exits(firefox_binary, doh, pages, gateway, trap, watcher):
    """Each context resolves by ITS proxy: the browser's for a context with none, its own for context B, each with
    the credentials of that gateway."""
    gw1 = gateway("gw1", user="gw1-user", password="gw1-pass")
    gw2 = gateway("gw2", user="gw2-user", password="gw2-pass")
    with _launch(firefox_binary, gw1.proxy) as browser:
        context_a, page_a = _page_in(browser)                    # no proxy of its own: the browser's, gw1
        context_b, page_b = _page_in(browser, proxy=gw2.proxy)   # its own: gw2
        page_a.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        page_b.goto(pages.url("page-b.test"), wait_until="load", timeout=30000)
        text_a, text_b = _text(page_a), _text(page_b)
        context_a.close()
        context_b.close()
    watcher.stop()

    why = _why(doh, gw1, gw2)
    assert "HOST=page-a.test" in text_a and "HOST=page-b.test" in text_b, (text_a, text_b)
    assert doh.vias_of("page-a.test", QTYPE_A) == {"gw1"}, "page-a.test must be resolved by gw1 only" + why
    assert doh.vias_of("page-b.test", QTYPE_A) == {"gw2"}, "page-b.test must be resolved by gw2 only" + why
    assert gw1.doh_connects() and gw2.doh_connects(), "each gateway must have carried a DoH CONNECT" + why
    assert ds.page_target(gw1, doh, "page-a.test", pages.port) in gw1.connects and ds.page_target(gw2, doh, "page-b.test", pages.port) in gw2.connects, (
        "each page must be reached, in the form of its road, through the gateway of its context" + why)
    assert gw1.credentials_seen and set(gw1.credentials_seen) == {("gw1-user", "gw1-pass")}, (
        "gw1 saw: %s" % gw1.credentials_seen)
    assert gw2.credentials_seen and set(gw2.credentials_seen) == {("gw2-user", "gw2-pass")}, (
        "gw2 saw: %s" % gw2.credentials_seen)
    _assert_stayed_home(watcher, trap, doh, gw1, gw2)


def test_an_authenticated_http_proxy_resolves(firefox_binary, doh, pages, trap, watcher):
    """An http proxy with credentials: the DoH CONNECT carries the PREEMPTIVE `Proxy-Authorization: Basic`, so it
    never needs a 407 round trip, and the page loads.

    Behind an HTTP proxy an `http` page's NAME goes to the proxy (which resolves it), so the browser's own DoH is
    triggered here by an ICE server name, which the browser always resolves itself.
    """
    user, password = "ferd_http_user", "pw-é42"
    proxy = HttpProxy("http1", doh, user=user, password=password)
    declare_exit(proxy.server, EXIT)         # the question of the exit crosses the proxy to the echo of the lab, which answers this exit
    try:
        with _launch(firefox_binary, proxy.proxy) as browser:
            context, page = _page_in(browser)
            page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
            text = _text(page)
            _create_a_peer_connection_for(page, "stun-a.test")
            asked = ds.wait_until(lambda: doh.queries_for("stun-a.test"), 30)
            page.evaluate("() => window.__pc.close()")
            context.close()
        watcher.stop()

        expected = "Basic " + base64.b64encode(("%s:%s" % (user, password)).encode("utf-8")).decode("ascii")
        assert expected == basic(user, password)
        why = _why(doh, proxy)
        assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text
        assert asked and doh.vias_of("stun-a.test") == {"http1"}, "the DoH was not reached through the proxy" + why
        authorizations = proxy.doh_authorizations()
        assert authorizations, "no DoH CONNECT reached the proxy" + why
        assert set(authorizations) == {expected}, (
            "every DoH CONNECT must carry the preemptive Basic header %r, saw %r" % (expected, authorizations) + why)
        assert [s for s in proxy.refused_for_credentials if (s.host, s.port) in ds.DOH_TARGETS] == [], (
            "the DoH CONNECT needed a 407 round trip: the header was not preemptive" + why)
        _assert_stayed_home(watcher, trap, doh, proxy)
    finally:
        forget_exit(proxy.server)
        proxy.close()


def test_nothing_leaves_the_host_between_launch_and_the_first_command(firefox_binary, doh, pages, gateway, trap,
                                                                      watcher):
    """The watcher runs from before the launch to the first navigation, against a gateway that is slow to say hello
    (its first accepted connection is answered a second late): the session proxy is the first command on the pipe and
    every proxied channel is held until then, so nothing may leave meanwhile."""
    gw1 = gateway("gw1", first_connection_delay=1.0)
    with _launch(firefox_binary, gw1.proxy) as browser:
        context, page = _page_in(browser)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=45000)
        text = _text(page)
        context.close()
    watcher.stop()

    why = _why(doh, gw1)
    assert "HOST=page-a.test" in text
    assert gw1.accepted_at, "the browser never connected to the gateway" + why
    _assert_stayed_home(watcher, trap, doh, gw1)


def test_no_helper_process_starts(firefox_binary, doh, pages, gateway, trap, watcher):
    """No crash reporter client, default browser agent, maintenance service, updater or pingsender is started,
    through the first five seconds of the session and its teardown (pingsender is the one that starts at exit)."""
    gw1 = gateway("gw1")
    with _launch(firefox_binary, gw1.proxy) as browser:
        context, page = _page_in(browser)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        time.sleep(5)
        context.close()
    time.sleep(1)  # the processes of the exit
    watcher.stop()

    assert watcher.watched_pids, "the watcher never saw a browser process: %s" % watcher.process_names
    started = watcher.helpers_seen(HELPERS)
    assert started == [], "helper processes were started: %s (all processes seen: %s)" % (
        started, watcher.process_names)


def test_a_dead_proxy_does_not_fall_back(firefox_binary, doh, pages, gateway, trap, watcher):
    """When the proxy dies, a navigation fails: it does not go direct and does not reach the resolver of the machine.

    `page-c.test` is not cached anywhere and the FakeDoh would answer it if it were reached.
    """
    gw1 = gateway("gw1")
    with _launch(firefox_binary, gw1.proxy) as browser:
        context, page = _page_in(browser)
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        gw1.kill()
        with pytest.raises(Exception) as failed:
            page.goto(pages.url("page-c.test"), wait_until="load", timeout=20000)
        context.close()
    watcher.stop()

    why = _why(doh, gw1)
    assert pages.hits and all(host.startswith("page-a.test") for host, _p in pages.hits), (
        "the dead proxy still served a page: %s" % pages.hits + why)
    assert doh.queries_for("page-c.test") == [], "page-c.test was resolved after the proxy died" + why
    assert gw1.killed and failed.value is not None
    _assert_stayed_home(watcher, trap, doh, gw1)


#: The roads of a launch proxy the default context of a persistent launch is tried behind: a SOCKS5 gateway (the page's name is asked of the DoH by the proxy) and an HTTP proxy
#: (the page's name goes to the proxy inside the request, the DoH is triggered by an ICE server name), as the new contexts of the tests above.
DEFAULT_CONTEXT_ROADS = ("socks5", "http")


def _demand_the_trap(trap):
    """Fail, before anything starts, a leg that the gate requires to run under the resolver trap and that has none (``_trap_policy.missing``)."""
    why = _trap_policy.missing(trap is not None)
    if why:
        pytest.fail(why)


@pytest.mark.parametrize("road", DEFAULT_CONTEXT_ROADS)
def test_the_default_context_of_a_persistent_launch_resolves_by_the_launch_proxy(road, firefox_binary, doh, pages, gateway, trap, watcher, tmp_path):
    """The page of the DEFAULT context (user context 0, the one a persistent launch gives back: ``profile_dir=``), behind the proxy of the launch, resolves its names
    by DoH through that proxy, and nothing leaves by another road or asks the resolver of the machine: the assertions of the pages of the new contexts above
    (`_assert_stayed_home`), on the context whose lookups are the browser's own too. Every other test of this file opens its page in a new context; the persistent
    launch is the only road to the default one, and its profile trusts the lab CA that signs the DoH (a lookup of the default context cannot be made to ignore
    HTTPS errors, as a context's can). Where the gate requires the trap (`INVPW_REQUIRE_TRAP=1`) a leg with no trap fails, with the reason, before the launch."""
    _demand_the_trap(trap)
    proxy = gateway("gw1") if road == "socks5" else HttpProxy("http1", doh)
    if road == "http":
        declare_exit(proxy.server, EXIT)     # the gateway of the fixture declared its own
    try:
        ca = LabCa(tmp_path)
        doh.use_certificate(*ca.leaf("doh", [ds.DOH_HOST], ["127.0.0.1"], None))
        profile = tmp_path / "profile"
        for line in add_ca_to_profile(firefox_binary, profile, ca.ca_b64, tmp_path / "xpcshell"):
            print("LAB-CA %s" % line)
        with _launch(firefox_binary, proxy.proxy, profile_dir=profile) as session:
            page = session.pages[0] if session.pages else session.new_page()
            page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
            text = _text(page)
            _create_a_peer_connection_for(page, "stun-a.test")
            asked = ds.wait_until(lambda: doh.queries_for("stun-a.test"), 30)
            page.evaluate("() => window.__pc.close()")
        watcher.stop()

        why = _why(doh, proxy)
        assert "HOST=page-a.test:%d" % pages.port in text, "the page of the default context did not load through the launch proxy: %r" % text + why
        assert asked, "the browser never asked the DoH for the ICE server name from the default context" + why
        assert doh.vias_of("stun-a.test") == {proxy.name}, "stun-a.test was not asked by the launch proxy only" + why
        if road == "socks5":
            assert doh.vias_of("page-a.test", QTYPE_A) == {proxy.name}, "page-a.test (A) was not asked by the launch proxy only" + why
        assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why
        _assert_stayed_home(watcher, trap, doh, proxy)
    finally:
        if road == "http":
            forget_exit(proxy.server)
            proxy.close()


def _road_of_the_launch(profile, wanted: str) -> list:
    """The lines of ``network.trr.stealth.roads`` the browser saved in the ``prefs.js`` of its profile, waited for until one says ``wanted`` (Firefox saves the file a while after a change)."""
    def saved() -> list:
        try:
            text = Path(profile, "prefs.js").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        return [line for line in text.splitlines() if "network.trr.stealth.roads" in line]

    read: list = []

    def said() -> bool:
        read[:] = saved()
        return any(wanted in line for line in read)

    ds.wait_until(said, 30)
    return read  # the read that was judged: a second one can fall on the rename of the next save (Windows) and give nothing


def test_a_doh_only_the_context_believes_leaves_the_name_to_the_proxy(firefox_binary, doh, pages, gateway, trap, watcher, tmp_path, engine_reaches):
    """The certificate of the DoH is believed by a context made with ``ignore_https_errors`` and by nobody else (a self-signed one, the profile trusts no CA of the lab): the case of a proxy that
    opens TLS. The road of the launch asks its DoH when the session starts, with no such exception, does not believe it, and says ``doh-none``: the page of the context opens, its CONNECT carries the
    NAME (the proxy resolves it, as behind a retail Firefox's SOCKS5 proxy), although the exit of this gateway answers and accepts addresses, and nothing leaves the host.
    The name in the CONNECT is asserted from firefox-78 (tests/data/engine_gates.json); on an older engine the hosts of the CONNECT are printed."""
    _demand_the_trap(trap)
    doh.use_certificate(*ds.make_certificate(tmp_path, (ds.DOH_HOST,), ("127.0.0.1",)))
    proxy = gateway("gw1")
    profiles = []

    class _RememberedFiles(juggler_server.SessionFiles):
        """The product's own, which also says which folder the profile of this launch is in."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            profiles.append(str(self.profile))

    with mock.patch.object(juggler_server, "SessionFiles", _RememberedFiles):
        with _launch(firefox_binary, proxy.proxy) as browser:
            context, page = _page_in(browser)
            page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
            text = _text(page)
            road = _road_of_the_launch(profiles[0], "doh-none")
            context.close()
    watcher.stop()

    why = _why(doh, proxy)
    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text + why
    assert any("doh-none" in line for line in road), "the road of the launch does not say that its DoH did not answer: %s" % road + why
    assert doh.tls_failures, "the certificate of the DoH was never refused: the case is not the one of this test" + why
    to_the_page = [host for host, port in proxy.connects if port == pages.port]
    assert to_the_page, "no CONNECT to the page reached the proxy" + why
    if engine_reaches("firefox-78"):
        assert set(to_the_page) == {"page-a.test"}, "the CONNECT of the page did not carry its name: %s" % to_the_page + why
    else:
        print("CONNECT hosts of the page on an engine before firefox-78: %s" % to_the_page)
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why
    _assert_stayed_home(watcher, trap)


def test_a_persistent_context_that_believes_the_doh_opens_every_connection_by_address(firefox_binary, doh, pages, gateway, trap, watcher, tmp_path):
    """``launch_persistent_context(ignore_https_errors=True)`` behind a proxy whose DoH only that context believes. The road of the launch asks its DoH before the context has
    its exception and does not believe it; the command that gives the exception asks again and answers after it, so the ``goto`` made right after the launch and every one after it
    find the same road: each CONNECT of the page carries an ADDRESS, the first included, and none depends on how long the client took to navigate."""
    _demand_the_trap(trap)
    doh.use_certificate(*ds.make_certificate(tmp_path, (ds.DOH_HOST,), ("127.0.0.1",)))
    proxy = gateway("gw1")
    given = EndingPlaywright._persistent_context_kwargs

    def _ignoring_certificate_errors(self):
        return dict(given(self), ignore_https_errors=True)

    with mock.patch.object(EndingPlaywright, "_persistent_context_kwargs", _ignoring_certificate_errors):
        with _launch(firefox_binary, proxy.proxy, profile_dir=tmp_path / "profile") as session:
            page = session.pages[0] if session.pages else session.new_page()
            page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
            text = _text(page)
    watcher.stop()

    why = _why(doh, proxy)
    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text + why
    assert doh.tls_failures, "the certificate of the DoH was never refused: the case is not the one of this test" + why
    to_the_page = [host for host, port in proxy.connects if port == pages.port]
    assert to_the_page and all(_is_address(host) for host in to_the_page), "a CONNECT of the page carried a name: %s" % to_the_page + why
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why
    _assert_stayed_home(watcher, trap)


def test_a_session_without_a_proxy_resolves_with_the_system_resolver(firefox_binary, pages, watcher):
    """The negative control: with no proxy anywhere the exit is the machine's own network and retail resolves with the
    system resolver. The core declares the DoH provider (uri + bootstrapAddr) in every session, but no engine-owned
    state (`network.trr.mode` and the other two), and no context has a proxy, so no lookup is a DoH lookup: the
    resolver trap sees the question and no connection goes to a DoH address."""
    trapped = ResolverTrap.available
    why = _trap_policy.failure(None, trapped, ResolverTrap.reason)
    if why:
        pytest.fail(why)
    name = "page-d.test" if trapped else "localhost"
    session = EndingPlaywright(seed=42, binary_path=firefox_binary, proxy=None, headless=True)
    session._timezone, session._locale = TIMEZONE, decide_session_locale(LOCALE)
    prefs = session._build_prefs()
    assert prefs.get("network.trr.mode") != 3, "a session without a proxy turned TRR on: %s" % prefs.get("network.trr.mode")
    engine_owned = [k for k in ("network.trr.mode", "network.trr.exclude-etc-hosts", "network.trr.excluded-domains")
                    if k in prefs]
    assert engine_owned == [], "a session without a proxy declared engine-owned TRR prefs: %s" % engine_owned

    trap = None
    if trapped:
        trap = ResolverTrap({"page-d.test": "127.0.0.1"})
        trap.__enter__()  # port 53 taken by another worker is a failure of the setup, not a reason to skip
    try:
        with session as browser:
            context = browser.new_context()
            page = context.new_page()
            page.goto(pages.url(name), wait_until="load", timeout=30000)
            text = _text(page)
            context.close()
    finally:
        if trap is not None:
            trap.__exit__(None, None, None)
        watcher.stop()

    assert "HOST=%s:%d" % (name, pages.port) in text, "the page did not load through the system resolver: %r" % text
    if trap is not None:
        assert trap.asked(name), "the system resolver was never asked for %s: %s" % (name, trap.describe())
    assert watcher.watched_pids, "the watcher never saw a browser process: %s" % watcher.process_names
    assert _direct_to_the_doh(watcher) == [], (
        "a session with no proxy reached a DoH (or a DNS server) instead of the system resolver: %s" % watcher.describe())


# ----------------------------------------------------------------------------------------- a DoH that is slow to confirm
# These cases launch with a proxy and, unlike the ones above, do not run under the trap of the host's resolver: they read the names the gateway is given.
#: Longer than a lookup is given (network.trr.request_timeout_ms, 1500), shorter than the confirmation of Firefox is given (network.trr.confirmation_timeout_ms, 6000).
SLOW_S = 3.0
#: Longer than the confirmation is given (6000 ms), for every answer: the DoH is not confirmed.
LATE_S = 9.0
#: Longer than any time the browser gives a DoH: the answer is never sent.
NEVER_S = 600.0


def _load_page_a(firefox_binary, doh, gw, pages, tmp_path, alive=None):
    """The page of the default context of a persistent launch, whose profile trusts the lab CA that signs the DoH: the confirmation is put at the birth of the road of the launch, before any context can be told to
    ignore certificate errors, so a certificate it does not trust would refuse it for that and not for its time."""
    ca = LabCa(tmp_path)
    doh.use_certificate(*ca.leaf("doh", [ds.DOH_HOST], ["127.0.0.1"], None))
    profile = tmp_path / "profile"
    for line in add_ca_to_profile(firefox_binary, profile, ca.ca_b64, tmp_path / "xpcshell"):
        print("LAB-CA %s" % line)
    with _launch(firefox_binary, gw.proxy, prefs=PREFS_AS_THE_PRODUCT, profile_dir=profile) as session:
        page = session.pages[0] if session.pages else session.new_page()
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        text = _text(page)
        if alive is not None:
            alive(profile)  # what is read of the running browser: the shutdown cancels what is in flight and writes to the roads
        return text


def _named_for_the_pages(gw, pages):
    """The hosts the browser named to the gateway for the pages (the CONNECTs to their port)."""
    return {host for host, port in gw.connects if port == pages.port}


@pytest.mark.wall_clock
def test_a_doh_slow_only_to_open_a_connection_leaves_the_road_by_address(firefox_binary, doh, pages, gateway, watcher, tmp_path, engine_at_least):
    """The confirmation is the first question, so it pays for the CONNECT, TLS and h2 that a lookup on an open connection does not pay. A DoH that is slow only there is confirmed, and the road takes addresses: the proxy is given no name.
    Every CONNECT to the DoH is held, because the browser opens several at once and one that is not held would carry the confirmation."""
    engine_at_least("firefox-78")
    gw1 = gateway("gw1", doh_connect_delay=SLOW_S)
    text = _load_page_a(firefox_binary, doh, gw1, pages, tmp_path)
    watcher.stop()

    why = _why(doh, gw1)
    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text
    assert ds.confirmation_ns() in [q.name for q in doh.queries], "the DoH was never asked to confirm itself" + why
    named = _named_for_the_pages(gw1, pages)
    assert named == {"127.0.0.1"}, "the page must be reached by address: only opening a connection to the DoH was slow; the gateway was asked for %s" % sorted(named) + why
    assert watcher.direct == [], "the browser connected past the gateway: %s" % watcher.describe()


@pytest.mark.wall_clock
@pytest.mark.parametrize("delay_s,confirmed", [pytest.param(LATE_S, False, id="every-answer-slow"), pytest.param(NEVER_S, False, id="never-answers"),
                                               pytest.param(SLOW_S, True, id="every-answer-slow-inside-the-time")])
def test_a_doh_that_would_fail_the_lookups_leaves_the_name_to_the_proxy(firefox_binary, doh, pages, gateway, watcher, tmp_path, engine_at_least, delay_s, confirmed):
    """A DoH whose every answer is slower than the confirmation is given, or that never answers, is not confirmed: the proxy is given the name. A DoH
    whose every answer comes inside that time is confirmed, however long a lookup waits for it: the road is born with its DoH and takes addresses, and the page loads with the lookup of the DoH."""
    engine_at_least("firefox-78")
    doh.delay_s = delay_s
    gw1 = gateway("gw1")
    born: list = []
    road_alive = (lambda profile: born.extend(_road_of_the_launch(profile, "address"))) if confirmed else None
    text = _load_page_a(firefox_binary, doh, gw1, pages, tmp_path, alive=road_alive)
    watcher.stop()

    why = _why(doh, gw1)
    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text
    assert ds.confirmation_ns() in [q.name for q in doh.queries], "the DoH was never asked to confirm itself" + why
    named = _named_for_the_pages(gw1, pages)
    if confirmed:
        assert born and not any("doh-none" in line for line in born), "the road was not born with its DoH answering: %s" % born + why
        assert any("address" in line for line in born), "the road of the launch does not take addresses: %s" % born + why
        assert "page-a.test" in [q.name for q in doh.queries], "the name of the page was never looked up at the DoH" + why
        assert named == {"127.0.0.1"}, "the page must be reached by address: the DoH answers inside the time of its confirmation; the gateway was asked for %s" % sorted(named) + why
    else:
        assert named == {"page-a.test"}, "the page must be reached by name: the confirmation is not answered in time; the gateway was asked for %s" % sorted(named) + why
    assert watcher.direct == [], "the browser connected past the gateway: %s" % watcher.describe()
