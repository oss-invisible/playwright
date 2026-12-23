"""The background task that sends the shutdown ping, `firefox --backgroundtask pingsender`, starts no socket process (firefox-78, Linux and Windows).

What it fixes. The task's first request initialises the HTTP handler, and Mozilla's handler launches a socket process in any parent process
(`nsHttpHandler.cpp`, `LaunchSocketProcess`), though the task's HTTP stays in the task itself. On Linux that child has a file-system broker, and a broker
thread that ends while the task exits crashes it: the task runs its static destructors on exit. The crash is rare, so the test does not wait for one:
it counts the processes.

What it does. A session (seed 42, no proxy) with the telemetry server pref at a fake endpoint on 127.0.0.1 is opened and closed. The endpoint holds its
answer, so the task is alive while the process table is read. The task outlives the browser that started it, so it is not looked for among the
descendants of the test: it is the process whose command line has `--backgroundtask`, `pingsender` and the address of this endpoint (its port belongs to
this test alone), and its children are read from the task itself. What it asserts:
* the request reached the endpoint, and the task was read alive while the endpoint held it (without that there is nothing to measure);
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
        self.holding = threading.Event()
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 20

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.agents.append(self.headers.get("User-Agent"))
                outer.holding.set()
                time.sleep(HOLD_S)
                outer.holding.clear()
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
    """Reads the process table until stopped: the pingsender tasks of ``endpoint``, and the socket processes of the browser and of the tasks."""

    def __init__(self, endpoint):
        self._endpoint = endpoint
        self.tasks = {}
        self.read_while_held = False
        self.of_the_tasks = set()
        self.of_the_browser = set()
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _is_task(self, command):
        return ("pingsender" in command and any(a.endswith("backgroundtask") for a in command)
                and any(a.startswith(self._endpoint.url + "/") for a in command))

    def observe(self):
        for process in psutil.process_iter():
            if process.pid not in self.tasks and self._is_task(_command(process)):
                self.tasks[process.pid] = process
        for task in self.tasks.values():
            held = self._endpoint.holding.is_set()
            try:
                children = task.children(recursive=True)
            except psutil.Error:
                continue
            self.of_the_tasks.update(c.pid for c in children if _command(c)[-1:] == [SOCKET_PROCESS])
            self.read_while_held |= held and self._endpoint.holding.is_set()
        for process in _descendants(psutil.Process()):
            if _command(process)[-1:] == [SOCKET_PROCESS]:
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
        with Reader(endpoint) as reader:
            with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False, locale="en-US",
                                  timezone="America/New_York", extra_prefs={SERVER: endpoint.url}) as browser:
                browser.new_page().goto("about:blank", timeout=60_000)
        assert "pingsender/2.0" in endpoint.agents, "the task sent no ping: there is nothing to measure (%s)" % (endpoint.agents,)
        assert reader.read_while_held, ("the task was never read alive while the endpoint held its request: there is nothing to measure "
                                        "(tasks seen: %s)" % sorted(reader.tasks))
        of_the_browser = reader.of_the_browser - reader.of_the_tasks
        assert of_the_browser, "the reader saw no socket process of the browser: it cannot tell one, or the browser lost its own"
        assert not reader.of_the_tasks, "the task started socket processes: %s" % sorted(reader.of_the_tasks)
    finally:
        endpoint.close()
