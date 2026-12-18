"""The process-priority tests of the dual-stack lab hold when the test process runs below NORMAL, as it does on the GitHub-hosted Windows runner (BELOW_NORMAL).

The tests of ``test_the_servers_of_the_dualstack_lab_are_born_above_the_browser.py`` read the class of the processes that a server of the lab, and a plain ``Popen`` of the test, start. On Windows a child created with no
priority-class flag gets NORMAL unless its creator is IDLE or BELOW_NORMAL, in which case it gets the class of its creator, so a test that assumed "the test is NORMAL" went red on the runner and green on a
developer's machine. What is held: the three tests that read the class of a server's process, of the process a server starts, and of the process the matrix starts, run in a python that lowered itself to BELOW_NORMAL
on Windows (niceness 1 on Linux) and pass there, whatever the class of the process that runs this test. Each of the three is selected by its name and must exist exactly once, so a renamed test cannot leave this one
checking nothing.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import psutil
import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
#: A run that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 120.0

#: The program of the inner python, run with ``-c`` (argv: the folder of the tests). Exit codes: 3 when it could not lower itself, 4 when a selector does not match exactly one function, 1 when a test failed.
INNER = r"""
import inspect, os, shutil, sys, tempfile, traceback
from pathlib import Path

if sys.platform == "win32":
    import psutil
    psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    took = psutil.Process().nice() == psutil.BELOW_NORMAL_PRIORITY_CLASS
    seen = psutil.Process().nice()
else:
    os.nice(1)
    import psutil
    seen = psutil.Process().nice()
    took = seen >= 1
if not took:
    print("the python could not lower itself below NORMAL: its class is %s" % seen, file=sys.stderr)
    sys.exit(3)

sys.path.insert(0, sys.argv[1])
import test_the_servers_of_the_dualstack_lab_are_born_above_the_browser as module

functions = [(name, value) for name, value in vars(module).items() if inspect.isfunction(value) and value.__module__ == module.__name__]
selectors = [
    ("name", "test_the_process_that_runs_a_server_of_the_lab_is_high_on_windows_and_as_the_test_on_linux"),
    ("name", "test_a_process_that_a_server_of_the_lab_starts_after_it_said_ready_is_normal_on_windows_and_as_the_test_on_linux"),
    ("prefix", "test_a_process_the_matrix_starts_like_its_runner_and_its_browser"),
]
chosen = []
for kind, text in selectors:
    found = [f for f in functions if (f[0] == text if kind == "name" else f[0].startswith(text))]
    if len(found) != 1:
        print("the selector %s %r matches %d functions of the module: %s" % (kind, text, len(found), [f[0] for f in found]), file=sys.stderr)
        sys.exit(4)
    chosen.append(found[0])

failed = False
for name, function in chosen:
    folder = None
    try:
        if "tmp_path" in inspect.signature(function).parameters:
            folder = Path(tempfile.mkdtemp())
            function(tmp_path=folder)
        else:
            function()
        print("PASSED %s" % name, flush=True)
    except BaseException:
        failed = True
        traceback.print_exc()
        print("FAILED %s" % name, flush=True)
    finally:
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
sys.exit(1 if failed else 0)
"""


def _kill_tree(process: subprocess.Popen) -> None:
    try:
        root = psutil.Process(process.pid)
        victims = root.children(recursive=True) + [root]
    except psutil.Error:
        return
    for victim in victims:
        try:
            victim.kill()
        except psutil.Error:
            pass
    psutil.wait_procs(victims, timeout=30)


def test_the_process_tests_of_the_lab_pass_in_a_python_that_lowered_itself_below_normal():
    process = subprocess.Popen([sys.executable, "-c", INNER, str(TESTS)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = process.communicate(timeout=DEAD_MAN)
        assert process.returncode == 0, "the inner python exited %s\nstdout:\n%s\nstderr:\n%s" % (process.returncode, stdout, stderr)
        passed = [line for line in stdout.splitlines() if line.startswith("PASSED ")]
        assert len(passed) == 3, "expected exactly three PASSED lines, got %d\nstdout:\n%s\nstderr:\n%s" % (len(passed), stdout, stderr)
    finally:
        _kill_tree(process)
        process.wait(DEAD_MAN)
