"""R1 of the way out of a server (F429): a place is never held while something is waited for.

While a thread fills a place, a wait for a reply of the engine is an error of the test that runs: what the place holds back may be what
the waited-for thing needs, a dialog of the page first of all. `send` is this wait and the write before it. A reply that is in already may
be read (`wait(0)`): nothing waits there.

The same while the answer of the running call holds its place (`way_out.Answer`, taken by the reader): there a reply that has not come,
a `sleep` and a wait on a condition are each the error.

The watch is put in once, for the whole session: what it wraps stays wrapped once, whatever a test replaces and puts back, and a test
only judges what was refused (`tests/conftest.py`). The `time` of the process is not changed: each module of the product and of the core
that sleeps is given its own (`_module_time.own_time`). Not seen, because they do not read the `time` of their module when they sleep:
the default `wait=time.sleep` of the core's `juggler/_stroke.py`, `download._SLEEP` and `release._sleep`, all bound when the module is
imported, and the stamp writer of `seal`, which imports `time` itself."""
from __future__ import annotations

import contextlib
import functools
import importlib
import threading
import time
from pathlib import Path

from _module_time import own_time

#: the packages whose modules that sleep are watched
PACKAGES = ("invisible_playwright", "invisible_core")

#: what was waited for where a place was held, since a test last judged it
waits: list = []
#: each message that held back every lane, because it named a guid its server never registered (R3), since a test last judged it
strangers: list = []


def _sleepers():
    """The modules of `PACKAGES` that sleep, found in their sources."""
    for name in PACKAGES:
        root = Path(importlib.import_module(name).__file__).parent
        for path in sorted(root.rglob("*.py")):
            if "time.sleep" not in path.read_text(encoding="utf-8"):
                continue
            parts = path.relative_to(root).with_suffix("").parts
            module = importlib.import_module(".".join([name, *(part for part in parts if part != "__init__")]))
            if getattr(module, "time", None) is time:
                yield module


def install(patch) -> None:
    """Puts the watch in through `patch`, a `pytest.MonkeyPatch` whose end takes it out."""
    from invisible_core.juggler.connection import PendingReply
    from invisible_playwright._juggler.dispatcher import Server
    from invisible_playwright._juggler.way_out import ANSWERING, Place

    filling = threading.local()
    fill, wait, condition_wait, lanes_of = Place.filling, PendingReply.wait, threading.Condition.wait, Server._lanes_of

    def answering_holds_a_place() -> bool:
        answer = ANSWERING.get()
        return answer is not None and answer.place is not None

    def refuse(what):
        waits.append(what)
        raise AssertionError("a place is held while %s is waited for" % what)

    @functools.wraps(fill)
    @contextlib.contextmanager
    def watched_filling(place):
        with fill(place):
            filling.depth = getattr(filling, "depth", 0) + 1
            try:
                yield
            finally:
                filling.depth -= 1

    @functools.wraps(wait)
    def watched_wait(reply, timeout=30.0):
        if getattr(filling, "depth", 0):
            if not (timeout == 0 and reply.done()):
                waits.append(reply.method)
                raise AssertionError("a place is held while the reply of %s is waited for" % reply.method)
        # The place is looked at first. The reader wakes the wait and then takes the place of that very reply (`Connection._settle`), so
        # with the reply asked first it can be not in yet, and its own place be there a moment later.
        elif answering_holds_a_place() and not reply.done():
            waits.append(reply.method)
            raise AssertionError("a place is held while the reply of %s is waited for" % reply.method)
        return wait(reply, timeout)

    def watched_sleep(seconds):
        if answering_holds_a_place():
            refuse("a sleep")
        return time.sleep(seconds)

    @functools.wraps(condition_wait)
    def watched_condition_wait(condition, timeout=None):
        if answering_holds_a_place():
            refuse("a condition")
        return condition_wait(condition, timeout)

    @functools.wraps(lanes_of)
    def watched_lanes_of(server, message, about):
        lanes = lanes_of(server, message, about)
        if lanes is None:
            strangers.append(message)
        return lanes

    patch.setattr(Place, "filling", watched_filling)
    patch.setattr(PendingReply, "wait", watched_wait)
    patch.setattr(threading.Condition, "wait", watched_condition_wait)
    patch.setattr(Server, "_lanes_of", watched_lanes_of)
    for module in _sleepers():
        own_time(patch, module, sleep=watched_sleep)
