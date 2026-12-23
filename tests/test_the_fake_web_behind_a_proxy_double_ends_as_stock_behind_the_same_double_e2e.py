"""E2E: the fake web (profiles P2 and P4 of ``tests/fakeweb``) loaded by our browser behind a double of a proxy ends as the control ends behind the SAME double: Playwright's own Firefox with the resolver settings of ours behind a proxy (the DoH provider of the test and ``network.trr.mode`` 3).

``scripts/run_fakeweb.py`` runs both browsers (Playwright's Firefox with its factory prefs, and ours) with no proxy. A user behind a proxy that takes names only (a residential provider: the CONNECT carries the name of the site and an address is refused) or behind a plain SOCKS5
proxy loads the same pages, and the browser that breaks there (does not start, never idles, loads another page) is a product that does not work where the control (Playwright's Firefox with the resolver settings of ours) does. So the verdict here is the outcome of the fake web, judged as
the fake web judges it, with both browsers behind a double of the lab and the control of the fake web (Playwright's Firefox, the one ``fakeweb.yml`` installs, with the resolver settings of ours) behind the same configuration of it.

WHAT THE CONTROL IS, WHAT THE COMPARISON PROVES AND WHAT IT NO LONGER PROVES. The control is no longer a Firefox with its factory prefs: it is Playwright's Firefox with the resolver settings of ours behind a proxy (the DoH provider of the test,
``network.trr.mode`` 3, ``network.trr.allow-rfc1918``, and the trust in the FakeDoh of the lab given to its default user context: ``_control``), behind the same double. So the comparison proves the same outcome of the fake web, and the same
requests but the ones declared, with the same resolver settings. It does NOT prove the outcome against a stock Firefox with its own default prefs behind the same double. This cell departs, with that text, from the rule of the cells behind
a proxy, which is: every cell behind a proxy has the Firefox with its factory settings (its default prefs, plus the prefs of the road only) behind the same proxy, and is judged on the outcome (the public text of that rule is the declaration
and the check of ``Cell.ref_outcome`` in ``tests/_dualstack_matrix.py``, lines 240-241 and 261, for the cells of the matrix). The departure is needed because ours resolves the names of the sites by DoH (the FakeDoh of the lab) behind a proxy, and the control, run without DoH, sends the same sites in other forms (the record of the double differs for the sites themselves); the cells of the matrix that are judged against a stock Firefox with its own
prefs behind the same proxy are the ones that keep the rule.

The lab is the one of ``tests/_proxy_lab.py`` (``Lab``), loopback only: the names of the two sites resolve at the proxy double (``Lab.resolve``) and at the FakeDoh of the lab, and nowhere else; the machine's network and
hosts file are not touched. The two names are top-level names of the lab (``Lab.new_top_level_url``: ``t<hex>.test``, a site of its own each by the public suffix list), so A and O stay two different SITES for Fission, as
``127.0.0.1`` and ``localhost`` are in ``fakeweb.yml``. The pages are served over plain HTTP on 127.0.0.1 by ``tests/fakeweb/sites.py`` (P2) and ``tests/fakeweb/journey_site.py`` (P4), which take the names to write into
the pages (``public_host``) and the address to bind (``bind``).

The doubles (``_proxy_lab._start_proxy``, a ``LabProxy`` of ``_dualstack_proxies``): ``socks5-names-only`` and ``http-names-only`` (``names_only``: the CONNECT to an address is refused, the one to a name is served, as the
cells of ``_dualstack_matrix`` of the same names) and ``socks5`` (accepts every destination). SOCKS5 carries no UDP (UDP ASSOCIATE is refused at once, as in the cells of the names-only road). ONE NEW INSTANCE PER LEG, the
same configuration: the control and ours never share the state of a double. No double has a delay, and nothing in this file waits for a time: the fake web decides each load by what the client hears and the site saw.

The legs, the control first and then ours (``scripts/run_fakeweb.py``, the same client drives both): the control (Playwright's Firefox with the resolver settings of ours) launched with ``proxy=`` on the double and the DoH provider of the test with ``network.trr.mode`` 3 (``p.firefox.launch_persistent_context(..., proxy=..., firefox_user_prefs=_control_prefs(), ignore_https_errors=True)``); ours served
(``launch_server(proxy=...)``, the launch of ``run_on_candidate``) behind the double with the DoH provider of the lab, the exit of its session discovered through the double, driven by the same stock client. Ours is not driven in process because the profiles reach the stock
client's own objects (``profile_p2.navigate``: ``page._sync``, ``page._impl_obj``).

Ours trusts the FakeDoh of the lab by ``launch_server(context_options={"ignoreHTTPSErrors": True})``, the way ``test_doh_through_the_proxy_e2e.py`` does, and NOT by the trust model of the other cells (``Lab.trust_model``,
``_dualstack_cells.prepare_trust_model``): that model is written by the retail Firefox, and the legs of the row ``wrapper.e2e.fakeweb`` do not have one (the ``e2e-fakeweb`` jobs of ``.github/workflows/e2e.yml`` install only
the Firefox of Playwright, and the leg of the row in the gate of the engine is not given the retail reference), so with the model the cell would be red with "MISSING REFERENCE". It is needed because behind a proxy the engine resolves
every name by DoH only, and the FakeDoh has a certificate of the CA of the lab: with no trust no name resolves (run 50520439567: "OURS DID NOT GO THROUGH THE DOUBLE", nothing served on the port of the site).

Both legs resolve the names of the sites the way every other cell of the DoH does behind a proxy: by the DoH provider of the test (``_doh_servers.DOH_PROVIDER_PREFS``, ``https://doh.gateway.test:443/dns-query``, bootstrap ``192.0.2.53``) and
``network.trr.allow-rfc1918`` (the answers of the FakeDoh are loopback addresses); the control has ``network.trr.mode`` 3 too (ours is given it by the engine). The control trusts the FakeDoh by ``ignore_https_errors`` of a persistent
context (the control, Playwright's Firefox, does not carry the user context into the TRR channel, so its DoH runs in the user context 0: ``_control``), and the CONNECT of a leg to the DoH goes to the double on the port 443 like any other CONNECT: each double ends it at the FakeDoh of the lab
(``LabProxy.serve_hosts``, ``_route_doh``), the way ``_doh_servers.DohGateway`` serves ``DOH_TARGETS``. The prefs are a formula of ``_doh_servers`` (``_doh_prefs``), never a value written here.

Both legs must have reached the site through the double (a record of the double that served the site's port): a control that did not is a broken control, and ours that did not has left by another road.

The exit of ours is DISCOVERED through the double, never declared: the core asks where it leaves from by the road the double allows (``invisible_core._geo``: the echoes by name and the echoes by literal, ``_dualstack_services.echo_hosts``),
and nothing of the launch is replaced. The echoes are the ones of the dual-stack lab (``_dualstack_services.EchoServer``) on loopback, in the way the cell of the lookup of a name serves them: HTTPS under an authority of the lab that the
core is given for the length of the session of ours (``REQUESTS_CA_BUNDLE``), the answer a public address of the lab's GeoIP database (``_lab_egress.LAB_EGRESS_IP``). One certificate holds as names the echo names of the core and as
addresses its echo literals, and both doubles of a cell end a CONNECT to port 443 of any of them at the echo (``LabProxy.serve_hosts``): a name is a name the double resolves, a literal is an address the double serves, and a double that takes names
only still refuses the literal before it dials.

The verdict has three parts:

* the fake web verdict, unchanged (``profile_p2.verdict``: ours idles where the control does, the control is what ``pages.json`` declares for Playwright's Firefox; ``profile_p4.judge``: every step the same as the control, ours in the state ``pages.json`` declares);
* every request ours sent the double that the control, behind the same configuration, did not send is declared in ``tests/gates/proxy_requests_beyond_stock.json`` (``_proxy_requests_beyond_stock.check_requests_declared``); the
  double numbers its records and the cell marks the birth of ours between the return of the launch and its first page (``LabProxy.number_records``, ``LabProxy.mark``); the tokens of the sites of the visit (``$VISITED_SITE_ADDRESSES``, ``$VISITED_SITE_PORTS``: ``beyond.visit_tokens``, read from the FakeDoh zone and from the origins the cell served) are given with those of the binary, and an entry that says ``only_in_cells`` counts in its own cell only;
* the question of the exit of ours went through its double and an echo answered it (``_dualstack_matrix.check_exit_asked``: a CONNECT to port 443 served and a record of the echo service).

A leg that cannot reach the site for the cause of the red of an earlier leg behind the same double stops at once with its name (``_UNREACHED``): the cell is red all the same, and the fail comes at the start of the leg, not at the deadline of
every step it would walk (run 50523740899).
"""
from __future__ import annotations

