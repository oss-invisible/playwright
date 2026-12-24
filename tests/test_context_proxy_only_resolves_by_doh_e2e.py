"""E2E: the rule "a context WITH a proxy resolves by DoH through it, a context WITHOUT one resolves natively and never
uses the DoH", on the case where the two meet: a session with NO launch proxy and a context with a proxy of its own.

The session is launched without a proxy (the DEFAULT context is the browser's own network: it resolves natively), then a
context is made with its own SOCKS5 gateway (`new_context(proxy=..., ignore_https_errors=True)`) and loads
`http://page-a.test:<port>/`. The name `page-a.test` is one that only the FakeDoh can resolve: the machine's resolver
cannot (a `.test` name is on no zone), and the gateway never resolves a name (it refuses a CONNECT that carries one). So
the page loads only if the lookup of that context went to the DoH, through the proxy it was handed, even though no proxy
exists at launch: the choice follows the proxy of the CONTEXT of each lookup, not the proxy of the launch.

The same test is the other half of the rule. While the proxied context loads its page, the default context is busy with
its own background lookups (telemetry, update and extension endpoints...), and those are the machine's own network:

* they must NOT go to the DoH: nothing connects to the bootstrap address or to port 53 by a direct road (the watcher), the
  FakeDoh has no query for a name that is not one of the zone names this test asked (a background name of the default
  context in `doh.queries` is a lookup of the wrong context sent to the DoH), and the FakeDoh has no failed handshake (a
  lookup of a context without `ignore_https_errors` can only fail it, so a failure IS a default-context lookup sent to the
  DoH);
* they go to the system resolver. Where the resolver trap runs (Linux, root) the trap sees at least one question that is
  no zone name: the background question of the default context. On Windows the native question cannot be observed
  without a resolver trap, so there the assertion is the negative one above (nothing of that traffic reaches the DoH).

Red on an engine that picks the road of a lookup by the session instead of by the user context: the background lookups of
the default context go to the DoH by a DIRECT connection (the bootstrap address 192.0.2.53:443 is reached with no proxy;
the giro-2 binary), or, if the proxy resolves remotely, arrive at the gateway as a NAME (refused, listed in `refused`) and
the page does not load. Green when the resolver hook of the engine chooses per lookup by the user context.

Hermetic like the DoH e2e it borrows from (`test_doh_through_the_proxy_e2e.py`: the fixtures, the FakeDoh, the gateway, the
watcher, the trap and the accounting of the end of a test are imported, not copied), with one difference in what is asserted:
with no launch proxy the default context is the machine's own network, so its background traffic is allowed to be direct
and to ask the machine's resolver; every assertion here is about the DoH road, the zone's names and this context.
"""
from __future__ import annotations

import pytest

# The fixtures and the helpers of the DoH e2e (imported, not copied): the hermetic session (autouse), the resolver trap, the
# watcher, the page server, the gateway factory, and the accounting of the connections to the FakeDoh.
from test_doh_through_the_proxy_e2e import (  # noqa: F401  (the hermetic session is autouse and imported by name; the
    # other fixtures of the DoH e2e are in conftest.py)
    DOH_ADDRESSES, LOCALE, PREFS, TIMEZONE, ZONE, _asked_outside, _assert_every_connection_went_through_the_gateway,
    _direct_to_the_doh, _hermetic_session, _is_address, _launch, _page_in, _text, _why)

import _doh_servers as ds
from _session_end import EndingPlaywright
from _doh_servers import QTYPE_A

pytestmark = pytest.mark.e2e

#: How long to wait, where the resolver trap runs, for the background question of the default context to reach it.
BACKGROUND_QUESTION_SECONDS = 20


