"""PROBE, never merged: the WebGL scenes of page_bytes_probe.js on one machine, in one job: stock Firefox 159.0 against ours with
`zoom.stealth.webgl.interpolator_noise` off (expected: the same bytes), then ours with the noise on, two launches of two reads each
(expected: the same bytes, which are the new reference)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

SCENES = ["gl%d.%s" % (v, s) for v in (1, 2) for s in ("blend", "math.highp", "math.mediump", "triangle", "texture.linear", "texture.mip", "texture.nearest")]
SCENES.append("gl2.float_target")


def test_probe_the_webgl_scenes_against_stock_and_twice_with_the_noise(firefox_binary, capsys):
    import _page_bytes as pb
    import _page_bytes_stock as st
    import _retail_reference
    import test_software_compositing_is_declared_e2e as sw
    from invisible_playwright import InvisiblePlaywright

    expression = (Path(__file__).resolve().parent / "page_bytes_probe.js").read_text(encoding="utf-8")
    server, url = sw._a_page_server("<!doctype html><meta charset=utf-8><title>probe</title><body></body>")
    try:
        stock = st.stock_launches(_retail_reference.retail_executable(), expression, url)
        off = st.ours_launch(firefox_binary, expression, url, sw.LAUNCH_REFERENCE, st.OURS_RAW_PREFS)
        on = []
        for _ in range(2):
            with InvisiblePlaywright(binary_path=firefox_binary, **sw.LAUNCH_REFERENCE) as browser:
                for _ in range(2):
                    page = browser.new_page()
                    page.goto(url, wait_until="load", timeout=60000)
                    on.append(page.evaluate(expression))
                    page.close()
    finally:
        server.shutdown()

    keys = sorted(k for k in set(off) | set(stock[0]) | set(on[0]) if any(k.startswith(s + ".") for s in SCENES))

    def same(a, b, key):
        return pb.comparable(key, a.get(key)) == pb.comparable(key, b.get(key))

    def pixels(a, b, key):
        va, vb = a.get(key) or {}, b.get(key) or {}
        if "b64" not in va or "b64" not in vb or "bpp" not in va:
            return "-"
        x, y, n = base64.b64decode(va["b64"]), base64.b64decode(vb["b64"]), va["bpp"]
        return "%d of %d" % (sum(x[i:i + n] != y[i:i + n] for i in range(0, max(len(x), len(y)), n)), len(x) // n)

    problems, lines, record = [], [], {"keys": {}, "pngs": {}}
    for k in keys:
        if not same(stock[0], stock[1], k):
            problems.append("%s: stock is not stable" % k)
        if not same(off, stock[0], k):
            problems.append("%s: noise off differs from stock, pixels %s" % (k, pixels(off, stock[0], k)))
        if not all(same(on[0], o, k) for o in on[1:]):
            problems.append("%s: noise on is not the same on two launches and two reads" % k)
        lines.append("%s | off==stock %s (pixels differing %s) | on==off %s (pixels differing %s)"
                     % (k, same(off, stock[0], k), pixels(off, stock[0], k), same(on[0], off, k), pixels(on[0], off, k)))
        if on[0].get(k) is not None:
            if pb.is_png_key(k):
                record["pngs"][k] = pb.png_entry(on[0][k])
            else:
                record["keys"][k] = pb.ident(on[0][k])
    with capsys.disabled():
        print("\nRENDERER %r / %r" % ((off.get("gl1.param.RENDERER") or {}).get("s"), (stock[0].get("gl1.param.RENDERER") or {}).get("s")))
        print("\n".join(lines))
        print("RECORD-BEGIN %s\n%s\nRECORD-END" % (sw.OS_NAME, json.dumps(record, sort_keys=True)))
        print("PROBLEMS %d\n%s" % (len(problems), "\n".join(problems)))
    assert keys and not problems, "\n".join(problems)