import importlib
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
from unittest import mock

import pytest

import _dualstack_cells as cells
import _dualstack_matrix as matrix
import _dualstack_proxies as dsp
import _proxy_lab as lab_of
import _proxy_requests_beyond_stock as beyond
import _doh_servers
from _lab_echoes import Echoes, _echoes
from _proxy_lab import Lab
from fakeweb import journey_site, profile_p2, profile_p4, sites

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import run_fakeweb as runner  # noqa: E402

pytestmark = pytest.mark.e2e

PAGES = json.loads((pathlib.Path(__file__).resolve().parent / "fakeweb" / "pages.json").read_text(encoding="utf-8"))
#: The pages P2 loads (``scripts/run_fakeweb.py``, ``HARD``): the ones the control idles on and a request of which the page itself aborts.
HARD = ["leaving_beacons_subframe", "leaving_beacons", "cancel_among_beacons"]
#: Loads of each page in P2 and walks of P4. P4 needs two walks at least: a step on which the control loses its networkidle event is told apart from one it does not by the other rounds of the same step (``profile_p4._lost_networkidle``).
REPETITIONS = 2
WALKS = 2
#: The doubles: ``(id, kind of the proxy, names only)``. The ids are the cells of ``_dualstack_matrix`` for the two that take names only.
DOUBLES = (("socks5-names-only", "socks5", True), ("http-names-only", "http", True), ("socks5", "socks5", False))
#: The legs that did not reach the site, ``(double, leg)`` -> the profile and the head of the message of that red (written by ``_checked``, read by ``_legs`` before it starts the double of a leg). Run 50523740899: the leg of ours
#: of P2 behind ``socks5-names-only`` failed in ``_checked``, then the leg of ours of P4 behind the same double walked every step to the guard of 120 s (``profile_p4.HANG_GUARD_MS``), the step of the job ended at 25 minutes and the
#: cells of the other doubles never ran. The cause of the red of a leg is the same for the next profile behind the same double, so that leg stops at once with its name, and the end follows the event of the red, never a time.
_UNREACHED: Dict[Tuple[str, str], str] = {}
RULE = ("rule: the fake web ends as the control ends behind the same proxy double (Playwright's Firefox with the resolver settings of ours: the DoH provider of the test and trr.mode 3, not a Firefox with its factory "
        "prefs; this proves the same outcome with the same resolver settings and does not prove the outcome against a stock Firefox with its default prefs behind the double), and every request ours sends the double "
        "beyond that control is declared in tests/gates/proxy_requests_beyond_stock.json with the decision that allows it")


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("fakeweb-behind-a-double"))
    yield made
    made.close()


