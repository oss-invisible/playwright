"""What the browser writes to its output, read by every e2e test that launches the engine, and the lines that fail the test.

The core reads the browser's stdout and stderr (one pipe) through ``invisible_core.juggler.connection.ProcessOutput``, one reader for the whole life of the process, and keeps the last 200 lines. Nothing in the e2e suites looked at those
lines: a line the engine writes to say that it did something it should not have done passed in silence. The check is here: while an e2e test runs, a tee in front of that reader (the bytes are the ones the reader gets, and the browser cannot
tell) matches every line against ``FAILING_LINES``; the test fails, at its teardown, naming each line it saw.

``tests/conftest.py`` installs it for every test marked ``e2e`` (``_the_browser_log_holds_no_line_that_fails_the_test``), and around every module that holds one (``_the_browser_log_of_a_module_holds_no_line_that_fails_it``): a browser a
module-scoped fixture starts is running before the fixture of the first test is set up, and its lines fail the module at its end. A browser that a test starts in a child process of its own (the A/B oracles) is not seen from here: its output is
kept by ``scripts/ci_crash_evidence.py`` and judged by the oracle.

THE LINES.

  * An expired wait for ``popupshown``. The engine's Juggler (``juggler/protocol/PageHandler.js``, ``_waitForPopupOfPress``) holds the release of a click until the popup its press opened (a select dropdown) says ``popupshown``, at most one
    second, and when the second passes it goes on and writes ``WARNING: popup <id> did not say popupshown within <ms> ms of its press, the release goes on``. The release that goes on is one the dropdown may drop, so a click that a test saw
    pass can have lost its ``mouseup``. The text here is the engine's, character for character; the id is the popup's element id (or its tag name) and the number is ``POPUP_SHOWN_WAIT_MS``.
  * An expired wait for the press of a release. The same handler holds a click's release at its gate until the page has handled the press (``_holdReleaseForItsPress``), at most five seconds, and then writes ``WARNING: the press of
    this release was not handled by the page within 5 s, the release goes on``: the release may reach a page that never saw its press.
  * A request held back for its context. Juggler's proxy filter (``juggler/NetworkObserver.js``) keeps off the network a request whose loading or triggering principal, or BrowsingContext, is of another context than the channel's own, and writes
    ``Juggler: held back a request born outside the context of its page``. The browser makes no such request on any page: the line means the engine gave a request of a page to another context.
"""
from __future__ import annotations

import re
import threading
from typing import List

import pytest

#: The lines of the browser's output that fail an e2e test, each with what it means (the message names both the line and this).
FAILING_LINES = (
    (re.compile(r"WARNING: popup \S+ did not say popupshown within \d+ ms of its press, the release goes on"),
     "a release waited for the popup its press opened to say popupshown, and went on without it (the engine's bound passed)"),
    (re.compile(r"WARNING: the press of this release was not handled by the page within \d+ s, the release goes on"),
     "a release waited for its press to be handled by the page, and went on without it (the engine's bound passed)"),
    (re.compile(r"Juggler: held back a request born outside the context of its page"),
     "a request made for a page was not in the context of that page, and was kept off the network"),
)


def failing(text: str) -> List[str]:
    """The lines of ``text`` that fail a test, each as ``line  <- what it means``."""
    found = []
    for line in text.splitlines():
        for pattern, meaning in FAILING_LINES:
            hit = pattern.search(line)
            if hit:
                found.append("%s  <- %s" % (hit.group(0), meaning))
    return found


class Sink:
    """What the browsers of one test wrote that fails it, and the readers that were tee'd."""

    def __init__(self) -> None:
        self.lines: List[str] = []
        self.outputs: list = []
        self._lock = threading.Lock()

    def add(self, text: str) -> None:
        found = failing(text)
        if found:
            with self._lock:
                self.lines.extend(found)

    def keep(self, output) -> None:
        """Hold ``output`` for ``fail_if_any`` and let go of every reader that has already reached the end: its lines are in ``self.lines`` and there is nothing left to wait for. A test that launches many times would otherwise keep every
        reader, its thread and its pipe alive to its end, and a test that measures what a launch leaves behind would measure this list."""
        with self._lock:  # two launches on two threads: neither reader may be lost
            self.outputs = [o for o in self.outputs if _still_reading(o)] + [output]

    def fail_if_any(self, wait: float = 0.5) -> None:
        """Fail the test, naming every line, when a browser of the test wrote one. A browser that has just closed has its last lines still in the pipe: its reader is given ``wait`` seconds to reach the end."""
        for output in self.outputs:
            if _still_reading(output):
                output._thread.join(wait)
        with self._lock:
            lines = list(self.lines)
        if lines:
            pytest.fail("the browser's output holds %d line(s) that fail an e2e test:\n  %s" % (len(lines), "\n  ".join(lines)), pytrace=False)


def _still_reading(output) -> bool:
    thread = getattr(output, "_thread", None)
    return thread is not None and thread.is_alive()


class ScanStream:
    """The stream the core's reader reads, with every line it reads matched against ``FAILING_LINES``: the same lines in the same order to the same reader, and nothing written to the browser."""

    def __init__(self, stream, sink: Sink) -> None:
        self._stream, self._sink = stream, sink

    def readline(self, *args):
        line = self._stream.readline(*args)
        if line:
            try:
                self._sink.add(line.decode("utf-8", "replace") if isinstance(line, bytes) else str(line))
            except Exception:  # noqa: BLE001 - a check never breaks a launch
                pass
        return line

    def __getattr__(self, name):
        return getattr(self._stream, name)


def install(monkeypatch, sink: Sink) -> None:
    """Put the tee in front of the reader of every browser the process launches through the core, until ``monkeypatch`` undoes it."""
    from invisible_core.juggler.connection import ProcessOutput

    original = ProcessOutput.__init__

    def init(self, stream, *args, **kwargs):
        original(self, ScanStream(stream, sink), *args, **kwargs)
        sink.keep(self)

    monkeypatch.setattr(ProcessOutput, "__init__", init)
