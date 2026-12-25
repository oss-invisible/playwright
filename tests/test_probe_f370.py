"""Probe F370 (never merged): the connections a site counts behind the proxy of the session at a distance, ours and retail Firefox at the exit, many readings of one case.

``F370_CASE`` is ``<proxy>:<place>:<milliseconds>``: ``socks`` | ``http``; ``farsite`` (the leg proxy -> site and DoH), ``farproxy`` (the leg browser -> proxy), ``dohfar`` (only what leaves the DoH server, the
site's IPv6 silent). The Firefox log of each run has the two modules ``nsHostResolver:4`` and ``nsSocketTransport:5`` only. Nothing is judged: the readings are printed and written."""
from __future__ import annotations

import collections
import contextlib
import dataclasses
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import _dualstack_lab as lab
import _dualstack_matrix as matrix
import _dualstack_proxies as proxies
import _probe_f370_times as times
import test_dualstack_matrix_e2e as e2e
import test_f94_tunnel_cost_e2e as f94

pytestmark = pytest.mark.e2e

CASE = os.environ.get("F370_CASE", "socks:farsite:30")
READINGS = int(os.environ.get("F370_N", "40"))
ARMS = os.environ.get("F370_ARMS", "ours,retail").split(",")
OUT = Path(os.environ.get("F370_OUT", "/tmp/f370-out"))
MODULES = "timestamp,sync,nsHostResolver:4,nsSocketTransport:5"
# "netem" (Linux): the kernel delays. "user": the fake proxy delays what it dials (ours) and, on Windows, a relay in front of the site delays the direct browser (retail).
DISTANCE = os.environ.get("F370_DISTANCE", "netem")


def _cell(proto):
    road = matrix.NO_UDP_V6_ROAD if proto == "socks" else matrix.road(proxies.HTTP, proxies.V6FIRST)
    return matrix.Cell("f370-proxy", "proxy", "clipx", road=road, workload="dual-only", prefs=matrix._ours_proxy_prefs(), ref_family=f94.DIRECT,
                       ref_outcome=matrix.retail_through("dual-only", road), expect_v6=matrix.road_expects_v6(road, f94.DIRECT), checks=("declaration", "atyp", "doh"))


def _direct_cell():
    base = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    return dataclasses.replace(base, id="f370-direct", workload="dual-only", ref_family=f94.DIRECT, checks=("declaration",))


def _kind(arm):
    return "ours" if arm.startswith("ours") else "retail"


@contextlib.contextmanager
def _netem_doh(milliseconds):
    """Delays only what leaves the server namespace with the address of the DoH server as its source."""
    script = ('set -e; for d in $(ls /sys/class/net); do [ "$d" = lo ] && continue; '
              'tc qdisc add dev "$d" root handle 1: prio bands 4 priomap 1 2 2 2 1 2 0 0 1 1 1 1 1 1 1 1; '
              'tc qdisc add dev "$d" parent 1:4 handle 40: netem delay %dms; '
              'tc filter add dev "$d" parent 1: protocol ip prio 1 u32 match ip src 192.0.2.53/32 flowid 1:4; '
              'tc filter add dev "$d" parent 1: protocol ipv6 prio 2 u32 match ip6 src 2001:db8:651::54/128 flowid 1:4; done') % milliseconds
    ns = ["ip", "netns", "exec", lab.server_ns(), "sh", "-c"]
    lab.run(ns + [script])
    try:
        yield
    finally:
        lab.run(ns + ['for d in $(ls /sys/class/net); do [ "$d" = lo ] || tc qdisc del dev "$d" root; done'])


@contextlib.contextmanager
def _distance(place, milliseconds, side):
    if DISTANCE == "user":
        assert place == "farsite"
        yield
    elif place == "farsite":
        with (f94._netem("px", milliseconds, keep=("lan0",)) if side == "ours" else f94._netem("cli46", milliseconds)):
            yield
    elif place == "farproxy":
        with f94._netem("clipx" if side == "ours" else "cli46", milliseconds):
            yield
    else:
        assert place == "dohfar", place
        with _netem_doh(milliseconds), f94._silent_ipv6_site():
            yield


