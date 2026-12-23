"""Probe (not part of the suite): which part of the bench makes the page of the row print-after-load read visibilityState 'hidden' in ours. The bench's own Road, direct."""
import os, pathlib, sys, tempfile, time
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

import _broken_sites as bench

ROW, WAY, READINGS = bench.ROWS["print-after-load"], "print-timer", 6


class NoRetail:
    """In the place of the retail session: nothing else is running beside our browser."""

    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def beacons(reading):
    return " ".join(q[3][4:] for q in reading.get("requests", []) if q[3].startswith("/ev/"))


def run(name, retail_beside, retail_reads):
    real = bench.CellRetailSession
    if not retail_beside:
        bench.CellRetailSession = NoRetail
    road = bench.Road("direct", os.environ["FF"], pathlib.Path(tempfile.mkdtemp(prefix="probe-print-bank-")))
    count = Counter()
    try:
        road.repeating = ROW.name
        for n in range(READINGS):
            try:
                if retail_reads:
                    print("READING", name, n, "retail", beacons(road.theirs(ROW, WAY, n)), flush=True)
                got = beacons(road.ours(ROW, WAY, n))
                time.sleep(3)
                host = road.addresses(ROW, WAY, n)[0]
                print("READING", name, n, "ours", got, "| 3s after the close:", " ".join(sorted(q[3][4:] for q in road.sites.seen(host, 0) if q[3].startswith("/ev/"))), flush=True)
            except Exception as error:      # noqa: BLE001
                got = "error-%s" % str(error).splitlines()[0][:200]
                print("READING", name, n, got, flush=True)
            count["hidden" if "visibility-hidden" in got else "other"] += 1
    finally:
        road.close()
        bench.CellRetailSession = real
    print("TOTAL", name, dict(count), flush=True)


run("ours-alone", False, False)
run("retail-open-and-idle", True, False)
run("retail-reads-first", True, True)
