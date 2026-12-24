"""A DoH that answered when the road was born and does not any more, on the three forms a road of a proxy can take.

Behind a proxy the browser resolves with the DoH of the session through that proxy (retail Firefox does not do DoH there), so a DoH that goes mute after birth is a fault only
we can have. On a road with a name form the connection goes on by name after the time of a lookup of the mode 2; on a road that takes both forms through SOCKS5 the two rounds of
a connection have half the time of the TRR-only mode each, the navigation ends with the error of a name in that time and not in twice that, and the road goes by name from
the next connection. A DoH that is healthy and slow is not an error."""
from __future__ import annotations

import time

import pytest
from invisible_playwright._errors import Error as PlaywrightError

import _doh_servers as ds
from _doh_servers import DohGateway, confirmation_ns
from _http_proxy import HttpProxy
from _lab_pki import LabCa, add_ca_to_profile
from _socks_servers import EXIT, declare_exit, forget_exit
from test_doh_through_the_proxy_e2e import (_demand_the_trap, _launch, _road_of_the_launch, _text, _why)

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("the_udp_line")]

#: A goto on a road that can go by name ends in this many seconds: two rounds of the time of a lookup (1.5 s each) and the margin of a runner. Before the fix it took 60 s.
BY_NAME_S = 12
#: A goto on a road that needs the address ends with its error in this window: two rounds of 15 s, never two of 30 s.
BOTH_FORMS_S = (25, 45)


class _NamesOnlyGateway(DohGateway):
    """A SOCKS5 proxy that carries a tunnel to a name and refuses one to an address."""

    def _admits(self, host, port, atyp, protocol, target=None):
        if protocol == "tcp" and atyp != 3:
            self.guard.refuse(host, port, atyp, protocol, reason="this proxy takes names only")
            return False
        return super()._admits(host, port, atyp, protocol, target)


ROADS = ("http", "socks5-both", "socks5-names")
FAULTS = ("mute", "close", "http503")


def _proxy_of(road, doh):
    if road == "http":
        proxy = HttpProxy("http1", doh)
    else:
        proxy = (_NamesOnlyGateway if road == "socks5-names" else DohGateway)("gw1", doh)
    declare_exit(proxy.server, EXIT)
    return proxy


def _break(doh, fault):
    if fault == "mute":
        doh.held_names = {"test", confirmation_ns()}
    else:
        doh.fail_all = fault


def _goto(page, url):
    """The seconds the navigation took, and the error it ended with or None."""
    started = time.monotonic()
    try:
        page.goto(url, wait_until="load", timeout=90000)
        error = None
    except PlaywrightError as problem:
        error = str(problem)
    return time.monotonic() - started, error


def _connects_to(proxy, port):
    return [host for host, at in proxy.connects if at == port]


class _Session:
    """A persistent launch behind the proxy of ``road``, its profile trusting the CA that signs the DoH, with the road born confirmed."""

    def __init__(self, road, firefox_binary, doh, tmp_path):
        self.road, self.doh, self.binary, self.tmp_path = road, doh, firefox_binary, tmp_path

    def __enter__(self):
        doh = self.doh
        doh.names.update({"page-%s.test" % letter: "127.0.0.1" for letter in "defgh"})
        self.proxy = _proxy_of(self.road, doh)
        ca = LabCa(self.tmp_path)
        doh.use_certificate(*ca.leaf("doh", [ds.DOH_HOST], ["127.0.0.1"], None))
        self.profile = self.tmp_path / "profile"
        for line in add_ca_to_profile(self.binary, self.profile, ca.ca_b64, self.tmp_path / "xpcshell"):
            print("LAB-CA %s" % line)
        self.launch = _launch(self.binary, self.proxy.proxy, profile_dir=self.profile)
        session = self.launch.__enter__()
        self.page = session.pages[0] if session.pages else session.new_page()
        assert ds.wait_until(lambda: doh.answers_for(confirmation_ns()), 30), "the road was never confirmed" + _why(doh, self.proxy)
        born = _road_of_the_launch(self.profile, "socks5" if self.road.startswith("socks5") else "http")
        assert born and not any("doh-none" in line for line in born), "the road was not born with its DoH answering: %s" % born
        assert any("address" in line for line in born) == (self.road != "socks5-names"), "the road does not have the form of this case: %s" % born
        return self

    def __exit__(self, *problem):
        try:
            self.launch.__exit__(*problem)
        finally:
            forget_exit(self.proxy.server)
            self.proxy.close()


