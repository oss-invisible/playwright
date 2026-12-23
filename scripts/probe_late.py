"""Probe (not part of the suite): does the print page left open go hidden by itself after a print, ours and retail, each on a name of its own."""
import os, pathlib, sys, tempfile, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

import _broken_sites as bench

ROW, WAY = bench.ROWS["print-after-load"], "print-timer"


def beacons(road, n, since=0):
    return " ".join(q[3][4:] for q in road.sites.seen(road.addresses(ROW, WAY, n)[0], since) if q[3].startswith("/ev/"))


road = bench.Road("direct", os.environ["FF"], pathlib.Path(tempfile.mkdtemp(prefix="probe-print-late-")))
try:
    road.repeating = ROW.name
    for n in range(1, 5):
        try:
            road.theirs(ROW, WAY, n)
            print("READING retail", n, "at once:", beacons(road, n), flush=True)
            time.sleep(8)
            print("READING retail", n, "8s later, page open:", beacons(road, n), flush=True)
            browser = road.pair(False)[0]
            context = browser.new_context()
            try:
                road._drive(context, context.new_page, ROW, WAY, n + 10, ())
                print("READING ours", n, "at once:", beacons(road, n + 10), flush=True)
                time.sleep(8)
                print("READING ours", n, "8s later, page open:", beacons(road, n + 10), flush=True)
            finally:
                context.close()
        except Exception as error:      # noqa: BLE001
            print("READING", n, "error", str(error).splitlines()[0][:200], flush=True)
finally:
    road.close()
