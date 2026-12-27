"""Probe (branch only, never merged): a few loads of the long page, each in a new window, with the Gecko profiler on from the start of the browser; the profile is written when the browser ends.

    python probe/arms/prof.py <directory>        with FF=<engine executable>, INVPW_RETAIL_FIREFOX
"""
import gzip
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tests"))
sys.path.insert(0, str(HERE))

INNER = [1920, 947]
LOADS = 12


def main(out_dir):
    import omni
    from run import Arm
    from test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e import _Site

    ff, out = os.environ["FF"], Path(out_dir)
    noactor = omni.copy_without(ff, os.path.join(tempfile.mkdtemp(prefix="invpw-prof-", dir=os.environ.get("RUNNER_TEMP")), "noactor"), "noactor")
    wanted = []
    same = os.environ.get("PROF_SAME") == "1"
    for name in os.environ.get("PROF_ARMS", "e es efr a b1").split():
        profile = out / ("%s.json" % name)
        os.environ.update(MOZ_PROFILER_STARTUP="1", MOZ_PROFILER_STARTUP_INTERVAL="1", MOZ_PROFILER_STARTUP_ENTRIES="8000000",
                          MOZ_PROFILER_STARTUP_FEATURES="js,stackwalk,cpu,ipcmessages,markersallthreads",
                          MOZ_PROFILER_STARTUP_FILTERS="GeckoMain,Compositor,Renderer,SocketThread,StyleThread,Vsync,Occlusion",
                          MOZ_PROFILER_SHUTDOWN=str(out / ("%s-%%p.json" % name)))
        try:
            with _Site() as site:
                arm = Arm(name, noactor if name[0] in "bmpq" else ff, INNER)
                try:
                    loads = [arm.load(site.url("/page"), same) for _ in range(LOADS)]
                finally:
                    arm.close()
            (out / ("%s.loads.json" % name)).write_text(json.dumps(loads), encoding="utf-8")
            written = sorted(out.glob("%s-*.json" % name), key=lambda f: f.stat().st_size)
            print("%s: profiles written %s" % (name, [(f.name, f.stat().st_size) for f in written]), flush=True)
            if written:
                written[-1].rename(profile)
                for other in written[:-1]:
                    other.unlink()
            size = profile.stat().st_size if profile.is_file() else 0
            print("%s: %d loads, profile %d bytes" % (name, len(loads), size), flush=True)
            if size:
                with open(profile, "rb") as source, gzip.open(str(profile) + ".gz", "wb") as packed:
                    shutil.copyfileobj(source, packed)
                profile.unlink()
            else:
                wanted.append(name)
        except Exception as exc:        # noqa: BLE001
            print("%s: %s: %s" % (name, type(exc).__name__, exc), flush=True)
            wanted.append(name)
    if wanted:
        raise SystemExit("FAIL no profile for %s" % wanted)


if __name__ == "__main__":
    main(sys.argv[1])
