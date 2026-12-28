"""Probe: the two small pages of ``tests/_hundred_scripts.py`` (a hundred scripts, a thousand nodes), each the first load
of a new window, read on ``old`` (the archive under test with the JavaScript of an earlier commit put back), ``ours``,
``pila`` and Mozilla's release.

A measurement, not a test, never merged. A visit of an arm is one load of each page. As in the test, every load of a
client that listens to nothing is made before the first one of a client that listens to the network.

``old`` is read by the client that listens to nothing alone: a client that listens to it is not told of all the scripts.
How many it is told of is one row of its own, ``heard``.

Rows: ``TRIAL {json}``. Times in ms.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import final  # noqa: E402
import parts  # noqa: E402

ARMS = ("old", "ours", "pila", "retail")
SCENE = "hundred"
SILENT = ("scripts_load", "nodes_made", "nodes_layout")
LISTENING = ("scripts_load_listening",)
HEARD_ALL = ("ours", "pila", "retail")

final.ARMS = ARMS
final.ARMS_BY_READING = {reading: HEARD_ALL for reading in LISTENING}
final.PAIRS = (("ours-retail", "ours", "retail"), ("pila-retail", "pila", "retail"), ("old-retail", "old", "retail"),
               ("pila-old", "pila", "old"), ("ours-old", "ours", "old"))
parts.COPY["old"] = "f463"
parts.UNPUBLISHED = ("old", "pila")
parts.ARMS_OF[SCENE] = ARMS
parts.TURNS[SCENE] = (10, 30)


def scene_run(machine, failed):
    import _hundred_scripts as hundred
    from _retail_reference import PlaywrightDriver, RetailDriver, RetailSession, retail_executable
    from _stock_twin import PRODUCT_FOCUS_PREFS, RETAIL_FOCUS_PREFS
    from _window_origin import CASES

    sites = {arm: hundred.Site() for arm in ARMS}
    for site in sites.values():
        site.__enter__()
    own, sessions, drivers, size = {}, {}, {}, None
    done = []
    try:
        for arm in ARMS:
            try:
                if arm == "retail":
                    reference = RetailSession(retail_executable(), CASES[parts.CASE][0], prefs=dict(RETAIL_FOCUS_PREFS), hidden=True)
                    reference.__enter__()
                    sessions[arm] = reference
                    drivers[arm] = RetailDriver(reference)
                    continue
                own[arm] = parts.Own()
                own[arm].open(arm, extra_prefs=dict(PRODUCT_FOCUS_PREFS))
                page = own[arm].call(lambda: own[arm].browser.new_context().new_page())
                drivers[arm] = PlaywrightDriver(page, None)
                if size is None:
                    size = own[arm].call(lambda: page.evaluate(hundred.PAGE_SIZE))
            except Exception as error:  # noqa: BLE001
                failed.add(arm, error)

        def on(arm, job):
            return job() if arm == "retail" else own[arm].call(job)

        def read_scripts(arm, listening):
            got = on(arm, lambda: hundred.load(drivers[arm], sites[arm].url("/page"), listening, size))
            assert got["inner"] == size, "the page of the new window has another size"
            if listening and arm != "retail":
                assert min(got["heard"].values()) >= hundred.BODIES, "the client listens and was not told of the scripts"
            return got["load"]

        def silent_visit(arm):
            got = {"scripts_load": read_scripts(arm, False)}
            nodes = on(arm, lambda: hundred.load_nodes(drivers[arm], sites[arm].url("/nodes"), size))
            assert nodes["inner"] == size, "the page of the new window has another size"
            got.update((reading, nodes[reading]) for reading in hundred.NODES_READINGS)
            return got

        def listening_visit(arm):
            return {"scripts_load_listening": read_scripts(arm, True)}

        for readings, visit, arms in ((SILENT, silent_visit, ARMS), (LISTENING, listening_visit, HEARD_ALL)):
            parts.ARMS_OF[SCENE] = arms
            times = {phase: {reading: {arm: [] for arm in ARMS} for reading in readings} for phase in ("fresh", "rest")}

            def keep(phase, arm, got):
                for reading in readings:
                    times[phase][reading][arm].append(got[reading])

            def summarise(phase):
                for reading in readings:
                    parts.arm_rows(SCENE, machine, phase, reading, times[phase][reading])

            parts.take_turns(SCENE, machine, visit, failed, lambda: None, keep, summarise)
            done.extend(arm for arm in arms if not times["rest"][readings[-1]][arm])
        if "old" not in failed.arms:
            try:
                got = on("old", lambda: hundred.load(drivers["old"], sites["old"].url("/page"), True, size))
                parts.row(kind="heard", scenario=SCENE, machine=machine, arm="old", of=hundred.BODIES, **got["heard"])
            except Exception as error:  # noqa: BLE001
                failed.add("old", error)
    finally:
        for reference in sessions.values():
            try:
                reference.__exit__(None, None, None)
            except Exception as error:  # noqa: BLE001
                parts.row(kind="error", scenario=SCENE, machine=machine, arm="close", error=type(error).__name__)
        for browser in own.values():
            browser.close()
        for site in sites.values():
            site.__exit__(None, None, None)
    return sorted(set(done))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=(SCENE,))
    parser.add_argument("--machine", type=int, default=1)
    parser.add_argument("--report", default="")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    if args.report:
        final.report(args.report)
        return
    parts.SMOKE = args.smoke
    failed = parts.Failed(SCENE, args.machine)
    try:
        without = scene_run(args.machine, failed)
    except BaseException as error:  # noqa: BLE001
        parts.row(kind="error", scenario=SCENE, machine=args.machine, arm="all", error=parts.told(error))
        without = ["all"]
    parts.row(kind="note", scenario=SCENE, machine=args.machine, arms_without_a_number=without,
              arms_failed=sorted(failed.arms), red=parts.RED)
    sys.stdout.flush()
    broken = bool(without or failed.arms)
    os._exit(1 if broken or (not args.smoke and parts.RED) else 0)


if __name__ == "__main__":
    main()
