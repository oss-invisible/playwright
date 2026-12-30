"""A browser that is asked to quit by itself ends at once, as a Firefox does, and its client is told. Asked to restart,
a driven browser quits and does not restart: the browser that would take its place has no client.

A person quits with the menu or the keys, or a page of Firefox asks to restart: no ``Browser.close`` reaches the browser.

The quit is asked here to Marionette (the same ``Services.startup.quit`` as the menu's, ``eAttemptQuit``, and the one that
asks no window, ``eForceQuit``). The restart is asked in the chrome context, as the restart page of Firefox does, and
what the browser answered at that moment is written to a file before it goes.

A person who quits from the menu has a client that is idle: it sends nothing while the browser quits. So the test sends
nothing either until the process is gone, because the bytes of a command would wake a thread of the browser that waits
for them and hide a hang.

The last case is a client that does not read: the reader of its end of the pipe stops, the browser starts to write an answer
larger than any channel holds, and is asked to quit in the middle of it. The browser does not wait for a reader.

Every limit here is a guard against a browser that never ends (the hang lasted more than 70 s), not the pace of one that
does: a quit takes less than a second.

Known-bad input: a browser that lets go of itself only on ``Browser.close`` -> the process is still there after 30 s. A
browser that obeys the restart -> ``restarting`` is true and ``MOZ_APP_RESTART`` is set. A browser whose pipe cannot be
stopped while a thread waits on it -> the process is still there after 30 s with the answer unread.
"""
from __future__ import annotations

import contextlib
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

import psutil
import pytest

from invisible_core.juggler import connection
from invisible_playwright import InvisiblePlaywright

import _marionette
from _waits import round_trip, wait_until

pytestmark = pytest.mark.e2e

#: From the moment the quit is asked to the end of the process.
SECONDS = 30
#: For what has to happen before the quit is asked: a browser that starts, a request that reaches the server.
STARTED_WITHIN = 180

RESTART = """
const [path] = arguments;
Services.startup.quit(Ci.nsIAppStartup.eRestart | Ci.nsIAppStartup.eAttemptQuit);
const said = JSON.stringify([Services.startup.restarting, Services.env.get("MOZ_APP_RESTART")]);
const file = Cc["@mozilla.org/file/local;1"].createInstance(Ci.nsIFile);
file.initWithPath(path);
const out = Cc["@mozilla.org/network/file-output-stream;1"].createInstance(Ci.nsIFileOutputStream);
out.init(file, -1, -1, 0);
out.write(said, said.length);
out.close();
"""

#: An answer of 20 MB: more than any pipe holds. ``/after`` is asked in a task after the one that gave the answer, so when
#: the server has it the browser has started to write the answer to its client.
LARGE_ANSWER = """
async () => {
  await fetch('/go');
  const answer = 'x'.repeat(20 << 20);
  const next = new MessageChannel();
  next.port1.onmessage = () => fetch('/after');
  next.port2.postMessage(0);
  return answer;
}
"""

class _Unread:
    """``os`` for the connection of the core, whose reader reads nothing while ``reading`` is clear: a client that does not
    read. ``read`` is what that reader alone calls."""

    def __init__(self):
        self.reading = threading.Event()
        self.reading.set()

    def read(self, fd, size):
        self.reading.wait()
        return os.read(fd, size)

    def __getattr__(self, name):
        return getattr(os, name)


@pytest.fixture
def spawned(monkeypatch):
    """The browser processes the core starts, to read how each one ends."""
    started = []
    for name in ("_spawn_windows", "_spawn_posix"):
        def spawn(executable, argv, env, real=getattr(connection, name)):
            result = real(executable, argv, env)
            started.append((argv, result[2]))
            return result

        monkeypatch.setattr(connection, name, spawn)
    return started


class _Site:
    """A page, a request the server holds until the test lets it go (``/go``), and one it only notes (``/after``)."""

    def __init__(self):
        self.go_asked, self.go, self.after = threading.Event(), threading.Event(), threading.Event()
        site = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/go":
                    site.go_asked.set()
                    site.go.wait(STARTED_WITHIN)
                elif self.path == "/after":
                    site.after.set()
                body = b"<!doctype html><title>q</title><p>quit"
                self.send_response(200)
                self.send_header("content-type", "text/html")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.go.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def site():
    served = _Site()
    yield served
    served.close()


def _minidumps(profile):
    reports = (Path(os.environ.get("APPDATA", "")) / "Mozilla" / "Firefox" if sys.platform == "win32"
               else Path.home() / ".mozilla" / "firefox") / "Crash Reports"
    return {path for root in (profile, reports) if root.is_dir() for path in root.rglob("*.dmp")}


def _end_what_is_left(profile):
    """What a red run leaves behind: every process of this profile, and its children."""
    for proc in psutil.process_iter(["cmdline"]):
        if str(profile) in (proc.info["cmdline"] or []):
            with contextlib.suppress(psutil.Error):
                for one in proc.children(recursive=True) + [proc]:
                    one.kill()


