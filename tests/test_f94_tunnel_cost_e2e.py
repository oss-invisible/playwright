"""F94: behind a SOCKS5 proxy the delay between two Happy Eyeballs attempts counts the cost of the tunnel of that proxy.

The timer of the second attempt runs from the start of the first, so behind a proxy it counts the tunnel: with the delay of Firefox alone, a site that
answers at once for the retail browser at the exit is still unanswered when the timer fires, and the site sees a second connection that no retail
browser makes. The site's log counts the connections accepted, by family, in the dual-stack lab of Linux (``_dualstack_lab.py``), with ``netem`` for
the distance. Red on the engines up to the candidate 51481304390: the first cell read two connections, IPv6 and IPv4.

The second cell holds a site 60 ms from the exit: both browsers open two connections (measured: GitHub runs 51581204915 and 51582476658, engine of the run 51549227523, the site 30 to 100 ms from the
exit: retail opened two in every reading from 55 ms, and ours the same connections at 55, 60, 80 and 100 ms). Under 50 ms no cell is held, because neither browser reads one value there: retail opened
one in every reading up to 45 ms of the first run and two at 40 ms in the second; ours opened more than one in one reading of three at 30 ms, [6, 6, 4], and at 45 ms, [6, 4]. That is open (F370 of
the list of the next release), not declared. At 30 ms the retail reference itself read [6, 4] once (run 51676694055, job 159742711562), cause not measured, so the control
accepts that reading too, and ours is held to the IPv6 connection alone or to what the retail browser of the same run opened: never a connection
it did not open. In this lab the whole leg that leaves the proxies is delayed, so a DoH server far from the exit while the site is near is not measured here.

Needs root, netem, the engine under test (INVPW_BINARY_PATH) and the retail build (INVPW_RETAIL_FIREFOX); a missing one is red, never a skip.
"""
from __future__ import annotations

import contextlib

import pytest

from _stock_twin import BrokenControl

import _dualstack_lab as lab
import _dualstack_matrix as matrix
import _dualstack_proxies as proxies
import test_dualstack_matrix_e2e as e2e

pytestmark = pytest.mark.e2e

DIRECT = matrix.Reference("cli46", "dual-only")


def _proxy_cell():
    road = matrix.NO_UDP_V6_ROAD
    return matrix.Cell("f94-proxy", "proxy", "clipx", road=road, workload="dual-only", prefs=matrix._ours_proxy_prefs(), ref_family=DIRECT,
                       ref_outcome=matrix.retail_through("dual-only", road), expect_v6=matrix.road_expects_v6(road, DIRECT), checks=("declaration", "atyp", "doh"))


@contextlib.contextmanager
def _netem(net, milliseconds, keep=()):
    """Delays what leaves every interface of the namespace ``net`` but ``lo`` and ``keep``."""
    ns = lab.namespace_name(net)
    skipped = " ".join(("lo",) + tuple(keep))
    script = 'set -e; for d in $(ls /sys/class/net); do case " %s " in *" $d "*) ;; *) tc qdisc %s dev "$d" root%s ;; esac; done'
    lab.run(["ip", "netns", "exec", ns, "sh", "-c", script % (skipped, "add", " netem delay %dms" % milliseconds)])
    try:
        yield
    finally:
        lab.run(["ip", "netns", "exec", ns, "sh", "-c", script % (skipped, "del", "")])


@contextlib.contextmanager
def _silent_ipv6_site():
    """The site's IPv6 address drops every TCP segment that reaches it: a connection to it gets no answer at all."""
    rule = ["ip", "netns", "exec", lab.server_ns(), "ip6tables", "-w"]
    match = ["INPUT", "-d", lab.SITE6, "-p", "tcp", "-j", "DROP"]
    lab.run(rule + ["-I"] + match)
    try:
        yield
    finally:
        lab.run(rule + ["-D"] + match)