def _stock_client():
    """The stock Playwright client (a pinned dev dependency), imported by name: the fork's guard forbids a static import."""
    try:
        return importlib.import_module("playwright.sync_api").sync_playwright
    except ImportError as exc:      # a broken environment, not a reason to skip: a skipped gate checks nothing
        pytest.fail("the stock Playwright client is missing (%s): install the wrapper with its dev extra (and `python -m playwright install firefox`, as .github/workflows/fakeweb.yml does). %s" % (exc, RULE), pytrace=False)


def _site_names(lab: Lab) -> Tuple[str, str]:
    """The names of A and O: two new top-level names of the lab, each a site of its own, which the proxy doubles resolve (``Lab.resolve``) and the FakeDoh answers."""
    return tuple(lab_of.host_of(lab.new_top_level_url()) for _ in range(2))      # type: ignore[return-value]


def _port_of(origin: str) -> int:
    return int(origin.rsplit(":", 1)[1])


def _declare_https_records(lab: Lab, origins: List[str]) -> None:
    """The FakeDoh answers the HTTPS-record question a browser asks for each origin (``_<port>._https.<name>``), as ``Lab.new_url`` does for its names: the question is about the port the fake web got."""
    for origin in origins:
        name, port = origin.split("://", 1)[1].rsplit(":", 1)[0], _port_of(origin)
        lab.doh.names["_%d._https.%s" % (port, name)] = "127.0.0.1"


