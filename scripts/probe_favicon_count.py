"""Probe (not part of the suite): how often /favicon.ico of broken-gzip reaches the server through the HTTP proxy, 20 readings per column, no profiler. Columns: retail, ours, ours' binary with no Juggler client, stock Playwright.

Criterion, written before any number: a column is "under retail" when its count is lower and the two-sided Fisher p is < SHARE_P (0.001) of the bench."""
import os, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))

import _broken_sites as sites  # noqa: E402

sites.LINGER_S = 5.0
OURS = os.environ["FF"]

ROW = sites.ROWS["broken-gzip"]
NAME = os.environ["PROBE_ROAD"]
READINGS = 20
FAVICON = (("https", "site", "GET", "/favicon.ico"),)

_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    return _settle(self, row, host, read, poke, since, expect or FAVICON)


sites.Road.settle = settle

road = sites.Road(NAME, OURS, Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = ROW.name


TALLY = {}


def reading(label, run, again):
    since = road.sites.mark()
    host = road.addresses(ROW, "goto-load", again)[0]
    failed = ""
    began = time.time()
    try:
        run(ROW, "goto-load", again)
    except Exception as error:  # noqa: BLE001
        failed = " raised %r" % error
    time.sleep(1)
    got = any(one[3] == "/favicon.ico" for one in road.sites.seen(host, since))
    asked, done = TALLY.get(label, (0, 0))
    if not failed:
        TALLY[label] = (asked + got, done + 1)
    print("READING column=%s n=%d began=%.3f took=%.1f asked=%s%s" % (label, again % READINGS, began, time.time() - began, got, failed), flush=True)


try:
    road.pair(False)
    key, (browser, retail_session) = road._pair
    nojuggler = sites.CellRetailSession(OURS, road._retail_prefs(False), {}, trust_model=road.model,
                                        session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
    nojuggler.__enter__()
    try:
        # one reading per column in turn, so a slow spell of the runner falls on the three of them
        for n in range(READINGS):
            reading("retail", road.theirs, n)
            reading("ours", road.ours, READINGS + n)
            road._pair = (key, (browser, nojuggler))
            try:
                reading("nojuggler", road.theirs, 2 * READINGS + n)
            finally:
                road._pair = (key, (browser, retail_session))
    finally:
        nojuggler.__exit__(None, None, None)
    road._close_pair()
    # stock Playwright is its own sync Playwright: it starts after ours is closed
    for n in range(READINGS):
        reading("stock", road.stock, 3 * READINGS + n)
finally:
    road.close()
    base = TALLY.get("retail", (0, 0))
    for label, (asked, done) in TALLY.items():
        line = "TOTAL column=%s favicon %d/%d" % (label, asked, done)
        if label != "retail" and done and base[1]:
            p = sites.fisher_exact(asked, done, base[0], base[1])
            line += " fisher_p_vs_retail=%.3g under_retail=%s" % (p, p < sites.SHARE_P and asked / done < base[0] / base[1])
        print(line, flush=True)
