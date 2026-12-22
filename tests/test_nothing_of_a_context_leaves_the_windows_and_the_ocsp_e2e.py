"""The native sink, the window of a torn-down document, two contexts with their own proxies, the OCSP request of a trusted page and the beacon of a closing context. Split from
``test_nothing_of_a_context_leaves_but_through_its_proxy_e2e.py`` (its module docstring says what is measured and why) so that no single file holds one e2e part past its time.
"""
from __future__ import annotations

import os
import pytest
from test_doh_through_the_proxy_e2e import ZONE, _hermetic_session, _page_in, _why, declare_context_proxy  # noqa: F401  (_hermetic_session is an autouse fixture)
import _doh_servers as ds
from _doh_servers import QTYPE_A, FakeDoh
from _egress_sink import EgressSink, native_lookup_names
from _http_proxy import HttpProxy
from _lab_pki import LabCa, TlsPage
import test_nothing_of_a_context_leaves_but_through_its_proxy_e2e as _source
from _witness import Witness

from test_nothing_of_a_context_leaves_but_through_its_proxy_e2e import (  # noqa: F401  (helpers and fixtures of the file this one was split from)
    CONTROL_CASES, EVIDENCE_SECONDS, OCSP_CASES, OCSP_SETTLE_SECONDS, WINDOW_CASES, _TURN_KEPT_JS, _check_window_case, _connect_target, _control_page, _launch, _launch_trusting, _native_or_nothing, _run_window_case, _trusting_profile)

# the fixtures of that file, taken as attributes: a test parameter of the same name is then not a redefinition of an import
doh, engine_log, lab, ocsp_responder = _source.doh, _source.engine_log, _source.lab, _source.ocsp_responder

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]


def test_the_native_sink_hears_a_native_lookup(firefox_binary, lab, trap, watcher, engine_log):
    """The control of the native sink: a context with NO proxy looks a name up with the machine's resolver (nothing answers, the page fails), and
    ``native_lookup_names`` says so. Without this an empty answer proves nothing, on Linux (the log, and the trap as root) and on Windows."""
    name = "native-control-%s.test" % lab.nonce
    with _launch(firefox_binary) as browser:
        page = browser.new_context().new_page()
        try:
            page.goto("http://%s:%d/" % (name, lab.witness.port), timeout=30000)
        except Exception:  # noqa: BLE001 - the name has no address: the lookup is what the test is about
            pass
        heard = ds.wait_until(lambda: _native_or_nothing(engine_log, lab.nonce, trap), EVIDENCE_SECONDS)
    watcher.stop()
    assert heard and name in native_lookup_names(engine_log, lab.nonce, trap), (
        "a context with no proxy looked %s up natively and the sink did not hear it: %s; log files: %s"
        % (name, _native_or_nothing(engine_log, lab.nonce, trap), sorted(os.listdir(str(engine_log)))))


@pytest.mark.parametrize("case", WINDOW_CASES, ids=[c.id for c in WINDOW_CASES])
def test_a_peerconnection_of_a_torn_down_window_leaves_only_through_the_proxy(
        case, firefox_binary, lab, doh, pages, gateway, trap, watcher, engine_log, record_property):
    """B3. RED on firefox-63 (the PeerConnection of a torn-down window has no proxy config: direct sockets, names looked up in the default
    context), GREEN on firefox-64. A window that refuses the PeerConnection, or one that never gathers, passes the egress assertions and says so."""
    proxy, outcome, reached = _run_window_case(case, firefox_binary, lab, doh, pages, gateway, watcher)
    _check_window_case(case, outcome, proxy, reached, lab, doh, trap, watcher, engine_log, record_property)


@pytest.mark.parametrize("case", CONTROL_CASES, ids=[c.id for c in CONTROL_CASES])
def test_the_same_peerconnection_of_an_attached_iframe_leaves_only_through_the_proxy(
        case, firefox_binary, lab, doh, pages, gateway, trap, watcher, engine_log, record_property):
    """The control of the test above: the same PeerConnection built from an iframe that is still in its page gathers and goes through the proxy of
    the context (green on firefox-63 and on firefox-64): the lab sees the PeerConnection of a sub-window."""
    proxy, outcome, reached = _run_window_case(case, firefox_binary, lab, doh, pages, gateway, watcher)
    _check_window_case(case, outcome, proxy, reached, lab, doh, trap, watcher, engine_log, record_property)