def _marionette_of(profile):
    import webfont_probe

    client = webfont_probe._Marionette(webfont_probe.marionette_active_port(profile))
    client.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
    client.sock.settimeout(SECONDS)
    return client


def _quit(marionette, flags):
    # The browser may be gone before it answers.
    with contextlib.suppress(OSError, ValueError):
        marionette.call("Marionette:Quit", {"flags": [flags]})


@contextlib.contextmanager
def _asked_from_inside(firefox_binary, spawned, url):
    """A driven browser on a page, with Marionette beside the client: what is needed to ask it to quit."""
    with InvisiblePlaywright(binary_path=firefox_binary, headless=True, humanize=False, **_marionette.launch()) as browser:
        told = []
        browser.on("disconnected", lambda *_: told.append(True))
        context = browser.new_context()
        page = context.new_page()
        page.goto(url)
        ask = round_trip(context)

        def pump():
            # A call of the client delivers the events that have arrived; once the browser is gone it answers with an error.
            with contextlib.suppress(Exception):
                ask()

        argv, process = spawned[-1]
        profile = Path(argv[argv.index("-profile") + 1])
        marionette = _marionette_of(profile)
        try:
            yield marionette, process, profile, told, pump, page
        finally:
            marionette.close()
            _end_what_is_left(profile)


def _ends(process, asked_at):
    """The exit code of the browser, which has to be gone ``SECONDS`` after ``asked_at``."""
    gone = wait_until(lambda: process.poll() is not None, max(0.0, asked_at + SECONDS - time.monotonic()),
                      lambda: time.sleep(0.05))
    assert gone, "blocked: the browser was still there %d s after it was asked" % SECONDS
    return process.poll()


@pytest.mark.parametrize("flags", ["eAttemptQuit", "eForceQuit"])
def test_the_client_hears_it_and_the_process_ends(firefox_binary, spawned, site, flags):
    with _asked_from_inside(firefox_binary, spawned, site.url) as (marionette, process, profile, told, pump, _):
        before = _minidumps(profile)
        asked_at = time.monotonic()
        _quit(marionette, flags)
        code = _ends(process, asked_at)
        assert code == 0, "the browser ended with %d" % code
        assert wait_until(lambda: told, SECONDS, pump), "the client was not told that the browser is gone"
        assert not _minidumps(profile) - before, "the browser crashed while quitting"


def test_a_restart_asked_of_a_driven_browser_is_not_a_restart(firefox_binary, spawned, site, tmp_path):
    with _asked_from_inside(firefox_binary, spawned, site.url) as (marionette, process, profile, told, pump, _):
        answer = tmp_path / "answer.json"
        marionette.call("Marionette:SetContext", {"value": "chrome"})
        asked_at = time.monotonic()
        with contextlib.suppress(OSError, ValueError):
            marionette.call("WebDriver:ExecuteScript", {"script": RESTART, "args": [str(answer)]})
        assert wait_until(lambda: answer.exists() and answer.stat().st_size, SECONDS, lambda: time.sleep(0.05)), \
            "blocked: the script that asks to restart wrote nothing"
        restarting, variable = json.loads(answer.read_text("utf-8"))
        assert (restarting, variable) == (False, ""), "the browser means to start again: %r %r" % (restarting, variable)
        code = _ends(process, asked_at)
        assert code == 0, "the browser ended with %d" % code
        assert wait_until(lambda: told, SECONDS, pump), "the client was not told that the browser is gone"


def test_a_client_that_does_not_read_does_not_hold_the_browser(firefox_binary, spawned, site, monkeypatch):
    unread = _Unread()
    monkeypatch.setattr(connection, "os", unread)
    with _asked_from_inside(firefox_binary, spawned, site.url) as (marionette, process, profile, told, pump, page):
        gone = []

        def quit_while_unread():
            try:
                if not site.go_asked.wait(STARTED_WITHIN):
                    return
                unread.reading.clear()
                site.go.set()
                if not site.after.wait(STARTED_WITHIN):
                    return
                asked_at = time.monotonic()
                _quit(marionette, "eAttemptQuit")
                gone.append(wait_until(lambda: process.poll() is not None,
                                       max(0.0, asked_at + SECONDS - time.monotonic()), lambda: time.sleep(0.05)))
            finally:
                # The reader reads again only now: a browser that is still there is ended first, so that the call returns.
                if not any(gone):
                    _end_what_is_left(profile)
                unread.reading.set()

        asker = threading.Thread(target=quit_while_unread, daemon=True)
        asker.start()
        try:
            page.evaluate(LARGE_ANSWER)
            arrived = True
        except Exception:
            arrived = False
        asker.join()
        assert gone, "blocked: the page did not ask /go, or did not give its answer"
        assert gone[0], "blocked: the browser was still there %d s after it was asked, its client not reading" % SECONDS
        # The control of the case: the answer was still on its way when the browser was asked to quit.
        assert not arrived, "the whole answer reached the client: it was not left unread"
        assert process.poll() == 0, "the browser ended with %d" % process.poll()