def _reading(world, models, proto, side, label, relay_port=None):
    logs = OUT / "moz"
    logs.mkdir(parents=True, exist_ok=True)
    os.environ["MOZ_LOG"] = MODULES
    os.environ["MOZ_LOG_FILE"] = str(logs / (label + ".%PID.moz.log"))
    direct = side in ("retail", "oursd") and relay_port
    ports = dataclasses.replace(world.ports, site=relay_port) if direct else world.ports
    if _kind(side) == "retail":
        ref = matrix.retail_through("dual-only", _cell(proto).road) if side == "retailp" else f94.DIRECT
        case = matrix.build_reference_case(ref, ports, str(world.ca_bundle), str(world.services_log), [str(p) for p in world.proxy_logs], e2e.machine_resolver(world))
        if e2e.returns_reference(ref):
            case["profile_model"] = str(models["retail"].directory)
        data = e2e.execute(world, e2e._run_name(label), ref.executor, "retail", case, e2e._net(world, ref.net), [ref.road] if ref.road is not None else [], watch=False)
    else:
        cell = _direct_cell() if side == "oursd" else _cell(proto)
        case = matrix.build_case(cell, ports, str(world.ca_bundle), str(world.geoip), str(world.services_log), platform=world.platform,
                                 proxy_logs=[str(p) for p in world.proxy_logs], resolver=e2e.machine_resolver(world))
        if e2e.returns_cell(cell):
            case["profile_model"] = str(models["ours"].directory)
        data = e2e.execute(world, e2e._run_name(label), cell.executor, cell.side, case, e2e._net(world, cell.net), [cell.road] if cell.road is not None else [], watch=True)
    for path in logs.glob(label + ".*"):
        if not path.name.endswith(".gz"):
            with open(path, "rb") as source, gzip.open(str(path) + ".gz", "wb") as target:
                shutil.copyfileobj(source, target)
            path.unlink()
    rows = sorted((r for r in data.site_log if r.get("service") == "site" and r.get("event") == "accept"), key=lambda r: int(r.get("seq", 0)))
    return rows, data.record.get("errors"), (relay_port if direct else rows[0].get("port") if rows else None)


@pytest.fixture(scope="module")
def world_of_the_case(tmp_path_factory):
    missing = e2e._inputs_missing()
    assert not missing, missing
    proto = CASE.split(":")[0]
    catalogue = matrix.cells_catalogue
    kept = {matrix.RESOLUTION_DELAY_PREF: "the default of Firefox", matrix.ATTEMPT_DELAY_PREF: "the default of Firefox"}
    with pytest.MonkeyPatch.context() as patch, contextlib.ExitStack() as stack:
        extra = (_cell(proto), _direct_cell())
        patch.setattr(matrix, "cells_catalogue", lambda: tuple(catalogue()) + extra)
        patch.setattr(matrix, "clock_choice", lambda *a, **k: ({}, dict(kept)))
        if DISTANCE == "user" and ("ours" in ARMS or "retailp" in ARMS):
            patch.setenv("F370_PROXY_DELAY_MS", CASE.split(":")[2])      # the proxies are a process of the lab and inherit it
        world = e2e.build_world(stack, tmp_path_factory.mktemp("f370-" + lab.ns_prefix()), lambda text: print(text, flush=True))
        relay_port = None
        if DISTANCE == "user" and ("retail" in ARMS or "oursd" in ARMS):
            assert sys.platform == "win32", "the relay of the direct browser is the Windows one"
            relay = subprocess.Popen([sys.executable, str(Path(__file__).with_name("_probe_f370_relay.py")), str(world.ports.site), CASE.split(":")[2]],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=dict(os.environ, F370_TRACE=str(OUT / "relay.jsonl")))
            stack.callback(relay.wait, 15)
            stack.callback(relay.stdin.close)
            relay_port = int(relay.stdout.readline())
        models = {}
        for side in sorted({_kind(arm) for arm in ARMS}):
            direct = world.ports
            if side == "retail" and relay_port:
                world.ports = dataclasses.replace(direct, site=relay_port)
            models[side] = e2e.make_model(world, side)
            world.ports = direct
        for side, model in models.items():
            assert not model.problem, (side, model.problem)
        yield world, models, relay_port


def test_probe_f370(world_of_the_case):
    world, models, relay_port = world_of_the_case
    proto, place, milliseconds = CASE.split(":")
    milliseconds = int(milliseconds)
    OUT.mkdir(parents=True, exist_ok=True)
    seen = {side: collections.Counter() for side in ARMS}
    bad = collections.Counter()
    with open(OUT / "readings.jsonl", "a", encoding="utf-8") as out:
        for index in range(READINGS):
            for side in ARMS:
                label = "%s-%s-%s-%d-%02d" % (side, proto, place, milliseconds, index)
                began = time.time() * 1000
                with _distance(place, milliseconds, side):
                    rows, errors, port = _reading(world, models, proto, side, label, relay_port)
                ended = time.time() * 1000
                families = [r.get("family") for r in rows]
                got = times.summary(times.reading(str(OUT), label, port), port) if port else None
                if len(rows) > 1:
                    print("F370TWO side=%s label=%s times=%s" % (side, label, json.dumps(got)), flush=True)
                else:
                    for path in (OUT / "moz").glob(label + ".*"):
                        path.unlink()
                if errors:
                    bad[side] += 1
                    print("F370ERR", label, str(errors)[:600], flush=True)
                else:
                    seen[side]["-".join(str(f) for f in families) or "none"] += 1
                out.write(json.dumps({"label": label, "side": side, "case": CASE, "rows": rows, "errors": errors, "times": got, "span": [round(began), round(ended)]}, default=str) + "\n")
                out.flush()
    for side in ARMS:
        total = sum(seen[side].values())
        second = sum(n for key, n in seen[side].items() if "-" in key)
        print("F370SUM case=%s engine=%s side=%s readings=%d second=%d errors=%d dist=%s" % (CASE, os.environ.get("F370_ENGINE", "?"), side, total, second, bad[side], dict(seen[side])), flush=True)
    assert sum(sum(c.values()) for c in seen.values()), "no reading at all"
