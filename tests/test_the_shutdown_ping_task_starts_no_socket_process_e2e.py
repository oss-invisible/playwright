"""The background task that sends the shutdown ping, `firefox --backgroundtask pingsender`, starts no socket process (firefox-78, Linux and Windows).

What it fixes. The task's first request initialises the HTTP handler, and Mozilla's handler launches a socket process in any parent process
(`nsHttpHandler.cpp`, `LaunchSocketProcess`), though the task's HTTP stays in the task itself. On Linux that child has a file-system broker, and a broker
thread that ends while the task exits crashes it: the task runs its static destructors on exit. The crash is rare, so the test does not wait for one:
it counts the processes.

What it does. A session (seed 42, no proxy) with the telemetry server pref at a fake endpoint on 127.0.0.1 is opened and closed. The endpoint holds its
answer, so the task is alive while the process table is read. What it asserts:
* the task was seen, and its request reached the endpoint (without the task there is nothing to measure);
* the same reader, on the browser, sees the browser's own socket process: it can tell one, and the browser keeps it;
* no process started by the task is a socket process.
"""
from __future__ import annotations

import http.server
import threading
import time

import psutil
import pytest

from _session_end import EndingPlaywright

pytestmark = pytest.mark.e2e

SERVER = "toolkit.telemetry.server"
HOLD_S = 3.0
STEP_S = 0.02
# The last argument of a child of Firefox is its process type.
SOCKET_PROCESS = "socket"


class HoldingEndpoint:
    """A telemetry endpoint on 127.0.0.1 that records a request and answers it after ``HOLD_S``."""

    def __init__(self):
        self.agents = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 20

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.agents.append(self.headers.get("User-Agent"))
                time.sleep(HOLD_S)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.url = "http://localhost:%d" % self._server.server_address[1]

    def close(self):
        self._server.shutdown()
        self._server.server_close()


def _command(process):
    try:
        return process.cmdline()
    except psutil.Error:
        return []


def _descendants(process):
    try:
        return process.children(recursive=True)
    except psutil.Error:
        return []


class Reader:
    """Reads the process table until stopped: the pingsender tasks, and the socket processes of the browser and of the tasks."""

    def __init__(self):
        self.tasks = set()
        self.of_the_tasks = set()
        self.of_the_browser = set()
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def observe(self):
        for process in psutil.Process().children(recursive=True):
            command = _command(process)
            if "pingsender" in command and any(a.endswith("backgroundtask") for a in command):
                self.tasks.add(process.pid)
                self.of_the_tasks.update(c.pid for c in _descendants(process) if _command(c)[-1:] == [SOCKET_PROCESS])
            elif command[-1:] == [SOCKET_PROCESS]:
                self.of_the_browser.add(process.pid)

    def _loop(self):
        while not self._stopped.wait(STEP_S):
            self.observe()

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stopped.set()
        self._thread.join()


def test_the_task_that_sends_the_shutdown_ping_starts_no_socket_process(firefox_binary):
    endpoint = HoldingEndpoint()
    try:
        with Reader() as reader:
            with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, locale="en-US",
                                  timezone="America/New_York", extra_prefs={SERVER: endpoint.url}) as browser:
                browser.new_page().goto("about:blank", timeout=60_000)
        assert "pingsender/2.0" in endpoint.agents, "the task sent no ping: there is nothing to measure (%s)" % (endpoint.agents,)
        assert reader.tasks, "the task was never seen in the process table: there is nothing to measure"
        of_the_browser = reader.of_the_browser - reader.of_the_tasks
        assert of_the_browser, "the reader saw no socket process of the browser: it cannot tell one, or the browser lost its own"
        assert not reader.of_the_tasks, "the task started socket processes: %s" % sorted(reader.of_the_tasks)
    finally:
        endpoint.close()
