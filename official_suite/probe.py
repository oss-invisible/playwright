"""Probe branch only: one test of the suite, 300 times a side, with the trace of the engine's pipe on ours."""
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
TEST = "tests/async/test_navigation.py::test_wait_for_nav_should_work_when_subframe_issues_window_stop"
SIDE = os.environ["SIDE"]
BATCHES, REPEAT = 3, 100
out = pathlib.Path("out").resolve()
out.mkdir(exist_ok=True)
env = {k: v for k, v in os.environ.items() if "TOKEN" not in k}
env.update(PYTHONUNBUFFERED="1", PYTHONPATH=os.pathsep.join([str(HERE), str(HERE / "shim")]))
SECRET = re.compile(r"(?i)authorization|password|passwd|ghp_|ghs_|github_pat_")
plugins = ["-p", "plugin_ours", "-p", "plugin_trace"] if SIDE == "ours" else []
if SIDE == "stock":
    env["PYTHONPATH"] = str(HERE)      # for plugin_repeat alone: no shim on the stock side
for i in range(BATCHES):
    trace = out / f"nav-{i:02}.trace"
    env["TRACE_FILE"] = str(trace)
    env["PROBE_REPEAT"] = str(REPEAT)
    done = subprocess.run([sys.executable, "-m", "pytest", TEST, "-p", "plugin_repeat", "--browser", "firefox", "--timeout", "90",
                           "-p", "no:rerunfailures", *plugins, "-q"], cwd="suite", env=env, capture_output=True, text=True)
    print(f"batch {i}: exit {done.returncode}: {done.stdout.strip().splitlines()[-1:]}", flush=True)
    if done.returncode:
        (out / f"nav-{i:02}.txt").write_text(done.stdout[-30000:] + done.stderr[-4000:], encoding="utf-8")
    elif i > 0 and trace.exists():
        trace.unlink()      # the first passing trace stays, to compare with a failing one
found = 0
for file in out.iterdir():
    text = file.read_text(encoding="utf-8", errors="replace")
    if SECRET.search(text):
        found += 1
        file.unlink()
print(f"credential scan: {found} files removed")
