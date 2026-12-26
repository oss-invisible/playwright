"""The sender of a held shutdown ping is read from the connection of its request, whatever a scan of the process table sees.

⛔ THE KNOWN-BAD INPUT: `tasks seen: []` with the ping received (a candidate round, Windows), from a reader that had to find the task by sampling
the table while the endpoint slept. The stand-in here runs with the command line of the background task and the scan of the table returns nothing.
"""
from __future__ import annotations

import subprocess
import sys
import threading
import time

import psutil

from test_the_shutdown_ping_task_starts_no_socket_process_e2e import HoldingEndpoint, Reader

GUARD_S = 30

STAND_IN = """
import subprocess, sys, urllib.request
child = None
if sys.argv[-1] == "with-a-socket-process":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "socket"])
try:
    print(child.pid if child else 0, flush=True)
    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(sys.argv[3].replace("localhost", "127.0.0.1"), b"x", timeout=30).read()
finally:
    if child:
        child.kill()
        child.wait()
"""


# The same sender, whose socket process is started only after its request has been answered. It lives until a line arrives on its input.
LATE_CHILD = """
import subprocess, sys, urllib.request
urllib.request.build_opener(urllib.request.ProxyHandler({})).open(sys.argv[3].replace("localhost", "127.0.0.1"), b"x", timeout=30).read()
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "socket"])
try:
    print(child.pid, flush=True)
    sys.stdin.readline()
finally:
    child.kill()
    child.wait()
"""


def held(monkeypatch, *extra):
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: iter(()))
    endpoint = HoldingEndpoint()
    try:
        ran = subprocess.run([sys.executable, "-c", STAND_IN, "--backgroundtask", "pingsender", endpoint.url + "/submit/x", *extra],
                             capture_output=True, text=True, timeout=60)
        assert ran.returncode == 0, ran.stderr
        return endpoint, int(ran.stdout.split()[0])
    finally:
        endpoint.close()


def test_the_sender_is_read_while_its_request_is_held_without_a_scan_of_the_process_table(monkeypatch):
    endpoint, _ = held(monkeypatch)
    assert len(getattr(endpoint, "tasks", ())) == 1, "the request was answered and its sender was not read: %s" % getattr(endpoint, "not_read", None)
    assert endpoint.of_the_tasks == set()


def test_a_socket_process_of_the_sender_is_read(monkeypatch):
    endpoint, child = held(monkeypatch, "with-a-socket-process")
    assert child in getattr(endpoint, "of_the_tasks", ()), "the socket process of the sender was not read"


def test_a_socket_process_started_after_the_answer_is_read_while_the_sender_lives(monkeypatch):
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: iter(()))
    endpoint = HoldingEndpoint(watch_s=0)
    try:
        with Reader(endpoint):
            sender = subprocess.Popen([sys.executable, "-c", LATE_CHILD, "--backgroundtask", "pingsender", endpoint.url + "/submit/x"],
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                child = int(sender.stdout.readline())
                guard = time.monotonic() + GUARD_S
                while child not in endpoint.of_the_tasks and time.monotonic() < guard:
                    threading.Event().wait(0.02)
                assert child in endpoint.of_the_tasks, "the socket process started after the answer was not read"
            finally:
                sender.communicate("done\n", timeout=60)
    finally:
        endpoint.close()
