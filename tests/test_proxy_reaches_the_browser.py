"""A proxy the caller passed must be the road the PAGE goes out on.

**What went wrong.** `proxy=` travelled to the vendored client and stopped
there. The engine has carried `Browser.setBrowserProxy` and
`Browser.setContextProxy` all along, and the Node driver used to call them; the
Python server that replaced it read `executablePath`, `env`, `userDataDir`,
`firefoxUserPrefs` and `timeout` out of the launch message and never looked at
`proxy`. So the option was accepted, dropped, and nothing said so.

SOCKS was unaffected and that is why it went unnoticed: `configure_proxy`
writes `network.proxy.*` prefs for SOCKS, and prefs do reach the engine. For
`http` and `https` it deliberately writes no prefs and hands the endpoint back
for the driver to route per channel - which, with no driver, routes nothing.

**Why it is worse than a proxy that does not work.** Everything else in the
session is already built on the proxy's country: the timezone, the locale and
the WebRTC candidate are resolved THROUGH the proxy before the browser starts.
A browser that then connects directly does not lose the proxy, it announces one
country and connects from another - the `timezone_mismatch` this package exists
to avoid, manufactured by the package itself. Measured on 2026-08-30: three
egress lookups reached the proxy, and the page resolved its own DNS and went
out on the host address.

**These tests are in the POSITIVE form on purpose.** "The home address does not
appear" would have passed throughout the whole regression, because the page
never printed an address at all. What is asserted is that the bytes the page
displays CAME FROM the proxy: the navigation targets a name that exists only in
the lab's DoH, which the browser reaches only through the proxy (its bootstrap
address 192.0.2.53 is TEST-NET and unreachable directly), so only a request that
went through the proxy can load the page. Behind an http or https proxy the
browser of engine 75 tunnels every request, a plain `http://` page too: it asks
the DoH for the name THROUGH the proxy and the proxy is shown a CONNECT in the form
of its road: the ADDRESS the DoH answered where the lab answered the exit echoes of
the proxy (a context proxy whose exit is declared), the NAME, and only after the DoH
answered it, where the road is not measured (the proxy of the launch, whose exit is
the declared one), as a retail Firefox names the origin.
"""
from __future__ import annotations

import pytest

from invisible_core import parse_proxy

from _http_proxy import HttpProxy, page_road_problems, road_evidence
from _socks_servers import EXIT, declare_exit, forget_exit


def _endpoint(proxy):
    """The engine-command form of what the caller wrote.

    Both halves are the core's: the parser, and the rendering into the
    command's params. The wrapper holds neither - it holds the connection.
    """
    return parse_proxy(proxy).as_engine_command()


@pytest.fixture
def http_proxy(doh):
    """The lab's HTTP proxy: it carries the DoH to the FakeDoh and relays a CONNECT to the loopback, and resolves a name with the zone of the FakeDoh and nothing else."""
    proxy = HttpProxy("http1", doh)
    try:
        yield proxy
    finally:
        proxy.close()


@pytest.fixture
def the_exit_of_the_http_proxy_is_declared(http_proxy):
    """The exit the proxy leaves from, declared for the length of the test: a context proxy is measured by the wrapper (its exit is asked
    through it), and the lab answers that question for a proxy that declared its exit, with no request to the internet."""
    declare_exit(http_proxy.server, EXIT)
    try:
        yield
    finally:
        forget_exit(http_proxy.server)


# ── what the caller wrote, in the shape the engine declares ──────────────────

