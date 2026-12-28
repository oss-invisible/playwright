"""The end of the start of a browser, read in the log of the engine: every arm of the bank opens its first page after it.

Marionette answers only after `browser-idle-startup-tasks-finished`, so retail navigated a browser whose start was over; ours is
driven about two seconds before that. A page tells the two states apart (the process of its first frame of another site, and how
often a request in flight at a redirect still ends), so the bank compared two states of a browser and not two browsers.

The engine says each notification in the log of the module `ObserverService`, to every client and with nothing a page reads. Every
arm has the same log. The wait is for that line and for no length of time: without it the arm is red.
"""
from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path

TOPIC = "browser-idle-startup-tasks-finished"
ANNOUNCED = ("NotifyObservers(%s)" % TOPIC).encode("ascii")
# sync: a line is in the file when it is said, not when the buffer fills. rotate: the log of a whole pass stays under 40 MB a process.
LOG_MODULES = "sync,rotate:40,ObserverService:4"
LIMIT_S = 120.0


def environment(folder: Path) -> dict:
    """The variables that make the browser launched with them say in `folder` what it notifies."""
    return {"MOZ_LOG": LOG_MODULES, "MOZ_LOG_FILE": str(Path(folder) / "observers")}


@contextlib.contextmanager
def logged(folder: Path):
    """`os.environ` with that log, for a launch that takes the environment of the browser from it; then as it was."""
    before = {name: os.environ.get(name) for name in environment(folder)}
    os.environ.update(environment(folder))
    try:
        yield
    finally:
        for name, value in before.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def wait(folder: Path) -> None:
    """Returns when the browser that logs in `folder` has said that the idle tasks of its start are done."""
    deadline = time.monotonic() + LIMIT_S
    while True:
        for log in Path(folder).glob("observers*"):
            with contextlib.suppress(OSError):  # a file that rotates away while it is read: the next look finds the others
                if ANNOUNCED in log.read_bytes():
                    return
        if time.monotonic() > deadline:
            raise RuntimeError("the browser did not say %s in %g s: the page would meet a browser still starting" % (TOPIC, LIMIT_S))
        time.sleep(0.02)