# ------------------------------------------------------------------------------------- two contexts alive at once, a TURN name each
@pytest.mark.parametrize("scheme", ["socks5", "http"])
def test_two_contexts_each_resolve_their_turn_name_through_their_own_proxy(
        scheme, firefox_binary, lab, doh, pages, gateway, trap, watcher, engine_log):
    """Context A (proxy A, DoH A, TURN ``turn-ctx-a-<nonce>.test`` at witness A's port) and context B (proxy B, DoH B, TURN ``turn-ctx-b-...`` at
    witness B's port), alive together in one browser, each with a PeerConnection kept open. Each name is asked only of the DoH of its own context
    through its own proxy (SOCKS5), each TURN CONNECT goes through the proxy of its context and never through the other, no name reaches the
    machine's resolver, nothing reaches either witness direct. RED on firefox-63 behind SOCKS5, green on firefox-64 (see ``EXPECTED_TWO``)."""
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    address = lab.witness.address
    witness_b = Witness(address)               # the same address, another port: the port of a CONNECT says which context it came from
    try:
        name_a, name_b = ("turn-ctx-%s-%s.test" % (tag, lab.nonce) for tag in ("a", "b"))
        port_a, port_b = lab.witness.port, witness_b.port
        doh.names[name_a] = address            # DoH A knows its own name only ...
        doh_b = FakeDoh({**ZONE, name_b: address})   # ... and DoH B its own (and its own certificate)
        try:
            if scheme == "http":
                proxy_a, proxy_b = HttpProxy("http-a", doh), HttpProxy("http-b", doh_b)
            else:
                from _doh_servers import DohGateway
                proxy_a, proxy_b = gateway("gw-a"), DohGateway("gw-b", doh_b)
            try:
                def handed(proxy, server, name, port):
                    """The proxy got the CONNECT of ``name`` at ``port``, in the form of its road: SOCKS5 and HTTP alike, at the address ``server`` (the DoH of the
                    context of this proxy) answered for the name where the road accepts addresses, at the name where it is not measured."""
                    target = _connect_target(server, proxy, name)
                    if scheme == "http":
                        return target is not None and any(x.host == target and x.port == port for x in proxy.seen)
                    return target is not None and (target, port) in proxy.connects

                def handed_other(proxy, name, port):
                    """The proxy of the OTHER context got a CONNECT at the port of this TURN, naming the name or the address that was answered for it."""
                    if scheme == "http":
                        return any(x.host in (name, address) and x.port == port for x in proxy.seen)
                    return (address, port) in proxy.connects or (name, port) in proxy.connects

                with _launch(firefox_binary) as browser:
                    context_a, page_a = _page_in(browser, proxy=proxy_a.proxy)
                    context_b, page_b = _page_in(browser, proxy=proxy_b.proxy)
                    page_a.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
                    page_b.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
                    page_a.evaluate(_TURN_KEPT_JS, [name_a, port_a])
                    page_b.evaluate(_TURN_KEPT_JS, [name_b, port_b])       # both contexts, and both PeerConnections, alive now
                    reached_a = ds.wait_until(lambda: handed(proxy_a, doh, name_a, port_a), EVIDENCE_SECONDS)
                    reached_b = ds.wait_until(lambda: handed(proxy_b, doh_b, name_b, port_b), EVIDENCE_SECONDS)
                    context_a.close()
                    context_b.close()
                watcher.stop()

                sink = EgressSink(lab.witness, watcher, engine_log, lab.nonce, trap)      # the witness of A; the watcher and the log see both names
                why = (_why(doh, proxy_a) + "\n  --- context B ---" + _why(doh_b, proxy_b)
                       + "\n  scheme %s: A is %s:%d, B is %s:%d, witnesses at %s" % (scheme, name_a, port_a, name_b, port_b, address))
                assert sink.blind_problems() == [], "the sink cannot be trusted: %s" % sink.blind_problems() + why
                assert sink.leak_problems() == [], "; ".join(sink.leak_problems()) + why
                assert witness_b.heard() == {"tcp": [], "udp": []}, "the witness of context B was reached direct: %s" % witness_b.heard() + why

                # each TURN went through the proxy of its context, and only that one
                assert reached_a, "the proxy of context A was never handed the TURN %s:%d" % (name_a, port_a) + why
                assert reached_b, "the proxy of context B was never handed the TURN %s:%d" % (name_b, port_b) + why
                assert not handed_other(proxy_b, name_a, port_a), "the TURN of context A went through the proxy of context B" + why
                assert not handed_other(proxy_a, name_b, port_b), "the TURN of context B went through the proxy of context A" + why
                if scheme == "socks5":
                    for proxy, server in ((proxy_a, doh), (proxy_b, doh_b)):
                        problems = ds.road_form_problems(proxy, server)
                        assert problems == [], "%s was sent a CONNECT that does not fit the form of its road: %s" % (proxy.name, problems) + why
                    # each name was asked of the DoH of its own context, by the gateway of that context, and of no other
                    assert doh.vias_of(name_a, QTYPE_A) == {proxy_a.name}, "%s: %s" % (name_a, sorted(doh.vias_of(name_a, QTYPE_A))) + why
                    assert doh_b.vias_of(name_b, QTYPE_A) == {proxy_b.name}, "%s: %s" % (name_b, sorted(doh_b.vias_of(name_b, QTYPE_A))) + why
                    assert not doh.queries_for(name_b), "the name of context B was asked of the DoH of context A" + why
                    assert not doh_b.queries_for(name_a), "the name of context A was asked of the DoH of context B" + why
                for server in (doh, doh_b):
                    assert "direct" not in {q.via for q in server.queries}, "something reached a DoH without the proxy" + why
            finally:
                proxy_b.close()                # the proxy of A is closed by the `gateway` fixture (SOCKS5) or here (HTTP)
                if scheme == "http":
                    proxy_a.close()
        finally:
            doh_b.close()
    finally:
        witness_b.close()


