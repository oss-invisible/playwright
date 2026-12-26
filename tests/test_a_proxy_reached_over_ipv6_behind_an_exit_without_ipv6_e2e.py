"""E2E: the browser goes out through a proxy it reaches over IPv6 when the exit of that proxy has no IPv6.

"The exit has no IPv6" is a fact about destinations. The road from this machine to the user's own proxy is not a destination:
an engine that judges it by the families of the exit refuses the proxy (``NS_ERROR_PROXY_CONNECTION_REFUSED``) and loads nothing.

The proxy listens on a documentation address (RFC 3849) that the host holds on ``lo`` for the length of the test, so Linux and
root. ``::1`` would prove nothing: loopback is allowed whatever the exit has. The exit the proxy declares is IPv4 alone.
"""
from __future__ import annotations

import pytest

from _http_proxy import HttpProxy, page_road_problems, road_evidence
from _socks_servers import EXIT, declare_exit, forget_exit
from _turn_chain import lab_exit_address

#: The address of the proxy: global in form, so the engine treats it as any remote IPv6 proxy.
PROXY6 = "2001:db8:7::7"


@pytest.fixture
def proxy_over_ipv6(doh):
    with lab_exit_address(PROXY6):
        proxy = HttpProxy("http6", doh, host=PROXY6)
        declare_exit(proxy.server, EXIT)
        try:
            yield proxy
        finally:
            forget_exit(proxy.server)
            proxy.close()


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line")
def test_the_page_goes_out_through_a_proxy_reached_over_ipv6(firefox_binary, doh, pages, proxy_over_ipv6):
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import provider_prefs_confirmed_under_any_load

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **provider_prefs_confirmed_under_any_load()}
    navigation_error = None
    text = ""
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, timezone="UTC",
                             proxy=proxy_over_ipv6.proxy, extra_prefs=prefs) as browser:
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        try:
            page.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
            text = page.evaluate("() => document.body.innerText")
        except Exception as exc:                # noqa: BLE001 - reported below
            navigation_error = exc
        context.close()

    evidence = road_evidence(proxy_over_ipv6, doh)
    assert navigation_error is None, (
        "the navigation never completed through the proxy reached over IPv6: %s. NS_ERROR_PROXY_CONNECTION_REFUSED with no request on "
        "the proxy is the engine judging the road to the proxy by the families of the exit. %s" % (navigation_error, evidence))
    problems = page_road_problems(proxy_over_ipv6, doh, "page-a.test", pages.port, text)
    assert problems == [], "the page did not go out through the proxy reached over IPv6: %s. %s" % (problems, evidence)
