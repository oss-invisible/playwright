"""Runs the forced-crash test in four loops side by side (the load of the suite's four workers) until one is red or the time is spent."""
import os
import subprocess
import sys
import threading
import time

TEST = "tests/test_the_windows_version_is_the_declared_one_e2e.py::test_a_crash_inside_the_launched_tree_is_counted_as_the_launchs_own_crash_reporter"
END = time.monotonic() + float(os.environ["SPEND_S"])
RED = threading.Event()
RUNS = [0]
LOCK = threading.Lock()


def loop(worker):
    while time.monotonic() < END and not RED.is_set():
        done = subprocess.run([sys.executable, "-m", "pytest", TEST, "-m", "e2e", "-q", "-rs", "-p", "no:cacheprovider", "-p", "no:rerunfailures", "--tb=long"],
                              capture_output=True, text=True, errors="replace")
        with LOCK:
            RUNS[0] += 1
            if done.returncode != 0 or "1 passed" not in done.stdout:
                RED.set()
                print("RED worker %d run %d exit %d\n%s\n%s" % (worker, RUNS[0], done.returncode, done.stdout, done.stderr), flush=True)


threads = [threading.Thread(target=loop, args=(n,)) for n in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
print("runs: %d red: %s" % (RUNS[0], RED.is_set()), flush=True)
sys.exit(1 if RED.is_set() else 0)