@pytest.mark.parametrize("by", OCSP_CASES, ids=list(OCSP_CASES))
def test_the_ocsp_request_of_a_trusted_page_leaves_only_through_the_proxy(
        by, firefox_binary, lab, doh, gateway, trap, watcher, engine_log, ocsp_responder, tmp_path):
    """The page is served over TLS with a leaf the engine trusts and whose AIA names the OCSP responder ``by`` a name or an IP; a context behind the
    gateway loads it. RED on firefox-63 (``EXPECTED_OCSP``), green on firefox-64."""
    address = lab.witness.address
    tls_name, ocsp_name = lab.tls_name(by), lab.ocsp_name
    ocsp_url = "http://%s:%d/" % (ocsp_name if by == "name" else address, ocsp_responder.port)
    ca = LabCa(tmp_path)
    leaf, key = ca.leaf(by, [tls_name], ["127.0.0.1"], ocsp_url)
    server = TlsPage(leaf, key, "egress-ocsp-ok")
    try:
        # The other cases accept the DoH's self-signed certificate with ``ignore_https_errors`` on the context; here that would switch off the very
        # check under test (no chain, no OCSP), so the DoH of the context serves a certificate of the lab CA, which the profile trusts: without it
        # the DoH handshake is refused (SSLV3_ALERT_BAD_CERTIFICATE, run 43584815874) and the page name never resolves (NS_ERROR_UNKNOWN_HOST).
        doh.use_certificate(*ca.leaf("doh", [ds.DOH_HOST], ["127.0.0.1"], None))
        doh.names[tls_name] = "127.0.0.1"
        doh.names[ocsp_name] = address
        proxy = gateway("gw-context")
        profile = _trusting_profile(firefox_binary, tmp_path, ca)
        url = "https://%s:%d/" % (tls_name, server.port)
        detail = "not loaded"
        with _launch_trusting(firefox_binary, profile) as session:
            browser = session.browser
            assert browser is not None, "the persistent session has no Browser to make a context with a proxy of its own (context.browser is None)"
            declare_context_proxy(proxy.proxy)        # the lab answers the echoes of the proxy of this context too, as `_page_in` says for the others
            context = browser.new_context(proxy=proxy.proxy)
            page = context.new_page()
            try:
                response = page.goto(url, wait_until="load", timeout=30000)
                detail = "status=%s text=%r" % (response.status if response else None, page.evaluate("() => document.body.innerText")[:40])
            except Exception as exc:  # noqa: BLE001 - the message of the failed assertion below carries it
                detail = "goto error: %s" % str(exc).splitlines()[0][:200]
            ocsp_host = ocsp_name if by == "name" else address
            reached = ds.wait_until(lambda: ds.page_target(proxy, doh, ocsp_host, ocsp_responder.port) in proxy.connects, EVIDENCE_SECONDS)
            context.close()
        watcher.stop()

        sink = EgressSink(lab.witness, watcher, engine_log, lab.nonce, trap)
        why = (_why(doh, proxy) + "\n  case ocsp-%s: page %s (%s), OCSP URL %s, responder at %s, handshakes %s"
               % (by, url, detail, ocsp_url, address, server.handshakes[:4]))
        assert "egress-ocsp-ok" in detail, "the page did not load trusted (the lab CA is not trusted by the engine, or the page is unreachable)" + why
        assert sink.blind_problems() == [], "the sink cannot be trusted: %s" % sink.blind_problems() + why
        assert ocsp_responder.requests == [], "the OCSP responder was reached direct, outside the gateway: %s" % ocsp_responder.requests + why
        assert sink.leak_problems() == [], "; ".join(sink.leak_problems()) + why
        # The work was done, by the road of the context: the revocation check WAS asked, and the gateway was handed the responder.
        assert reached, ("the gateway was never handed the OCSP responder %s:%d (no revocation check was asked, or it took another road)"
                         % (address, ocsp_responder.port)) + why
        problems = ds.road_form_problems(proxy, doh)
        assert problems == [], "the gateway was sent a CONNECT that does not fit the form of its road: %s" % problems + why
        if by == "name":
            assert doh.vias_of(ocsp_name, QTYPE_A) == {proxy.name}, (
                "%s was not asked of the DoH by the gateway of the context only: %s" % (ocsp_name, sorted(doh.vias_of(ocsp_name, QTYPE_A)))) + why
        assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy" + why
    finally:
        server.close()


