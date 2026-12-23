"""E2E: a proxy that stops taking the credentials in the middle of a session ends the lookup; it does not loop.

A context with a proxy resolves names with DNS over HTTPS through that proxy. When the proxy starts to answer 407 to the CONNECT of the DoH
server (credentials rotated or expired), the lookup is tried once more and then fails, as the page's navigation does. Before the fix the lookup
was tried again with no end: the navigation never completed and the proxy received CONNECTs without pause. When the proxy takes the
credentials again, a new page loads.

The lab: the FakeDoh, the page server, and the HTTP proxy with credentials of ``_http_proxy``, whose password the test changes. The DoH
connections the browser holds are dropped at the change, so the lookup of the next name opens a new tunnel and meets the 407.
"""
from __future__ import annotations

import pytest

from _http_proxy import HttpProxy
from _socks_servers import EXIT, declare_exit, forget_exit

_USER = "ferd_http_user"
_PASS = "ferd_http_pw_42"
_ROTATED = "ferd_http_pw_rotated"

#: The most CONNECTs one refused navigation may send. A lookup is tried twice and each try opens a few connections (the browser restarts a
#: tunnel that closes at most ten times, `network.http.request.max-attempts`), and a navigation asks a few records: tens. The loop sends more
#: than a thousand a second until the navigation is given up.
MOST_REFUSED = 100


@pytest.fixture
def rotating_proxy(doh):
    """The lab's HTTP proxy with credentials, with its exit declared so that the context proxy can be measured through it."""
    proxy = HttpProxy("http1", doh, user=_USER, password=_PASS)
    declare_exit(proxy.server, EXIT)
    try:
        yield proxy
    finally:
        forget_exit(proxy.server)
        proxy.close()


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line")
def test_a_proxy_that_stops_taking_the_credentials_ends_the_lookup(doh, pages, rotating_proxy, firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC", extra_prefs=prefs) as browser:
        context = browser.new_context(proxy=rotating_proxy.proxy, ignore_https_errors=True)
        first = context.new_page()
        first.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
        assert "HOST=page-a.test" in first.evaluate("() => document.body.innerText"), "the control: the page did not load before the change"

        if not engine_reaches("firefox-78"):
            context.close()     # the older engine tries the lookup again with no end: the bound is asserted from firefox-78 on
            return

        rotating_proxy.password = _ROTATED
        before = len(rotating_proxy.refused_for_credentials)
        doh.drop(rotating_proxy.name)
        refused_page = context.new_page()
        error = None
        try:
            refused_page.goto(pages.url("page-b.test"), wait_until="domcontentloaded", timeout=30_000)
        except Exception as exc:                # noqa: BLE001 - judged below
            error = str(exc)
        refused = rotating_proxy.refused_for_credentials[before:]
        refused_page.close()

        assert refused, "the lab did not refuse anything after the change: the navigation proves nothing (%s)" % error
        assert len(refused) <= MOST_REFUSED, (
            "the proxy refused %d requests in one navigation: the lookup is tried again without end. The first ones: %s"
            % (len(refused), [(s.method, s.host, s.port) for s in refused[:5]]))
        assert error is not None, "the navigation completed while the proxy refused the credentials"
        assert "NS_ERROR" in error, "blocked: the navigation was still waiting when the guard expired, it must end with an error: %s" % error

        rotating_proxy.password = _PASS
        again = context.new_page()
        again.goto(pages.url("page-c.test"), wait_until="domcontentloaded", timeout=30_000)
        assert "HOST=page-c.test" in again.evaluate("() => document.body.innerText"), "a new page did not load after the credentials were taken again"
        context.close()