def test_a_context_that_is_the_only_proxy_resolves_its_names_by_doh_through_it(firefox_binary, doh, pages, gateway, trap,
                                                                              watcher):
    """No proxy at launch; the context has gw. `page-a.test` is asked to the FakeDoh BY gw, the page is reached by ADDRESS
    through gw, nothing reaches the DoH directly, the machine's resolver is never asked for the name, and the background
    names of the default context neither reach the DoH nor are lost: they go to the system resolver."""
    gw = gateway("gw")
    background_question = None
    with _launch(firefox_binary, None) as browser:             # no launch proxy: the session itself is on the host's network
        context, page = _page_in(browser, proxy=gw.proxy)      # the only proxy there is: the context's own
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        text = _text(page)
        if trap is not None:
            # The default context asks the system resolver for its own background names while the session lives; the trap
            # answers nothing but REFUSED, so the question is all that is left of them. Wait for it here, before teardown.
            background_question = ds.wait_until(
                lambda: [q for q in trap.queries if q.name not in ZONE], BACKGROUND_QUESTION_SECONDS)
        context.close()
    watcher.stop()

    why = _why(doh, gw)
    assert "HOST=page-a.test:%d" % pages.port in text, (
        "the page did not load: the name page-a.test, which only the FakeDoh can resolve, was not resolved by DoH through "
        "the proxy of the context (the lookup of a context with a proxy did not go to the DoH?): %r" % text + why)
    assert doh.vias_of("page-a.test", QTYPE_A) == {"gw"}, "page-a.test (A) was not asked by gw (the proxy of the context) only" + why
    assert ds.doh_server_problems(gw) == [], "the DoH did not reach the gateway of the context in the form of its road: %s" % ds.doh_server_problems(gw) + why
    assert ds.road_form_problems(gw, doh) == [], (
        "the form in which the browser named the page to the gateway is not the one of its road: %s" % ds.road_form_problems(gw, doh) + why)
    assert ds.page_target(gw, doh, "page-a.test", pages.port) in gw.connects, (
        "the page was not reached, in the form of the road, through the gateway of the context" + why)
    assert pages.hits and all(host.startswith("page-a.test") for host, _p in pages.hits), pages.hits
    assert "direct" not in {q.via for q in doh.queries}, "something reached the DoH without the proxy of the context" + why
    _assert_every_connection_went_through_the_gateway(doh, gw)
    # The connection the engine opens to the DoH ahead of the first lookup of the context carries no request of its own.
    # Red without the hook of `TRRServiceChannel::Connect`: the channel of that connection sends a request with no question.
    assert doh.bad_requests == [], "the DoH received a request that is not a DNS question: %s" % doh.bad_requests + why

    # The names the DoH was asked for are the names of THIS context and no other: a background name of the default context
    # (a mozilla.org or github.com name...) in the log is a lookup of a context without a proxy sent to the DoH.
    assert _asked_outside(doh, "page-a.test", gateways=[gw]) == [], (
        "the DoH was asked for a name that is not the proxied context's: the default context, which has no proxy, must "
        "resolve natively and never use the DoH: %s" % _asked_outside(doh, "page-a.test", gateways=[gw]) + why)
    # A lookup of a context without `ignore_https_errors` (the default one) can only REFUSE the FakeDoh's certificate: a refusal
    # is a lookup of the wrong context that reached the DoH through this gateway (a dropped connection is not one).
    assert doh.certificate_refusals() == [], (
        "a DoH handshake was refused: a context that does not accept the FakeDoh certificate (the default context, which has no "
        "proxy) used the DoH: %s (every failed handshake: %s)" % (doh.certificate_refusals(), doh.tls_failures) + why)

    assert watcher.watched_pids, ("the watcher never saw a browser process (it saw: %s): a watcher that cannot see proves "
                                  "nothing" % watcher.process_names)
    assert _direct_to_the_doh(watcher) == [], (
        "the browser reached a DoH (%s) or a DNS server (port 53) without the proxy: the background lookups of the default "
        "context, which has no proxy, went to the DoH instead of the system resolver: %s"
        % (", ".join(DOH_ADDRESSES), watcher.describe()))
    if trap is not None:
        assert [name for name in ZONE if trap.asked(name)] == [], (
            "the browser asked the resolver of the machine for a name of the zone: %s" % trap.describe() + why)
        assert background_question, (
            "the system resolver was asked nothing but zone names (nothing at all, here): the background names of the "
            "default context did not go to it. They went to the DoH, or the default context made no lookup in %d s: %s"
            % (BACKGROUND_QUESTION_SECONDS, trap.describe()) + why)
    # Where the trap cannot run (Windows, or Linux without root) the native question of the default context cannot be
    # observed: the assertion for it is the negative one above (no direct DoH connection, no query outside the zone, no
    # failed handshake).