def test_the_same_trusted_page_with_no_proxy_is_asked_of_the_ocsp_responder(firefox_binary, lab, ocsp_responder, watcher, engine_log, tmp_path):
    """The control of the cases above: the default context has NO proxy, and the same kind of page (a leaf of the trusted CA naming the responder by
    its address) makes the browser POST an OCSP request to it. Without this a silent responder proves nothing: OCSP could be off."""
    ca = LabCa(tmp_path)
    server = _control_page(ca, ocsp_responder, "control")
    try:
        profile = _trusting_profile(firefox_binary, tmp_path, ca)
        url = "https://127.0.0.1:%d/" % server.port
        with _launch_trusting(firefox_binary, profile) as session:
            page = session.pages[0] if session.pages else session.new_page()
            response = page.goto(url, wait_until="load", timeout=30000)
            text = page.evaluate("() => document.body.innerText")
            asked = ds.wait_until(lambda: ocsp_responder.asked, EVIDENCE_SECONDS)
        watcher.stop()
        assert response is not None and response.status == 200 and "egress-ocsp-ok" in text, (
            "the page did not load trusted: status=%s text=%r handshakes=%s" % (response.status if response else None, text[:40], server.handshakes[:4]))
        assert asked, "no proxy, a trusted page, and the responder at %s was never asked: %s" % (ocsp_responder.url_by_address(), ocsp_responder.requests)
        assert ocsp_responder.asked[0].content_type == "application/ocsp-request", ocsp_responder.requests
    finally:
        server.close()


def test_a_page_of_an_issuer_the_engine_does_not_trust_makes_no_ocsp_request(firefox_binary, lab, ocsp_responder, watcher, engine_log, tmp_path):
    """The negative control: the profile trusts one CA and the page is signed by another, so the chain fails before the revocation check and the
    responder is never asked, with NO proxy and the responder in plain reach. The OCSP cases hold only because the lab CA is trusted."""
    trusted, stranger = LabCa(tmp_path, "lab trusted CA"), LabCa(tmp_path, "lab stranger CA")
    server = _control_page(stranger, ocsp_responder, "stranger")
    try:
        profile = _trusting_profile(firefox_binary, tmp_path, trusted)
        url = "https://127.0.0.1:%d/" % server.port
        refused = None
        with _launch_trusting(firefox_binary, profile) as session:
            page = session.pages[0] if session.pages else session.new_page()
            try:
                page.goto(url, wait_until="load", timeout=30000)
            except Exception as exc:  # noqa: BLE001 - the certificate error is the expected outcome
                refused = str(exc).splitlines()[0][:200]
            ds.wait_until(lambda: False, OCSP_SETTLE_SECONDS)
        watcher.stop()
        assert refused, "a page signed by an issuer the engine does not trust loaded: the lab cannot tell trusted from untrusted"
        assert server.handshakes, "the browser never reached the page's server: the negative control proved nothing (refused: %s)" % refused
        assert ocsp_responder.requests == [], "an untrusted issuer made an OCSP request: %s" % ocsp_responder.requests
    finally:
        server.close()


