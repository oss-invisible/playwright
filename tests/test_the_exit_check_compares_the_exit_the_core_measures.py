"""The check that a proxy's exit holds (decision wrapper-08) measures the exit as the core does and compares it with the exit of the launch (no browser).

At launch the core measures the exit of the session once (``invisible_core.measure_exit``: the address a site sees, the IPv4 exit, the IPv6 exit). A
session behind a proxy asks again, at most every 120 s, on the road of the session and with no STUN server (the UDP of the relay is measured at launch only), and, when the exit it
left from is not the exit it leaves from now, the zone and the position follow the new exit (the language and the declared network stay the launch's: it decided them).
What is compared is what a page can tell apart (``_session.exit_changes``):

* the IPv4 exit (``Exit.v4``);
* the /64 of the IPv6 exit (``Exit.prefix6``): a different /64 is a different network, and an exit that gained IPv6 is a different network;
* the stable identity of the address a site sees (``Exit.seen``): the address itself when it is IPv4, its /64 when it is IPv6. Inside one /64 a host
  changes its IPv6 address by itself (RFC 4941 temporary addresses), which is not a drift of the exit.

Any one of the three that was measured different is ``derivata``. A measurement that saw no address at all, or that did not see a family the launch had (an
IPv4 or an IPv6 echo that stayed silent), is ``non_misurabile`` (it is not a drift and it is not a confirmation; a measured difference wins over a missing family), and the session goes on whatever the check says: the zone and the position follow the exit (``tests/test_the_zone_follows_the_exit.py``), and `exit_changes` says WHICH of the three changed. The check is only ever stricter than the one that compared
a single address: it is not loosened by the /64 rule, which only says that two addresses of one /64 are one exit.

The check asks the core only for the probes of the form of destination the road of the launch uses (``known_forms``), and an exit the launch measured as
rotating (``Exit.stable`` is False: another exit for each connection) is never a drift.

Addresses are of the documentation ranges (IPv4 203.0.113.0/24 and 198.51.100.0/24, IPv6 3fff::/20); nothing leaves the machine.
"""
from __future__ import annotations

import asyncio
import inspect
import time
from types import SimpleNamespace

import pytest

from _ipv6_documentation import V6_EXIT, V6_EXIT_SAME_NET, V6_OTHER_EXIT, V6_OTHER_PREFIX, V6_PREFIX
from _lab_egress import an_exit
from _module_time import own_time
from invisible_core import SessionLocale, _udp_exit
from invisible_core._exit import ACCEPTED, REFUSED, UNMEASURED, Exit, Forms
from invisible_playwright import _session
from invisible_playwright.async_api import InvisiblePlaywright as AsyncInvisiblePlaywright
from invisible_playwright.launcher import InvisiblePlaywright

pytestmark = pytest.mark.unit

PROXY = {"server": "socks5://127.0.0.1:1"}
A4, B4 = "203.0.113.7", "198.51.100.9"
A6, A6_SAME_NET, A6_OTHER_NET = V6_EXIT, V6_EXIT_SAME_NET, V6_OTHER_EXIT
REGGE, DERIVATA, NON_MISURABILE = _session.USCITA_REGGE, _session.USCITA_DERIVATA, _session.USCITA_NON_MISURABILE


def _dual(seen=A6, v4=A4, v6=A6, forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None):
    return Exit(seen, v4, v6, None, None, forms=forms, stable=stable)


def _measuring(monkeypatch, result, calls=None):
    """The core's measurement answers ``result`` (an Exit, or an exception to raise); every call is appended to ``calls`` as (proxy, stun, kwargs)."""
    def fake(proxy, stun_servers, **kwargs):
        if calls is not None:
            calls.append((proxy, stun_servers, kwargs))
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr("invisible_core.measure_exit", fake)


def _check(monkeypatch, launched, now):
    _measuring(monkeypatch, now)
    return _session.egress_ancora_valido(PROXY, launched)[0]


@pytest.mark.parametrize("launched", [an_exit(v4=A4), _dual(), _dual(seen=A4, v4=A4, v6=A6), an_exit(v4=None, v6=A6)],
                         ids=["ipv4", "dual-stack-seen-v6", "dual-stack-seen-v4", "ipv6-only"])
def test_the_same_exit_holds(monkeypatch, launched):
    assert _check(monkeypatch, launched, launched) == REGGE


def test_a_different_ipv4_exit_is_a_drift(monkeypatch):
    assert _check(monkeypatch, _dual(seen=A6), _dual(seen=A6, v4=B4)) == DERIVATA
    assert _session.exit_changes(_dual(seen=A6), _dual(seen=A6, v4=B4)) == [
        "the IPv4 exit was %s at launch and is now %s" % (A4, B4)], "only the IPv4 exit changed, and the message says so"


