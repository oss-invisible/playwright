"""A DoH that answered when the road was born and does not any more, on the three forms a road of a proxy can take.

Behind a proxy the browser resolves with the DoH of the session through that proxy (retail Firefox does not do DoH there), so a DoH that goes mute after birth is a fault only
we can have. On a road with a name form a late lookup has the DoH of the road confirmed again, and the connection goes on by name within the time of a lookup plus the time of a confirmation; on a road that takes both forms through SOCKS5 the two rounds of
a connection have half the time of the TRR-only mode each, the navigation ends with the error of a name in that time and not in twice that, and the road goes by name from
the next connection. A DoH that is healthy and slow is not an error."""
from __future__ import annotations

import sys
import time

import pytest
from invisible_playwright._pw._impl._errors import Error as PlaywrightError

import _doh_servers as ds
from _doh_servers import DohGateway, confirmation_ns
from _http_proxy import HttpProxy
from _lab_pki import LabCa, add_ca_to_profile
from _socks_servers import EXIT, declare_exit, forget_exit
from test_doh_through_the_proxy_e2e import (PREFS_AS_THE_PRODUCT, _demand_the_trap, _launch, _road_of_the_launch, _text, _why)

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock, pytest.mark.usefixtures("the_udp_line")]

#: The times, from modules/libpref/init/StaticPrefList.yaml: network.trr.request_timeout_ms (1500, :16240), network.trr.request_timeout_mode_trronly_ms (30000, :16246) and
#: network.trr.confirmation_timeout_ms (6000, :16259), the one time of the confirmation of a road.
ROUND_S = 1.5
CONFIRMATION_S = 6.0
TRR_ONLY_S = 30.0
#: The latency of the healthy and slow DoH: above ROUND_S and below CONFIRMATION_S.
SLOW_S = 3.0
#: A threshold sits half way between what the engine takes and the nearest wrong time, so that only a different behaviour crosses it. By name: a late lookup is noticed after ROUND_S and the
#: road waits for the verdict of the confirmation, at most CONFIRMATION_S, against one round of half the TRR-only time, the time of a road that needs the address. Both forms: two rounds of TRR_ONLY_S / 2 against one round (below) and against two
#: rounds of TRR_ONLY_S (above, what the engine did before the fix).
BY_NAME_S = (ROUND_S + CONFIRMATION_S + TRR_ONLY_S / 2) / 2
BOTH_FORMS_S = ((TRR_ONLY_S / 2 + TRR_ONLY_S) / 2, (TRR_ONLY_S + 2 * TRR_ONLY_S) / 2)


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


def _no_resolver_of_the_machine(trap):
    if trap is not None:
        assert trap.queries == [], "the browser asked the resolver of the machine: %s" % trap.describe()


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
        # The confirmation keeps the time of the product: the cases below judge a slow or mute DoH against it.
        self.launch = _launch(self.binary, self.proxy.proxy, prefs=PREFS_AS_THE_PRODUCT, profile_dir=self.profile)
        session = self.launch.__enter__()
        try:
            self._born(session)
        except BaseException:
            self.__exit__(*sys.exc_info())  # a ``with`` whose ``__enter__`` raises calls no ``__exit__``: the browser would stay open for every test after it
            raise
        return self

    def _born(self, session):
        doh = self.doh
        self.page = session.pages[0] if session.pages else session.new_page()
        assert ds.wait_until(lambda: doh.answers_for(confirmation_ns()), 30), "the road was never confirmed" + _why(doh, self.proxy)
        born = _road_of_the_launch(self.profile, "socks5" if self.road.startswith("socks5") else "http")
        assert born and not any("doh-none" in line for line in born), "the road was not born with its DoH answering: %s" % born
        assert any("address" in line for line in born) == (self.road != "socks5-names"), "the road does not have the form of this case: %s" % born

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
        if road == "socks5-both" and fault == "mute":
            assert error and "NS_ERROR_UNKNOWN_HOST" in error, "the navigation did not end with the error of the name" + why
            assert BOTH_FORMS_S[0] <= took <= BOTH_FORMS_S[1], "the lookups of the navigation took %.1f s" % took + why
        elif road == "socks5-both":
            # A DoH that fails at once: the confirmation a failed lookup asks for can write doh-none before the lookup of the page ends, and the road is read live, when the route is
            # made (netwerk/base/StealthRoute.cpp:321) and when the lookup of the connection ends (netwerk/protocol/http/StealthConnectTarget.cpp:636-640). So the navigation ends with
            # the error of the name (the road did not know yet) or loads by name (it did), and nothing else.
            assert took <= BY_NAME_S, "the lookups of the navigation took %.1f s" % took + why
            by_name = [event for event, host, _port in s.proxy.connect_events if host == first]
            if error:
                assert "NS_ERROR_UNKNOWN_HOST" in error, "the navigation did not end with the error of the name" + why
                assert not by_name, "the navigation failed after a CONNECT that carried the name" + why
            else:
                assert "HOST=%s:%d" % (first, pages.port) in _text(s.page) and by_name, "the page did not load by name" + why
                failed = [event for event, name, _type, _via, outcome in doh.answer_events if name == confirmation_ns() and outcome == fault]
                assert failed and failed[0] < by_name[0], "the page went by name before the confirmation of the DoH had failed: %s, CONNECT at %s" % (failed, by_name) + why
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
        _no_resolver_of_the_machine(trap)


