"""F94: behind a SOCKS5 proxy the delay between two Happy Eyeballs attempts counts the cost of the tunnel of that proxy.

The timer of the second attempt runs from the start of the first, so behind a proxy it counts the tunnel: with the delay of Firefox alone, a site that
answers at once for the retail browser at the exit is still unanswered when the timer fires, and the site sees a second connection that no retail
browser makes. The site's log counts the connections accepted, by family, in the dual-stack lab of Linux (``_dualstack_lab.py``), with ``netem`` for
the distance. Red on the engines up to the candidate 51481304390: the first cell read two connections, IPv6 and IPv4.

The second cell holds the declared limit (FEATURE.md of network/doh in the series): a site farther from the exit than the delay of Firefox gets one
connection here where the retail browser at the exit opens two. It is red if that changes, either way.

Needs root, netem, the engine under test (INVPW_BINARY_PATH) and the retail build (INVPW_RETAIL_FIREFOX); a missing one is red, never a skip.
"""
from __future__ import annotations

import contextlib

import pytest

import _dualstack_lab as lab
import _dualstack_matrix as matrix
import _dualstack_proxies as proxies
import test_dualstack_matrix_e2e as e2e

pytestmark = pytest.mark.e2e

DIRECT = matrix.Reference("cli46", "dual-only")


def _proxy_cell():
    road = matrix.road(proxies.SOCKS5, proxies.V6FIRST, proxies.UDP_NONE, klass="tunnel-cost")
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
    assert retail == [6], retail
    assert ours == retail, "connections the site accepted: ours behind the proxy %s, retail at that distance %s" % (ours, retail)


def test_a_site_60_ms_from_the_exit_gets_one_connection_where_retail_at_the_exit_opens_two(f94):
    # "px" is the namespace of the proxies; "lan0" is its leg to the browser, which stays near.
    with _netem("px", 60, keep=("lan0",)):
        ours = f94.ours_behind_the_proxy("ours-far-site")
    with _netem("cli46", 60):
        retail = f94.retail_direct("retail-far-site")
    assert sorted(retail) == [4, 6], "the retail browser at that distance opens both: %s" % retail
    assert ours == [6], "the declared limit of network/doh: one connection, over IPv6; read %s" % ours


def test_a_site_whose_ipv6_is_silent_at_the_exit_opens_over_ipv4(f94):
    with _silent_ipv6_site():
        ours = f94.ours_behind_the_proxy("ours-silent-ipv6")
    assert ours == [4], ours
