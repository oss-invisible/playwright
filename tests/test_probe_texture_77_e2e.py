"""PROBE, never merged: the five sampled or float WebGL keys of page_bytes_probe.js on the published engine 77, with the canvas readback noise
off and on. With it off the bytes are the ones the library of the engine samples; with it on they should be the ones of the reference."""
from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.e2e

KEYS = ["gl%d.texture.%s.readPixels" % (v, s) for v in (1, 2) for s in ("linear", "mip", "nearest")] + ["gl2.float_target.readPixels"]


def test_probe_the_texture_keys_of_the_published_engine(firefox_binary, capsys):
    import _page_bytes as pb
    import _page_bytes_stock as st
    import test_software_compositing_is_declared_e2e as sw

    expression = (Path(__file__).resolve().parent / "page_bytes_probe.js").read_text(encoding="utf-8")
    server, url = sw._a_page_server("<!doctype html><meta charset=utf-8><title>probe</title><body></body>")
    try:
        off = [st.ours_launch(firefox_binary, expression, url, sw.LAUNCH_REFERENCE, st.OURS_RAW_PREFS) for _ in range(2)]
        on = st.ours_launch(firefox_binary, expression, url, sw.LAUNCH_REFERENCE)
    finally:
        server.shutdown()
    with capsys.disabled():
        for k in KEYS:
            print("KEY %s off %s / %s on %s" % (k, pb.ident(off[0][k])["h"], pb.ident(off[1][k])["h"], pb.ident(on[k])["h"]))
    assert all(off[0].get(k) for k in KEYS)