def test_a_different_ipv6_prefix_is_a_drift(monkeypatch):
    launched, now = _dual(seen=A4, v6=A6), _dual(seen=A4, v6=A6_OTHER_NET)
    assert _check(monkeypatch, launched, now) == DERIVATA
    assert _session.exit_changes(launched, now) == [
        "the IPv6 prefix of the exit was %s at launch and is now %s" % (V6_PREFIX, V6_OTHER_PREFIX)], "only the /64 changed, and the message says so"


def test_an_exit_that_gained_a_family_is_a_drift(monkeypatch):
    """The declared network said v6=1 or v6=0 and the exit now has the other way round: the page would see two networks."""
    assert _check(monkeypatch, _dual(seen=A4, v6=None), _dual(seen=A4, v6=A6)) == DERIVATA
    assert _session.exit_changes(_dual(seen=A4, v6=None), _dual(seen=A4, v6=A6)) == [
        "the IPv6 prefix of the exit was absent at launch and is now %s" % V6_PREFIX]
    assert _check(monkeypatch, _dual(seen=A4, v4=None), _dual(seen=A4, v4=B4)) == DERIVATA, "an IPv4 exit that the launch did not have"


def _said(launched, now):
    """What the check made of two exits, in words, for the message of an assert: the outcome, the differences it measured and the gaps."""
    return "launched %r, measured now %r: differences %r, gaps %r" % (
        launched, now, _session.exit_changes(launched, now), _session.exit_gaps(launched, now))


@pytest.mark.parametrize("launched, now, gap", [
    (_dual(seen=A4), _dual(seen=A4, v4=None), "the IPv4 exit was %s at launch and was not measured now" % A4),
    (_dual(seen=A4), _dual(seen=A4, v6=None), "the IPv6 prefix of the exit was %s at launch and was not measured now" % V6_PREFIX),
], ids=["ipv4-missing", "ipv6-missing"])
def test_a_family_the_launch_had_and_the_remeasurement_did_not_see_is_not_measurable_and_no_drift(monkeypatch, launched, now, gap):
    """One silent echo is the network and not another exit: nothing measured differs, so the session is neither refused as drifted nor said to hold."""
    outcome = _check(monkeypatch, launched, now)
    assert outcome == NON_MISURABILE, "a family missing from the remeasurement gave %r instead of %r; %s" % (outcome, NON_MISURABILE, _said(launched, now))
    assert _session.exit_changes(launched, now) == [], _said(launched, now)
    assert _session.exit_gaps(launched, now) == [gap], _said(launched, now)


@pytest.mark.parametrize("launched, now", [
    (_dual(seen=A4), _dual(seen=A4, v4=B4, v6=None)),
    (_dual(seen=A4), _dual(seen=A4, v4=None, v6=A6_OTHER_NET)),
    (_dual(seen=A4), _dual(seen=B4, v4=None)),
    (_dual(seen=A6), _dual(seen=A4, v6=None)),
], ids=["ipv4-differs-ipv6-missing", "ipv6-differs-ipv4-missing", "seen-differs-ipv4-missing", "seen-changed-family-ipv6-missing"])
def test_a_measured_difference_wins_over_a_family_that_is_missing(monkeypatch, launched, now):
    outcome = _check(monkeypatch, launched, now)
    assert outcome == DERIVATA, "a difference that was measured, next to a missing family, gave %r instead of %r; %s" % (outcome, DERIVATA, _said(launched, now))
    assert _session.exit_gaps(launched, now), "the control: this case really has a missing family. " + _said(launched, now)


def test_an_exit_that_has_every_family_it_had_and_nothing_else_holds(monkeypatch):
    """The positive next to the gaps: all the families are there and equal, so no gap and no difference."""
    launched = _dual(seen=A4)
    assert _check(monkeypatch, launched, _dual(seen=A4)) == REGGE, _said(launched, _dual(seen=A4))
    assert _session.exit_gaps(launched, _dual(seen=A4)) == []


def test_a_different_ipv4_address_a_site_sees_is_a_drift(monkeypatch):
    """The echo that answers over IPv4 and IPv6 ('seen') names another IPv4 address while the IPv4 exit and the prefix are as they were."""
    launched, now = _dual(seen=A4, v4=A4), _dual(seen=B4, v4=A4)
    assert _check(monkeypatch, launched, now) == DERIVATA
    assert _session.exit_changes(launched, now) == ["the address a site sees was %s at launch and is now %s" % (A4, B4)]