def _served_the_site(records: List[Dict[str, Any]], port: int) -> List[Dict[str, Any]]:
    """The records of a double that served a request for the site's port: the tunnel (CONNECT) or the request of the HTTP proxy."""
    return [r for r in records if r.get("port") == port and r.get("outcome") == dsp.OK]


def _doh_prefs() -> Dict[str, Any]:
    """The DoH provider both legs are given: ``_doh_servers.DOH_PROVIDER_PREFS`` (the name of the provider, port 443, and its bootstrap) and ``network.trr.allow-rfc1918``, because the answers of the FakeDoh are loopback addresses."""
    return dict(_doh_servers.DOH_PROVIDER_PREFS, **{"network.trr.allow-rfc1918": True})


def _ours_prefs() -> Dict[str, Any]:
    """``_doh_prefs()`` and no confirmation of the DoH (``network.trr.confirmationNS`` ``skip``, ``StealthTRRWarm.cpp:381-384``), for ours only."""
    # The lab's DoH has a certificate that user context 0 cannot believe (ignoreHTTPSErrors reaches only the client's contexts), so at birth the road
    # would be marked doh-none and the names would go to the proxy. The real confirmation is measured in test_doh_through_the_proxy_e2e.py.
    return dict(_doh_prefs(), **{"network.trr.confirmationNS": "skip"})


def _route_doh(lab: Lab, proxy: lab_of.LabProxy) -> None:
    """The double ends a CONNECT to port 443 of the DoH host and of its bootstrap at the FakeDoh of the lab (``LabProxy.serve_hosts``), before the browser starts."""
    proxy.serve_hosts([_doh_servers.DOH_HOST, _doh_servers.DOH_BOOTSTRAP], ("127.0.0.1", lab.doh.port), _doh_servers.DOH_PORT)


def _control_prefs() -> Dict[str, Any]:
    """The prefs of the control: the DoH provider of the test (``_doh_prefs()``) and ``network.trr.mode`` 3, the mode ours is given behind a proxy by the engine (nothing but DoH resolves)."""
    return dict(_doh_prefs(), **{"network.trr.mode": 3})


def _control(sync_playwright: Any, proxy: lab_of.LabProxy, kind: str, drive: Any) -> Any:
    """Playwright's own Firefox, behind the double with ``proxy=`` and the prefs of ``_control_prefs()`` (the DoH provider of the test and ``network.trr.mode`` 3, as ours has them), driven by ``drive(browser)``.

    The control, Playwright's Firefox, does not carry the user context into the TRR channel (ours does, by ``StealthApplyTRRContextToChannel``, ``test_doh_through_the_proxy_e2e.py``), so in the control the DoH request of every resolution runs in
    the user context 0, the default one, and the trust in the certificate of the FakeDoh (a leaf of the CA of the lab) has to be given to that context. That is ``launch_persistent_context(..., ignore_https_errors=True)``: it is
    the one way the stock client gives it to the default context. The option touches only the TLS toward the FakeDoh, because the sites are served in plain HTTP on 127.0.0.1 (``sites.py``, ``journey_site.py``), so nothing the
    site serves or sees changes. The browser the driver is given is the one of the persistent context (``context.browser``); the profile is a new folder of the temporary directory, deleted when the leg ends."""
    pw = sync_playwright().start()
    profile = tempfile.mkdtemp(prefix="fakeweb-control-")
    try:
        context = pw.firefox.launch_persistent_context(profile, headless=True, proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}, firefox_user_prefs=_control_prefs(), ignore_https_errors=True)
        try:
            return drive(context.browser)
        finally:
            context.close()
    finally:
        pw.stop()
        shutil.rmtree(profile, ignore_errors=True)


