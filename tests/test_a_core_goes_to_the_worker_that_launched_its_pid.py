"""A core goes to the test of the pytest process that launched its pid, not to whichever test ends first.

The cores of every xdist worker of an e2e job land in one folder. Taken by moment, the core of a browser that died at launch
went to a passing test of another worker, and the failing test said "no core file" (run 51590786889). Here two processes use
`tests/_crash_cores.py` as two workers do: one starts a process, this one ends a test first.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import _crash_cores

pytestmark = pytest.mark.unit

OTHER_WORKER = """
import subprocess, sys
import _crash_cores

_crash_cores.lift_the_core_limit_of_the_session()
browser = subprocess.Popen([sys.executable, "-c", ""])
browser.wait()
print(browser.pid, flush=True)
sys.stdin.readline()
_crash_cores.after_the_report("test_b", "call", True)
"""


@pytest.mark.parametrize("name", ["core.pool.%d", "core.Web Content.%d.1797655899"], ids=["without-time", "with-time"])
def test_the_test_that_ends_first_leaves_the_core_of_another_worker(monkeypatch, tmp_path, name):
    cores = tmp_path / "cores"
    cores.mkdir()
    monkeypatch.setenv("INVPW_CORE_DIR", str(cores))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parent))
    monkeypatch.setattr(_crash_cores, "gdb", lambda: None)
    other = subprocess.Popen([sys.executable, "-c", OTHER_WORKER], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        pid = int(other.stdout.readline())
        core = cores / (name % pid)
        core.write_bytes(b"core")

        _crash_cores.after_the_report("test_a", "teardown", False)
        assert core.exists(), "a passing test took the core of a process another worker launched: %s" % sorted(os.listdir(str(cores)))

        other.stdin.write("\n")
        other.stdin.flush()
        assert other.wait(timeout=60) == 0
    finally:
        other.kill()
        other.wait()
    notes = (tmp_path / "invpw-evidence" / "cores" / "test_b" / "notes.txt").read_text(encoding="utf-8")
    assert not core.exists() and core.name in notes, "the worker that launched the pid did not get its core: %s" % notes


def test_a_core_of_a_pid_nobody_wrote_down_is_taken_as_before(monkeypatch, tmp_path):
    core = tmp_path / "core.pool.4194000.1797655899"
    core.write_bytes(b"core")
    assert not _crash_cores.started_by_another(core)