@pytest.mark.parametrize("server,expected", [
    ("http://gate.example.com:8080",
     {"type": "http", "host": "gate.example.com", "port": 8080}),
    ("https://gate.example.com:3128",
     {"type": "https", "host": "gate.example.com", "port": 3128}),
    # `socks5` is what everybody writes and is NOT one of the four names the
    # engine declares. Translating it is the whole reason this function exists
    # rather than the dict being forwarded as it arrived.
    ("socks5://gate.example.com:1080",
     {"type": "socks", "host": "gate.example.com", "port": 1080}),
    ("socks4://gate.example.com:1080",
     {"type": "socks4", "host": "gate.example.com", "port": 1080}),
    # No scheme at all: Playwright documents http as the default.
    ("gate.example.com:9999",
     {"type": "http", "host": "gate.example.com", "port": 9999}),
    # No port: the default for the scheme, not a crash and not port 0.
    ("socks5://gate.example.com",
     {"type": "socks", "host": "gate.example.com", "port": 1080}),
    ("http://[2001:db8::1]:8080",
     {"type": "http", "host": "2001:db8::1", "port": 8080}),
])
def test_the_server_string_becomes_the_fields_the_engine_declares(server, expected):
    got = _endpoint({"server": server})
    for key, value in expected.items():
        assert got[key] == value, (key, got)
    assert got["bypass"] == []


def test_credentials_and_bypass_travel_in_the_shape_the_engine_wants():
    """`bypass` is a comma string on the wire and a list in the command."""
    got = _endpoint({"server": "http://h:1", "username": "u",
                         "password": "p", "bypass": "a.local, b.local"})
    assert got["username"] == "u" and got["password"] == "p"
    assert got["bypass"] == ["a.local", "b.local"]


def test_credentials_are_omitted_rather_than_sent_empty():
    """The engine declares them Optional; an empty string is not 'unset'."""
    got = _endpoint({"server": "http://h:1", "username": "", "password": None})
    assert "username" not in got and "password" not in got


@pytest.mark.parametrize("server", ["", "   ", "direct://"])
def test_no_proxy_is_the_only_case_a_caller_may_carry_on_from(server):
    """`None` back means "none was asked for", and nothing else may."""
    assert parse_proxy({"server": server}) is None


@pytest.mark.parametrize("server", [
    "ftp://h:1",           # a scheme the engine cannot express
    "http://:80",          # no host
    "http://h:abc",        # a port that is not a number
    "http://h:99999",      # a port outside the range
])
def test_a_proxy_that_cannot_be_expressed_raises_rather_than_returning_nothing(server):
    """Returning None here would be the regression, in a smaller place.

    The caller has no way to tell "no proxy was asked for" from "the proxy was
    dropped", and the second must stop the launch.
    """
    with pytest.raises(ValueError):
        _endpoint({"server": server})


# ── and the road the page actually goes out on ───────────────────────────────

@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line", "_geo_declared")
def test_what_the_page_receives_came_through_the_proxy(firefox_binary, doh, pages, http_proxy):
    """The positive form: the page loaded, and the proxy carried the DoH and was shown the page in the form of its road (the NAME, after the DoH answered it).

    The name exists only in the lab's DoH, which the browser reaches only through the proxy of the launch. Before the fix this
    failed with NS_ERROR_UNKNOWN_HOST: the browser resolved the name itself, which is the proof that the proxy never reached it.
    The session geo is declared (`_geo_declared`): the lab proxy refuses the exit lookups a launch makes through it.
    """
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC",
                             proxy=http_proxy.proxy, extra_prefs=prefs) as browser:
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        page.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
        text = page.evaluate("() => document.body.innerText")
        context.close()

    problems = page_road_problems(http_proxy, doh, "page-a.test", pages.port, text)
    assert problems == [], "the page did not go out through the proxy: %s. %s" % (problems, road_evidence(http_proxy, doh))


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line")
def test_a_context_proxy_is_the_road_that_context_goes_out_on(firefox_binary, doh, pages, http_proxy,
                                                              the_exit_of_the_http_proxy_is_declared):
    """A per-context proxy has its own command and its own place to be lost.

    The browser is launched with no proxy and only the context has one, so the DoH of the name and the page both have to leave
    by that context's road: the context accepts the FakeDoh certificate (`ignore_https_errors`), and nothing else could answer.
    """
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS

    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC",
                             extra_prefs=prefs) as browser:
        context = browser.new_context(proxy=http_proxy.proxy, ignore_https_errors=True)
        page = context.new_page()
        page.goto(pages.url("page-a.test"), wait_until="domcontentloaded", timeout=30_000)
        text = page.evaluate("() => document.body.innerText")
        context.close()

    problems = page_road_problems(http_proxy, doh, "page-a.test", pages.port, text)
    assert problems == [], "the context did not go out through its proxy: %s. %s" % (problems, road_evidence(http_proxy, doh))


