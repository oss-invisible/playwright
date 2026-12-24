"""E2E: a browser context behind a proxy finds its DNS-over-HTTPS connection open before its first page, and its first page opens no new one.

The model. A home user's Firefox opens its DNS-over-HTTPS connection when it starts, long before the first page: the connection to the provider is there when the first name has to be looked up, so the first
page waits for no handshake with the provider. A context behind a proxy is that user. When the road of the context (its proxy) is born, the DoH tunnel through that proxy should already be open before the first
navigation of the context, and the first navigation should open no new DoH tunnel through it.

Which tunnels are the navigation's. A navigation opens a DoH tunnel only to ask about the host of the page (or a name under it, the record of its HTTPS service included), so a tunnel is the navigation's by that cause and never by the time alone (a browser that starts may open two tunnels
a few milliseconds apart, and the wait ends on the first): with no question for that host, no tunnel is the navigation's; with such questions, a tunnel recorded since the navigation began is the navigation's when it carried one of them, or when it carried no question at all while one of them went on a tunnel opened since the navigation began. Which tunnel carried a question is read from the
connection (``FakeDoh.direct_questions`` and the ``upstream_port`` of the proxy's record), not from a clock.

What each outcome means (the tunnels are the CONNECTs the proxy that carries the road recorded for the port of the DoH provider of the lab):

* WARM: at least one DoH tunnel was recorded before the first navigation began, and none is the navigation's. This is the model.
* COLD: no DoH tunnel before the first navigation, at least one of the navigation's: the first page opens the DoH connection and waits for it. This is what the engine does when nothing opens it earlier.
* NOT WARMED WITHIN THE GUARD: no DoH tunnel was recorded on the proxy within ``GUARD_S`` seconds of the birth of the page (the guard expired), so the cell navigated anyway; the red that then comes has this name, never COLD
  (COLD is a first page that opens the tunnel when a tunnel was there to be waited for, this is a tunnel that never came). The message says how many tunnels the navigation opened after the guard.
* OTHER: anything else (no tunnel at all, or tunnels on both sides of the first navigation). The message lists every DoH record of the proxy: command, target, port, and the time of the record relative to the
  beginning of the navigation.

The cases, each for an HTTP, an HTTPS and a SOCKS5 proxy of the lab (``_proxy_lab``: one lab, loopback only, the names resolve at the FakeDoh and nowhere else):

* ``test_a_context_with_a_proxy_of_its_own_finds_its_doh_connection_open``: ours is launched behind a proxy P1; a context is made with a proxy P2 of its own, of the same kind, that asks a username and a password
  (the context is given them); a page is made in it and the cell waits for a DoH tunnel on P2; then the page navigates. Measured on P2, the proxy that carries the road of the context.
* ``test_a_context_under_the_launch_proxy_finds_its_doh_connection_open``: ours is launched behind P1; a context is made with no proxy of its own, so its road is the launch proxy; the cell waits for a DoH tunnel
  on P1 recorded since the context was made; then the page navigates. Measured on P1, counting the tunnels that came after the context was made.
* ``test_a_context_made_without_a_page_opens_no_doh_tunnel``: the negative edge of the first two. Ours is launched behind P1 and the observation begins at the first question of the launch to the FakeDoh (the launch does a
  lookup of its own through P1 and keeps that DoH connection open, so the tunnels of the launch are on P1 by then and are not the context's); a context A with no proxy of its own is made and NO page is made in it; then, as the event that
  closes the observation, a context B with a proxy P2 of its own gets a page, the cell waits for a DoH tunnel on P2 and B navigates until ``load``. No DoH tunnel was recorded on P1 since A was made: the road of A is born
  when its first page is, never when the context is, and B (whose proxy is set after A was made) finishes loading after anything A could have started. The verdict of B is not asserted here (the second case does); it is in the message.
  The case is judged only when both of its instruments worked in the same run: if the FakeDoh got no question of the launch within ``GUARD_S`` the observation has no start, and if the double saw no DoH tunnel of context B
  a silence on P1 proves nothing; each is a LAB FAILURE, never a pass.
* ``test_a_direct_context_opens_no_doh_connection``: ours launched with NO proxy, the URI of the DoH provider pointing at the FakeDoh and the mode of the resolver left as the core derives it for a launch without a proxy
  (the native resolver: ``network.trr.mode`` is not given, ``Lab.provider_prefs`` does not give it either). A context with a page (the point at which a context behind a proxy would warm its DoH connection) navigates to the TLS
  site of the lab by its literal address, which asks no name, until ``load``. The FakeDoh accepted no connection since the context was made.
* ``test_retail_behind_the_same_proxy_finds_its_doh_connection_open``: retail Firefox 159 behind a proxy of the same kind (given as a user's proxy settings write it, ``_dualstack_cells.retail_road_prefs``),
  DoH to the FakeDoh, no navigation until a DoH tunnel is on the proxy; then the page navigates. The reference the model claims.
* ``test_retail_with_the_start_of_a_home_firefox_behind_the_same_proxy_finds_its_doh_connection_open``: the same, with the connectivity check and the captive portal check restored, as a home Firefox starts.

The two negative cases are judged only after an event of the browser (``load`` of a page), never at the end of a wait: an absence is read after the event that would have shown the presence, with no waiting for it to appear.

The page is a new name of the lab's zone on the TLS site of the lab (``Lab.new_url``): a name nobody resolved, so the first navigation has to look it up. The proxy is the one that carries the road, so the
CONNECT to the site arrives there too. For ours the cell also asks that the FakeDoh received a question for the host of the page: a navigation that never asked it did not run the path the verdict is about
(a lab failure, never a pass). Retail behind a proxy that takes the name is not asked that: it sends the name to the proxy and need not look it up, and what it did is in the message.

Outcomes are judged, never seconds. A timestamp only says whether a tunnel was recorded before or since the navigation began (a record of the proxy and the beginning of the navigation, both read from one clock); whose tunnel it is is read from the question it carried; no duration is asserted. The only wait is
``GUARD_S``, the deadline of "a DoH tunnel exists on that proxy since the context was made": a deadline on an event, not a pause. When it passes the cell navigates anyway and judges what it finds; a red that comes
after an expired guard is named NOT WARMED WITHIN THE GUARD.

The reference. Retail Firefox 159 here has TRR in mode 3 (DoH only, to the provider of the lab) behind the same double, so the cell is a test of the mechanism (where the DoH connection of a road is born), not of the default settings of a retail user. Behind the https proxy this reference starts with ``network.trr.high_priority_events`` false (``_dualstack_cells.RETAIL_HTTPS_PROXY_PREF``): Firefox 159 hangs there by Mozilla bug 2096698, which our engine does not have.

The exit. Ours is given no zone and no language: the core discovers where it leaves from through the proxy, as in production. The proxies of ours end the CONNECT of an echo name or literal the core asks (``echo_hosts`` of the
dual-stack services) at the echoes of the lab on loopback, which answer the public address the lab declares (``_lab_egress.LAB_EGRESS_IP``, mapped to New York and en-US by the lab's GeoIP database); the core is given the authorities
of the echoes and of the lab for the length of the session. Those CONNECTs go to the port of the echoes, never to the port of the DoH provider, so they are no part of the count of DoH tunnels. Retail needs no echoes.

The Firefox log. Only when ``DUALSTACK_MOZLOG`` is on (``_dualstack_mozlog.diagnostic``) every browser of the cell writes ``MOZ_LOG`` with exactly ``timestamp,sync,nsHttp:5,nsHostResolver:5,TRR:5`` (never the module ``proxy``,
which prints the login of a proxy), one file for each process of the browser, to a folder of the test under ``DOH_WARM_REPORT_DIR`` or the temporary folder of the test. With the option off nothing is logged. The option changes no verdict.
"""
from __future__ import annotations