@pytest.mark.parametrize("fault", FAULTS)
@pytest.mark.parametrize("road", ROADS)
def test_a_doh_that_stops_answering_does_not_hold_the_next_names(road, fault, firefox_binary, doh, pages, trap, tmp_path):
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        _break(doh, fault)
        first = "page-d.test"
        took, error = _goto(s.page, pages.url(first))
        why = _why(doh, s.proxy) + "\n  first: %.1f s, %s" % (took, error)
        if road == "socks5-both":
            assert error and "NS_ERROR_UNKNOWN_HOST" in error, "the navigation did not end with the error of the name" + why
            low, high = BOTH_FORMS_S if fault == "mute" else (0, BY_NAME_S)
            assert low <= took <= high, "the lookups of the navigation took %.1f s" % took + why
        else:
            assert not error and "HOST=%s:%d" % (first, pages.port) in _text(s.page), "the page did not load by name" + why
            assert took <= BY_NAME_S, "the navigation waited %.1f s for the DoH" % took + why
            assert first in _connects_to(s.proxy, pages.port), "the CONNECT of the page did not carry its name" + why
            if road == "http":
                waited = s.page.evaluate("() => { const n = performance.getEntriesByType('navigation')[0]; return n.domainLookupEnd - n.domainLookupStart; }")
                assert waited <= BY_NAME_S * 1000, "the page reads a lookup of %.0f ms" % waited + why
        road_now = _road_of_the_launch(s.profile, "doh-none")
        assert any("doh-none" in line for line in road_now), "the road still says that its DoH answers: %s" % road_now + why

        second = "page-e.test"
        took, error = _goto(s.page, pages.url(second))
        why = _why(doh, s.proxy) + "\n  second: %.1f s, %s" % (took, error)
        assert not error and took <= BY_NAME_S, "the next name did not load at once" + why
        assert second in _connects_to(s.proxy, pages.port), "the CONNECT of the next page did not carry its name" + why


@pytest.mark.parametrize("road", ROADS)
def test_a_healthy_doh_that_answers_in_three_seconds_is_no_error(road, firefox_binary, doh, pages, trap, tmp_path):
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        doh.delay_s = 3.0
        name = "page-d.test"
        took, error = _goto(s.page, pages.url(name))
        why = _why(doh, s.proxy) + "\n  %.1f s, %s" % (took, error)
        assert not error and "HOST=%s:%d" % (name, pages.port) in _text(s.page), "a slow DoH became an error" + why
        carried = _connects_to(s.proxy, pages.port)
        if road == "socks5-both":
            assert carried and name not in carried, "a slow DoH changed the form of the road" + why
            road_now = _road_of_the_launch(s.profile, "socks5")
            assert not any("doh-none" in line for line in road_now), "a slow DoH was judged mute: %s" % road_now + why
        else:
            assert name in carried, "the CONNECT of the page did not carry its name" + why


@pytest.mark.parametrize("road", ROADS)
def test_a_doh_that_comes_back_takes_the_road_back(road, firefox_binary, doh, pages, trap, tmp_path):
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        _break(doh, "http503")
        _goto(s.page, pages.url("page-d.test"))
        assert any("doh-none" in line for line in _road_of_the_launch(s.profile, "doh-none")), "the failure was not written on the road" + _why(doh, s.proxy)
        doh.fail_all = None

        def healed():
            # A navigation is the attempt: the road is confirmed again at the step of Mozilla's own retry.
            _goto(s.page, pages.url("page-e.test"))
            return not any("doh-none" in line for line in _road_of_the_launch(s.profile, "*"))

        assert ds.wait_until(healed, 120, step=2.0), "the road never took its DoH back" + _why(doh, s.proxy)


@pytest.mark.parametrize("road", ROADS)
def test_a_healthy_doh_is_asked_once_for_each_name_and_each_name_has_one_connection(road, firefox_binary, doh, pages, trap, tmp_path):
    """What a healthy road does must not move with the handling of a mute DoH: the questions of a name and the connections of the page are those of the engine before it."""
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        names = ("page-d.test", "page-e.test")
        for name in names:
            took, error = _goto(s.page, pages.url(name))
            assert not error, "the page did not load" + _why(doh, s.proxy) + "\n  %.1f s, %s" % (took, error)
        why = _why(doh, s.proxy)
        for name in names:
            asked = sorted(query.qtype for query in doh.queries_for(name))
            assert asked == [1, 28, 65], "%s was not asked its A, its AAAA and its HTTPS record once each: %s" % (name, asked) + why
        carried = _connects_to(s.proxy, pages.port)
        assert sorted(carried) == (sorted(names) if road == "socks5-names" else ["127.0.0.1", "127.0.0.1"]), \
            "the connections of the two pages are not one each in the form of the road: %s" % carried + why
