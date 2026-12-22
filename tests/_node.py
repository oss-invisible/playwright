"""The one way a test of this suite runs `node`.

How long `node` takes to start is the business of the machine: on a fresh Windows runner the first launch of the job has taken up to 20.5 s (measured), and in
one run two calls that counted the start reached their 60 s. So the script says that it has started, that line is waited for with no limit of ours, and the limit of the script is
counted from it. A `node` that never starts is ended by the limit of the test (`node_test`).
"""
from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

_STARTED = "node-started"
_PROLOGUE = "process.stdout.write('%s\\n');\n" % _STARTED

#: The seconds the script has from its first line.
SCRIPT_S = 60
#: The limit of a test that runs `node`, start included: the per-test limit of the e2e run.
TEST_S = 420


def node_test(test):
    """Marks a test that runs `node`: skipped where there is none, ended after `TEST_S` if `node` never answers."""
    test = pytest.mark.timeout(TEST_S, method="thread")(test)
    return pytest.mark.skipif(shutil.which("node") is None, reason="needs node")(test)


def _wait_for_node_to_start(process):
    sys.stderr.write("waiting for node to start: it has not started yet\n")
    line = process.stdout.readline()
    sys.stderr.write("node started\n" if line else "node did not start\n")
    return line


def run_node(script, *, script_s=SCRIPT_S, command=("node", "-")):
    """Runs `script` in `node` and returns what it wrote on its standard output; a failure names the phase it happened in."""
    # unbuffered: reading the first line must not take what the rest of the output is read from
    process = subprocess.Popen(list(command), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
    try:
        try:
            process.stdin.write((_PROLOGUE + script).encode("utf-8"))
            process.stdin.close()
        except OSError:
            pass  # it ended before it read the script: the missing first line says so below
        process.stdin = None
        if _wait_for_node_to_start(process).strip() != _STARTED.encode():
            _, err = process.communicate()
            raise AssertionError("node did not start (exit code %s): %s" % (process.returncode, err.decode("utf-8", "replace")))
        try:
            out, err = process.communicate(timeout=script_s)
        except subprocess.TimeoutExpired:
            process.kill()
            _, err = process.communicate()
            raise AssertionError("node started and its script did not finish in %s s: %s" % (script_s, err.decode("utf-8", "replace"))) from None
        assert process.returncode == 0, "the script of node failed (exit code %s): %s" % (process.returncode, err.decode("utf-8", "replace"))
        return out.decode("utf-8")
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
