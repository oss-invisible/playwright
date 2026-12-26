"""R1 of the way out of a server (F429): a place is never held while something is waited for.

While a thread fills a place, a wait for a reply of the engine is an error of the test that runs: what the place holds back may be what
the waited-for thing needs, a dialog of the page first of all. `send` is this wait and the write before it. A reply that is in already may
be read (`wait(0)`): nothing waits there."""
from __future__ import annotations

import contextlib
import threading


@contextlib.contextmanager
def watch():
    """While the block runs, each wait for a reply of the engine made by a thread that fills a place raises and is listed."""
    from invisible_core.juggler.connection import PendingReply
    from invisible_playwright._juggler.way_out import Place

    filling, waits = threading.local(), []
    fill, wait = Place.filling, PendingReply.wait

    @contextlib.contextmanager
    def watched_filling(place):
        with fill(place):
            filling.depth = getattr(filling, "depth", 0) + 1
            try:
                yield
            finally:
                filling.depth -= 1

    def watched_wait(reply, timeout=30.0):
        if getattr(filling, "depth", 0) and not (timeout == 0 and reply.done()):
            waits.append(reply.method)
            raise AssertionError("a place is held while the reply of %s is waited for" % reply.method)
        return wait(reply, timeout)

    Place.filling, PendingReply.wait = watched_filling, watched_wait
    try:
        yield waits
    finally:
        Place.filling, PendingReply.wait = fill, wait


@contextlib.contextmanager
def strangers():
    """R3 of the way out: while the block runs, each message that held back every lane, because it named a guid its server never registered,
    is listed."""
    from invisible_playwright._juggler.dispatcher import Server

    found: list = []
    told = Server._lanes_of

    def watched(server, message, about):
        lanes = told(server, message, about)
        if lanes is None:
            found.append(message)
        return lanes

    Server._lanes_of = watched
    try:
        yield found
    finally:
        Server._lanes_of = told