def _ours(sync_playwright: Any, lab: Lab, proxy: lab_of.LabProxy, kind: str, binary: str, drive: Any, echoes: Echoes, prefs: Optional[Dict[str, Any]] = None) -> Any:
    """Ours, served behind the double (the proxy goes to the core, the DoH provider is the FakeDoh's), driven by the stock client as ``run_on_candidate`` drives it. No zone, no language and no exit are given: the core asks where it leaves
    from through the double, and the authority of the echoes is the one it is given for that question (``REQUESTS_CA_BUNDLE``, as the dual-stack lab gives it), for the length of the session. The birth of ours ends when the launch returns:
    the double is marked there, before the first page.

    The prefs are ``_ours_prefs()``: ``_doh_prefs()`` (the DoH provider of the test on ``doh.gateway.test:443``, ``network.trr.allow-rfc1918``), which the control is given too, and no confirmation of the DoH. Not ``Lab.provider_prefs`` (that one names the random port of the FakeDoh).
    The server is given ``context_options={"ignoreHTTPSErrors": True}`` and nothing else new: it applies them to every context the stock client creates, the engine implements them per user context, and the DoH request of a
    resolution carries the user context of that resolution (``test_doh_through_the_proxy_e2e.py``), so the resolutions of the pages accept the certificate of the FakeDoh, which is a leaf of the CA of the lab. The trust model of
    the other cells is not used: it is written by the retail Firefox, which the legs of the row ``wrapper.e2e.fakeweb`` do not have (it would end "MISSING REFERENCE"). The resolutions of the default context (the background
    activity of the browser) do not accept it, and their TLS failures at the FakeDoh are expected: no assertion counts them.

    ``ignoreHTTPSErrors`` changes nothing of what the site serves or sees: the fake web is served in plain HTTP on 127.0.0.1 (``sites.py`` and ``journey_site.py``), and the only TLS the option touches is the one toward the FakeDoh."""
    from invisible_playwright._juggler import server as juggler_server
    from invisible_playwright._juggler.remote import launch_server

    profiles: List[str] = []

    class _RememberedFiles(juggler_server.SessionFiles):
        """The product's own, which also says which folder the profile of this launch is in (for the print of its road)."""

        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            profiles.append(str(self.profile))

    with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(echoes.bundle)}), mock.patch.object(juggler_server, "SessionFiles", _RememberedFiles):
        server = launch_server(headless=True, binary_path=binary, proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}, extra_prefs=_ours_prefs() if prefs is None else prefs,
                               context_options={"ignoreHTTPSErrors": True})
        proxy.mark("birth")
        try:
            with sync_playwright() as p:
                browser = p.firefox.connect(server.ws_endpoint)
                try:
                    return drive(browser)
                finally:
                    browser.close()
        finally:
            _print_the_road(profiles, "skip" if prefs is None else "no skip", None if prefs is None else "doh-none")
            server.close()


def _keep(line: str) -> None:
    """In the captured output and in the evidence of the job (``invpw-evidence/fakeweb-roads.txt``), which is kept also when the run is green."""
    print(line)
    if os.environ.get("RUNNER_TEMP"):
        folder = pathlib.Path(os.environ["RUNNER_TEMP"]) / "invpw-evidence"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "fakeweb-roads.txt").open("a", encoding="utf-8") as record:
            record.write("%s | %s\n" % (os.environ.get("PYTEST_CURRENT_TEST", ""), line))


def _print_the_road(profiles: List[str], launch: str, wait_for: Optional[str]) -> None:
    """The road of the launch as the browser holds it: the lines of ``prefs.js`` of ``network.trr.stealth.roads``. Firefox saves the file a while after a change: the read waits for ``wait_for`` (else for any line), 30 s at most."""
    for profile in profiles:
        lines: List[str] = []
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                saved = pathlib.Path(profile, "prefs.js").read_text(encoding="utf-8", errors="replace")
            except OSError:
                saved = ""
            lines = [line for line in saved.splitlines() if "network.trr.stealth.roads" in line]
            if any((wait_for or "") in line for line in lines):
                break
            time.sleep(0.5)
        _keep("ROAD (%s): %s" % (launch, lines or "no line of network.trr.stealth.roads saved"))


def _p2_problems(candidate, stock, may_lose) -> List[str]:
    fails, broken, unsettled = profile_p2.verdict(candidate, stock, PAGES["stock_firefox"], may_lose, profile_p4.read_stock_idle_quiet_s())
    for key, why in unsettled:
        print("STOCK UNSETTLED  %s round %d: %s" % (key[1], key[0], why))
    return (["ours, round %d %s%s: %s" % (key[0], key[1], " (canary after %s)" % key[3] if key[2] else "", err) for key, err in fails]
            + ["BROKEN CONTROL, the control (Playwright's Firefox with the resolver settings of ours) did not idle on %s round %d: %s" % (key[1], key[0], err) for key, err in broken])