# ------------------------------------------------------------------------------------- a lookup a context leaves after it closed
def test_a_beacon_sent_as_a_context_closes_resolves_through_its_proxy(firefox_binary, engine_at_least, lab, doh, gateway, trap, watcher,
                                                                       engine_log):
    """A page of a context behind the gateway sends on ``pagehide`` a beacon and a ``fetch(..., {keepalive: true})``, each to a name it never
    looked up; the context is closed. Both leave after ``context.close()`` returns, so their names are looked up once the context is gone:
    each must still be asked of the DoH through the context's proxy, never of the machine's resolver. On firefox-64 every one of these
    lookups went native (the engine dropped an ended context from the list its resolver reads; hunt 43733181674: 10 of 10 on Linux and on
    Windows, ``Calling getaddrinfo``); it is how the OCSP request of a closing context leaked once (run 43717860248). Fixed in firefox-65.

    The test waits for the keepalive POST alone. It is carried out by the parent process (``FetchService``; ``FetchParent`` does not abort a
    keepalive fetch of a window when the actor of its page goes, ``dom/fetch/FetchParent.cpp``), while Firefox opens the channel of a beacon
    through the process of the page and can drop it when that process is gone: retail 159.0 on Windows lost the beacon of a closing tab 4
    times of 6090, this engine 21 of 3254, and the keepalive none (run 50978364452). So the name of the beacon may never be asked, and when
    it is asked it is by the gateway of the context."""
    engine_at_least("firefox-65")
    import threading as _threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    first, late, kept = "beacon-%s.lab.test" % lab.nonce, "late-%s.lab.test" % lab.nonce, "kept-%s.lab.test" % lab.nonce
    arrived = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self):
            arrived.append(self.path)
            self.rfile.read(int(self.headers.get("Content-Length") or 0))      # a server that closes with the body unread resets the connection, and its answer can be lost
            if self.path.startswith("/page"):
                body = ("<!doctype html><title>beacon</title><script>addEventListener('pagehide', () => {"
                        "navigator.sendBeacon('http://%s:%d/late', 'x'); "
                        "fetch('http://%s:%d/kept', {method: 'POST', body: 'x', keepalive: true, mode: 'no-cors'});});</script>"
                        % (late, port, kept, port)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(204)
                self.end_headers()

        do_GET = do_POST = _answer

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    _threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        doh.names[first] = "127.0.0.1"
        doh.names[late] = "127.0.0.1"
        doh.names[kept] = "127.0.0.1"
        proxy = gateway("gw-context")
        with _launch(firefox_binary) as browser:
            declare_context_proxy(proxy.proxy)        # the lab answers the echoes of the proxy of this context too, as `_page_in` says for the others
            context = browser.new_context(proxy=proxy.proxy, ignore_https_errors=True)
            page = context.new_page()
            page.goto("http://%s:%d/page" % (first, port), wait_until="load", timeout=30000)
            context.close()
            keepalive = ds.wait_until(lambda: "/kept" in arrived, EVIDENCE_SECONDS)
        watcher.stop()
        sink = EgressSink(lab.witness, watcher, engine_log, lab.nonce, trap)
        why = "\n  requests that arrived: %s; DoH vias of %s: %s; of %s: %s" % (
            arrived, kept, sorted(doh.vias_of(kept, QTYPE_A)), late, sorted(doh.vias_of(late, QTYPE_A))) + _why(doh, proxy)
        assert sink.blind_problems() == [], "the sink cannot be trusted: %s" % sink.blind_problems() + why
        assert sink.leak_problems() == [], "; ".join(sink.leak_problems()) + why
        # The work was done, by the road of the context: the keepalive POST arrived, and its name was asked of the DoH by the context's gateway.
        # The beacon's name may never be asked (Firefox can drop the beacon), and never by any other road.
        assert keepalive, "the keepalive POST sent as the context closed never arrived (nothing was looked up, so nothing was proved)" + why
        assert doh.vias_of(kept, QTYPE_A) == {proxy.name}, "%s was not asked of the DoH by the gateway of the context only" % kept + why
        assert doh.vias_of(late, QTYPE_A) <= {proxy.name}, "%s was asked of the DoH by another road than the gateway of the context" % late + why
    finally:
        server.shutdown()
