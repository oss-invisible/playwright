"""How often a goto issued right after a goto that timed out, while the page was moving to another process, is aborted.

Argument ``count``: 100 attempts with nothing logged. Argument ``trace``: 50 attempts with the engine's navigation logs,
saved as evidence when one of them fails."""
import collections
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

from test_a_goto_during_a_change_of_process_is_not_aborted_e2e import GIVE_UP_AFTER_MS, LATE_S, Sites  # noqa: E402
from _evidence_on_failure import FailureEvidence  # noqa: E402

import invisible_playwright  # noqa: E402
from invisible_playwright import InvisiblePlaywright  # noqa: E402
from invisible_playwright.sync_api import TimeoutError as GaveUp  # noqa: E402

mode = sys.argv[1]
rounds = 20 if mode == "count" else 10
binary = os.environ.get("INVPW_BINARY_PATH")
launch = dict(seed=42, humanize=False, headless=True, **({"binary_path": binary} if binary else {}))


def attempts(context, sites):
    failed, gave_up, done = collections.Counter(), 0, 0
    for round_ in range(rounds):
        for after in GIVE_UP_AFTER_MS:
            key = "?n=%d-%d" % (round_, after)
            page = context.new_page()
            page.goto(sites.at("127.0.0.1", "/start" + key))
            try:
                page.goto(sites.at("localhost", "/late" + key), timeout=LATE_S * 1000 + after)
            except GaveUp:
                gave_up += 1
            target = sites.at("localhost", "/read" + key)
            try:
                response = page.goto(target)
                assert response.url == page.url == target
            except Exception as error:
                failed[after] += 1
                print("FAILED %s at %.3f: %s" % (key, time.time(), str(error).splitlines()[0]), flush=True)
            done += 1
            page.close()
    print("RESULT %s package=%s attempts=%d gave_up=%d failed=%d by_after=%s" % (
        mode, invisible_playwright.__file__.split("site-packages")[-1], done, gave_up, sum(failed.values()), dict(failed)))
    return sum(failed.values())


sites = Sites()
try:
    with FailureEvidence("goto-after-timeout-" + mode) as evidence:
        if mode == "trace":
            evidence.arm(moz_log="timestamp,DocumentChannel:5,ProcessIsolation:5,nsDocShell:4")
        with InvisiblePlaywright(**launch) as browser:
            if attempts(browser.new_context(), sites) and mode == "trace":
                raise RuntimeError("an attempt failed: keep the evidence")
except RuntimeError as kept:
    print(kept)
finally:
    sites.close()