import contextlib
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterator, List, Optional, Tuple
from unittest import mock

import pytest

import _dualstack_cells as cells
import _dualstack_mozlog as mozlog
import _dualstack_proxies as dsp
import _dualstack_services as services
import _lab_egress
import _proxy_lab as lab_of
from _proxy_lab import KINDS, Lab
from _session_end import EndingPlaywright
from _waits import wait_until

pytestmark = pytest.mark.e2e

#: The login of the proxy of the context of the first case: fake, the proxy is a double of the lab.
USER = "doh-warm-lab-user"
PASSWORD = "doh-warm-lab-pass-7f3a"
#: The deadline, in seconds, of "a DoH tunnel exists on that proxy since the context was made": a guard on an event, never a pause. When it passes the cell navigates anyway and judges what it finds.
GUARD_S = 10
#: The modules of the Firefox log of the diagnostic run: ``nsHttp`` is allowed, the module ``proxy`` never is (it prints the login of a proxy).
MOZ_LOG = "timestamp,sync,nsHttp:5,nsHostResolver:5,TRR:5"
WARM, COLD, OTHER = "WARM", "COLD", "OTHER"
#: What a home Firefox has on at its start and the lab's retail has off (``_proxy_lab.RETAIL_PREFS``).
HOME_START_PREFS = {"network.captive-portal-service.enabled": True, "network.connectivity-service.enabled": True}