def _p4_problems(candidate, stock, logs, site_records) -> List[str]:
    """The verdict of ``scripts/run_fakeweb.py --profile p4`` (``finish_p4``): the comparison, then the same comparison again with the evidence of the steps that differ, which is what excuses a lost networkidle event of the control."""
    not_idle = PAGES["journey_p4"]["not_idle_steps"]
    first = profile_p4.judge(candidate, stock, not_idle)
    keys = {(r, n) for r, n, *_ in first["fails"] + first["broken_control"] + first["ours_off_declared"]}
    evidence = {side: runner.step_evidence(keys, logs[side][1], logs[side][0], site_records) for side in logs} if keys else None
    result = profile_p4.judge(candidate, stock, not_idle, evidence, profile_p4.read_stock_idle_quiet_s())
    for row in result["stock_lost_idle"]:
        print(profile_p4.lost_line(row))
    return (["ours, round %d step %d %s: control=%r ours=%r" % (r, n, field, want, got) for r, n, field, want, got in result["fails"]]
            + ["ours, round %d step %d idle: declared=%r ours=%r" % (r, n, declared, got) for r, n, declared, got in result["ours_off_declared"]]
            + ["BROKEN CONTROL, the control (Playwright's Firefox with the resolver settings of ours), round %d step %d (%s): %s" % (r, n, field, err) for r, n, field, err in result["broken_control"]])


def _run_p2(lab: Lab, names: Tuple[str, str], kind: str, names_only: bool, binary: str, double: str) -> Tuple[Dict[str, Any], List[str]]:
    may_lose = profile_p2.declared_may_lose()
    origin_a, origin_o, stop = sites.start((0, 0), "127.0.0.1", names)
    try:
        _declare_https_records(lab, [origin_a, origin_o])

        def drive(browser):
            return profile_p2.drive(browser, origin_a, HARD, REPETITIONS, may_lose=may_lose, state=stop.state)

        legs = _legs(lab, kind, names_only, binary, lambda side: drive, double, origin_a, "P2")
        legs["origins"] = [origin_a, origin_o]      # the sites of the visit: the tokens $VISITED_SITE_ADDRESSES and $VISITED_SITE_PORTS are read from them
    finally:
        stop()
    return legs, _p2_problems(legs["ours"][0], legs["control"][0], may_lose)


def _run_p4(lab: Lab, names: Tuple[str, str], kind: str, names_only: bool, binary: str, double: str) -> Tuple[Dict[str, Any], List[str]]:
    origin_a, origin_o, stop = journey_site.start((0, 0), "127.0.0.1", names[0], names[1])
    logs = {"stock": ([], []), "candidate": ([], [])}       # (client_log, step_log) of each browser, for the evidence of a red
    try:
        _declare_https_records(lab, [origin_a, origin_o])

        def drive_of(side):
            return lambda browser: profile_p4.drive(browser, origin_a, origin_o, WALKS, client_log=logs[side][0], step_log=logs[side][1])

        legs = _legs(lab, kind, names_only, binary, lambda side: drive_of("stock" if side == "control" else "candidate"), double, origin_a, "P4")
        legs["origins"] = [origin_a, origin_o]
        site_records = list(stop.state.records)
    finally:
        stop()
    return legs, _p4_problems(legs["ours"][0], legs["control"][0], logs, site_records)


