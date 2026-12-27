"""The background task that sends the shutdown ping, `firefox --backgroundtask pingsender`, starts no socket process (firefox-78, Linux and Windows).

What it fixes. The task's first request initialises the HTTP handler, and Mozilla's handler launches a socket process in any parent process
(`nsHttpHandler.cpp`, `LaunchSocketProcess`), though the task's HTTP stays in the task itself. On Linux that child has a file-system broker, and a broker
thread that ends while the task exits crashes it: the task runs its static destructors on exit. The crash is rare, so the test does not wait for one:
it counts the processes.

Firefox 162 has no socket process (Mozilla bug 2077172), so neither the task nor the browser has one: the two counts stay, and a socket process
that came back would show here.

What it does. A session (seed 42, no proxy) with the telemetry server pref at a fake endpoint on 127.0.0.1 is opened and closed. The endpoint holds its
answer until it has read the sender (`HoldingEndpoint`): the process that holds the connection of the request, which is the task, outlives the
browser that started it and so is not looked for among the descendants of the test. Its command line has `--backgroundtask`, `pingsender` and the
address of this endpoint. Its children are read from the task itself: at least once before the answer, then for the whole hold, then by the
`Reader` for as long as the task lives and the session is being watched. What it asserts:
* the request reached the endpoint, and the task was read alive while the endpoint held it (without that there is nothing to measure);
* the same reader, on the browser, sees no socket process: Firefox 162 has none (that the reader can tell one is held by
  tests/test_the_sender_of_a_held_ping_is_read_from_its_connection.py);
* no process started by the task is a socket process.

⛔ THE KNOWN-BAD INPUT: the sender used to be looked for by a thread that sampled the whole process table while the endpoint slept a fixed time.
Nothing tied a pass of that sampling to the request, and a candidate round on a loaded Windows runner ended with the ping received and no pass that
had seen its task (`tasks seen: []`). The process is now taken from the connection of the held request: its owner is, by construction, alive and
identified, whatever the machine is doing.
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
STEP_S = 0.02
# The last argument of a child of Firefox is its process type.
SOCKET_PROCESS = "socket"


def command_of(process):
    try:
        return process.cmdline()
    except psutil.Error:
        return []


def socket_processes_under(process):
    """The pids of the socket processes among the descendants of ``process``."""
    try:
        children = process.children(recursive=True)
    except psutil.Error:
        return set()
    return {child.pid for child in children if command_of(child)[-1:] == [SOCKET_PROCESS]}


def owner_of(client_port, server_port):
    """The process that holds the connection from ``client_port`` to ``server_port`` of this machine, or None."""
    for connection in psutil.net_connections("tcp"):
        if (connection.pid and connection.laddr and connection.raddr and connection.laddr.port == client_port
                and connection.raddr.port == server_port):
            return psutil.Process(connection.pid)
    return None


class HoldingEndpoint:
    """A telemetry endpoint on 127.0.0.1. It answers a POST only after it has read, from the connection of that request, the process that sent it
    and, for ``watch_s`` from then on, the socket processes that process started (a child is launched without the request waiting for it). A sender
    counts as a task only once its children have been read while it was alive; the process is kept, so a ``Reader`` goes on reading it."""

    def __init__(self, watch_s=3.0, step_s=0.02):
        self.agents = []
        self.tasks = {}                 # pid -> command line of the sender of a held request
        self.of_the_tasks = set()       # socket processes started by those senders
        self.senders = []               # the processes of those senders, read by a Reader for as long as they live
        self.not_read = []              # why a held request's sender could not be read
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 20

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.agents.append(self.headers.get("User-Agent"))
                outer._read_sender(self.client_address[1], self.server.server_address[1], watch_s, step_s)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        self.url = "http://localhost:%d" % self._server.server_address[1]

    def is_task(self, command):
        return ("pingsender" in command and any(a.endswith("backgroundtask") for a in command)
                and any(a.startswith(self.url + "/") for a in command))

    def _read_sender(self, client_port, server_port, watch_s, step_s):
        try:
            sender = owner_of(client_port, server_port)
            if sender is None:
                self.not_read.append("no process holds the connection from port %d" % client_port)
                return
            command = sender.cmdline()
            if not self.is_task(command):
                self.not_read.append("the sender is not the background task: %s" % (command,))
                return
            self.senders.append(sender)
            sender.children(recursive=True)         # this read must succeed, or there is nothing to say about this sender
            if not sender.is_running():
                self.not_read.append("the sender ended before its children were read")
                return
            self.tasks[sender.pid] = command
            deadline = time.monotonic() + watch_s
            while True:
                self.of_the_tasks |= socket_processes_under(sender)
                if time.monotonic() >= deadline:
                    break
                time.sleep(step_s)
        except psutil.Error as error:
            self.not_read.append("%s: %s" % (type(error).__name__, error))

    def close(self):
        self._server.shutdown()
        self._server.server_close()


class Reader:
    """Reads, until stopped, the socket processes among the descendants of the test (the browser's own) and, into the endpoint, those of every
    sender of a held request."""

    def __init__(self, endpoint):
        self._endpoint = endpoint
        self.of_the_browser = set()
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def _loop(self):
        while not self._stopped.wait(STEP_S):
            self.of_the_browser |= socket_processes_under(psutil.Process())
            for sender in list(self._endpoint.senders):
                self._endpoint.of_the_tasks |= socket_processes_under(sender)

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
        assert endpoint.tasks, ("the task was never read alive while the endpoint held its request: there is nothing to measure (%s)"
                                % (endpoint.not_read,))
        of_the_browser = reader.of_the_browser - endpoint.of_the_tasks
        assert not of_the_browser, "Firefox 162 has no socket process, and the browser has: %s" % sorted(of_the_browser)
        assert not endpoint.of_the_tasks, "the task started socket processes: %s" % sorted(endpoint.of_the_tasks)
    finally:
        endpoint.close()
