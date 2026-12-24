# Study probe (never merged): how many connections the site sees per first visit of a new name, retail 159 (direct, and behind SOCKS5 with DoH) against ours behind SOCKS5.
import statistics
import time

import pytest

import _dualstack_cells as cells
import _proxy_lab as lab_of
from _proxy_lab import Lab, ours_page, retail_page, visit

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]
VISITS = 8
HE = "network.http.happy_eyeballs_enabled"


def _count(lab):
    seen = []
    original = lab._site.get_request

    def get_request():
        got = original()
        seen.append(time.perf_counter())
        return got

    lab._site.get_request = get_request
    return seen


def _arm(label, lab, seen, evaluate, pause, proxy):
    rows = []
    for _ in range(VISITS):
        before = len(seen)
        reading = visit(lab, evaluate, pause, proxy=proxy)
        time.sleep(2.0)    # study only: lets a connection made beside the fetch reach the site before the count
        rows.append((len(seen) - before, reading["tunnels"], reading.get("timing"), reading.get("error")))
    print("PROBE %-34s site connections %s; CONNECTs %s; dns %s; errors %d" % (
        label, [r[0] for r in rows], [r[1] for r in rows] if proxy is not None else "-",
        statistics.median(r[2]["dns"] for r in rows if r[2]), len([r for r in rows if r[3]])), flush=True)


def test_probe(tmp_path):
    lab = Lab(tmp_path, delay_s=0.06)
    seen = _count(lab)
    try:
        model = lab.trust_model()
        for label, happy in (("retail direct DoH, HE on", True), ("retail direct DoH, HE off", False)):
            with retail_page(lab, prefs={HE: happy}) as (evaluate, pause):
                _arm(label, lab, seen, evaluate, pause, None)
        for label, happy, local_names in (("retail socks5 DoH local, HE on", True, True), ("retail socks5 DoH local, HE off", False, True), ("retail socks5 DoH remote, HE on", True, False)):
            proxy = lab_of._start_proxy(lab, "socks5", "probe%d%d" % (happy, local_names))
            try:
                prefs = dict(cells.retail_road_prefs({"kind": "socks5", "host": "127.0.0.1", "port": proxy.port}), **{HE: happy, "network.proxy.socks5_remote_dns": not local_names})
                with retail_page(lab, prefs=prefs) as (evaluate, pause):
                    _arm(label, lab, seen, evaluate, pause, proxy)
            finally:
                proxy.stop()
        for label, extra in (("ours socks5, HE as the product", None), ("ours socks5, HE off", {HE: False})):
            where = tmp_path / ("ours-%d" % bool(extra))
            where.mkdir()
            with ours_page(lab, "socks5", model, where, extra_prefs=extra) as (evaluate, pause, proxy):
                _arm(label, lab, seen, evaluate, pause, proxy)
    finally:
        lab.close()