@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("doh-warm"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab, copied into the profile of every launch of ours."""
    return lab.trust_model()


class Echoes:
    """The echoes of the lab as a launch of ours meets them: ``hosts`` (the names the core asks where it leaves from), ``addresses`` (the literal addresses it may ask too), ``port`` (where they listen, on loopback), ``bundle``
    (the authorities the core is given to trust the echoes and a proxy of the lab that speaks TLS), ``records`` (one dict for each question an echo answered) and ``failures``."""

    def __init__(self, hosts: FrozenSet[str], addresses: FrozenSet[str]) -> None:
        self.hosts, self.addresses = hosts, addresses
        self.port = 0
        self.bundle: Optional[Path] = None
        self.records: List[Dict[str, Any]] = []
        self.failures: List[str] = []


@pytest.fixture(scope="module")
def echoes(lab, tmp_path_factory):
    """The service the dual-stack lab runs for the question of the exit (``EchoServer``), on loopback: HTTPS for every echo host the installed core asks (``echo_hosts``), under an authority of the lab, answering the public address
    every direct launch of the tests declares (``_lab_egress.LAB_EGRESS_IP``, which the lab's GeoIP database maps to New York and en-US). The lab proxies of ours end the CONNECT of an echo name or literal here."""
    directory = tmp_path_factory.mktemp("doh-warm-echoes")
    named, literals = services.echo_hosts()
    authority = services.LabAuthority(directory / "echo-authority")
    certificate, key = authority.issue("echoes", sorted(named), [])
    found = Echoes(frozenset(h.lower() for h in named), frozenset(dsp.address_of(a)[1] for _family, a in literals if dsp.address_of(a)))
    server = services.EchoServer(services.open_sockets(("127.0.0.1",), ("tcp",), 0), certificate, key, found.records.append,
                                 lambda service, failure: found.failures.append("%s: %s: %s" % (service, type(failure).__name__, failure)), services.parse_declared_exits(_lab_egress.LAB_EGRESS_IP))
    found.port = server.port
    # The core is given the authority of the echoes and the one of the lab (the certificate of an HTTPS lab proxy is signed by it), for the length of the session only.
    found.bundle = directory / "authorities.pem"
    found.bundle.write_bytes(Path(authority.bundle).read_bytes().rstrip(b"\n") + b"\n" + Path(lab.ca.ca_pem).read_bytes())
    server.start()
    try:
        yield found
    finally:
        server.stop()


# ------------------------------------------------------------------------------------------------------- the Firefox log
@contextlib.contextmanager
def _firefox_log(monkeypatch, request, tmp_path: Path) -> Iterator[None]:
    """The Firefox log of the cell, only when the diagnostic option is on (``DUALSTACK_MOZLOG``), one file for each process of the browser. With the option off there is no ``MOZ_LOG`` at all. The option changes no verdict."""
    if not mozlog.diagnostic():
        monkeypatch.delenv("MOZ_LOG", raising=False)
        monkeypatch.delenv("MOZ_LOG_FILE", raising=False)
        yield
        return
    directory = Path(os.environ.get("DOH_WARM_REPORT_DIR") or tmp_path) / re.sub(r"[^A-Za-z0-9_.-]+", "_", request.node.name)
    directory.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
    monkeypatch.setenv("MOZ_LOG_FILE", str(directory / "firefox-%PID.log"))
    yield


# ------------------------------------------------------------------------------------------------------- the two browsers
class _ProxyWithTheEchoes(lab_of.LabProxy):
    """A lab proxy of ours: a CONNECT to an echo name or literal of the core (``Echoes``) ends at the echoes of the lab, whatever the port asked (a resolver of the lab maps a name to an address and not to a port, so the
    proxy is told where the echoes listen); every other CONNECT is served as ``LabProxy`` serves it, the names at ``Lab.resolve``."""

    def __init__(self, config: dsp.ProxyConfig, resolve: Any, log: Any, found: Echoes) -> None:
        super().__init__(config, resolve, log)
        self._echoes = found

    def _dial(self, host: str, port: int, declared_name: bool = False) -> dsp.Dial:
        literal = dsp.address_of(host)
        if (literal[1] in self._echoes.addresses) if literal else (host.lower().rstrip(".") in self._echoes.hosts):
            return super()._dial("127.0.0.1", self._echoes.port, False)
        return super()._dial(host, port, declared_name)


def _start_proxy(lab: Lab, kind: str, name: str, udp: str, credentials: bool, found: Echoes) -> lab_of.LabProxy:
    """A started lab proxy of ours of ``kind`` that records into its own ``records``; with ``credentials`` it asks the login of the cell (``lab_of._start_proxy`` makes one that asks none). It answers the echoes of the core."""
    config = dsp.ProxyConfig(name=name, kind=lab_of.PROXY_KINDS[kind], host="127.0.0.1", udp=udp, user=USER if credentials else None, password=PASSWORD if credentials else None,
                             cert=str(lab.proxy_certificate[0]) if kind == "https" else None, key=str(lab.proxy_certificate[1]) if kind == "https" else None)
    proxy = _ProxyWithTheEchoes(config, lab.resolve, lab.proxy_log.append, found)
    proxy.start()
    return proxy


@contextlib.contextmanager
def _ours_browser(lab: Lab, kind: str, model: Path, directory: Path, found: Echoes, prefs: Optional[Dict[str, Any]] = None) -> Iterator[Tuple[Any, lab_of.LabProxy, List[lab_of.LabProxy]]]:
    """Ours launched as the product launches it behind the lab proxy P1 of ``kind`` (the proxy is the core's, the provider is the FakeDoh's): ``(browser, P1, proxies)``. No zone and no language are given: the core asks where
    it leaves from through the proxy, and the authorities of the echoes and of the lab are the ones it is given for that question (``REQUESTS_CA_BUNDLE``, as the dual-stack lab gives it), for the length of the session. ``proxies``
    is the list of proxies stopped after the browser ended: a case that starts another proxy appends it. ``prefs`` are the preferences one case adds to those of the provider."""
    launch_proxy = _start_proxy(lab, kind, kind, dsp.UDP_NONE, False, found)
    proxies = [launch_proxy]
    try:
        profile = cells.copy_trust_model(model, directory / "profile-ours")
        session = EndingPlaywright(42, headless=True, proxy={"server": "%s://127.0.0.1:%d" % (kind, launch_proxy.port)}, humanize=False, show_cursor=False,
                                   extra_prefs={**lab.provider_prefs(), **(prefs or {})}, binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
        with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(found.bundle)}), session as launched:
            root = launched.browser
            session._patch_new_context_defaults(root)
            yield root, launch_proxy, proxies
    finally:
        for proxy in proxies:
            proxy.stop()


# ------------------------------------------------------------------------------------------------------- what a case reads
def _doh_records(lab: Lab, proxy: lab_of.LabProxy) -> List[Dict[str, Any]]:
    """The records of ``proxy`` for the port of the DoH provider of the lab, in the order they were written."""
    return [r for r in list(proxy.records) if r.get("port") == lab.doh.port]


def _wait_for_a_doh_tunnel(lab: Lab, proxy: lab_of.LabProxy, since: float, pump: Callable[[], Any]) -> bool:
    """Wait, at most ``GUARD_S``, for a DoH tunnel on ``proxy`` recorded at or after ``since``. Returns True if the tunnel arrived, False if the guard expired. When the deadline passes the cell goes on and judges what it finds
    (the verdict then carries the name NOT WARMED WITHIN THE GUARD)."""
    return wait_until(lambda: any(r["at"] >= since for r in _doh_records(lab, proxy)), GUARD_S, pump)


def _of_the_navigation(since_nav: List[Dict[str, Any]], questions: List[Tuple[str, int, int]], host: str) -> List[Dict[str, Any]]:
    """Of the DoH tunnels recorded since the navigation began, the ones the navigation opened (see the module docstring). ``questions`` are ``FakeDoh.direct_questions``, ``host`` the host of the page."""
    ports_of_host = {port for name, _qtype, port in questions if name == host or name.endswith("." + host)}
    if not ports_of_host:
        return []
    ports_asked = {port for _name, _qtype, port in questions}
    opened_to_ask = any(r.get("upstream_port") in ports_of_host for r in since_nav)
    return [r for r in since_nav if r.get("upstream_port") in ports_of_host or (opened_to_ask and r.get("upstream_port") not in ports_asked)]


def _outcome(before: List[Dict[str, Any]], by_navigation: List[Dict[str, Any]]) -> str:
    if before and not by_navigation:
        return WARM
    if not before and by_navigation:
        return COLD
    return OTHER


def _records_text(records: List[Dict[str, Any]], t_nav: float) -> str:
    return "[%s]" % "; ".join("%s %s:%s %s at %+.3f s" % (r.get("command"), r.get("target"), r.get("port"), r.get("outcome"), r["at"] - t_nav) for r in records) if records else "no DoH record"


def _navigate_and_judge(lab: Lab, proxy: lab_of.LabProxy, since: float, goto: Callable[[str], Any], who: str, kind: str, ask_the_lookup: bool, warmed: bool) -> None:
    """The first navigation of the context and the verdict. ``before`` are the DoH tunnels of ``proxy`` recorded from ``since`` until the navigation began, ``by_navigation`` the ones the navigation opened (``_of_the_navigation``), read once the page
    loaded. ``warmed`` is whether the wait for a DoH tunnel ended with one (False: the guard expired). With ``ask_the_lookup`` the FakeDoh must have received a question for the host of the page, else the cell did not run the path it is about and the failure is the lab's."""
    url = lab.new_url()
    host = lab_of.host_of(url)
    error: Optional[str] = None
    t_nav = time.perf_counter()
    try:
        goto(url)
    except Exception as failure:      # the words of a browser that could not load the page are part of what the cell reads
        text = str(failure).strip()
        error = "%s: %s" % (type(failure).__name__, text.splitlines()[0] if text else "")
    records = _doh_records(lab, proxy)
    before = [r for r in records if since <= r["at"] < t_nav]
    since_nav = [r for r in records if r["at"] >= t_nav]
    by_navigation = _of_the_navigation(since_nav, list(lab.doh.direct_questions), host)
    outcome = _outcome(before, by_navigation)
    asked = lab.doh.queries_for(host)
    detail = "%s behind the %s proxy that carries its road: %d DoH tunnel(s) before the first navigation, %d opened by the navigation, %d recorded since it began that are not its own; the FakeDoh received %d question(s) for %s; " \
             "the navigation said %s; records: %s" % (who, kind, len(before), len(by_navigation), len(since_nav) - len(by_navigation), len(asked), host, error or "nothing wrong", _records_text(records, t_nav))
    if ask_the_lookup and not asked:
        pytest.fail("LAB FAILURE, no finding about the DoH connection: the FakeDoh got no question for %s, so the navigation did not run the lookup the cell is about: %s" % (host, detail), pytrace=False)
    # The attribution rests on knowing which tunnel carried the question: a question for the host on none of the proxy's tunnels would leave the navigation with no tunnel of its own, a WARM that says nothing.
    ports_of_host = {port for name, _qtype, port in lab.doh.direct_questions if name == host or name.endswith("." + host)}
    if (ask_the_lookup or ports_of_host) and not ports_of_host & {r.get("upstream_port") for r in records}:
        pytest.fail("LAB FAILURE, no finding about the DoH connection: no question for %s is on a tunnel the proxy recorded (ports of the questions %s), so no tunnel can be told as the navigation's: %s" % (host, sorted(ports_of_host), detail), pytrace=False)
    name = "the outcome is %s, not WARM (WARM: a DoH tunnel before the first navigation and none by it): %s" % (outcome, detail)
    if not warmed:
        name = "NOT WARMED WITHIN THE GUARD: no DoH tunnel on that proxy within %d s of the birth of the page (the guard expired); the navigation then opened %d DoH tunnel(s) (outcome %s, not WARM): %s" \
               % (GUARD_S, len(by_navigation), outcome, detail)
    assert outcome == WARM, name


# ------------------------------------------------------------------------------------------------------- the cases
@pytest.mark.parametrize("kind", KINDS)
def test_a_context_with_a_proxy_of_its_own_finds_its_doh_connection_open(kind, lab, echoes, trust_model, tmp_path, monkeypatch, request):
    """Ours behind P1, a context made with a proxy P2 of its own (of the same kind, asking the login it is given, UDP refused as ``_proxy_lab._ours`` refuses it for the proxy of a context); a page is made and the cell
    waits for a DoH tunnel on P2. Measured on P2: its DoH tunnel is open before the first navigation and the navigation opens none."""
    with _firefox_log(monkeypatch, request, tmp_path), _ours_browser(lab, kind, trust_model, tmp_path, echoes) as (root, _launch_proxy, proxies):
        context_proxy = _start_proxy(lab, kind, kind + "-context", dsp.UDP_NONE, True, echoes)
        proxies.append(context_proxy)
        since = time.perf_counter()
        context = root.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, context_proxy.port), "username": USER, "password": PASSWORD}, ignore_https_errors=True)
        page = context.new_page()
        warmed = _wait_for_a_doh_tunnel(lab, context_proxy, since, pump=lambda: page.wait_for_timeout(50))
        _navigate_and_judge(lab, context_proxy, since, lambda url: page.goto(url, wait_until="load", timeout=45000), "ours, in a context with a proxy of its own", kind, ask_the_lookup=True, warmed=warmed)


