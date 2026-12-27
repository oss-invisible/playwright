"""The text bytes a page reads (tests/page_bytes_probe.js of the candidate's wrapper): ours on this runner and, where a retail Firefox is given, retail's.

    python scripts/text_proof/page_bytes.py <cand-wrapper> <out directory>

The page, the persona and the two launchers are those of test_the_bytes_a_page_reads_are_the_reference_of_the_system. INVPW_RETAIL_FIREFOX, when set, adds
one launch of the retail that is thrown away and the launches that count. Every launch is written whole to the out directory as soon as it ends.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path


def main() -> None:
    wrapper, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(wrapper / "tests"))
    import _page_bytes as pb
    import _page_bytes_stock as stock
    import test_software_compositing_is_declared_e2e as test

    probe = (wrapper / "tests" / "page_bytes_probe.js").read_text(encoding="utf-8")
    # The scenes that draw no WebGL and no WebGPU: for the case in which the whole probe does not end on this runner.
    head = "async function scene(k, fn) {"
    assert probe.count(head) == 1, "the probe has no scene()"
    light = probe.replace(head, head + " if (!/^(env|c2d|dom)/.test(k)) return;")
    keys = pb.HOST_TEXT_KEYS

    def show(label: str, values: dict) -> None:
        (out / (label + ".json")).write_text(json.dumps(values), encoding="utf-8")
        for key in keys:
            value = values.get(key) or {}
            print("%-10s %-30s %s %s" % (label, key, value.get("h", value.get("s", "MISSING"))[:40], value.get("n", "")), flush=True)

    server, url = test._a_page_server("<!doctype html><meta charset=utf-8><title>probe</title><body></body>")
    ours, retail = [], []
    try:
        ours.append(stock.ours_launch(os.environ["FF"], probe, url, test.LAUNCH_REFERENCE))
        show("ours", ours[0])
        binary = os.environ.get("INVPW_RETAIL_FIREFOX")
        if binary:
            for name, expression in (("whole", probe), ("light", light)):
                try:
                    show("retail-cold", stock.stock_launch(binary, expression, url))
                    for i in (1, 2):
                        retail.append(stock.stock_launch(binary, expression, url))
                        show("retail-%d" % i, retail[-1])
                    print("retail read with the %s probe" % name, flush=True)
                    break
                except Exception:
                    print("retail with the %s probe failed:\n%s" % (name, traceback.format_exc()[-1500:]), flush=True)
    finally:
        server.shutdown()
    for key in keys:
        theirs = [pb.comparable(key, launch.get(key)) for launch in retail]
        mine = pb.comparable(key, ours[0].get(key))
        print("VERDICT %-30s %s" % (key, "no retail" if not theirs else "retail-unstable" if theirs[0] != theirs[-1] else
                                    "SAME" if mine == theirs[0] else "DIFF"), flush=True)


if __name__ == "__main__":
    main()