def _legs(lab: Lab, kind: str, names_only: bool, binary: str, drive_of: Any, double: str, origin_a: str, profile: Optional[str] = None) -> Dict[str, Any]:
    """The control (Playwright's Firefox with the resolver settings of ours) first, then ours, each behind a NEW instance of the double (the same configuration, the echoes routed in both): ``{"control": (cells, the double's records), "ours": (...), "echo_log": what the echoes answered ours}``.
    ``drive_of(leg)`` is the ``drive(browser)`` of the leg (``control`` or ``ours``). A leg that did not reach the site through its double is a failure of the lab or of the leg, said where it is.
    A leg whose same leg behind the same double did not reach the site in an earlier profile (``_UNREACHED``) stops before its double starts, with its name."""
    sync_playwright = _stock_client()
    port = _port_of(origin_a)
    out: Dict[str, Any] = {}
    with _echoes(lab) as echoes:
        for leg in ("control", "ours"):
            _stop_if_unreached(leg, double, profile)
            proxy = lab_of._start_proxy(lab, kind, "fakeweb-%s-%s" % (double, leg), dsp.UDP_NONE, names_only=names_only)
            proxy.number_records()
            echoes.served_by(proxy)
            _route_doh(lab, proxy)
            asked = len(echoes.records)
            marked = len(lab.doh.tls_failures)
            try:
                run = drive_of(leg)
                if leg == "control":
                    outcome = _control(sync_playwright, proxy, kind, run)
                else:
                    outcome = _ours(sync_playwright, lab, proxy, kind, binary, run, echoes)
            finally:
                proxy.stop()
            _keep("CONNECTS of %s behind %s: %s" % (leg, double, [_full(r) for r in proxy.records if r.get("command") == "CONNECT"]))
            _keep("ECHOES of %s behind %s: %s" % (leg, double, echoes.records[asked:]))
            out[leg] = _checked(leg, double, port, outcome, list(proxy.records), tls_failures=lab.doh.tls_failures[marked:], profile=profile)
            if leg == "ours":
                out["echo_log"] = list(echoes.records[asked:])
        out["echo_failures"] = list(echoes.failures)
    return out


def _stop_if_unreached(leg: str, double: str, profile: Optional[str]) -> None:
    """The same leg behind the same double did not reach the site in an earlier profile of this module (``_UNREACHED``): this leg stops at once with its name, and not at the deadline of every step it would walk."""
    earlier = _UNREACHED.get((double, leg))
    if earlier is None:
        return
    name = "THE LEG OF %s OF %s BEHIND %s" % (("THE CONTROL" if leg == "control" else leg.upper()), profile or "THIS PROFILE", double)
    pytest.fail("%s CANNOT REACH THE SITE: the same leg behind the same double did not reach it in an earlier profile (%s). Where: the leg %s of %s behind %s. What: the cause of that red is the double and the leg, "
                "not the profile, so the leg stops at once instead of walking every step to the deadline of the step. How to fix: fix the red of the earlier profile first (its message is above); this leg runs again then. %s"
                % (name, earlier, leg, profile or "this profile", double, RULE), pytrace=False)


def _checked(leg: str, double: str, port: int, outcome: Any, records: List[Dict[str, Any]],
             tls_failures: Any = None, profile: Optional[str] = None) -> Tuple[Any, List[Dict[str, Any]]]:
    """``(outcome, records)`` of a leg that reached the site through its double; a leg that did not is a failure of the lab or of the leg, said where it is, with what the double saw: the number of records, every record of the
    site's port, every record whose (target, port) is a DoH target (``_doh_servers.DOH_TARGETS``), the TLS handshakes the FakeDoh could not complete during the leg, and what the drive returned (cut). With the ``profile`` the red is written in
    ``_UNREACHED`` for the same leg behind the same double of the next profile."""
    if not _served_the_site(records, port):
        who = ("BROKEN CONTROL: the control (Playwright's Firefox with the resolver settings of ours) did not reach the fake web through the double (the double recorded: %s). Where: the control leg of %s, port %d. What: no request of the site was served by the "
               "double, so the control cannot say what Playwright's Firefox does behind it (it may resolve the name itself instead of sending it to a double that takes names only). How to fix: read what the double refused and make the "
               "control send the name through the double with the proxy option and the prefs of the control (``_control_prefs``: the DoH provider of the test and ``network.trr.mode`` 3), and no other pref. " % (_seen(records), double, port)
               if leg == "control" else
               "OURS DID NOT GO THROUGH THE DOUBLE: the double recorded %s and served nothing for the site's port %d. Where: the leg of ours of %s. What: our browser did not load the fake web through the proxy it was given "
               "(or the double refused it). How to fix: read the record of the double and the refusal of the launch. " % (_seen(records), port, double))
        if profile is not None:
            _UNREACHED[(double, leg)] = "%s: %s" % (profile, who.split(" Where:")[0][:300])
        site = [_full(r) for r in records if r.get("port") == port]
        doh = [_full(r) for r in records if (r.get("target"), r.get("port")) in _doh_servers.DOH_TARGETS]
        saw = ("%d record(s) in all. Records of the site's port %d: %s. Records of the DoH (targets %s): %s. TLS handshakes the FakeDoh could not complete during the leg: %s. What the drive returned: %s. "
               % (len(records), port, site, sorted(_doh_servers.DOH_TARGETS), doh, list(tls_failures or []), repr(outcome)[:1500]))
        pytest.fail(who + saw + RULE, pytrace=False)
    return outcome, records


