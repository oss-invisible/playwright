"""The published arm of the frequency pages: ours as the package index has it, run by the python of an environment of its own.

run.py starts it once per pass with the profile it prepared. It reads one address per line, opens it as run.py opens a page of ours,
and answers one line: "ok", or the failure. It ends when its input ends.
"""
from __future__ import annotations

import sys

import idle_startup

from invisible_playwright import InvisiblePlaywright


def main(argv: list) -> int:
    profile, zone, language, seed = argv
    with idle_startup.logged(profile), InvisiblePlaywright(seed=int(seed), headless=True, humanize=False, show_cursor=False, profile_dir=profile, timezone=zone, locale=language) as context:
        open_page = context.pages[0] if context.pages else context.new_page()
        idle_startup.wait(profile)
        print("ready", flush=True)
        for line in sys.stdin:
            try:
                context.clear_cookies()
                page = context.new_page()
                open_page.close()
                open_page = page
                page.goto(line.strip(), wait_until="commit", timeout=30000)
                print("ok", flush=True)
            except Exception as failure:  # noqa: BLE001  the failure of one page is its outcome
                print(f"{type(failure).__name__}: {str(failure)[:300]}".replace("\r", " ").replace("\n", " "), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
