"""E2E: the patched Firefox AUTHENTICATES to an HTTP proxy and goes out through it.

**What went wrong (issue #206).** With an authenticated HTTP proxy the browser
started without an error and the page came out of the HOST address, while the
same credentials over `socks5` worked. The cause is in the engine, not here:
Gecko carries username and password on `nsIProxyInfo` for SOCKS only, so
supplying them for `http` made the construction throw inside the channel
filter, the filter never answered, and necko carried on with no proxy at all.
A direct connection, and nothing said so.

**Why no gate here could have seen it.** Measured on this tree before the file
was written: the two HTTP arms of `test_proxy_reaches_the_browser.py`
(`test_what_the_page_receives_came_through_the_proxy` and
`test_a_context_proxy_is_the_road_that_context_goes_out_on`) launch with no
credentials at all; the only authenticated end-to-end arm is SOCKS5, in
`test_proxy_socks_auth_e2e.py`; and the single test that puts `http` and
credentials together,
`test_credentials_and_bypass_travel_in_the_shape_the_engine_wants`, asserts on
a Python dict and never opens a browser. So the product had never once been
driven out through an authenticated HTTP proxy under test, and the one
combination that was broken is the one nothing exercised.

**The assertion is positive and double, on purpose.** "The proxy received
something" would have been GREEN on the leak: a browser that connects directly
leaves no trace on the proxy, so an empty recorder and a healthy proxy are the
same observation, and the negative form cannot tell them apart. What is
asserted instead is that this proxy ROUTED the page's own request, with the
configured credentials, and that the page the browser displays is one only this
road can load: the name exists only in the lab's DoH, which the browser reaches
only through the proxy (its bootstrap address 192.0.2.53 is TEST-NET, unreachable
directly). Behind an http proxy the browser of engine 75 tunnels every request,
a plain `http://` page too: the DoH CONNECT and the CONNECT to the page both
carry the credentials, and the page is named in the form of the road
(`_http_proxy.page_road_problems`): by the ADDRESS the DoH answered where the lab
answered the exit echoes of the proxy (its exit is declared), by NAME, and only
after the DoH answered it, where it did not and the road is not measured.

Hermetic, like the SOCKS file beside it: a local HTTP proxy that refuses with
407 until it is shown the right `Proxy-Authorization`. No network, no external
site, nobody's real credentials.
"""
from __future__ import annotations

import pytest

from _http_proxy import HttpProxy, page_road_problems, road_evidence
from _socks_servers import EXIT, declare_exit, forget_exit
from test_proxy_reaches_the_browser import _geo_declared  # noqa: F401  (a fixture: used through usefixtures only)

_USER = "ferd_http_user"
_PASS = "ferd_http_pw_42"


@pytest.fixture
def authenticating_proxy(doh):
    """The lab's HTTP proxy with credentials: 407 until it is shown them, then the DoH to the FakeDoh and a CONNECT to the loopback."""
    proxy = HttpProxy("http1", doh, user=_USER, password=_PASS)
    try:
        yield proxy
    finally:
        proxy.close()


@pytest.fixture
def the_exit_of_the_authenticating_proxy_is_declared(authenticating_proxy):
    """The exit the proxy leaves from, declared for the length of the test: a context proxy is measured by the wrapper (its exit is asked
    through it, with its credentials), and the lab answers that question for a proxy that declared its exit, with no request to the internet."""
    declare_exit(authenticating_proxy.server, EXIT)
    try:
        yield
    finally:
        forget_exit(authenticating_proxy.server)


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line", "_geo_declared")
def test_the_page_goes_out_through_an_authenticated_http_proxy(firefox_binary, doh, pages, authenticating_proxy):
    """The gate issue #206 needed and this repository did not have.

    The navigation error is caught rather than left to propagate, and that is
    not leniency - it is the whole diagnosis. Both known-bad engines fail
    INSIDE `goto`, so an uncaught error puts a bare Gecko code in the report
    and none of the assertions below ever print. The two codes mean opposite
    things and the message names them: NS_ERROR_UNKNOWN_HOST is the name not
    being resolved by the DoH THROUGH the proxy, i.e. the browser went around
    the proxy (issue #206) or the proxy never carried the DoH;
    NS_ERROR_PROXY_CONNECTION_REFUSED is the browser reaching the proxy and
    being turned away, i.e. the credentials did not arrive. Nothing is
    swallowed: a caught error fails the first assertion, and `text` stays
    empty so it would fail the second one too.

    The session geo is declared (`_geo_declared`): the lab proxy refuses the exit lookups a launch makes through it.
    """
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    navigation_error = None
    text = ""
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC",
                             proxy=authenticating_proxy.proxy, extra_prefs=prefs) as browser:
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        try:
            page.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
            text = page.evaluate("() => document.body.innerText")
        except Exception as exc:                # noqa: BLE001 - reported below
            navigation_error = exc
        context.close()

    evidence = road_evidence(authenticating_proxy, doh)
    assert navigation_error is None, (
        "the navigation never completed through the authenticated proxy: %s. "
        "NS_ERROR_UNKNOWN_HOST means the name was not resolved by the DoH through the proxy: the browser went around it "
        "(issue #206) or the proxy never carried the DoH; "
        "NS_ERROR_PROXY_CONNECTION_REFUSED means it reached the proxy and was "
        "refused, i.e. the credentials never arrived. %s" % (navigation_error, evidence))
    problems = page_road_problems(authenticating_proxy, doh, "page-a.test", pages.port, text)
    assert problems == [], "the page did not go out through the authenticated proxy: %s. %s" % (problems, evidence)


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line")
def test_a_context_proxy_with_credentials_is_the_road_that_context_goes_out_on(
        doh, pages, authenticating_proxy, firefox_binary, the_exit_of_the_authenticating_proxy_is_declared):
    """The same question one level down, because the report measured both.

    Issue #206 listed the launch proxy and the context proxy as two separate
    arms and both leaked, which is what you would expect from a cause that
    lives under both: the channel filter is one, and neither road writes any
    network.proxy preference.

    The fix is one function too, so this arm cannot fail while the one above
    passes for a reason inside the engine. It can fail for a reason inside the
    WIRING: `Browser.setBrowserProxy` and `Browser.setContextProxy` are two
    commands, two handlers and two stores, and the eager refusal that stops an
    inexpressible proxy from becoming a silent direct connection is installed
    at two call sites. One of them could be removed on its own, and then a
    context would go out in the clear while every launch stayed proxied - the
    exact shape of the original bug, on the road nothing was watching.

    Same assertions as above and for the same reason: what the PAGE read, and
    what the proxy was shown. A browser that ignores the proxy leaves no trace
    on it, so a count of zero reads as "not yet" rather than as a leak.
    """
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    navigation_error = None
    text = ""
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC",
                             extra_prefs=prefs) as browser:
        context = browser.new_context(proxy=authenticating_proxy.proxy, ignore_https_errors=True)
        page = context.new_page()
        try:
            page.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
            text = page.evaluate("() => document.body.innerText")
        except Exception as exc:                # noqa: BLE001 - reported below
            navigation_error = exc
        context.close()

    evidence = road_evidence(authenticating_proxy, doh)
    assert navigation_error is None, (
        "the context never navigated through its own authenticated proxy: %s. "
        "The browser was launched with NO proxy, so going out around it here "
        "is the context proxy being dropped rather than a launch-level "
        "problem. %s" % (navigation_error, evidence))
    problems = page_road_problems(authenticating_proxy, doh, "page-a.test", pages.port, text)
    assert problems == [], "the context did not go out through its authenticated proxy: %s. %s" % (problems, evidence)