def _full(record: Dict[str, Any]) -> Tuple[Any, ...]:
    return (record.get("command"), record.get("target_kind"), record.get("target"), record.get("port"), record.get("outcome"))


def _seen(records: List[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    return [(r.get("command"), r.get("target_kind"), r.get("port"), r.get("outcome")) for r in records][:12]


@pytest.mark.parametrize("profile", ("p2", "p4"))
@pytest.mark.parametrize("double,kind,names_only", DOUBLES, ids=[d[0] for d in DOUBLES])
def test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double(lab, firefox_binary, profile, double, kind, names_only):
    names = _site_names(lab)
    run = _run_p2 if profile == "p2" else _run_p4
    legs, problems = run(lab, names, kind, names_only, firefox_binary, double)
    assert not problems, ("the fake web %s behind the double %s does not end as the control (Playwright's Firefox with the resolver settings of ours) behind the same double (%d problem(s)). Where: %s. What: %s. How to fix: the first lines name the step or the page; "
                          "read what the double recorded for each leg (the proxy's own record) and correct the part of ours that differs, never the control. %s"
                          % (profile.upper(), double, len(problems), "tests/fakeweb/profile_%s.py judges, tests/_proxy_lab.py starts the double" % profile, "; ".join(problems[:8]), RULE))
    difference = beyond.check_requests_declared(legs["ours"][1], legs["control"][1], run="ours behind %s" % double, retail_run="the control (Playwright's Firefox with the resolver settings of ours) behind the same %s" % double,
                                                cell_id="fakeweb-%s-%s" % (profile, double),
                                                tokens=dict(beyond.lab_tokens(firefox_binary), **beyond.visit_tokens(legs["origins"], lab.doh.address_of)))
    assert difference is None, ("the double %s recorded requests of ours that the control (Playwright's Firefox with the resolver settings of ours), behind the same double, did not send, in the fake web %s. Where: the record of the double of the leg of ours "
                                "(tests/_proxy_requests_beyond_stock.py check_requests_declared). What: %s. How to fix: if the request is wanted, declare it with the decision that allows it; if not, "
                                "remove it from the product. %s" % (double, profile.upper(), difference.signature, RULE))
    unasked = matrix.check_exit_asked(legs["ours"][1], legs["echo_log"])
    assert unasked is None, ("ours behind the double %s did not discover its exit through the double, in the fake web %s. Where: the record of the double of the leg of ours and the record of the echoes of the lab "
                             "(tests/_dualstack_matrix.py check_exit_asked); the echoes could not serve: %s. What: %s. How to fix: read what the double did with the CONNECTs to port 443 of the echo names and echo literals "
                             "(a literal is refused by a double that takes names only, so the road by name must open) and correct the part of ours that asks. %s"
                             % (double, profile.upper(), legs["echo_failures"], unasked.signature, RULE))


def test_the_road_of_a_launch_whose_doh_is_not_believed_is_printed(lab, firefox_binary):
    """Diagnostic: the same launch of ours behind the socks5 double without ``confirmationNS`` ``skip``, to read the road the browser gives it (expected: ``doh-none``). It asserts nothing."""
    with _echoes(lab) as echoes:
        proxy = lab_of._start_proxy(lab, "socks5", "fakeweb-road-noskip", dsp.UDP_NONE, names_only=False)
        proxy.number_records()
        echoes.served_by(proxy)
        _route_doh(lab, proxy)
        try:
            _ours(_stock_client(), lab, proxy, "socks5", firefox_binary, lambda browser: browser.new_page().goto("about:blank"), echoes, prefs=_doh_prefs())
        finally:
            proxy.stop()
