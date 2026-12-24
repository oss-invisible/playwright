"""Probe: does Page.go_back after a page of another site ever do nothing, and what does the parent's session history log say then?

Usage: probe.py ENGINE ROUNDS ARM...   arms: same (as the test), noclick, clicknav (go_back after a click that navigated),
nobf (the page gone back to cannot enter the back/forward cache).
"""
import collections
import glob
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.getcwd(), "tests"))
from _fission_frames import Sites, launch, new_page  # noqa: E402

CACHEABLE = [("Cache-Control", "max-age=0")]
PAGE = "<!doctype html><meta charset=utf-8><body style='margin:0;height:2000px'>text"
KEYS = ("HistoryGo(", "Same epoch", "Set epoch", "Dropping HistoryGo", "Aborting GotoIndex", "Invalid index", "LoadEntry(", "ChildSHistory::Go")


def lines_of(prefix, offsets):
    """The new lines of every log file since the last call."""
    found = []
    for path in sorted(glob.glob(prefix + "*")):
        with open(path, errors="replace") as log:
            log.seek(offsets.get(path, 0))
            found += [(os.path.basename(path), line.rstrip()) for line in log if any(k in line for k in KEYS)]
            offsets[path] = log.tell()
    return found


def arm_run(engine, arm, rounds):
    prefix = os.path.join(tempfile.mkdtemp(prefix="goback-"), "sh")
    os.environ["MOZ_LOG"] = "timestamp,sync,SessionHistory:5,nsSHistory:5"
    os.environ["MOZ_LOG_FILE"] = prefix + "-%PID"
    offsets, tally, shown = {}, collections.Counter(), 0
    start = time.time()
    with Sites() as sites:
        back = PAGE + ("<script>addEventListener('unload', () => {})</script>" if arm == "nobf" else "")
        link = back + "<a href='%s' style='position:fixed;left:0;top:0;width:300px;height:300px'>go</a>"
        sites.route("B", "/child", "<!doctype html>child", headers=CACHEABLE)
        sites.route("C", "/framed", lambda h: PAGE + "<iframe src='%s'></iframe>" % sites.url("B", "/child"), headers=CACHEABLE)
        sites.route("A", "/plain", lambda h: link % sites.url("C", "/framed") if arm == "clicknav" else back, headers=CACHEABLE)
        with launch(os.environ.get("INVPW_BINARY_PATH") or None) as browser:
            context, page = new_page(browser)
            for i in range(rounds):
                try:
                    page.goto(sites.url("A", "/plain"), wait_until="load")
                    if arm == "clicknav":
                        page.mouse.click(100, 100)
                        page.wait_for_url("**/framed", wait_until="load")
                    else:
                        page.goto(sites.url("C", "/framed"), wait_until="load")
                    lines_of(prefix, offsets)
                    page.go_back(wait_until="load", timeout=10000)
                    tally["ok"] += 1
                    dropped = [l for l in lines_of(prefix, offsets) if "Aborting GotoIndex" in l[1] or "Dropping HistoryGo" in l[1]]
                    if dropped:
                        tally["ok_with_drop_line"] += 1
                    if arm != "noclick":
                        page.mouse.click(100 + (i % 7) * 20, 400)
                except Exception as error:
                    tally["failed"] += 1
                    new = lines_of(prefix, offsets)
                    tally["failed_with_drop_line"] += any("Aborting GotoIndex" in l or "Dropping HistoryGo" in l for _, l in new)
                    print("FAIL %s %s round=%d url=%s %s" % (engine, arm, i, page.url, str(error)[:300].replace("\n", " | ")))
                    if shown < 5:
                        shown += 1
                        for name, line in new[-25:]:
                            print("  LOG %s %s" % (name, line[:220]))
                    sys.stdout.flush()
                if i % 50 == 49:
                    print("PROGRESS %s %s %d %s %.0fs" % (engine, arm, i + 1, dict(tally), time.time() - start), flush=True)
    print("SUMMARY %s %s rounds=%d %s logs=%d %.0fs" % (engine, arm, rounds, dict(tally), len(offsets), time.time() - start), flush=True)


if __name__ == "__main__":
    for name in sys.argv[3:]:
        try:
            arm_run(sys.argv[1], name, int(sys.argv[2]))
        except Exception as error:
            print("ERROR %s %s %s: %s" % (sys.argv[1], name, type(error).__name__, str(error)[:400]), flush=True)
