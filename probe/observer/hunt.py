"""Probe (branch only): the hunt of F406, a page of 100 scripts of 1 MiB that reads another number of resource entries.

    python probe/observer/hunt.py <arms.json> <out dir> <job number> <loads per arm>
    python probe/observer/hunt.py total <dir with the artifacts of the jobs>

Two browsers, ``ours`` (the published engine as it is, driven by the client) and ``retail`` (the stock Firefox of the job), load the page in a page of their own and take turns, the one that
goes first changing at every turn. A browser is closed and started again after ``PROBE_AGE`` loads, so the loads are of a young browser, as the one the case was seen on. Every load counts the
entries of its scripts: when they are not 100 the line ``F406 <arm>`` says, for each name read twice, every field of its entries and how many requests the server saw for it in that load,
and the names the server was not asked exactly once. A browser that stops is started again and the stop is written down.
"""
import glob
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from run import Arm  # noqa: E402  (it puts tests/ on the path)

NAMES = ("ours", "retail")


def kill_tree(arm):
    import psutil

    with_children = []
    try:
        with_children = psutil.Process(arm.process.pid).children(recursive=True)
    except psutil.Error:
        pass
    arm.process.kill()
    for child in with_children:
        try:
            child.kill()
        except psutil.Error:
            pass


def hunt(arms_file, out, job, wanted):
    import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as bodies

    arms = json.loads(Path(arms_file).read_text(encoding="utf-8"))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    age_limit = int(os.environ.get("PROBE_AGE", "100"))
    budget = int(os.environ.get("PROBE_BUDGET_MIN", "300")) * 60
    began = time.monotonic()
    record = {"job": int(job), "loads": {name: 0 for name in NAMES}, "cases": {name: [] for name in NAMES}, "stops": [], "seconds": 0.0}
    paths = ["/script-big/%d.js" % index for index in range(bodies.BODIES)]

    def save():
        record["seconds"] = time.monotonic() - began
        draft = out / "f406.tmp"
        draft.write_text(json.dumps(record), encoding="utf-8")
        draft.replace(out / ("f406-%s.json" % job))

    def progress():
        print("F406 loads of ours: %d, cases %d; loads of retail: %d, cases %d; stops %d; %.0f s" % (
            record["loads"]["ours"], len(record["cases"]["ours"]), record["loads"]["retail"], len(record["cases"]["retail"]), len(record["stops"]), time.monotonic() - began), flush=True)

    with bodies._Site() as server, tempfile.TemporaryDirectory(prefix="invpw-hunt-", ignore_cleanup_errors=True) as cwd:
        alive, age, in_a_row = {}, {}, {name: 0 for name in NAMES}
        try:
            for turn in range(wanted):
                if time.monotonic() - began > budget:
                    print("F406 budget of %d s reached at turn %d" % (budget, turn), flush=True)
                    break
                for name in NAMES if turn % 2 == 0 else NAMES[::-1]:
                    try:
                        if name in alive and age[name] >= age_limit:
                            alive.pop(name).close()
                        if name not in alive:
                            alive[name], age[name] = Arm(name, arms, server.url(""), cwd), 0
                        before = server.asked()
                        row = alive[name].ask(cmd="big")
                    except Exception as exc:        # noqa: BLE001
                        in_a_row[name] += 1
                        record["stops"].append({"arm": name, "turn": turn, "age": age.get(name), "what": "%s: %s" % (type(exc).__name__, exc)})
                        print("STOP %s at turn %d: %s: %s" % (name, turn, type(exc).__name__, exc), flush=True)
                        if name in alive:
                            kill_tree(alive.pop(name))
                        if in_a_row[name] >= 10:
                            raise SystemExit("FAIL %s stopped 10 times in a row" % name)
                        continue
                    in_a_row[name] = 0
                    age[name] += 1
                    record["loads"][name] += 1
                    if row["count"] != bodies.BODIES:
                        asked = server.asked() - before         # the arms load one at a time: these are the requests of this load
                        for entry in row["doubled"]:
                            entry["server_requests"] = asked[entry["name"]]
                        case = {"turn": turn, "age": age[name], "count": row["count"], "doubled": row["doubled"], "server_not_once": {path: asked[path] for path in paths if asked[path] != 1}}
                        record["cases"][name].append(case)
                        print("F406 %s: %d entries %s" % (name, row["count"], json.dumps(case)), flush=True)
                        save()
                if turn % 50 == 49:
                    save()
                    progress()
        finally:
            save()
            progress()
            for arm in alive.values():
                arm.close()


def total(root):
    loads, cases, stops, jobs = {name: 0 for name in NAMES}, {name: [] for name in NAMES}, [], 0
    for path in sorted(glob.glob(str(Path(root) / "**" / "f406-*.json"), recursive=True)):
        record = json.loads(Path(path).read_text(encoding="utf-8"))
        jobs += 1
        for name in NAMES:
            loads[name] += record["loads"][name]
            cases[name] += [dict(case, job=record["job"]) for case in record["cases"][name]]
        stops += [dict(stop, job=record["job"]) for stop in record["stops"]]
    for name in NAMES:
        for case in cases[name]:
            print("F406 %s: %d entries %s" % (name, case["count"], json.dumps(case)), flush=True)
    for stop in stops[:40]:
        print("STOP job %d %s at turn %d: %s" % (stop["job"], stop["arm"], stop["turn"], stop["what"][:300]), flush=True)
    print("TOTAL jobs %d; ours loads %d, cases %d; retail loads %d, cases %d; stops %d" % (jobs, loads["ours"], len(cases["ours"]), loads["retail"], len(cases["retail"]), len(stops)), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "total":
        total(sys.argv[2])
    else:
        hunt(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))