@pytest.mark.e2e
def test_a_proxy_that_cannot_be_applied_refuses_the_launch(firefox_binary):
    """Asked for by the reporter, and the half that stops the next regression.

    A browser that starts without the proxy it was given is the dangerous
    outcome, because the session around it is already built on that proxy's
    country. Refusing is loud; proceeding is a live session that lies.
    """
    from invisible_playwright import InvisiblePlaywright

    with pytest.raises(Exception) as caught:
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary,
                                 humanize=False, timezone="UTC",
                                 proxy={"server": "ftp://gate.example.com:21"}):
            pass
    assert "proxy" in str(caught.value).lower()


@pytest.fixture
def _geo_declared(monkeypatch):
    """The session facts a launch would ask the exit for, declared (the same as test_doh_through_the_proxy_e2e.py): the
    test process would otherwise ask `api.ipify.org` and its siblings BY NAME, at :443, of a gateway that serves only the DoH
    and the pages."""
    from invisible_core import SessionGeo, decide_session_locale
    from invisible_playwright import InvisiblePlaywright

    import _lab_egress

    geo = SessionGeo("America/New_York", _lab_egress.an_exit(), latitude=40.7128, longitude=-74.0060,
                     locale=decide_session_locale("en-US"))
    monkeypatch.setattr("invisible_playwright.launcher.prepare_session_geo", lambda tz, proxy, locale, **_kw: geo)
    monkeypatch.setattr(InvisiblePlaywright, "_assert_uscita_invariata", lambda self: None)
    monkeypatch.setattr("invisible_core._geo._http_get", _lab_egress.echoes_of(geo.exit.v4))


@pytest.mark.e2e
@pytest.mark.usefixtures("the_udp_line", "_geo_declared")
def test_socks_still_goes_out_through_the_proxy_after_the_roads_were_merged(firefox_binary, doh, pages, gateway):
    """The branch that already worked, on the road that replaced its own: a page behind a SOCKS5 proxy is loaded THROUGH it.

    Since the DoH road (docs decision core-19) the browser behind a proxy asks the name to a DNS-over-HTTPS server THROUGH the
    proxy first. So this asserts that the DoH request and the page both travelled the gateway, the page in the form of the road
    of this launch proxy (not measured: the NAME, and only after the DoH answered it, as a retail Firefox names the origin).
    The DoH server is reached in the form of that road too: by name here, as the road is not measured.
    The gateway is the suite's one SOCKS5 gateway that carries the DoH (the old fake of this file accepted every CONNECT and
    answered nothing to the DoH, so the name never resolved).
    """
    from invisible_playwright import InvisiblePlaywright

    from _doh_servers import DOH_PROVIDER_PREFS, QTYPE_A, doh_server_problems, page_target, road_form_problems

    gw = gateway("gw1")
    prefs = {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS}
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, humanize=False, timezone="UTC", headless=True,
                             proxy=gw.proxy, extra_prefs=prefs) as browser:
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        page.goto(pages.url("page-a.test"), wait_until="load", timeout=30_000)
        text = page.evaluate("() => document.body.innerText")
        context.close()

    seen = "gateway CONNECTs: %s; DoH queries: %s" % (gw.connects, [tuple(q) for q in doh.queries])
    assert "HOST=page-a.test:%d" % pages.port in text, "the page did not load through the proxy: %r" % text + " " + seen
    assert doh.vias_of("page-a.test", QTYPE_A) == {"gw1"}, "the name was not asked to the DoH through the proxy: " + seen
    assert doh_server_problems(gw) == [], "the DoH did not reach the proxy in the form of its road: %s: %s" % (doh_server_problems(gw), seen)
    assert page_target(gw, doh, "page-a.test", pages.port) in gw.connects, "the page was not reached, in the form of the road, through the proxy: " + seen
    assert road_form_problems(gw, doh) == [], "the form in which the proxy was shown the page is not the one of its road: %s: %s" % (road_form_problems(gw, doh), seen)