def test_another_ipv6_address_inside_the_same_64_is_no_drift(monkeypatch):
    """RFC 4941: a host changes its temporary address by itself. The IPv6 exit and the address a site sees are another address of the same /64."""
    launched, now = _dual(seen=A6, v6=A6), _dual(seen=A6_SAME_NET, v6=A6_SAME_NET)
    assert launched.seen != now.seen and launched.prefix6 == now.prefix6
    assert _check(monkeypatch, launched, now) == REGGE
    assert _session.exit_changes(launched, now) == []


def test_the_identity_of_the_address_a_site_sees_is_the_rule_of_the_core_and_not_a_copy(monkeypatch):
    """The wrapper keeps no second copy of "IPv4 as it is, IPv6 its /64": ``exit_changes`` asks ``Exit.seen_identity``, which is the core's ``network_identity``."""
    assert not hasattr(_session, "_stable_identity"), "the wrapper still has its own copy of the identity rule of the core"
    launched, now = _dual(seen=A4, v4=A4, v6=None), _dual(seen=B4, v4=A4, v6=None)
    assert _session.exit_changes(launched, now), "the control: two different IPv4 addresses a site sees are two identities"
    monkeypatch.setattr("invisible_core._exit.network_identity", lambda address: "one network")
    assert _session.exit_changes(launched, now) == [], (
        "the core's rule says one network and exit_changes still reported %r: it decides the identity by a rule of its own"
        % _session.exit_changes(launched, now))


def test_another_ipv6_address_in_another_64_is_a_drift(monkeypatch):
    launched, now = _dual(seen=A6, v6=A6), _dual(seen=A6_OTHER_NET, v6=A6_OTHER_NET)
    assert _check(monkeypatch, launched, now) == DERIVATA
    assert len(_session.exit_changes(launched, now)) == 2, "the prefix and the address a site sees both name the other network"


def test_the_address_a_site_sees_changing_family_is_a_drift(monkeypatch):
    """A dual-stack echo that answered an IPv6 address at launch and an IPv4 one now (the exit lost the IPv6 path a site connects over)."""
    assert _check(monkeypatch, _dual(seen=A6), _dual(seen=A4)) == DERIVATA


def test_a_measurement_that_saw_no_address_is_not_measurable_whatever_else_it_says(monkeypatch):
    nothing_seen = Exit(None, A4, A6, None, RuntimeError("no echo answered"), forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None)
    assert _check(monkeypatch, _dual(), nothing_seen) == NON_MISURABILE
    outcome, current = _session.egress_ancora_valido(PROXY, _dual())
    assert outcome == NON_MISURABILE and current is nothing_seen


def test_a_measurement_that_raises_is_not_measurable(monkeypatch):
    _measuring(monkeypatch, OSError("network is down"))
    assert _session.egress_ancora_valido(PROXY, _dual()) == (NON_MISURABILE, None)


def test_the_remeasurement_is_made_on_the_road_of_the_session_and_asks_no_stun_server(monkeypatch):
    """The check compares addresses: the UDP of the relay is measured at launch only, so the core is asked with no STUN server (and then it opens no exchange)."""
    calls = []
    _measuring(monkeypatch, _dual(), calls)
    assert _session.egress_ancora_valido(PROXY, _dual())[0] == REGGE
    (proxy, stun, _kw), = calls
    assert proxy == PROXY, "the check measured through %r and not on the road of the session" % (proxy,)
    assert len(stun) == 0, "the check asked the core to measure the UDP from %r: no STUN server, no exchange" % (stun,)
    assert "stun_servers" not in inspect.signature(_session.egress_ancora_valido).parameters, "the check still takes a STUN list it must not use"


def test_the_remeasurement_asks_only_the_form_of_the_road_of_the_launch(monkeypatch):
    """The check asks the core for the probes of the form of destination the road of the launch uses, and never repeats the whole measurement of a
    birth: the core is given the forms of the exit of the launch (``known_forms``), and the proxy is asked 5 connections, not 20."""
    launched = _dual(seen=A4, forms=Forms(ACCEPTED, REFUSED, ACCEPTED))
    calls = []
    _measuring(monkeypatch, launched, calls)
    assert _session.egress_ancora_valido(PROXY, launched)[0] == REGGE
    (_proxy, _stun, kwargs), = calls
    assert "known_forms" in kwargs, "the check asked for the whole measurement of a birth: it gave the core no `known_forms` (%r)" % (kwargs,)
    assert kwargs["known_forms"] == launched.forms == Forms(ACCEPTED, REFUSED, ACCEPTED), (
        "the check gave the core %r and not the forms of the exit of the launch, %r" % (kwargs["known_forms"], launched.forms))


