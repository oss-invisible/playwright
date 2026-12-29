"""Stand-ins for what the server's pointer talks to: the page's engine side
(`Actions`), the page's script (`InjectedScript`) and a clock.

Nothing launches a browser. `make_pointer` builds a real `Pointer` over them, the
way `PageDispatcher._build` does, and the page records what the engine would
receive.
"""
from __future__ import annotations

from invisible_core.juggler import _pacing
from invisible_core.juggler.actions import Actions
from invisible_playwright._juggler import pointer as pointer_mod
from invisible_playwright._juggler.pointer import Pointer

# A 100x40 control at (400, 300): centre exactly (450, 320).
BOX = {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}


class VirtualClock:
    """A clock that only advances when something sleeps.

    Plumbing assertions must not be at the mercy of what the machine running
    them was doing at the time. The dispatcher drops waypoints it cannot
    deliver on time; against a clock that never falls behind nothing is dropped
    and the behaviour is exactly reproducible."""

    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += max(0.0, seconds)


class LateClock(VirtualClock):
    """A platform that always oversleeps by a fixed amount: Windows with its
    default 15.6 ms timer tick, in a form that can be asserted on exactly."""

    def __init__(self, overshoot: float = 0.006) -> None:
        super().__init__()
        self.overshoot = overshoot

    def sleep(self, seconds: float) -> None:
        self.t += max(0.0, seconds) + self.overshoot


class FakeActions:
    def __init__(self, page) -> None:
        self._page = page
        self.position = (0.0, 0.0)

    def pointer_rest_ms(self):
        """No event of the core's goes through this stand-in, so the pointer has never rested."""
        return None

    def move(self, x, y, steps=1):
        self._page.moves.append((round(x, 4), round(y, 4)))
        self.position = (x, y)
        self._page.singles.append(("move", steps))

    def walk(self, events, *, origin=None, buttons=None, modifiers=0, emit_last=True, now=None, sleep=None):
        """`Actions.walk`: the pacer's loop over the events, one stroke per call. The points land in `moves` and the notches in
        `wheels`, as the single commands did, and `walks` keeps what was handed over, so a test sees that a path left as a walk."""
        evs = list(events)
        self._page.walks.append({"events": evs, "origin": origin, "emit_last": emit_last})

        def move(x, y, t_ms):
            self._page.moves.append((round(x, 4), round(y, 4)))
            self.position = (x, y)

        def wheel(dx, dy, t_ms):
            self._page.wheels.append((dx, dy))
        return _pacing.drive(evs, move, emit_wheel=wheel, emit_last=emit_last, now=now, sleep=sleep, origin=origin, timed=True)

    #: The core's own block of an action whose target is brought into view with the wheel: `_wheel_hand` says whether the
    #: action ran inside it.
    by_wheel = Actions.by_wheel
    _wheel_hand = None

    #: The core's own way of letting the client's hand walk inside an action.
    walking = Actions.walking
    _client_hand = None

    #: The core's own series of notches, over this stand-in: a notch is worth what a retail page's is, and lands in `wheels`.
    wheel = Actions.wheel

    def _notch(self, notch_x, notch_y):
        self._page.wheels.append((notch_x, notch_y))
        return 102

    def hit_target(self, frame_id, element, point):
        self._page.hit_asked.append((frame_id, element, point))
        hits = self._page.hits
        return "done" if (hits(point) if callable(hits) else hits) else "other"


class FakeInjected:
    def __init__(self, page) -> None:
        self._page = page

    def context_id(self, frame_id, *, timeout=30.0):
        return "utility"                                     # the world is born: nothing to wait for

    def query_selector(self, frame_id, selector, strict=False):
        self._page.queried.append((frame_id, selector))
        return "el" if self._page.box is not None else None

    def bounding_box(self, frame_id, element):
        return dict(self._page.box) if self._page.box else None

    def border_widths(self, frame_id, element):
        return (0.0, 0.0)

    def dispose(self, frame_id, element):
        self._page.disposed.append(element)


class FakePage:
    def __init__(self, width=1280, height=720, box=BOX, hits=True) -> None:
        self.viewport_size = {"width": width, "height": height}
        self.box = box
        self.hits = hits
        self.moves = []
        self.wheels = []
        self.walks = []
        self.singles = []
        self.hit_asked = []
        self.queried = []
        self.disposed = []
        self.actions = FakeActions(self)
        self.injected = FakeInjected(self)


def make_pointer(seed=4242, max_seconds=1.5, *, number=0, width=1280,
                 height=720, box=BOX, hits=True, draws=True):
    """A real `Pointer` on a fake page. Returns `(page, pointer)`."""
    page = FakePage(width, height, box, hits)
    pointer = Pointer(page.actions, page.injected, number, seed, max_seconds,
                      lambda: page.viewport_size, draws=draws)
    return page, pointer


def core_action(pointer, selector="#buy", *, seen=None, force=False, point=None):
    """`run(position, timeout)` as the core's action goes about it with the client's hand on it (`Actions.walking`): the
    element, the point it would press (`point`, else the centre of the box or the caller's offset in it), `choose`, and
    `walk` to the point to press. The press itself is not sent: what reaches the engine is the hand's walk. `seen` gets
    what the hand chose, the point to press, and the two arguments of the action."""
    def run(position, timeout):
        actions, injected = pointer.actions, pointer.injected
        element = injected.query_selector("main", selector)
        box = injected.bounding_box("main", element)
        if point is not None:
            target = point
        elif position is not None:
            target = (box["x"] + position["x"], box["y"] + position["y"])
        else:
            target = (box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0)
        gesture, chosen = actions._client_hand, None
        if gesture is not None:
            chosen = gesture.choose("main", element, target, position, force)
            if chosen is not None:
                target = (box["x"] + chosen["x"], box["y"] + chosen["y"])
            gesture.walk(target)
        if seen is not None:
            seen.update(chosen=chosen, point=target, position=position, timeout=timeout)
        injected.dispose("main", element)
        return "done"

    return run


def walk_to(pointer, selector="#buy", position=None, timeout=30.0, **how):
    """One action of the page's hand on `selector`, up to the press; returns what `core_action` saw."""
    seen = how.pop("seen", {})
    pointer.act("main", selector, position, timeout, core_action(pointer, selector, seen=seen, **how))
    return seen


def use_clock(monkeypatch, clock) -> None:
    monkeypatch.setattr(pointer_mod, "_CLOCK", clock)
