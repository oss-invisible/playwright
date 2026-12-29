"""A probe, never merged (F554). The two pages of probe/f554/pages.py in the build under test, three launches on a fresh runner:
the first is the first browser of this machine, the third is warm.

    python probe/f554/two_pages.py --binary <browser> --page a|b --label <name> [--log]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pages  # noqa: E402

MODULES = "timestamp,sync,cubeb:5,MediaTrackGraph:4,audioipc2_server::*:4,audioipc2_client::*:4"
LINE = re.compile(r"cubeb|wasapi|winmm|allback|STARTED|latency|StartAudio|Init|stream", re.I)


def clock(ms: float) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%H:%M:%S.%f")[:-3]


def one(binary: str, page_name: str, url: str, label: str, launch: int, log: bool) -> None:
    from invisible_playwright import InvisiblePlaywright

    folder = Path(tempfile.mkdtemp(prefix="f554-pages-"))
    if log:
        os.environ["MOZ_LOG"] = MODULES
        os.environ["MOZ_LOG_FILE"] = str(folder / "moz")
    with InvisiblePlaywright(seed=42, binary_path=binary, headless=True, locale="en-US",
                             timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(url + page_name, wait_until="load", timeout=60_000)
        page.wait_for_timeout(pages.WAIT[page_name] * 1000)
        page.click("#go")
        page.wait_for_function("() => document.body.dataset.got", timeout=60_000)
        got = json.loads(page.evaluate("() => document.body.dataset.got"))
    print("ROW %s page %s launch %d %s" % (label, page_name, launch,
          json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in got.items()})), flush=True)
    if log:
        marks = " ".join("%s=%s" % (k, clock(got[k])) for k in ("load", "click") if k in got)
        print("ROW %s page %s launch %d %s" % (label, page_name, launch, marks), flush=True)
        for path in sorted(folder.iterdir()):
            lines = [ln for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if LINE.search(ln)]
            print("LOG %s %d %s: %d lines" % (label, launch, path.name, len(lines)), flush=True)
            for line in lines[:120]:
                print("LOG %s %d %s| %s" % (label, launch, path.name, line[11:230]), flush=True)
    shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True)
    parser.add_argument("--page", required=True, choices=sorted(pages.PAGES))
    parser.add_argument("--label", required=True)
    parser.add_argument("--log", action="store_true")
    args = parser.parse_args()
    url = pages.serve()
    for launch in (1, 2, 3):
        one(args.binary, args.page, url, args.label, launch, args.log)


if __name__ == "__main__":
    main()