@pytest.mark.parametrize("stable, expected", [(True, DERIVATA), (None, DERIVATA), (False, REGGE)], ids=["stable", "stability-unknown", "rotating"])
def test_a_different_exit_is_a_drift_unless_the_exit_of_the_launch_rotates(monkeypatch, stable, expected):
    """An exit the launch measured as ROTATING (``Exit.stable`` is False: the proxy gives another exit to each connection) was never one exit, so another
    exit now is not a drift; with ``stable`` True or None it is. What was not measured is not a drift whatever ``stable`` says: a family the launch had that
    this measurement did not see, and a measurement with no address at all, stay ``non_misurabile``."""
    launched = _dual(seen=A4, stable=stable)
    now = _dual(seen=B4, v4=B4)
    assert _session.exit_changes(launched, now) and not _session.exit_gaps(launched, now), (
        "the control: the remeasurement has the same families and another IPv4 exit. " + _said(launched, now))
    outcome = _check(monkeypatch, launched, now)
    assert outcome == expected, "an exit of the launch with stable=%r and another exit now gave %r instead of %r; %s" % (stable, outcome, expected, _said(launched, now))
    missing_family = _dual(seen=A4, v4=None, stable=stable)
    assert _session.exit_gaps(launched, missing_family), "the control: this remeasurement lacks the IPv4 family. " + _said(launched, missing_family)
    assert _check(monkeypatch, launched, missing_family) == NON_MISURABILE, (
        "a family the launch had and the remeasurement did not see is not measurable, whatever `stable` is (%r); %s" % (stable, _said(launched, missing_family)))
    nothing_seen = Exit(None, A4, A6, None, RuntimeError("no echo answered"), forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=stable)
    assert _check(monkeypatch, launched, nothing_seen) == NON_MISURABILE, "a measurement with no address is not measurable, whatever `stable` is (%r)" % (stable,)


def test_the_check_opens_no_udp_association_at_the_proxy_and_the_launch_still_does(monkeypatch):
    """Behind the fake SOCKS5 proxy of the tests, which counts the UDP ASSOCIATE requests it receives: the measurement of the launch sends one and reads
    ``coherent``; the periodic check that follows compares the addresses and sends none (no traffic of its own, no wait for the end of the schedule)."""
    from _socks_servers import coherent
    from _udp_line import egress_by_proxy, measure_servers
    from invisible_core import _geo

    with coherent() as gateway:
        monkeypatch.setattr(_geo, "_http_get", egress_by_proxy(gateway))
        launched = _geo.measure_exit(gateway.proxy, _udp_exit.stun_servers(measure_servers(gateway)))
        assert gateway.associates >= 1 and launched.udp_verdict == "coherent", (
            "the measurement of the launch sent %d UDP ASSOCIATE and read %r: the control of this test, that the relay is measured at launch"
            % (gateway.associates, launched.udp_verdict))
        at_launch = gateway.associates
        outcome, current = _session.egress_ancora_valido(gateway.proxy, launched)
        assert outcome == REGGE, "the exit did not change and the check said %r (%r)" % (outcome, current)
        assert current.udp is None, "the check measured the relay: it read %r" % (current.udp,)
        assert gateway.associates == at_launch, "the periodic check sent %d UDP ASSOCIATE to the proxy" % (gateway.associates - at_launch)


def test_with_no_proxy_or_no_launched_address_there_is_nothing_to_betray(monkeypatch):
    calls = []
    _measuring(monkeypatch, _dual(), calls)
    assert _session.egress_ancora_valido(None, _dual())[0] == REGGE
    assert _session.egress_ancora_valido(PROXY, None)[0] == REGGE
    assert _session.egress_ancora_valido(PROXY, Exit(None, None, None, None, None, forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None))[0] == REGGE
    assert calls == [], "nothing was measured: there was nothing to compare with"


# -- the two classes go on whatever the check says, and say which of the three changed to the zone ---------------------------------------------------
# The source is wrapper-08, rewritten on 19/12: the exit check does not refuse a changed exit or a run of silent checks; the zone and the position
# follow the exit (tests/test_the_zone_follows_the_exit.py). What stays here is what the check measures and what the session makes of each outcome.

def _session_with(cls, launched):
    session = cls(seed=7, proxy=PROXY, udp_stun_servers=["198.51.100.5:19302"])
    session._exit = launched
    # due now: `time.monotonic` counts from boot, and the default 0.0 is "not due" for the first 120 s of a machine
    session._ultimo_controllo_uscita = _session.time.monotonic() - session._INTERVALLO_CONTROLLO_USCITA_S - 1
    session._locale = SessionLocale.of("en-US")
    session._timezone = session._launch_timezone = "Europe/Rome"
    return session