class _World:
    def __init__(self, world, models):
        self.world, self.models = world, models

    def retail_direct(self, label):
        world = self.world
        case = matrix.build_reference_case(DIRECT, world.ports, str(world.ca_bundle), str(world.services_log), [str(p) for p in world.proxy_logs], e2e.machine_resolver(world))
        if e2e.returns_reference(DIRECT):
            case["profile_model"] = str(self.models["retail"].directory)
        return self._families(e2e.execute(world, e2e._run_name(label), DIRECT.executor, "retail", case, e2e._net(world, DIRECT.net), [], watch=False,
                                          observed=matrix.observed_by_the_control(DIRECT.executor, None, DIRECT.workload)))

    def ours_behind_the_proxy(self, label):
        world, cell = self.world, _proxy_cell()
        case = matrix.build_case(cell, world.ports, str(world.ca_bundle), str(world.geoip), str(world.services_log), platform=world.platform,
                                 proxy_logs=[str(p) for p in world.proxy_logs], resolver=e2e.machine_resolver(world))
        if e2e.returns_cell(cell):
            case["profile_model"] = str(self.models["ours"].directory)
        return self._families(e2e.execute(world, e2e._run_name(label), cell.executor, cell.side, case, e2e._net(world, cell.net), [cell.road], watch=True,
                                          observed=matrix.observed_by_the_control(cell.executor, cell.road, cell.workload)))

    @staticmethod
    def _families(data):
        assert data.record.get("errors") == [], data.record.get("errors")
        rows = sorted((r for r in data.site_log if r.get("service") == "site" and r.get("event") == "accept"), key=lambda r: int(r.get("seq", 0)))
        return [r.get("family") for r in rows]


@pytest.fixture(scope="module")
def f94(tmp_path_factory):
    missing = e2e._inputs_missing()
    assert not missing, missing
    catalogue = matrix.cells_catalogue
    # The delays of Happy Eyeballs stay those of Firefox: they are what this file measures.
    kept = {matrix.RESOLUTION_DELAY_PREF: "the default of Firefox", matrix.ATTEMPT_DELAY_PREF: "the default of Firefox"}
    with pytest.MonkeyPatch.context() as patch, contextlib.ExitStack() as stack:
        patch.setattr(matrix, "cells_catalogue", lambda: tuple(catalogue()) + (_proxy_cell(),))
        patch.setattr(matrix, "clock_choice", lambda *a, **k: ({}, dict(kept)))
        world = e2e.build_world(stack, tmp_path_factory.mktemp("f94-" + lab.ns_prefix()), lambda text: print(text, flush=True))
        models = {side: e2e.make_model(world, side) for side in ("retail", "ours")}
        for side, model in models.items():
            assert not model.problem, (side, model.problem)
        yield _World(world, models)


def test_a_proxy_30_ms_away_adds_no_connection_the_retail_browser_does_not_make(f94):
    with _netem("clipx", 30):
        ours = f94.ours_behind_the_proxy("ours-proxy-30")
    with _netem("cli46", 30):
        retail = f94.retail_direct("retail-direct-30")
    if retail not in ([6], [6, 4]):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the retail browser at that distance opens the IPv6 connection, at most with a second one over IPv4 after it: %s" % retail)
    assert ours in ([6], retail), "connections the site accepted: ours behind the proxy %s, retail at that distance %s" % (ours, retail)


def _far_site(world, milliseconds):
    """What a site ``milliseconds`` from the exit counts of each browser: ours behind the proxy, the retail browser at the exit. "px" is the namespace of the proxies; "lan0" is its leg to the browser, which stays near."""
    with _netem("px", milliseconds, keep=("lan0",)):
        ours = world.ours_behind_the_proxy("ours-far-site-%d" % milliseconds)
    with _netem("cli46", milliseconds):
        retail = world.retail_direct("retail-far-site-%d" % milliseconds)
    return ours, retail


def test_a_site_60_ms_from_the_exit_gets_the_connections_of_the_retail_browser_at_the_exit(f94):
    ours, retail = _far_site(f94, 60)
    assert sorted(retail) == [4, 6], "the retail browser at that distance opens both: %s" % retail
    assert sorted(ours) == sorted(retail), "ours behind the proxy %s, retail at that distance %s" % (ours, retail)


def test_a_site_whose_ipv6_is_silent_at_the_exit_opens_over_ipv4(f94):
    with _silent_ipv6_site():
        ours = f94.ours_behind_the_proxy("ours-silent-ipv6")
    assert ours == [4], ours
