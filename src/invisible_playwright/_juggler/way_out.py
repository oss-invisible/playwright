"""The one way out of the messages a server sends to its client.

The client takes them in the order they are sent, and they are sent by threads that do not wait for each other: an event by the thread that
reads the engine, a reply by the thread that worked it out, so a reply can leave before an event the engine wrote before it. Every message of
a server leaves here. A `Place` taken in the queue holds back what is sent after it in the same lane (`Lanes`: a page, or a context with its
pages), until it is closed; a message whose lanes cannot be told waits for every place, and what is sent after it waits for it.

Nothing is held while no place is taken: a message then leaves as it is handed in, under one lock and with no look at what it says.

An `Answer` is the place of the reply of one call: taken by the reader as it hears the answer of the command the reply is, or the
message that decides what the call waits for, so that what the engine says after it reaches the client after the reply."""

from __future__ import annotations

import contextlib
import contextvars
import threading
from collections import deque
from typing import AbstractSet, Callable, Deque, Dict, FrozenSet, Iterable, Iterator, List, NamedTuple, Optional, Tuple

from invisible_core.juggler import waiting

Deliver = Callable[[Dict], None]

#: The messages that say an object is over: the client is told nothing of it, or of what lies within it, after them.
ENDS = frozenset({"close", "__dispose__"})


class Lanes(NamedTuple):
    """What a message or a place speaks of. `own`: the pages, or with no page the contexts, it is about: it waits for what is about one of
    them and holds back what comes after. `within`: what those lie within (the context of a page, the browser of a context): it waits for
    what is about one of these, and such a message waits for it, while two that only lie within the same thing do not wait for each other."""

    own: FrozenSet[str] = frozenset()
    within: FrozenSet[str] = frozenset()


def _waits(lanes: Lanes, own: AbstractSet[str], within: AbstractSet[str]) -> bool:
    """Whether a message of `lanes` waits for what is about `own`, lying within `within`."""
    return not (own.isdisjoint(lanes.own) and own.isdisjoint(lanes.within) and within.isdisjoint(lanes.own))


class Place:
    """A position in the queue of a `WayOut`, for the lanes it names (None: all of them). Closed once, from any thread: what was put in it
    leaves in its position and what it held back follows. A message held back is a place that was born closed, with that message in it."""

    __slots__ = ("_way", "lanes", "held", "closed")

    def __init__(self, way: "WayOut", lanes: Optional[Lanes], held: Iterable[Tuple[Deliver, Dict]] = (), closed: bool = False) -> None:
        self._way = way
        self.lanes = lanes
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


#: The answer of the call whose code is running: set where the call is taken (`Server._handle`) and carried with its context to the thread
#: that goes on with it. None for a call whose reply is not the answer of a command.
ANSWERING: "contextvars.ContextVar[Optional[Answer]]" = contextvars.ContextVar("answering", default=None)


def leave_the_place() -> None:
    """The running call is about to wait, or hands its work to a thread that may: the place of its answer is given up, as a place is
    never held across a wait."""
    answer = ANSWERING.get()
    if answer is not None:
        answer.leave()


def _about_to_wait(for_reply: bool) -> None:
    """The hook of the client (`juggler.waiting`): the running call is about to wait. Nothing to do when what it waits for is the reply of
    a command already written: a call holds a place only once every command it wrote is answered (`Answer.answered`), so when it holds
    one the reader has that reply already."""
    if not for_reply:
        leave_the_place()


waiting.about_to_wait = _about_to_wait


def keep_the_place() -> Optional[Callable[[], None]]:
    """`Answer.keep` of the running call; None for a call with no answer to place."""
    answer = ANSWERING.get()
    return None if answer is None else answer.keep()


@contextlib.contextmanager
def keeping_the_place() -> Iterator[Optional[Callable[[], None]]]:
    """`Answer.keeping` of the running call: yields None for a call with no answer to place, whose wait then reads for itself."""
    answer = ANSWERING.get()
    if answer is None:
        yield None
        return
    with answer.keeping() as decided:
        yield decided


