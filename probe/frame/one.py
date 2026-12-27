"""Probe (branch only, never merged): one browser of one arm, frames of another site one after the other, and what the parent process said about its preallocated processes.

    python probe/frame/one.py <arm> <engine executable of the arm> <folder of the block> <parent URL>

The last line of stdout is ``ARM <json>``: the samples the page took and the counts of the log ``Process``.
"""
import json
import os
import re
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "tests"))

INNER = [1920, 947]
SITE = re.compile(r"webIsolated=http://127\.0\.[1-9]")
STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC")


def log_counts(folder):
    out = {"adopted": 0, "adopted_launching": 0, "use": 0, "use_launching": 0, "available_after_take": [], "reused_site": 0, "idle_waits_ms": [], "blocked_ms": [], "files": 0}
    for path in sorted(folder.iterdir()):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "Preallocat" not in text:
            continue
        out["files"] += 1
        asked = None
        for line in text.splitlines():
            stamp = STAMP.match(line)
            when = datetime.strptime(stamp.group(1), "%Y-%m-%d %H:%M:%S.%f") if stamp else None
            if "Adopted preallocated process" in line and SITE.search(line):
                out["adopted"] += 1
                out["adopted_launching"] += "(still launching)" in line
            elif "Use prealloc process" in line:
                out["use"] += 1
                out["use_launching"] += "(still launching)" in line
                left = re.search(r"(\d+) available", line)
                out["available_after_take"].append(int(left.group(1)) if left else -1)
            elif "Reused process" in line and SITE.search(line):
                out["reused_site"] += 1
            elif "Starting process allocate on idle" in line:
                asked = when
            elif "Trying to start process now" in line and asked and when:
                out["idle_waits_ms"].append(round((when - asked).total_seconds() * 1000, 1))
                asked = None
            elif "Blocked preallocation for" in line:
                blocked = re.search(r"for ([\d.]+)ms", line)
                out["blocked_ms"].append(float(blocked.group(1)) if blocked else -1)
    return out


def read(driver, url, deadline_s):
    driver.goto(url)
    query = dict(part.split("=") for part in url.split("?", 1)[1].split("&"))
    driver.wait_for_timeout(int(query["settle"]) + int(query["n"]) * (int(query["gap"]) + 1000))
    end = time.monotonic() + deadline_s
    while True:
        got = driver.eval("window.result || null")
        if got is not None:
            return got, driver.eval("[innerWidth, innerHeight]")
        if time.monotonic() > end:
            raise RuntimeError("the page did not end: %s" % driver.eval("window.seen || null"))
        driver.wait_for_timeout(2000)


def main(arm, firefox, folder, url):
    os.environ["MOZ_REMOTE_ALLOW_SYSTEM_ACCESS"] = "1"
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["MOZ_LOG"] = "timestamp,Process:4"
    os.environ["MOZ_LOG_FILE"] = str(folder / "moz")
    import pytest

    import _lab_egress
    import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as page_test
    import webfont_probe
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable, size_by_content
    from _stock_twin import RETAIL_FOCUS_PREFS
    from _window_origin import CASES, launch_case

    patch = pytest.MonkeyPatch()
    _lab_egress.install(patch, Path(tempfile.mkdtemp(prefix="invpw-lab-")))
    dpr, _panel = CASES[page_test.CASE]
    result = {}

    def retail(executable, prefs):
        with RetailSession(executable, dpr, prefs=prefs) as session:
            size_by_content(session, INNER)
            result["samples"], result["inner"] = read(RetailDriver(session), url, 180)

    if arm in ("a", "a2"):
        retail(retail_executable(), dict(RETAIL_FOCUS_PREFS))
    elif arm == "b":
        import importlib.util
        import shutil

        spec = importlib.util.spec_from_file_location("arms_one", str(HERE.parent / "arms" / "one.py"))
        arms_one = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(arms_one)
        ours, env, kept = arms_one.declared(os.environ["FF"], page_test.CASE, launch_case)
        os.environ.update(env)
        plain_log = webfont_probe.open_launch_log

        def with_declared_files(profile, *rest):
            shutil.copytree(kept, profile, ignore=shutil.ignore_patterns("user.js"), dirs_exist_ok=True)
            return plain_log(profile, *rest)

        webfont_probe.open_launch_log = with_declared_files
        retail(firefox, dict(ours, **RETAIL_FOCUS_PREFS))
    elif arm in ("e", "ec", "ei", "nf", "nf0"):
        with launch_case(firefox, page_test.CASE) as browser:
            page = browser.new_context().new_page()
            result["samples"], result["inner"] = read(PlaywrightDriver(page, None), url, 180)
    else:
        raise SystemExit("unknown arm %r" % arm)
    patch.undo()
    result["log"] = log_counts(folder)
    print("ARM " + json.dumps(result), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
