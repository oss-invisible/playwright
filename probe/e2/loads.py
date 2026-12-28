"""Probe: where does the time of a load of 100 small scripts go, and does the client of the test hold any body?

A measurement, not a test, never merged. Every arm runs ``_measure`` of
``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` unchanged (the page of the hits, then the
rounds of SMALL and LARGE loads in one window). What is added is the arms, and the count of the body files the engine keeps.

Arms (the copies of the engine are made by probe/e2/variants.py, every one with its omni.ja written by the same code)
  retail        Mozilla's release, Marionette alone, as the test drives it.
  engine        the unchanged copy started the same way: Marionette alone, the profile of retail.
  ours          the package with the unchanged copy, as the test drives it: the client listens to nothing.
  ours-nofilter the same with the proxy channel filter of the JavaScript never registered.
  ours-nostart  the same with the one ``.start(`` call of NetworkObserver.js not made.
  ours-neither  the same with both.

With ``--smoke`` (two loads, never the measure) the client of each arm of ours also listens to the requests of one more
SMALL load: a copy without the start call tells its client of none, which shows that the copy that ran is the changed
one. The run ends red when an arm gave no reading.

``--machine N`` rotates the order of the arms. Rows: ``TRIAL {json}``, numbers and names of arms only. Times in ms.

After the reading of the test, ``PHASE_LOADS`` more SMALL loads in the same window tell where the time of a request goes,
from the Resource Timing entries of the page: the means over the 100 scripts and the loads of each phase.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
WRAPPER = Path(os.environ.get("WRAPPER_DIR") or "wrapper").resolve()
sys.path[:0] = [str(WRAPPER / "tests"), str(WRAPPER / "scripts")]

sys.path.insert(0, str(HERE))
import variants  # noqa: E402

#: arm -> the copy it runs; the arms whose pages no client can drive are not here (this test drives every load)
VARIANT = {("ours" if name == "ours" else "ours-" + name): name for name in variants.VARIANTS if name not in variants.PAGELESS}
ARMS = tuple(VARIANT) + ("retail", "engine")
VARIANT["engine"] = "ours"
SMOKE = False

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
    fields["leg"] = "win" if sys.platform == "win32" else "linux"
    print("TRIAL " + json.dumps(fields, separators=(",", ":")), flush=True)


def told(error):
    """The type and the start of the text of an error, and where the last frame of this tree raised it."""
    frames = [f for f in traceback.extract_tb(error.__traceback__)]
    where = "%s:%d" % (Path(frames[-1].filename).name, frames[-1].lineno) if frames else ""
    first = (str(error).splitlines() or [""])[0]
    return "%s at %s: %s" % (type(error).__name__, where, re.sub(r"tk1\.[\w.-]+", "[cut]", first)[:200])


def copy_of(arm):
    """The executable of the copy of the engine an arm runs, with its seal made current."""
    copies = Path(os.environ["VARIANTS_DIR"])
    os.environ["INVISIBLE_SEAL_FILE"] = str(copies / (VARIANT[arm] + ".seal.json"))
    return str(copies / VARIANT[arm] / ("firefox.exe" if sys.platform == "win32" else "firefox"))


def content_area(case):
    """The content area of the window of the product, as the test starts it."""
    with case.launch_case(copy_of("ours"), case.CASE, **case._marionette.launch()) as browser:
        page = browser.new_context().new_page()
        chrome = case.Chrome(page)
        try:
            return case.PlaywrightDriver(page, chrome).scales()["chrome_inner"]
        finally:
            chrome.close()


def kept_files(case, site, driver):
    """The body files after one LARGE load, in a page of its own, while the page is open."""
    with case._fresh_page(driver) as page:
        case._load(site, page, "big")
        return driver.chrome.script(COUNT_JS)


def measure(case, site, driver):
    record = case._measure(site, driver)
    files = kept_files(case, site, driver)
    return record, files, phases(case, site, driver)


def run_arm(case, site, arm, content):
    if arm.startswith("ours"):
        with case.launch_case(copy_of(arm), case.CASE, **case._marionette.launch()) as browser:
            context = browser.new_context()
            page = context.new_page()
            chrome = case.Chrome(page)
            try:
                driver = case.PlaywrightDriver(page, chrome)
                measured = measure(case, site, driver)
                count = None
                if SMOKE:                   # a request listener changes what the engine does: never in the measure
                    seen = []
                    context.on("request", lambda request: seen.append(1))
                    case._load(site, driver, "small")
                    count = len(seen)
                    silent = all(edit in variants.VARIANTS[VARIANT[arm]] for edit in variants.NO_TAP)
                    assert (count == 0) == silent, "%s told its client of %d requests" % (arm, count)
                return measured + (count,)
            finally:
                chrome.close()
    executable = case.retail_executable() if arm == "retail" else copy_of(arm)
    with case.RetailSession(executable, case.CASES[case.CASE][0], hidden=True) as session:
        driver = case.RetailDriver(session)
        driver.content = content
        case._size_as_ours(driver)
        return measure(case, site, driver) + (None,)


def run(machine):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as case

    os.environ.setdefault("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    if SMOKE:
        case.ROUNDS, globals()["PHASE_LOADS"] = 2, 2
    content = content_area(case)
    row(kind="note", machine=machine, content=content)
    shift = (machine - 1) % len(ARMS)
    failed = []
    with case._Site() as site:
        for turn, arm in enumerate(ARMS[shift:] + ARMS[:shift]):
            try:
                record, files, told_phases, seen = run_arm(case, site, arm, content)
            except Exception as error:      # noqa: BLE001  one arm that fails leaves the others
                row(kind="error", machine=machine, arm=arm, error=told(error))
                failed.append(arm)
                continue
            stats = record["statistics"]
            row(kind="arm", machine=machine, arm=arm, turn=turn, load_SMALL=stats["load_SMALL"], y=stats["y"], x=stats["x"],
                body_files=files, requests_seen=seen, hit_before=round(stats["hit"]["before"], 3),
                hit_after=round(stats["hit"]["after"], 3))
            row(kind="phases", machine=machine, arm=arm, phases=told_phases)
            row(kind="raw", machine=machine, arm=arm, small_loads=stats["small_loads"], load_diffs=stats["load_diffs"])
    return failed


def report(folder):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as case

    rows = {}
    for path in sorted(Path(folder).rglob("probe.log")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.startswith("TRIAL "):
                continue
            item = json.loads(line[6:])
            leg = item.get("leg")
            if item["kind"] == "error" and "scenario" not in item:
                print("ERROR", leg, item["machine"], item["arm"], item["error"])
            elif item["kind"] in ("arm", "raw", "phases") and "scenario" not in item:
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
        for leg in sorted({leg for leg, _ in rows}):
            for arm in ARMS:
                pairs = [a["ours"][reading] - a[arm][reading] for (l, _), a in sorted(rows.items()) if l == leg and "ours" in a and arm in a]
                if pairs and arm != "ours":
                    print("PART %s load %s: ours - %s = %+.2f ms (machines %s)" % (leg, reading, arm, statistics.fmean(pairs),
                                                                        ", ".join("%+.1f" % v for v in pairs)))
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        report(args.report)
        return
    globals()["SMOKE"] = args.smoke
    failed = run(args.machine)
    sys.stdout.flush()
    os._exit(1 if failed else 0)


if __name__ == "__main__":
    main()
