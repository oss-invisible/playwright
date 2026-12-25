"""Temporary, never merged: a few pages on four arms in turn on one machine: retail, the published 77, firefox-78, the engine of the round."""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

import run

PAGES = [
    "/webrtc/RTCIceTransport.html?rest",
    "/fetch/api/redirect/redirect-keepalive.https.any.html",
    "/content-security-policy/img-src/img-src-none-blocks-css-background-image.html",
    "/resource-timing/object-not-found-after-TAO-cross-origin-redirect.html",
    "/fetch/fetch-later/quota/cross-origin-iframe/multiple-iframes.https.window.html",
    "/fetch/fetch-later/quota/cross-origin-iframe/small-payload.https.window.html",
    "/resource-timing/interim-response-times.html",
]
ARMS = ("retail", "v77", "v78", "d1")


def main() -> int:
    parser = argparse.ArgumentParser()
    for name in ("wpt", "manifest", "venv", "out"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--v77", required=True)
    parser.add_argument("--v78", required=True)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--passes", required=True, type=int)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    system = platform.system().lower()
    tests, _ = run.manifest_tests(json.loads(args.manifest.read_text(encoding="utf-8")), run.folders.run_folders())
    by_url = {test["url"]: test for test in tests}
    mine = [by_url[url] for url in PAGES]
    listing = {arm: subprocess.run([python, "-c", "from importlib.metadata import version as v; import invisible_core, pathlib, json; "
                                    "print(v('invisible-playwright'), v('invisible-core'), json.loads(pathlib.Path(invisible_core.__file__).with_name('seal.json').read_text())['tag'])"],
                                   check=True, capture_output=True, text=True, env=run.published_environment()).stdout.strip()
               for arm, python in (("v77", args.v77), ("v78", args.v78))}
    print(f"arms: {listing}", flush=True)
    (args.out / f"arms-{args.shard}.json").write_text(json.dumps(listing), encoding="utf-8")

    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / f"server-{args.shard}.log"), \
            open(args.out / f"results-{args.shard}.jsonl", "w", encoding="utf-8") as results:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        retail_seconds: dict = {}
        for number in range(args.passes):
            turn = (args.shard + number) % len(ARMS)
            for arm in ARMS[turn:] + ARMS[:turn]:
                if arm in ("v77", "v78"):
                    run.PUBLISHED = getattr(args, arm)
                side = {"retail": "retail", "d1": "ours"}.get(arm, "published")

                def record(url, seconds, report, outcome, arm=arm):
                    results.write(json.dumps({"side": arm, "shard": args.shard, "pass": number, "url": url, "seconds": round(seconds, 2),
                                              "report": report, "outcome": outcome}) + "\n")
                    results.flush()
                    if arm == "retail" and report is not None:
                        retail_seconds.setdefault(url, seconds)

                run.one_pass(side, mine, trust_model, dpr, reports, record, retail_seconds)
                print(f"pass {number} {arm} done", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
