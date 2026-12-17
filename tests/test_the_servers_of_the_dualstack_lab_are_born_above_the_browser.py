"""The servers of the dual-stack lab are born with the HIGH priority class on Windows, and nothing else of a run is.

A server of the lab stands "beyond the wire" for the browser under test, and a real server does not share its cores with the client: with every process at NORMAL, when the content processes of the browser start the
process of the services is left without CPU for tens of ms, and the family that wins Happy Eyeballs becomes random. What is held, on the real road (``ServerProcess.start``, no stand-in of ``Popen``):

* a server is HIGH on Windows (``psutil.HIGH_PRIORITY_CLASS``, never REALTIME), and on Linux it has the niceness of the test (the lab declares nothing there: a negative nice needs root);
* a process that a server starts with a plain ``Popen`` is NORMAL on Windows (a child created without a priority flag does not inherit the class of its parent) and has the niceness of the test on Linux;
* a process started as the matrix starts the runner of its cells and the browser (a plain ``Popen`` from the process of the test) is NORMAL on Windows and has the niceness of the test on Linux, and so is the test:
  the browser keeps the priority, the affinity (``navigator.hardwareConcurrency``) and the environment of a user's.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Tuple

import psutil
import pytest

import _dualstack_lab as lab

pytestmark = pytest.mark.unit

#: A wait that has not finished in this many seconds is stuck, not slow: a bound for a failure message, never a pace.
DEAD_MAN = 30.0
SLEEPER = "import time; time.sleep(600)"
#: The server of the test: it starts a process with a plain ``Popen``, writes the pid of that process to the file it is given, says READY and stays alive until it is closed.
SERVER = (
    "import subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', %r])\n"
    "open(sys.argv[1], 'w').write(str(child.pid))\n"
    "print('READY', flush=True)\n"
    "time.sleep(600)\n" % SLEEPER
)
WINDOWS = sys.platform == "win32"


def _name(priority: int) -> str:
    if WINDOWS:
        names = {getattr(psutil, name): name for name in dir(psutil) if name.endswith("_PRIORITY_CLASS")}
        return "%s (%d)" % (names.get(priority, "unknown class"), priority)
    return "nice %d" % priority


def _own() -> int:
    return psutil.Process().nice()


def _expected_of_a_plain_process() -> int:
    """What a process that is not raised has: NORMAL on Windows, the niceness of the test on Linux."""
    return psutil.NORMAL_PRIORITY_CLASS if WINDOWS else _own()


def _start(tmp_path: Path) -> Tuple[lab.ServerProcess, int]:
    pid_file = tmp_path / "child.pid"
    server = lab.ServerProcess("priority-test", [sys.executable, "-c", SERVER, str(pid_file)], tmp_path)
    server.start(DEAD_MAN)
    return server, int(pid_file.read_text())


def test_a_server_of_the_lab_is_high_on_windows_and_as_the_test_on_linux(tmp_path):
    server = None
    child = None
    try:
        server, child = _start(tmp_path)
        assert server.process is not None
        seen = psutil.Process(server.process.pid).nice()
        wanted = psutil.HIGH_PRIORITY_CLASS if WINDOWS else _own()
        assert seen == wanted, "a server started by ServerProcess.start has the priority %s, the lab declares %s (the test itself runs at %s)" % (_name(seen), _name(wanted), _name(_own()))
    finally:
        if server is not None:
            server.stop()
        if child is not None:
            lab.kill_tree(child)


def test_a_process_that_a_server_of_the_lab_starts_is_normal_on_windows_and_as_the_test_on_linux(tmp_path):
    server = None
    child = None
    try:
        server, child = _start(tmp_path)
        seen, wanted = psutil.Process(child).nice(), _expected_of_a_plain_process()
        assert seen == wanted, "a process that a server starts with a plain Popen has the priority %s, a child created without a priority flag must have %s" % (_name(seen), _name(wanted))
    finally:
        if server is not None:
            server.stop()
        if child is not None:
            lab.kill_tree(child)


def test_a_process_the_matrix_starts_like_its_runner_and_its_browser_is_normal_on_windows_and_as_the_test_on_linux():
    own, wanted = _own(), _expected_of_a_plain_process()
    if WINDOWS:
        assert own == psutil.NORMAL_PRIORITY_CLASS, "precondition: the process of the test itself has the priority %s, not NORMAL, so the run is not one of a user's session and a plain Popen of it says nothing" % _name(own)
    process = subprocess.Popen([sys.executable, "-c", SLEEPER], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        seen = psutil.Process(process.pid).nice()
        assert seen == wanted, "a process started as the matrix starts its runner and its browser (a plain Popen from the test) has the priority %s, wanted %s" % (_name(seen), _name(wanted))
    finally:
        lab.kill_tree(process.pid)
        process.wait(DEAD_MAN)