class Answer:
    """The place of the reply of one call, one command after the other.

    `writing` is said by whoever writes a command of the call and `answered` by the reader when the engine answers it: the last command
    written is the one whose answer the reply is, so the place taken for an earlier one is given up there. A gesture writes several
    commands before it reads any reply, and the engine need not answer them in the order it was asked: the place is taken when no
    command of the call is out any more. A call whose reply waits for
    something the engine SAYS (a load, a history move, a page that closed) is decided by that message and not by an answer: around the
    wait (`keeping`) it is handed `decided`, which the reader calls as the message decides, and the place is the one of that moment.
    `say` sends the reply in the place. `leave` gives the place up: before the call waits for anything, because a place is never held
    across a wait (what it holds back may be what the wait is for). A place taken by `decided` is that of a wait that is over, and stays.

    `_lock` is a leaf lock, as `WayOut._lock` is: whoever holds one of them takes no lock of the core. The core calls `decided` under the
    lock of a page's lifecycle, so a thread that held one of these and asked for that one would wait for the reader that waits for it."""

    def __init__(self, way: "WayOut", lanes: Callable[[], Optional[Lanes]]) -> None:
        self._way = way
        self._lanes = lanes
        self._lock = threading.Lock()
        self._written = 0
        #: The numbers of the commands written and not answered yet.
        self._out: set = set()
        #: The number of the command whose answer the reply is; 0 when no answer takes the place.
        self._awaited = 0
        #: The reply is sent: no command written after it takes a place, which nobody would fill.
        self._said = False
        #: Inside `keeping`, where `decided` counts, and `decided` was said: `leave` then keeps the place.
        self._keeping = False
        self._kept = False
        self.place: Optional[Place] = None

    def speaks_of(self, lanes: Callable[[], Optional[Lanes]]) -> None:
        """The reply is about what `lanes` names, and not only about the object the call was asked of: what the call creates."""
        with self._lock:
            self._lanes = lanes

    def writing(self) -> int:
        """A command of the call is about to be written: its number, to hand to `answered`."""
        with self._lock:
            self._give_up()
            self._kept = False
            self._written += 1
            self._out.add(self._written)
            self._awaited = 0 if self._said else self._written
            return self._written

    def answered(self, command: int) -> None:
        """The engine answered the command of that number: asked by the reader, before it reads what the engine said next. The place is
        taken here when it was the last command out: while another is, the call waits for it, and holds nothing back."""
        with self._lock:
            self._out.discard(command)
            if self._awaited and not self._out and self.place is None:
                self.place = self._way.take(self._lanes())

    def keep(self) -> Callable[[], None]:
        """`decided`, which counts from here to the reply: for a wait that ends on another thread than the one that sets it up."""
        with self._lock:
            self._keeping = True
        return self.decided

    @contextlib.contextmanager
    def keeping(self) -> Iterator[Callable[[], None]]:
        """Around the wait of a call whose reply is decided by what the engine says: yields `decided`, for that wait. What the call does
        after the block keeps no place."""
        try:
            yield self.keep()
        finally:
            with self._lock:
                self._keeping = self._kept = False

    def decided(self) -> None:
        """The message being read decides what the call waits for: the place of the reply is here. Asked by the thread that reads it,
        under whatever lock of the core it holds; it does nothing outside `keeping`, nor once the reply is said."""
        with self._lock:
            if self._said or not self._keeping:
                return
            self._awaited = 0
            self._give_up()
            self.place = self._way.take(self._lanes())
            self._kept = True

    def leave(self) -> None:
        with self._lock:
            self._awaited = 0
            if not self._kept:
                self._give_up()

    def say(self, send: Callable[[], None]) -> None:
        """Run `send`, which sends the reply, in the place of the answer; a call that wrote nothing, or left its place, is said in turn."""
        with self._lock:
            # The thread that waited for the answer can be here before the reader has run `answered`: it takes the place itself, which
            # is still before the reader reads what came next.
            if self._awaited and self.place is None:
                self.place = self._way.take(self._lanes())
            self._awaited, self._said = 0, True
            place, self.place = self.place, None
        if place is None:
            send()
        else:
            with place.filling():
                send()

    def _give_up(self) -> None:
        place, self.place = self.place, None
        if place is not None:
            place.close()