@pytest.mark.parametrize("kind", KINDS)
def test_a_context_under_the_launch_proxy_finds_its_doh_connection_open(kind, lab, echoes, trust_model, tmp_path, monkeypatch, request):
    """Ours behind P1, a context made with no proxy of its own: its road is the launch proxy. The tunnels counted are those recorded on P1 since the context was made (the ones of the start of the browser are not the context's)."""
    with _firefox_log(monkeypatch, request, tmp_path), _ours_browser(lab, kind, trust_model, tmp_path, echoes) as (root, launch_proxy, _proxies):
        since = time.perf_counter()
        context = root.new_context(ignore_https_errors=True)
        page = context.new_page()
        warmed = _wait_for_a_doh_tunnel(lab, launch_proxy, since, pump=lambda: page.wait_for_timeout(50))
        _navigate_and_judge(lab, launch_proxy, since, lambda url: page.goto(url, wait_until="load", timeout=45000), "ours, in a context under the launch proxy", kind, ask_the_lookup=True, warmed=warmed)


@pytest.mark.parametrize("kind", KINDS)
def test_a_context_made_without_a_page_opens_no_doh_tunnel(kind, lab, echoes, trust_model, tmp_path, monkeypatch, request):
    """Ours behind P1, a context A made with no proxy of its own and no page: the launch proxy P1 records no DoH tunnel since A was made. The event that closes the observation is the ``load`` of a page of a context B made
    afterwards with a proxy P2 of its own (the same kind, with the login it is given): a warm-up of A, if the engine started one when A is made, starts before the proxy of B is set, and the load of B ends after it."""
    questions_before_launch = len(lab.doh.queries)
    # The tunnels of P1 are told apart only by the time they were recorded, so a second connection of the launch must not exist. Firefox opens one, a backup, when the first is not connected after
    # network.http.connection-retry-timeout (250 ms, modules/libpref/init/all.js:1197): on this build the connections go through DnsAndConnectSocket, not Happy Eyeballs (network.http.happy_eyeballs_enabled is
    # @IS_NIGHTLY_BUILD@, modules/libpref/init/StaticPrefList.yaml:17339-17341; netwerk/protocol/http/ConnectionAttemptPool.cpp:43), and that class arms the timer (netwerk/protocol/http/DnsAndConnectSocket.cpp:310-327,
    # also when a transaction claims a speculative connection, :915) only when the pref is not zero. Only this case sets it: a warm-up of A would still open its own first connection, which the assertion counts.
    with _firefox_log(monkeypatch, request, tmp_path), _ours_browser(lab, kind, trust_model, tmp_path, echoes, prefs={"network.http.connection-retry-timeout": 0}) as (root, launch_proxy, proxies):
        context_proxy = _start_proxy(lab, kind, kind + "-context", dsp.UDP_NONE, True, echoes)
        proxies.append(context_proxy)
        # The start of the observation is an event too: the launch does a lookup of its own through P1 and keeps its DoH connection open, and its tunnel is not the context's. The FakeDoh got the first question of the launch
        # once that connection is open and its tunnel recorded on P1. No page is made to wait (a page warms); the deadline is ``GUARD_S`` as for the tunnel of the cases above, and when it passes the cell goes on and says so.
        launch_asked = wait_until(lambda: len(lab.doh.queries) > questions_before_launch, GUARD_S, lambda: time.sleep(0.05))
        if not launch_asked:
            pytest.fail("LAB FAILURE, no finding about the context made without a page: the FakeDoh got no question of the launch within %d s, so the DoH connection of the launch is not known to be open and its tunnels are not known to be "
                        "recorded on P1; the observation has no start (P1 records: %s)" % (GUARD_S, _records_text(_doh_records(lab, launch_proxy), time.perf_counter())), pytrace=False)
        since_a = time.perf_counter()
        root.new_context(ignore_https_errors=True)         # the context A: no proxy of its own and no page
        since_b = time.perf_counter()
        context_b = root.new_context(proxy={"server": "%s://127.0.0.1:%d" % (kind, context_proxy.port), "username": USER, "password": PASSWORD}, ignore_https_errors=True)
        page_b = context_b.new_page()
        _wait_for_a_doh_tunnel(lab, context_proxy, since_b, pump=lambda: page_b.wait_for_timeout(50))
        url = lab.new_url()
        t_nav = time.perf_counter()
        try:
            page_b.goto(url, wait_until="load", timeout=45000)
        except Exception as failure:      # without the load of B the observation has no closing event: a failure of the lab, not a finding
            text = str(failure).strip()
            pytest.fail("LAB FAILURE, no finding about the context made without a page: the page of context B did not load, so the observation was never closed by an event of the browser: %s: %s"
                        % (type(failure).__name__, text.splitlines()[0] if text else ""), pytrace=False)
        on_launch_proxy = [r for r in _doh_records(lab, launch_proxy) if r["at"] >= since_a]
        on_context_proxy = [r for r in _doh_records(lab, context_proxy) if r["at"] >= since_b]
        before_b = [r for r in on_context_proxy if r["at"] < t_nav]
        outcome_of_b = _outcome(before_b, [r for r in on_context_proxy if r["at"] >= t_nav])
        if not on_context_proxy:
            pytest.fail("LAB FAILURE, no finding about the context made without a page: the double saw no DoH tunnel of context B (outcome %s), so its silence on P1 proves nothing; P1 records: %s"
                        % (outcome_of_b, _records_text(_doh_records(lab, launch_proxy), t_nav)), pytrace=False)
        before_a = [r for r in _doh_records(lab, launch_proxy) if r["at"] < since_a]
        assert not on_launch_proxy, ("ours, a context made with no proxy of its own and no page (the question of the launch to the FakeDoh was %s; the FakeDoh got %d question(s) since before the launch; P1 recorded before the context: %s): %d DoH tunnel(s) on the launch %s proxy P1 since the context was made, before the load of the page of context B (no DoH tunnel is expected: "
                                    "the road of a context is born with its first page); P1 records: %s; P2 (the proxy of context B, outcome %s, not asserted here) records: %s"
                                    % ("seen" if launch_asked else "NOT seen within the guard", len(lab.doh.queries) - questions_before_launch, _records_text(before_a, t_nav), len(on_launch_proxy), kind, _records_text(on_launch_proxy, t_nav), outcome_of_b, _records_text(on_context_proxy, t_nav)))