@pytest.mark.parametrize("pref", [
    # Mozilla's default before a release: the DoH channel takes one connection info made from the proxy of the session,
    # here none, and skips the proxy lookup of its own request. Red without the hook of `TRR::SendHTTPRequest`.
    "network.trr.async_connInfo",
    # The DoH runs in the socket process, and the proxy lookup of its channel crosses to the parent: the context of the
    # lookup must cross with it. Red without the hooks of `ProxyConfigLookupChild::Create` and of
    # `SocketProcessParent::RecvPProxyConfigLookupConstructor`.
    "network.http.network_access_on_socket_process.enabled",
])
def test_a_context_keeps_the_doh_of_its_proxy_with_a_pref_of_the_user(firefox_binary, doh, pages, gateway, pref):
    """A lookup of a context goes to the DoH through the proxy of that context, also with a pref a user can turn on that
    takes the DoH channel on another path. Two names are loaded one after the other, so the second one is asked after the
    connection info of the session is there. A failure here is a DoH reached with no proxy, or a page that does not load."""
    gw = gateway("gw")
    with EndingPlaywright(seed=42, binary_path=firefox_binary, proxy=None, extra_prefs={**PREFS, pref: True},
                          headless=True, timezone=TIMEZONE, locale=LOCALE) as browser:
        context, page = _page_in(browser, proxy=gw.proxy)
        for name in ("page-a.test", "page-b.test"):
            page.goto(pages.url(name), wait_until="load", timeout=30000)
            assert "HOST=%s:%d" % (name, pages.port) in _text(page), "%s: %s did not load" % (pref, name) + _why(doh, gw)
        context.close()

    why = _why(doh, gw)
    for name in ("page-a.test", "page-b.test"):
        assert doh.vias_of(name, QTYPE_A) == {"gw"}, "%s: %s (A) was not asked by the proxy of the context only" % (pref, name) + why
    assert "direct" not in {q.via for q in doh.queries}, "%s: the DoH was reached with no proxy" % pref + why
    _assert_every_connection_went_through_the_gateway(doh, gw)


def test_the_bypass_list_of_a_context_does_not_send_its_doh_direct(firefox_binary, doh, pages, gateway):
    """The bypass list of the proxy of a context matches the host of the DoH: the lookup proxy answers "no proxy" for the
    DoH request, and the request ends there. A DoH request exists only because the context has a proxy, so it has no
    direct road. The DoH is written by its address, so that a direct connection would reach it. Red without the hook of
    `TRRServiceChannel::OnProxyAvailable`: the FakeDoh receives a connection."""
    gw = gateway("gw")
    prefs = {**PREFS, "network.trr.uri": "https://127.0.0.1:%d%s" % (doh.port, ds.DOH_PATH),
             "network.trr.bootstrapAddr": "127.0.0.1"}
    with EndingPlaywright(seed=42, binary_path=firefox_binary, proxy=None, extra_prefs=prefs,
                          headless=True, timezone=TIMEZONE, locale=LOCALE) as browser:
        context, page = _page_in(browser, proxy={**gw.proxy, "bypass": "127.0.0.1"})
        try:
            page.goto(pages.url("page-a.test"), wait_until="load", timeout=30000)
        except Exception:  # noqa: BLE001 - whether the page loads by the name is the proxy's matter, not this verdict
            pass
        context.close()

    why = _why(doh, gw)
    assert doh.connections == [] and doh.tls_failures == [], "the DoH of a context with a proxy was reached directly" + why