@pytest.mark.parametrize("road", ROADS)
def test_a_healthy_doh_that_answers_in_three_seconds_is_no_error(road, firefox_binary, doh, pages, trap, tmp_path):
    """A DoH slower than the step a lookup is looked at with, ROUND_S, and faster than the confirmation of a road, network.trr.confirmation_timeout_ms (6000,
    modules/libpref/init/StaticPrefList.yaml:16259), the one time of that confirmation since engine commit bafdb6b016a. The lookup goes on to its answer (engine commit 7b05b3f7bc0), the confirmation
    succeeds, and the road keeps its form: on a road that has addresses the page goes by address after that answer, on a road of names only it goes by name."""
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        doh.delay_s = SLOW_S
        name = "page-d.test"
        took, error = _goto(s.page, pages.url(name))
        why = _why(doh, s.proxy) + "\n  %.1f s, %s" % (took, error)
        assert not error and "HOST=%s:%d" % (name, pages.port) in _text(s.page), "a slow DoH became an error" + why
        carried = _connects_to(s.proxy, pages.port)
        if road == "socks5-both":
            # The page came by address: the lookup answered inside its round (half the TRR-only time), so nothing failed and nothing asks the road again.
            assert carried and name not in carried, "a slow DoH changed the form of the road" + why
        else:
            if road == "http":
                # The road keeps its form: the answer comes inside the one time of the confirmation, so the page goes by address, after that answer.
                assert carried and name not in carried, "a slow DoH changed the form of the road" + why
                answered = [e for e, n, t, _v, _o in doh.answer_events if n == name and t == 1]
                assert answered and min(answered) < min(e for e, _h, p in s.proxy.connect_events if p == pages.port), "the page did not come by the answer of the slow DoH" + why
            else:
                assert name in carried, "the CONNECT of the page did not carry its name" + why
            # This DoH is slower than the step a lookup is looked at with, so the road is confirmed again while the lookup goes on to its answer. That answer is inside the time of the
            # confirmation, the road stays as it is, and the answer of the confirmation is the event the road is read after.
            assert ds.wait_until(lambda: len(doh.answers_for(confirmation_ns())) >= 2, 60), "the road was not confirmed again after a lookup the DoH was too slow for" + why
        doh.delay_s = 0.0
        second = "page-e.test"
        took, error = _goto(s.page, pages.url(second))
        why = _why(doh, s.proxy) + "\n  second: %.1f s, %s" % (took, error)
        assert not error and "HOST=%s:%d" % (second, pages.port) in _text(s.page), "the next name did not load" + why
        road_now = _road_of_the_launch(s.profile, "socks5" if road.startswith("socks5") else "http")
        assert road_now and not any("doh-none" in line for line in road_now), "a slow DoH was judged mute: %s" % road_now + why
        _no_resolver_of_the_machine(trap)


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
            lines = _road_of_the_launch(s.profile, "*")
            back = any("address" in line for line in lines) == (road != "socks5-names")
            return bool(lines) and back and not any("doh-none" in line for line in lines)

        assert ds.wait_until(healed, 120, step=2.0), "the road never took its DoH back" + _why(doh, s.proxy)
        _no_resolver_of_the_machine(trap)


@pytest.mark.parametrize("road", ROADS)
def test_a_healthy_doh_is_asked_the_records_of_a_name_and_each_name_has_one_connection(road, firefox_binary, doh, pages, trap, tmp_path):
    """What a healthy road does must not move with the handling of a mute DoH: the three records of a name are asked by the road and the page has one connection. How many times each is asked is judged
    against retail in the same job, host by host, by test_the_doh_questions_of_a_visit_behind_a_proxy_are_the_ones_retail_asks_direct_per_host_and_type_e2e.py."""
    _demand_the_trap(trap)
    with _Session(road, firefox_binary, doh, tmp_path) as s:
        names = ("page-d.test", "page-e.test")
        for name in names:
            took, error = _goto(s.page, pages.url(name))
            assert not error, "the page did not load" + _why(doh, s.proxy) + "\n  %.1f s, %s" % (took, error)
        why = _why(doh, s.proxy)
        for name in names:
            asked = {query[2] for query in doh.queries_under(s.proxy.name, name)}
            assert asked == {1, 28, 65}, "%s was not asked its A, its AAAA and its HTTPS record: %s" % (name, sorted(asked)) + why
        carried = _connects_to(s.proxy, pages.port)
        assert sorted(carried) == (sorted(names) if road == "socks5-names" else ["127.0.0.1", "127.0.0.1"]), \
            "the connections of the two pages are not one each in the form of the road: %s" % carried + why
        _no_resolver_of_the_machine(trap)