class WayOut:
    def __init__(self, lanes_of: Callable[[Dict, object], Optional[Lanes]]) -> None:
        #: Asked only of a message sent while a place is taken: the message, and `about`, what the sender says of the call it answers.
        self._lanes_of = lanes_of
        #: A leaf lock (`Answer`): `deliver` only queues and `_lanes_of` reads the server's dispatchers, neither takes a lock of the core.
        self._lock = threading.RLock()
        #: Places and held messages, oldest first. Empty while no place is taken.
        self._queue: Deque[Place] = deque()
        #: What the entries of the queue are about, what that lies within, and how many entries hold back everything.
        self._own: set = set()
        self._within: set = set()
        self._walls = 0
        self._local = threading.local()

    def send(self, deliver: Deliver, message: Dict, about: object = None) -> None:
        """Hand `message` to `deliver` now, or in its turn when something before it is not out yet. `deliver` only queues: it is called
        under the lock, so two messages are delivered in the order they leave."""
        with self._lock:
            if not self._queue:
                deliver(message)
                return
            place = getattr(self._local, "place", None)
            if place is None:
                # What the call itself says while its place is open is before its reply: the `__create__` of what the reply names.
                answer = ANSWERING.get()
                place = answer.place if answer is not None else None
            if place is not None and not place.closed:
                if message.get("method") not in ENDS or not self._said_behind(place, message["guid"]):
                    place.held.append((deliver, message))
                    return
                # Said while it lived, and in the place the end would overtake it: the place is given up and the end goes in turn.
                place.close()
            lanes = self._lanes_of(message, about)
            if lanes is not None and not self._walls and not _waits(lanes, self._own, self._within):
                deliver(message)
                return
            self._append(Place(self, lanes, ((deliver, message),), closed=True))

    def _said_behind(self, place: Place, guid: str) -> bool:
        """Whether something said behind `place` is about `guid` or about what lies within it."""
        entries = iter(self._queue)
        for entry in entries:
            if entry is place:
                break
        return any(entry.held and (entry.lanes is None or guid in entry.lanes.own or guid in entry.lanes.within)
                   for entry in entries)

    def take(self, lanes: Optional[Lanes]) -> Place:
        """A place at the end of the queue for `lanes`. Taken by the thread whose order it is (the engine's reader)."""
        with self._lock:
            place = Place(self, lanes)
            self._append(place)
            return place

    def _append(self, place: Place) -> None:
        self._queue.append(place)
        if place.lanes is None:
            self._walls += 1
        else:
            self._own.update(place.lanes.own)
            self._within.update(place.lanes.within)

    def _close(self, place: Place) -> None:
        with self._lock:
            if place.closed:
                return
            place.closed = True
            kept: Deque[Place] = deque()
            ready: List[Tuple[Deliver, Dict]] = []
            own: set = set()
            within: set = set()
            wall = False
            for entry in self._queue:
                lanes = entry.lanes
                behind = wall or (bool(kept) if lanes is None else _waits(lanes, own, within))
                if entry.closed:
                    if not behind:
                        ready.extend(entry.held)
                        continue
                    if not entry.held:
                        continue
                kept.append(entry)
                if lanes is None:
                    wall = True
                else:
                    own.update(lanes.own)
                    within.update(lanes.within)
            self._queue, self._own, self._within = kept, own, within
            self._walls = sum(1 for entry in kept if entry.lanes is None)
            for deliver, message in ready:
                deliver(message)
