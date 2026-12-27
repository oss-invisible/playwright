"""E2E (Linux): with no proxy, the time a browser spends resolving a name it has never seen is DNS time for the page, ours as retail, both resolving with the resolver of the machine.

The sibling file ``test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py`` judges the same two numbers (``gap``, ``dns``) behind an HTTP, an HTTPS and a SOCKS5 proxy, where the lookups are DoH lookups to the
lab's FakeDoh, which holds each answer. This is its fifth arm, ours launched as the product launches it with NO proxy, judged visit by visit against retail Firefox 162 connected directly in the same conditions.

Why a different resolver. With no proxy a browser has no DoH to the lab: ours resolves every lookup with the resolver of the machine whatever the global TRR mode (``netwerk/dns/StealthSessionResolver.h:26,35``:
"the context has none: TRR disabled, the native resolver, as in retail"; a ``network.trr.mode`` of 3 given in ``extra_prefs`` is cleared by the engine, ``juggler/TrrPrefs.js:219-223``), and retail resolves the same
way when ``network.trr.mode`` is not written, its default. The names of the lab exist only in a resolver of the lab, so both browsers are given one: ``ResolverTrap`` points ``/etc/resolv.conf`` at a resolver on
the loopback that answers every name of the zone with ``127.0.0.1`` and holds every answer (A, AAAA and the HTTPS question ``_<port>._https.<name>``) by ``DELAY_S``, the stimulus the FakeDoh makes in the sibling
file. Neither browser is given a TRR pref or the address of the FakeDoh.

Why Linux only. The trap rewrites ``/etc/resolv.conf``, which is the one place a Linux process reads its resolver from. Windows has no way to delay its system resolver without changing the machine (its resolver is
the DNS client service, set by the adapter or by a policy of the machine, and a hold of the answers needs one of them to point at a resolver of the lab). The file is a named exclusion of the whole-suite rows
(``tests/test_the_e2e_suite_is_accounted_for.py``) and its row, ``wrapper.e2e.doh_native``, names Linux alone, with the reason.

The type 65 question. Retail asks it natively only where the platform has a native HTTPS-record query, and Linux may not. It is therefore required of ours in a visit exactly when retail's visit of the same number
asked it (``_missing``, ``https_required``), and the trap is where it is looked for.

The lab stops if it sees a DoH request. No pref names a DoH provider here, so none may be made: a query, a TLS connection or a failed handshake that reaches the FakeDoh of the lab, a question put to the resolver
trap for the host of a DoH provider, and a connection of the browser's processes to the address of a provider outside the lab or to port 53 are each a LAB FAILURE that says so (``DohTripwire``). The connection
check samples the processes and skips the loopback, so a connection that opens and closes between two samples, or a bare TCP connect to the FakeDoh's own port that never starts a handshake, cannot be seen.

The verdict is the one of the sibling file. Each visit is judged alone and must give one of the two outcomes of ``nsHttpChannel::OnStopRequest`` (``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``, the copy of the
times of the DNS prefetch only when it ended no later than ``connectStart``, a race between threads that retail itself loses in some visits: measured on retail Firefox 159, the copy in 7 of 8 visits, one visit stalled by its
own main thread): the prefetch's times (``dns >= DELAY_MS - 1`` and ``gap < DELAY_MS``) or the connection's times (``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``: the part of the lookup that was left when the socket asked is the DNS phase and the rest is in the gap, see the sibling file), or the lookup that started late and ran whole (``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``), which retail gives when something delays the start of its lookup (published-gate 50315334890, job 155205635419, the retail arm of this file, visit 5 of 8: gap 74 ms, dns 60 ms) and is an outcome of retail and of ours alike. The held time that is nowhere (``gap + dns < DELAY_MS - 1``) is a finding, printed with the numbers
and the conditions, and at least one of the ``VISITS`` visits must give the prefetch's times, else it is a finding that names the count (0 of 8). Retail follows the same criterion or the lab is broken
(``BrokenControl``, a lab failure), and the report puts ours next to retail visit by visit, with how many visits gave each outcome.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

import _proxy_lab as lab_of
import _trap_policy
import test_a_new_name_costs_dns_time_behind_a_proxy_e2e as sibling
from _leaks import ResolverTrap, Watcher
from _proxy_lab import DIRECT, DohTripwire, Lab, ours_page, retail_page
from _stock_twin import BrokenControl

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock,
              pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Windows has no way to delay its system resolver without changing the machine")]

#: The fixture of the sibling file that this one uses as it is: the trust files of a profile (it takes the ``lab`` fixture of THIS module). The exit of a launch with no proxy is the one the session fixture of ``conftest.py`` declares for every direct launch.
trust_model = sibling.trust_model

RETAIL_DIRECT = "retail_direct"


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    """The lab of the sibling file with a FakeDoh that holds nothing: here it is a tripwire, no browser is told its address and every request that reaches it is a lab failure."""
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("dns-timing-native"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def native_resolver():
    """The resolver of the machine for both browsers: it answers every name of the zone at the loopback and holds each answer ``DELAY_S``. It runs for this module only; ``/etc/resolv.conf`` is put back after."""
    if not ResolverTrap.available:
        why = _trap_policy.failure(None, False, ResolverTrap.reason)
        if why:
            pytest.fail(why)
        pytest.skip(ResolverTrap.reason)
    trap = ResolverTrap(zones={lab_of.ZONE: "127.0.0.1"}, delay_names={lab_of.ZONE: sibling.DELAY_S})
    try:
        trap.__enter__()
    except OSError as exc:      # port 53 taken: a failure of the setup where the gate requires the trap
        why = _trap_policy.failure(None, True, bind_error=exc)
        if why:
            pytest.fail(why)
        pytest.skip("the resolver trap could not bind its port: %s" % exc)
    try:
        yield trap
    finally:
        trap.__exit__(None, None, None)


def _watcher(*extra: str) -> Watcher:
    return Watcher(match=("firefox",) + tuple(e for e in extra if e))


@pytest.fixture(scope="module")
def retail_direct_arm(lab, native_resolver):
    """Retail Firefox 162, directly connected, given no TRR pref, resolving with the resolver of the machine (the trap): the arm ours is judged by. Its numbers are read once per module.

    The type 65 question is required of no visit of the control (it is what the control shows), and what the lab saw of a DoH request while it ran is kept with it (``doh``)."""
    tripwire = DohTripwire(lab, native_resolver)
    with _watcher() as watcher:
        with retail_page(lab, native=True) as (evaluate, pause):
            visits = sibling._visits(lab, evaluate, pause, trap=native_resolver)
    arm = sibling._arm(visits, RETAIL_DIRECT, https_required=[False] * len(visits))
    arm["doh"] = tripwire.seen(watcher)
    lab.arms[RETAIL_DIRECT] = arm
    return arm


def test_a_new_name_costs_dns_time_with_no_proxy(lab, native_resolver, retail_direct_arm, trust_model, tmp_path):
    """The time of resolving a name never seen, by the resolver of the machine, is read by a page as DNS time in every fetch of ours with no proxy, as on retail connected directly: each visit gives one of the two outcomes of ``nsHttpChannel::OnStopRequest``.

    The source is ``netwerk/protocol/http/nsHttpChannel.cpp:10426-10434``, a race that retail itself loses in some visits (measured on retail Firefox 159: the copy of the prefetch's times in 7 of 8 visits, one visit stalled
    by its own main thread). The lab first: a DoH request made by retail is a lab failure (nothing names a provider), and retail must give in every visit the prefetch's times (``dns >= DELAY_MS - 1`` and
    ``gap < DELAY_MS``) or the connection's times (``gap + dns >= DELAY_MS - 1`` and ``dns < DELAY_MS - 1``) or the lookup that started late (``dns >= DELAY_MS - 1`` and ``gap >= DELAY_MS``, visit 5 of retail in published-gate 50315334890), with at least one visit that gives the prefetch's times, else the lab says nothing about ours. Then the arm of ours,
    by the same criterion (the held time that is nowhere is a finding with the numbers and the conditions, no visit giving the prefetch's times is a finding that names the count), and each visit asked the type 65 question wherever retail's visit of the same number asked it. A DoH request made by ours, or a
    visit that lacks what the lab needs, is a failure of the lab, not a finding. No engine gate: with no proxy the lookups are the native ones of any engine, and what is proved is that nothing of
    ours moves their time out of the DNS phase."""
    reference = retail_direct_arm
    if reference["doh"]:
        pytest.fail("LAB FAILURE, no finding about ours: retail Firefox 162, connected directly and given no TRR pref, made a DoH request (%s):%s"
                    % ("; ".join(reference["doh"]), sibling._report(lab, reference=RETAIL_DIRECT)), pytrace=False)
    if not reference["ok"] or not reference["lab_ok"]:
        raise BrokenControl("BROKEN CONTROL, no finding about ours, lab failure: retail Firefox 162, connected directly and resolving with a resolver that holds each answer %d ms, does not give in every visit "
                            "the prefetch's times or the connection's times of nsHttpChannel.cpp:10426-10434 or the times of a lookup that started late, with at least one visit that gives the prefetch's times, or the lab did not see what it needs in one: %s%s"
                            % (sibling.DELAY_MS, " | ".join(sibling._problems(reference)), sibling._report(lab, reference=RETAIL_DIRECT)))
    tripwire = DohTripwire(lab, native_resolver)
    binary = os.environ.get("INVPW_BINARY_PATH") or ""
    with _watcher(Path(binary).stem.lower() if binary else "") as watcher:
        with ours_page(lab, DIRECT, trust_model, tmp_path) as (evaluate, pause, _proxy):
            visits = sibling._visits(lab, evaluate, pause, trap=native_resolver)
    arm = sibling._arm(visits, DIRECT, https_required=[v["asked"] for v in reference["visits"]])
    lab.arms[DIRECT] = arm
    report = sibling._report(lab, DIRECT, reference=RETAIL_DIRECT)
    print("dns timing with no proxy, one block per arm (every visit judged alone):%s" % report)
    doh = tripwire.seen(watcher)
    if doh:
        pytest.fail("LAB FAILURE, no finding about ours: ours with no proxy and no TRR pref made a DoH request (%s):%s" % ("; ".join(doh), report), pytrace=False)
    if not arm["lab_ok"]:
        pytest.fail("LAB FAILURE, no finding about ours: a visit with no proxy lacks what the lab needs (%s):%s"
                    % (" | ".join("visit %d: %s" % (n + 1, "; ".join(m)) for n, m in enumerate(arm["missing"]) if m), report), pytrace=False)
    assert arm["ok"], ("a name never seen costs no DNS time with no proxy as it does on retail: %d of %d visits give neither the prefetch's times (dns >= %d ms and gap < %d ms) nor the connection's times "
                       "(gap + dns >= %d ms and dns < %d ms) nor the times of a lookup that started late (dns >= %d ms and gap >= %d ms) of nsHttpChannel.cpp:10426-10434; %s (the resolver of the machine holds each answer %d ms; ours against retail visit by visit):%s"
                       % (len([w for w in arm["whys"] if w]), len(arm["whys"]), sibling.DELAY_MS - 1, sibling.DELAY_MS, sibling.DELAY_MS - 1, sibling.DELAY_MS - 1,
                          sibling.DELAY_MS - 1, sibling.DELAY_MS,
                          "; ".join(arm["arm_why"]) or "at least one visit gave the prefetch's times", sibling.DELAY_MS, report))