def test_a_direct_context_opens_no_doh_connection(lab, trust_model, tmp_path, monkeypatch, request):
    """Ours launched with no proxy (as ``_proxy_lab._ours`` launches ``DIRECT``: no proxy, and the core derives ``network.trr.mode`` 0, the native resolver). Unlike ``_ours`` the DoH URI is given
    (``Lab.provider_prefs``: the URI, the bootstrap address and the RFC 1918 allowance, no ``network.trr.mode``, so the mode stays the core's): a warm-up that opened a DoH connection where a context has no proxy would reach the
    FakeDoh, which a launch with no URI could not show. A context with a page is made; the page navigates to the TLS site of the lab by its literal address (``https://127.0.0.1:<port>/``, no name to look up) until ``load``.
    The FakeDoh then holds no connection, accepted or failed, made since the context was. The FakeDoh records a connection when its handshake ends (``connections``, or ``tls_failures`` when it did not complete), not when it
    is accepted: a connection that never begins a handshake is not seen, and the browser begins it at once."""
    def accepted() -> List[Tuple[str, str]]:
        return list(lab.doh.connections) + list(lab.doh.tls_failures)

    with _firefox_log(monkeypatch, request, tmp_path):
        profile = cells.copy_trust_model(trust_model, tmp_path / "profile-direct")
        session = EndingPlaywright(42, headless=True, proxy=None, humanize=False, show_cursor=False, extra_prefs=lab.provider_prefs(), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=profile)
        with session as launched:
            root = launched.browser
            session._patch_new_context_defaults(root)
            known = len(accepted())
            requests_before = len(lab.requests)
            context = root.new_context(ignore_https_errors=True)
            page = context.new_page()
            url = "https://127.0.0.1:%d/direct" % lab.site_port
            try:
                page.goto(url, wait_until="load", timeout=45000)
            except Exception as failure:      # without the load the observation has no closing event: a failure of the lab, not a finding
                text = str(failure).strip()
                pytest.fail("LAB FAILURE, no finding about the direct context: the page did not load, so the observation was never closed by an event of the browser: %s: %s"
                            % (type(failure).__name__, text.splitlines()[0] if text else ""), pytrace=False)
            served = [r for r in lab.requests[requests_before:] if r["scheme"] == "https" and r["path"] == "/direct"]
            if not served:
                pytest.fail("LAB FAILURE, no finding about the direct context: the TLS site of the lab did not serve the page asked by its literal address (%s)" % url, pytrace=False)
            found = accepted()[known:]
            assert not found, "ours with no proxy: the FakeDoh accepted %d connection(s) since the context was made, before the load of a page asked by its literal address (none is expected: a direct context has no DoH connection); them (via, protocol or error): %s" \
                              % (len(found), found)


