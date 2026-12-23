"""#799 study: the upstream file of the red, whole, one pytest process per turn, as official_suite/run.py runs it.

Usage: python official_loop.py <label> <instrumented firefox> <seal> <out dir> <turns> <budget seconds>   (from the repository)
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

FILE = "tests/async/test_emulation_focus.py"
TARGET = "test_should_not_affect_mouse_event_target_page"


def main():
    label, binary, seal, out, turns, budget = sys.argv[1:]
    root = os.getcwd()
    env = dict(os.environ, INVPW_BINARY_PATH=binary, INVISIBLE_SEAL_FILE=seal, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow",
               PYTHONUNBUFFERED="1", PYTHONPATH=os.pathsep.join(
                   os.path.join(root, p) for p in ("official_suite", "official_suite/shim", "scripts/probe_799")))
    env.pop("GITHUB_TOKEN", None)
    command = [sys.executable, "-m", "pytest", FILE, "--browser", "firefox", "--timeout", "90", "-p", "no:rerunfailures",
               "-p", "plugin_log", "-p", "plugin_ours", "-p", "plugin_trace", "-p", "plugin_probe"]
    started, done, lost, other, traced = time.monotonic(), 0, 0, 0, 0
    for i in range(int(turns)):
        if time.monotonic() - started > float(budget):
            break
        folder = os.path.abspath(os.path.join(out, "turn%04d" % i))
        os.makedirs(folder)
        turn_env = dict(env, OFFICIAL_LOG=os.path.join(folder, "log.jsonl"), INVISIBLE_JUGGLER_TRACE_DIR=folder)
        with open(os.path.join(folder, "pytest.txt"), "w") as output:
            try:
                subprocess.run(command, cwd=os.path.join(root, "suite"), env=turn_env, timeout=600, stdout=output, stderr=output)
            except subprocess.TimeoutExpired:
                print("turn %d: the pytest process was stopped at 600 s" % i)
        done += 1
        ends = {}
        if os.path.exists(turn_env["OFFICIAL_LOG"]):
            with open(turn_env["OFFICIAL_LOG"], encoding="utf-8") as f:
                for line in f:
                    record = json.loads(line)
                    if "end" in record:
                        ends[record["end"].split("::")[-1]] = (record["outcome"], record["message"])
        lines = []
        for path in glob.glob(os.path.join(folder, "*.jsonl")):
            with open(path, encoding="utf-8", errors="replace") as f:
                lines += [line.rstrip() for line in f if '"p799"' in line]
        traced += bool(lines)
        target = next((v for k, v in ends.items() if k.startswith(TARGET)), ("missing", ""))
        if i == 0:
            for name, (outcome, message) in ends.items():
                print("first turn:", name, outcome, message[:160])
            print("\n".join(line[:3000] for line in lines[-40:]))
            if target[0] == "missing":
                with open(os.path.join(folder, "pytest.txt"), errors="replace") as f:
                    print(f.read()[-4000:])
        if target[0] == "passed":
            shutil.rmtree(folder)
            continue
        if "did not handle" in target[1]:
            lost += 1
        else:
            other += 1
        print("RED %s turn %d %s: %s" % (label, i, target[0], target[1]))
        if lost + other <= 5:
            print("\n".join(line[:3000] for line in lines[-80:]))
    print("DONE %s turns %d lost %d other %d traced %d seconds %d" % (label, done, lost, other, traced, time.monotonic() - started), flush=True)
    if not traced or other == done:
        sys.exit("the probe measured nothing")


main()
