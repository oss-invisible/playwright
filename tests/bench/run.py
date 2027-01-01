"""The bench: the same gestures on the same page in every arm of ``arms.json``, on one machine, in alternate blocks. With
``BENCH_HIDDEN`` the scenes are the hidden ones of that folder.

    python tests/bench/run.py env                                    the values of arms.json, for the workflow
    python tests/bench/run.py ours                                   "arm|core|package" of every arm of ours
    python tests/bench/run.py measure <records> <os> <machine> <job> <jobs>

With ``BENCH_PRIVATE``, the questions and the scenes of the run are those of ``private.json`` of that folder.
An arm of ours takes its engine from ``EXE_<arm>`` and ``SEAL_<arm>``, and its Python from ``PYTHON_<arm>`` when its
core or package are not those of the job. The broken arm runs on those of the arm it breaks.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import scene as scenes  # noqa: E402

#: The longest one launch may take before it counts as stuck.
LAUNCH_S = 360


def arms() -> dict:
    return scenes.with_private(json.loads((HERE / "arms.json").read_text("utf-8")))


@contextlib.contextmanager
def window_manager():
    if sys.platform == "win32":
        yield
    else:
        from _x_window_frame import a_window_manager

        with a_window_manager(os.environ["DISPLAY"]):
            yield


def launches(wanted: dict, machine: str, arms: list):
    """(block, arm, layout, scenes) in the order they run: the arms of a block take turns to go first, and the broken
    ones come last, in the scenes with ``BREAK``."""
    layouts = sorted({scenes.layout(module) for module in wanted.values()})
    turns = [arm for arm in arms if arm["kind"] != "broken"]
    for block in range(scenes.BLOCKS):
        turn = (int(machine) + block) % len(turns)
        for layout in layouts:
            mine = [name for name, module in wanted.items() if scenes.layout(module) == layout]
            for arm in turns[turn:] + turns[:turn] + [arm for arm in arms if arm["kind"] == "broken"]:
                names = [name for name in mine if arm["kind"] != "broken" or getattr(wanted[name], "BREAK", "")]
                if names:
                    yield block, arm, layout, names


def measure(records: Path, system: str, machine: str, job: int, jobs: int) -> int:
    """One job of the matrix. The log of a job is public: everything said here and by what is started here goes into
    ``bench.log`` of the records, which leave sealed, and one line of counts is printed."""
    records.mkdir(parents=True, exist_ok=True)
    ran, failed = [], []
    with (records / "bench.log").open("a", encoding="utf-8") as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                _blocks(records, system, machine, job, jobs, log, ran, failed)
            except BaseException:  # noqa: BLE001  the traceback stays in the file
                traceback.print_exc()
                failed.append("the job itself")
            for line in failed:
                print("::error::" + line)
    (records / "blocks.jsonl").write_text("".join(json.dumps(line) + "\n" for line in failed), "utf-8")
    print("blocks run: %d, failed: %d" % (len(ran), len(failed)))
    return 1 if failed else 0


def _blocks(records: Path, system: str, machine: str, job: int, jobs: int, log, ran: list, failed: list) -> None:
    chosen = arms()
    every = scenes.load(chosen["scenes"])
    wanted = scenes.shard(every, job - 1, jobs)
    # the broken arm runs on the engine of the arm before it in the table: the second of ``compare.table_arms``
    broken_on = [arm["name"] for arm in chosen["arms"] if arm.get("table", True)][1]
    site = subprocess.Popen([sys.executable, str(HERE / "server.py"), str(records)], stdout=subprocess.PIPE,
                            stderr=log, text=True)
    try:
        port = int(site.stdout.readline())
        with window_manager():
            for block, arm, layout, names in launches(wanted, machine, chosen["arms"]):
                engine = broken_on if arm["kind"] == "broken" else arm["name"]
                plan = records / "plan.json"
                plan.write_text(json.dumps({"records": str(records), "port": port, "os": system, "machine": machine,
                                            "scenes": names, "layout": layout, "arm": arm["name"], "kind": arm["kind"],
                                            "engine": engine, "block": block, "stuck": LAUNCH_S - 30}), "utf-8")
                python = os.environ.get("PYTHON_" + engine) or sys.executable
                print("block %d %s %s: %s" % (block, arm["name"], layout, " ".join(names)), flush=True)
                ran.append(block)
                try:
                    code = subprocess.run([python, str(HERE / "browser.py"), str(plan)], timeout=LAUNCH_S, stdout=log,
                                          stderr=log).returncode
                except subprocess.TimeoutExpired:
                    code = "timeout"
                if code != 0:
                    failed.append("%s %s block %d: %s" % (arm["name"], layout, block, code))
    finally:
        site.terminate()
        site.wait(30)
        (records / "plan.json").unlink(missing_ok=True)


def main() -> int:
    if sys.argv[1] not in ("env", "ours"):
        return measure(Path(sys.argv[2]).resolve(), sys.argv[3], sys.argv[4], int(sys.argv[5]), int(sys.argv[6]))
    try:  # the private part of the run is read here too: of an error only the type reaches the log, no traceback
        chosen = arms()
        if sys.argv[1] == "env":
            for name in ("engine_run", "seal_tag", "core", "data_sha", "hidden_sha"):
                print("%s=%s" % (name, chosen.get(name, "")))
        else:
            for arm in chosen["arms"]:
                if arm["kind"] == "ours":
                    print("%s|%s|%s" % (arm["name"], arm.get("core", ""), arm.get("package", "")))
    except BaseException as error:  # noqa: BLE001
        print("arms: %s" % type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
