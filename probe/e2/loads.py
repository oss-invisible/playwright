"""Probe: where does the time of a load of 100 small scripts go, and does the client of the test hold any body?

A measurement, not a test, never merged. Every arm runs ``_measure`` of
``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` unchanged (the page of the hits, then the
rounds of SMALL and LARGE loads in one window). What is added is the arms, and the count of the body files the engine keeps.

Arms
  retail        Mozilla's release, Marionette alone, as the test drives it.
  engine        the engine under test started the same way: Marionette alone, the profile of retail.
  engine-prefs  the same, and the profile and the environment also hold what a launch of the product sets (read from one launch).
  ours          the package with the engine, as the test drives it: the client listens to nothing.
  ours-failed   the same with ``context.on("requestfailed")``: the engine observes the requests and keeps no body.
  ours-bodies   the same with ``context.on("request" / "response" / "requestfinished")``: the engine keeps the bodies.

``--machine N`` rotates the order of the arms. Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms.

After the reading of the test, ``PHASE_LOADS`` more SMALL loads in the same window tell where the time of a request goes,
from the Resource Timing entries of the page: the means over the 100 scripts and the loads of each phase.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAPPER = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
sys.path[:0] = [str(WRAPPER / "tests"), str(WRAPPER / "scripts")]

ARMS = ("ours", "retail", "engine", "engine-prefs", "ours-failed", "ours-bodies")
LISTENS = {"ours": (), "ours-failed": ("requestfailed",), "ours-bodies": ("request", "response", "requestfinished")}

#: How many files of bodies the engine keeps for its client in this profile.
COUNT_JS = """
return (async () => {
  const root = PathUtils.join(PathUtils.localProfileDir, "juggler-bodies");
  let files = 0;
  if (await IOUtils.exists(root))
    for (const page of await IOUtils.getChildren(root))
      files += (await IOUtils.getChildren(page)).length;
  return JSON.stringify(files);
})();
"""


PHASE_LOADS = 6  # the first is not read
PHASE_JS = """(() => {
  const nav = performance.getEntriesByType('navigation')[0];
  const res = performance.getEntriesByType('resource').filter(e => e.name.includes('/script-small/'));
  const mean = read => res.reduce((sum, e) => sum + read(e), 0) / res.length;
  const sorted = res.map(e => e.responseStart).sort((a, b) => a - b);
  return {count: res.length,
    before_request: mean(e => e.requestStart - e.fetchStart),
    to_response: mean(e => e.responseStart - e.requestStart),
    response: mean(e => e.responseEnd - e.responseStart),
    connect: mean(e => e.connectEnd - e.connectStart),
    start_after_document: Math.min(...res.map(e => e.startTime)) - nav.responseStart,
    span_of_responses: sorted[sorted.length - 1] - sorted[0],
    after_last: nav.loadEventStart - Math.max(...res.map(e => e.responseEnd)),
    load: nav.loadEventStart};
})()"""


def phases(case, site, driver):
    reads = []
    for turn in range(PHASE_LOADS):
        case._load(site, driver, "small")
        if turn:
            reads.append(driver.eval(PHASE_JS))
    assert all(read["count"] == case.BODIES for read in reads)
    return {name: round(statistics.fmean(read[name] for read in reads), 3) for name in reads[0] if name != "count"}


def row(**fields):
    print("TRIAL " + json.dumps(fields, separators=(",", ":")), flush=True)


def told(error):
    """The type and the start of the text of an error, and where the last frame of this tree raised it."""
    frames = [f for f in traceback.extract_tb(error.__traceback__)]
    where = "%s:%d" % (Path(frames[-1].filename).name, frames[-1].lineno) if frames else ""
    return "%s at %s: %s" % (type(error).__name__, where, str(error).replace("\n", " ")[:200])


def product_prefs(case, binary):
    """One launch of the product, as the test starts it: the prefs of its profile, the environment it adds (both kept in
    memory, never printed) and the content area of its window."""
    import psutil
    from invisible_core._headless import DESKTOP_ENV

    with case.launch_case(binary, case.CASE, **case._marionette.launch()) as browser:
        context = browser.new_context()
        page = context.new_page()
        chrome = case.Chrome(page)
        try:
            content = case.PlaywrightDriver(page, chrome).scales()["chrome_inner"]
        finally:
            chrome.close()
        for process in psutil.process_iter(["cmdline"]):
            argv = process.info["cmdline"] or []
            if "-juggler-pipe" in argv and "-contentproc" not in argv and "-profile" in argv:
                profile = Path(argv[argv.index("-profile") + 1])
                prefs = {}
                for line in (profile / "user.js").read_text(encoding="utf-8").splitlines():
                    if line.startswith('user_pref("') and line.endswith(");"):
                        name, value = json.loads("[%s]" % line[len("user_pref("):-2])
                        if not name.startswith(("marionette.", "remote.")):
                            prefs[name] = value
                extra = {key: value for key, value in process.environ().items()
                         if os.environ.get(key) != value and key != DESKTOP_ENV and not key.startswith(("=", "XRE_"))}
                return prefs, extra, content
    raise AssertionError("no running browser of the product found")


def kept_files(case, site, driver):
    """The body files after one LARGE load, in a page of its own, while the page is open."""
    with case._fresh_page(driver) as page:
        case._load(site, page, "big")
        return driver.chrome.script(COUNT_JS)


def measure(case, site, driver):
    record = case._measure(site, driver)
    files = kept_files(case, site, driver)
    return record, files, phases(case, site, driver)


def run_arm(case, site, arm, binary, prefs, extra, content):
    if arm in LISTENS:
        with case.launch_case(binary, case.CASE, **case._marionette.launch()) as browser:
            context = browser.new_context()
            for event in LISTENS[arm]:
                context.on(event, lambda _: None)
            page = context.new_page()
            chrome = case.Chrome(page)
            try:
                return measure(case, site, case.PlaywrightDriver(page, chrome))
            finally:
                chrome.close()
    executable = case.retail_executable() if arm == "retail" else binary
    added = extra if arm == "engine-prefs" else {}

    class Session(case.RetailSession):
        def _launch(self, env, more=()):
            super()._launch(dict(env, **added), more)

    with Session(executable, case.CASES[case.CASE][0], prefs=prefs if arm == "engine-prefs" else None, hidden=True) as session:
        driver = case.RetailDriver(session)
        driver.content = content
        case._size_as_ours(driver)
        return measure(case, site, driver)


def run(machine):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as case

    os.environ.setdefault("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    binary = os.environ["FF_EXE"]
    prefs, extra, content = product_prefs(case, binary)
    row(kind="note", machine=machine, prefs_set=len(prefs), content=content)
    shift = (machine - 1) % len(ARMS)
    with case._Site() as site:
        for turn, arm in enumerate(ARMS[shift:] + ARMS[:shift]):
            try:
                record, files, told_phases = run_arm(case, site, arm, binary, prefs, extra, content)
            except Exception as error:      # noqa: BLE001  one arm that fails leaves the others
                row(kind="error", machine=machine, arm=arm, error=told(error))
                continue
            stats = record["statistics"]
            row(kind="arm", machine=machine, arm=arm, turn=turn, load_SMALL=stats["load_SMALL"], y=stats["y"], x=stats["x"],
                body_files=files, hit_before=round(stats["hit"]["before"], 3), hit_after=round(stats["hit"]["after"], 3))
            row(kind="phases", machine=machine, arm=arm, phases=told_phases)
            row(kind="raw", machine=machine, arm=arm, small_loads=stats["small_loads"], load_diffs=stats["load_diffs"])


def report(folder):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as case

    rows = {}
    for path in sorted(Path(folder).rglob("probe.log")):
        leg = path.parent.name.split("-", 1)[1].rsplit("-", 1)[0]
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            if item["kind"] == "error":
                print("ERROR", leg, item["machine"], item["arm"], item["error"])
            elif item["kind"] in ("arm", "raw", "phases"):
                rows.setdefault((leg, item["machine"]), {}).setdefault(item["arm"], {}).update(item)
    for reading, raw in (("load_SMALL", "small_loads"), ("x", "load_diffs")):
        print("\n== %s: median of the %d rounds (ms); against retail of the same machine: difference, exact one-sided p that the arm is longer"
              % (reading, case.ROUNDS))
        sums = {}
        for (leg, machine), arms in sorted(rows.items()):
            retail = arms.get("retail")
            cells = []
            for arm in ARMS:
                got = arms.get(arm)
                if not got:
                    cells.append("%s -" % arm)
                    continue
                cell = "%s %.1f" % (arm, got[reading])
                if retail and arm != "retail":
                    difference = got[reading] - retail[reading]
                    cell += " (%+.1f, p %.4f)" % (difference, case._rank_sum_p(retail[raw], got[raw]))
                    sums.setdefault((leg, arm), []).append(difference)
                cells.append(cell)
            print("%s %d | %s" % (leg, machine, " | ".join(cells)))
        for (leg, arm), values in sorted(sums.items()):
            print("MEAN %s %s - retail: %+.1f ms over %d machines" % (leg, arm, statistics.fmean(values), len(values)))
    print("\n== phases of a SMALL load (ms), arm - retail of the same machine, mean over the machines")
    diffs = {}
    for (leg, machine), arms in sorted(rows.items()):
        retail = arms.get("retail", {}).get("phases")
        for arm in ARMS:
            got = arms.get(arm, {}).get("phases")
            if retail and got:
                for name, value in got.items():
                    diffs.setdefault((leg, arm, name), []).append(value - retail[name])
                diffs.setdefault((leg, arm, "_"), [])
    for leg, arm in sorted({(leg, arm) for leg, arm, _ in diffs}):
        print("PHASES %s %s | %s" % (leg, arm, " | ".join(
            "%s %+.2f" % (name, statistics.fmean(values)) for (l, a, name), values in diffs.items()
            if (l, a) == (leg, arm) and values)))
    print("\n== body files the engine keeps after a LARGE load")
    for (leg, machine), arms in sorted(rows.items()):
        print("%s %d | %s" % (leg, machine, " | ".join("%s %s" % (arm, arms[arm]["body_files"]) for arm in ARMS if arm in arms)))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report")
    args = parser.parse_args()
    if args.report:
        report(args.report)
    else:
        run(args.machine)


if __name__ == "__main__":
    main()