def _run(session):
    """One check of the exit, as the session makes it (the async class off the loop, the sync one inline)."""
    if isinstance(session, AsyncInvisiblePlaywright):
        asyncio.run(session._segui_uscita())
    else:
        session._segui_uscita()


def _decided(monkeypatch, zone="Asia/Tokyo"):
    """The core decides ``zone`` for any exit it is given (its decision is not what these tests are about)."""
    monkeypatch.setattr("invisible_core._geo.session_geo_of", lambda exit, timezone, proxy, locale, *, seed=None: SimpleNamespace(
        timezone=zone, geolocation_override=lambda: None), raising=False)


def _drift(cls, launched, now, monkeypatch):
    calls = []
    _measuring(monkeypatch, now, calls)
    _decided(monkeypatch)
    session = _session_with(cls, launched)
    _run(session)
    assert calls and len(calls[0][1]) == 0, "the check of the session asked for a UDP measurement from %r" % (calls[0][1],)
    return session


@pytest.mark.parametrize("cls", [InvisiblePlaywright, AsyncInvisiblePlaywright])
@pytest.mark.parametrize("launched, now, said", [
    (_dual(seen=A4), _dual(seen=A4, v4=B4), "IPv4 exit was %s at launch and is now %s" % (A4, B4)),
    (_dual(seen=A4, v6=A6), _dual(seen=A4, v6=A6_OTHER_NET), "IPv6 prefix of the exit was %s at launch and is now %s" % (V6_PREFIX, V6_OTHER_PREFIX)),
    (_dual(seen=A4), _dual(seen=B4), "address a site sees was %s at launch and is now %s" % (A4, B4)),
], ids=["ipv4-exit", "ipv6-prefix", "address-seen"])
def test_a_drift_raises_nothing_and_the_session_follows_the_zone_the_core_decides(monkeypatch, cls, launched, now, said):
    session = _drift(cls, launched, now, monkeypatch)
    assert said in "; ".join(_session.exit_changes(launched, now)), "the control: the check measures a difference of this kind (%s)" % _said(launched, now)
    assert session._timezone == "Asia/Tokyo", "the session declares %r after the exit changed, expected the zone the core decided" % (session._timezone,)


def test_the_check_of_a_session_built_here_is_due_on_a_machine_booted_a_moment_ago(monkeypatch):
    own_time(monkeypatch, _session, monotonic=lambda: 30.0)
    session = _drift(InvisiblePlaywright, _dual(seen=A4), _dual(seen=A4, v4=B4), monkeypatch)
    assert session._timezone == "Asia/Tokyo", "the check did not run 30 s after boot"


@pytest.mark.parametrize("cls", [InvisiblePlaywright, AsyncInvisiblePlaywright])
def test_an_exit_that_holds_raises_nothing_and_changes_nothing(monkeypatch, cls):
    _measuring(monkeypatch, _dual(seen=A6_SAME_NET, v6=A6_SAME_NET))
    session = _session_with(cls, _dual(seen=A6, v6=A6))
    _run(session)
    assert session._timezone == "Europe/Rome", "an exit that holds left the session declaring %r" % (session._timezone,)


@pytest.mark.parametrize("cls", [InvisiblePlaywright, AsyncInvisiblePlaywright])
def test_a_family_missing_from_the_remeasurement_raises_no_drift_and_changes_nothing(monkeypatch, cls):
    _measuring(monkeypatch, _dual(seen=A4, v4=None))
    session = _session_with(cls, _dual(seen=A4))
    _run(session)
    assert session._timezone == "Europe/Rome", "a missing IPv4 exit left the session declaring %r" % (session._timezone,)


@pytest.mark.parametrize("cls", [InvisiblePlaywright, AsyncInvisiblePlaywright])
def test_silent_checks_in_a_row_raise_nothing_and_change_nothing(monkeypatch, cls):
    _measuring(monkeypatch, Exit(None, None, None, None, RuntimeError("no echo answered"), forms=Forms(UNMEASURED, UNMEASURED, UNMEASURED), stable=None))
    session = _session_with(cls, _dual())
    for _ in range(4):
        session._ultimo_controllo_uscita = time.monotonic() - session._INTERVALLO_CONTROLLO_USCITA_S - 1  # the interval between two checks has passed
        _run(session)
    assert session._timezone == "Europe/Rome", "silent checks left the session declaring %r" % (session._timezone,)
