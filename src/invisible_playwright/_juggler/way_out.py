"""The one way out of the messages a server sends to its client.

The client takes them in the order they are sent, and they are sent by threads that do not wait for each other: an event by the thread that
reads the engine, a reply by the thread that worked it out, so a reply can leave before an event the engine wrote before it. Every message of
a server leaves here. A `Place` taken in the queue holds back what is sent after it and speaks of the same page, until it is closed; a message
that speaks of no page waits for every place, and what is sent after it waits for it.

Nothing is held while no place is taken: a message then leaves as it is handed in, under one lock and with no look at what it says."""

from __future__ import annotations

import contextlib
import threading
from collections import deque
from typing import Any, Callable, Deque, Dict, FrozenSet, Iterable, Iterator, List, Optional, Tuple

#: The pages a message or a place speaks of; None: no page in particular, and so every one of them.
Pages = Optional[FrozenSet[str]]
Deliver = Callable[[Dict], None]


class Place:
    """A position in the queue of a `WayOut`, for the pages it names. Closed once, from any thread: what was put in it leaves in its
    position and what it held back follows. A message held back is a place that was born closed, with that message in it."""

    __slots__ = ("_way", "pages", "held", "closed")

    def __init__(self, way: "WayOut", pages: Pages, held: Iterable[Tuple[Deliver, Dict]] = (), closed: bool = False) -> None:
        self._way = way
        self.pages = pages
        self.held: List[Tuple[Deliver, Dict]] = list(held)
        self.closed = closed

    @contextlib.contextmanager
    def filling(self) -> Iterator[None]:
        """What this thread sends inside goes into this place, which is closed at the end, also on an error. The block waits for nothing
        the client has to do: what the place holds back would never reach it."""
        local = self._way._local
        before = getattr(local, "place", None)
        local.place = self
        try:
            yield
        finally:
            local.place = before
            self.close()

    def close(self) -> None:
        self._way._close(self)


class WayOut:
    def __init__(self, pages_of: Callable[[Dict, Optional[str]], Pages]) -> None:
        #: Asked only of a message sent while a place is taken: the message, and the guid of the object whose call it answers.
        self._pages_of = pages_of
        self._lock = threading.RLock()
        #: Places and held messages, oldest first. Empty while no place is taken.
        self._queue: Deque[Place] = deque()
        #: Every page an entry of the queue speaks of, and how many entries speak of no page.
        self._spoken: set = set()
        self._walls = 0
        self._local = threading.local()

    def send(self, deliver: Deliver, message: Dict, about: Optional[str] = None) -> None:
        """Hand `message` to `deliver` now, or in its turn when something before it is not out yet. `deliver` only queues: it is called
        under the lock, so two messages are delivered in the order they leave."""
        with self._lock:
            if not self._queue:
                deliver(message)
                return
            place = getattr(self._local, "place", None)
            if place is not None and not place.closed:
                place.held.append((deliver, message))
                return
            pages = self._pages_of(message, about)
            if pages is not None and not self._walls and self._spoken.isdisjoint(pages):
                deliver(message)
                return
            self._append(Place(self, pages, ((deliver, message),), closed=True))

    def take(self, pages: Pages) -> Place:
        """A place at the end of the queue for `pages`. Taken by the thread whose order it is (the engine's reader)."""
        with self._lock:
            place = Place(self, pages)
            self._append(place)
            return place

    def _append(self, place: Place) -> None:
        self._queue.append(place)
        if place.pages is None:
            self._walls += 1
        else:
            self._spoken.update(place.pages)

    def _close(self, place: Place) -> None:
        with self._lock:
            if place.closed:
                return
            place.closed = True
            kept: Deque[Place] = deque()
            ready: List[Tuple[Deliver, Dict]] = []
            blocked: set = set()
            wall = False
            for entry in self._queue:
                pages = entry.pages
                behind = wall or (bool(kept) if pages is None else not blocked.isdisjoint(pages))
                if entry.closed:
                    if not behind:
                        ready.extend(entry.held)
                        continue
                    if not entry.held:
                        continue
                kept.append(entry)
                if pages is None:
                    wall = True
                else:
                    blocked.update(pages)
            self._queue = kept
            self._walls = sum(1 for entry in kept if entry.pages is None)
            self._spoken = {page for entry in kept if entry.pages is not None for page in entry.pages}
            for deliver, message in ready:
                deliver(message)