def _retail_behind_a_proxy(kind: str, lab: Lab, monkeypatch, request, tmp_path: Path, who: str, prefs: Dict[str, Any]) -> None:
    proxy = lab_of._start_proxy(lab, kind, kind)
    try:
        given = {**cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port}), **prefs}
        with _firefox_log(monkeypatch, request, tmp_path), lab_of._retail_driver(lab, prefs=given) as (driver, pause):
            warmed = _wait_for_a_doh_tunnel(lab, proxy, 0.0, pause)
            _navigate_and_judge(lab, proxy, 0.0, driver.goto, who, kind, ask_the_lookup=False, warmed=warmed)
    finally:
        proxy.stop()


@pytest.mark.parametrize("kind", KINDS)
def test_retail_behind_the_same_proxy_finds_its_doh_connection_open(kind, lab, tmp_path, monkeypatch, request):
    """Retail Firefox 159 behind a lab proxy of ``kind``, resolving by DoH (TRR mode 3) to the FakeDoh, started with the lab's retail preferences (the checks of the connectivity and of the captive portal off)."""
    _retail_behind_a_proxy(kind, lab, monkeypatch, request, tmp_path, "retail", {})


@pytest.mark.parametrize("kind", KINDS)
def test_retail_with_the_start_of_a_home_firefox_behind_the_same_proxy_finds_its_doh_connection_open(kind, lab, tmp_path, monkeypatch, request):
    """The same retail, with the connectivity check and the captive portal check on, as a home Firefox starts."""
    _retail_behind_a_proxy(kind, lab, monkeypatch, request, tmp_path, "retail with the start of a home Firefox", HOME_START_PREFS)
