"""PROBE F94 (never merged): how many connections the site counts, ours and retail, with the same delay on the road: (a) direct on a network with netem, (b) behind a SOCKS5 proxy that dials at once, with netem on the leg from the client to the proxy."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

import pytest

import _dualstack_lab as lab
import _dualstack_matrix as matrix
import _dualstack_proxies as proxies
import test_dualstack_matrix_e2e as e2e

pytestmark = pytest.mark.e2e

DELAYS = (0, 60, 150)
REPEATS = 3
NET = "cli46"
FAMILY = matrix.Reference(NET, "dual-only")


def _road(delay):
    return matrix.road(proxies.SOCKS5, proxies.V6FIRST, proxies.UDP_NONE, klass="probe-delay-%d" % delay)


def _proxy_cell(delay):
    r = _road(delay)
    return matrix.Cell("f94-proxy-%d" % delay, "proxy", "clipx", road=r, workload="dual-only", prefs=matrix._ours_proxy_prefs(), ref_family=FAMILY, ref_outcome=matrix.retail_through("dual-only", r),
                       expect_v6=matrix.road_expects_v6(r, FAMILY), checks=("declaration", "atyp", "doh"))


def _direct_cell():
    return matrix.Cell("f94-direct", "direct", NET, workload="dual-only", ref_family=FAMILY, expect_v6=True)


@contextlib.contextmanager
def _netem(delay, net=NET):
    ns = lab.namespace_name(net)
    script = 'set -e; for d in $(ls /sys/class/net); do [ "$d" = lo ] || tc qdisc %s dev "$d" root%s; done'
    if delay:
        lab.run(["ip", "netns", "exec", ns, "sh", "-c", script % ("add", " netem delay %dms" % delay)])
    try:
        yield
    finally:
        if delay:
            lab.run(["ip", "netns", "exec", ns, "sh", "-c", script % ("del", "")])


def _summary(name, data):
    rows = sorted((r for r in data.site_log if r.get("service") == "site" and r.get("event") in ("accept", "request", "tls", "handshake")), key=lambda r: int(r.get("seq", 0)))
    accepts = [r for r in rows if r.get("event") == "accept"]
    out = {"run": name, "accept_families": [r.get("family") for r in accepts], "accepts": accepts, "events": [(r.get("event"), r.get("conn"), r.get("family"), r.get("host")) for r in rows],
           "visits": data.record.get("visits"), "errors": data.record.get("errors"), "proxy_log": [r for r in data.proxy_log][:60]}
    print("F94 %s accepts=%s errors=%s" % (name, out["accept_families"], out["errors"]), flush=True)
    return out


def test_probe_f94(tmp_path_factory, request, monkeypatch):
    missing = e2e._inputs_missing()
    assert not missing, missing
    probe_cells = [_proxy_cell(0), _direct_cell()]
    catalogue = matrix.cells_catalogue
    monkeypatch.setattr(matrix, "cells_catalogue", lambda: tuple(catalogue()) + tuple(probe_cells))
    kept = {matrix.RESOLUTION_DELAY_PREF: "probe: the default of Firefox", matrix.ATTEMPT_DELAY_PREF: "probe: the default of Firefox"}
    monkeypatch.setattr(matrix, "clock_choice", lambda *a, **k: ({}, dict(kept)))
    results = []
    with contextlib.ExitStack() as stack:
        world = e2e.build_world(stack, tmp_path_factory.mktemp("f94-" + lab.ns_prefix()), lambda text: print(text, flush=True))
        models = {side: e2e.make_model(world, side) for side in ("retail", "ours")}
        for side, model in models.items():
            assert not model.problem, (side, model.problem)

        def retail(ref, label):
            case = matrix.build_reference_case(ref, world.ports, str(world.ca_bundle), str(world.services_log), [str(p) for p in world.proxy_logs], e2e.machine_resolver(world))
            if e2e.returns_reference(ref):
                case["profile_model"] = str(models["retail"].directory)
            data = e2e.execute(world, e2e._run_name(label), ref.executor, "retail", case, e2e._net(world, ref.net), [ref.road] if ref.road is not None else [], watch=False,
                               observed=matrix.observed_by_the_control(ref.executor, ref.road, ref.workload))
            results.append(_summary(label, data))

        def ours(cell, label):
            case = matrix.build_case(cell, world.ports, str(world.ca_bundle), str(world.geoip), str(world.services_log), platform=world.platform, proxy_logs=[str(p) for p in world.proxy_logs],
                                     resolver=e2e.machine_resolver(world))
            if e2e.returns_cell(cell):
                case["profile_model"] = str(models["ours"].directory)
            data = e2e.execute(world, e2e._run_name(label), cell.executor, cell.side, case, e2e._net(world, cell.net), [cell.road] if cell.road is not None else [], watch=True,
                               observed=matrix.observed_by_the_control(cell.executor, cell.road, cell.workload))
            results.append(_summary(label, data))

        for repeat in range(REPEATS):
            for delay in DELAYS:
                cell = _proxy_cell(0)
                with _netem(delay, "clipx"):
                    ours(cell, "ours-proxy-%d-r%d" % (delay, repeat))
                    retail(cell.ref_outcome, "retail-proxy-%d-r%d" % (delay, repeat))
        for repeat in range(REPEATS):
            for delay in DELAYS:
                with _netem(delay):
                    retail(FAMILY, "retail-direct-%d-r%d" % (delay, repeat))
                    ours(_direct_cell(), "ours-direct-%d-r%d" % (delay, repeat))
    folder = Path(os.environ.get(matrix.REPORT_VARIABLE, "result/f94"))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "f94.json").write_text(json.dumps(results, indent=1, default=str), encoding="utf-8")
    for r in results:
        print("F94-TABLE %s %s" % (r["run"], r["accept_families"]))
