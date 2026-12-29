"""A probe, never merged (F554). Pages c and d of probe/f554/pages_c.py in the build under test, three launches on a fresh runner.

    python probe/f554/more_pages.py --binary <browser> --page c|d --label <name>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pages_c  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", required=True)
    parser.add_argument("--page", required=True, choices=["c", "d"])
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    from invisible_playwright import InvisiblePlaywright

    url = pages_c.serve()
    for launch in (1, 2, 3):
        with InvisiblePlaywright(seed=42, binary_path=args.binary, headless=True, locale="en-US",
                                 timezone="America/New_York") as browser:
            page = browser.new_page()
            page.goto(url + args.page, wait_until="load", timeout=60_000)
            page.click("#go")
            page.wait_for_function("() => document.body.dataset.got", timeout=150_000)
            got = page.evaluate("() => document.body.dataset.got")
        print("ROW %s page %s launch %d %s" % (args.label, args.page, launch, json.dumps(json.loads(got))), flush=True)


if __name__ == "__main__":
    main()
