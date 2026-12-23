"""Probe (not part of the suite): Gecko profile of the parent and content main threads while broken-gzip loads through the HTTP proxy, four columns (retail, ours, ours with no Juggler client, stock Playwright). One profile per browser, five readings each."""
import os, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, "tests")
work = Path(tempfile.mkdtemp(prefix="probe-", dir=os.environ.get("RUNNER_TEMP")))
OUT = Path(os.environ["PROFILE_DIR"])
OUT.mkdir(parents=True, exist_ok=True)

import _broken_sites as sites  # noqa: E402
import invisible_core.environment as engine_env  # noqa: E402

PROFILER = {
    "MOZ_PROFILER_STARTUP": "1",
    "MOZ_PROFILER_STARTUP_FEATURES": "js,stackwalk,leaf,cpu,ipcmessages",
    "MOZ_PROFILER_STARTUP_FILTERS": "GeckoMain",
    "MOZ_PROFILER_STARTUP_INTERVAL": "1",
    "MOZ_PROFILER_STARTUP_ENTRIES": "48000000",
}


class profiled:
    """The profiler's variables while one browser starts; the browser writes its profile when it quits."""

    def __init__(self, column):
        self.column = column

    def __enter__(self):
        os.environ.update(PROFILER, MOZ_PROFILER_SHUTDOWN=str(OUT / (self.column + ".json")))

    def __exit__(self, *exc):
        for name in [*PROFILER, "MOZ_PROFILER_SHUTDOWN"]:
            os.environ.pop(name, None)


def starting(cls, column):
    enter = cls.__enter__

    def with_profiler(self, *a, **k):
        with profiled(column(self)):
            return enter(self, *a, **k)

    cls.__enter__ = with_profiler


# The core drops the MOZ_* of the host; the profiler's own are let through for this probe only.
_NAMES = ("MOZ_PROFILER_STARTUP", "MOZ_PROFILER_STARTUP_FEATURES", "MOZ_PROFILER_STARTUP_FILTERS", "MOZ_PROFILER_STARTUP_INTERVAL", "MOZ_PROFILER_STARTUP_ENTRIES", "MOZ_PROFILER_SHUTDOWN")
engine_env.MOZ_PASSED += _NAMES
engine_env.FAMILIES_PASSED += _NAMES
sites.LINGER_S = 5.0
OURS = os.environ["FF"]
starting(sites.CellRetailSession, lambda s: "nojuggler" if s.executable == OURS else "retail")
starting(sites.EndingPlaywright, lambda s: "ours")

ROW = sites.ROWS["broken-gzip"]
NAME = os.environ["PROBE_ROAD"]
READINGS = 5
FAVICON = (("https", "site", "GET", "/favicon.ico"),)

_settle = sites.Road.settle


def settle(self, row, host, read, poke, since, expect=()):
    return _settle(self, row, host, read, poke, since, expect or FAVICON)


sites.Road.settle = settle

road = sites.Road(NAME, OURS, Path(tempfile.mkdtemp(prefix="probe-road-", dir=work)))
road.repeating = ROW.name


def column(label, run, offset):
    asked = done = 0
    for again in range(offset, offset + READINGS):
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
        if not failed:
            done += 1
            asked += got
        print("READING column=%s host=%s began=%.3f took=%.1f asked=%s%s" % (label, host, began, time.time() - began, got, failed), flush=True)
    print("TOTAL column=%s favicon %d/%d" % (label, asked, done), flush=True)


try:
    column("retail", road.theirs, 0)
    key, (browser, retail_session) = road._pair
    # the retail browser quits as a user's does, right after its readings, so its profile is written before the ring buffer drops them
    retail_session.quit()
    column("ours", road.ours, 10)
    try:
        nojuggler = sites.CellRetailSession(OURS, road._retail_prefs(False), {}, trust_model=road.model,
                                            session_parameters={"pageLoadStrategy": "none", "unhandledPromptBehavior": "ignore"})
        nojuggler.__enter__()
        try:
            road._pair = (key, (browser, nojuggler))
            column("nojuggler", road.theirs, 20)
            nojuggler.quit()
        finally:
            road._pair = (key, (browser, retail_session))
            nojuggler.__exit__(None, None, None)
    except Exception as error:  # noqa: BLE001
        print("COLUMN nojuggler not possible: %r" % error, flush=True)
    road._close_pair()
    with profiled("stock"):
        column("stock", road.stock, 30)
finally:
    road.close()
    for one in sorted(OUT.iterdir()):
        print("PROFILE %s %d bytes" % (one.name, one.stat().st_size))
