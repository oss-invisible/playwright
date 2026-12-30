"""The page's pointer, humanised ONCE, on the server.

⛔ WHY IT LIVES HERE AND NOT IN THE CLIENT. Until this module the walk of the
pointer onto an element belonged to the in-process Playwright client
(`_cursor.py` patched `Frame._click`, `Mouse.click`, `Mouse.wheel`, ... and sent
N `mouseMove` to the page before the action). A client that is not ours - a
Go, Node or stock Python Playwright talking to `launch_server` - sends ONE
`Frame.click` and the page saw one `mousemove`: measured with humanize=True on
a served browser. The rule is that a page sees EXACTLY the same through every
client, so the walk is drawn where every client's actions arrive. The in-process
client now sends the plain action and this module does the rest, which is also
why nothing here is asked of a client: there is no copy of it on that side to
get out of step.

WHAT IS HUMANISED, and what is not (this is the list the in-process client
used to answer, carried over unchanged):

* `Frame.click / dblclick / hover / tap / check / uncheck` - the approach to the
  element, the landing off its centre, the fidget that fills an idle gap;
* `Mouse.click / dblclick` - the stroke to the point, then the click;
* `Mouse.wheel` - a burst of detents with the hand creeping between them;
* NOT `Mouse.move`: an explicit move is the caller's. (The in-process client
  marks its own with `humanise`, see `_cursor._wrap_mouse_move`; a client that
  does not say so is answered with exactly the point it named.)
* `ElementHandle.click / dblclick / hover / tap / check / uncheck` (and so
  `set_checked`): the same walk, onto the node the handle already names
  (`act(..., element=)`: the node is not looked up again and is not disposed).
  One click path is one fingerprint, so a handle click and a selector click
  arrive as the same kind of stroke;
* NOT `dragAndDrop`, whose travel the core's `Actions` already draws.

THE ORDER IS A HAND'S: the element is there, the page scrolls, the hand goes to
it, presses. When there is nothing to walk to yet (no element, a point outside
the window, a point that does not land on the element) the action's own loop
runs first as a `trial` (it waits, scrolls with the engine's command, checks the
target and touches nothing), and then the hand walks. There is one definition of
"ready and in view", the loop's: nothing here waits or scrolls. Until 77.66.0 the
hand gave up in that case and the page saw ONE `mousemove`, onto the exact centre
(oss-invisible/playwright#764).

HOW IT STAYS THE SAME AS THE CLIENT WAS. The stroke generator, the planners
(`_behaviour`) and the discipline events are delivered under (`Pacer`) are the
core's, unchanged; the hand is the session's (`session_hand(session seed)`) and
the page number only changes the streams drawn from it, the budget is the session's `humanize=` cap. What changed
is only who calls them, and `tests/data/pointer_golden.json` holds what the
engine received from the client-side code of 5d9ad70 for the same seed, page
and targets, with the paths of the core's generator of now (revision 3 of its
origin): this module must reproduce it to the last coordinate and millisecond.

⛔ NOTHING HERE MAY FAIL AN ACTION THAT WOULD HAVE SUCCEEDED. A probe that finds
the element gone, a planner that raises, a viewport that cannot be read: the
action runs exactly as the caller wrote it. The `trial` is the action itself:
what it raises is the action's error, raised once. Only a broken install says so, once
per process.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from invisible_core.juggler import (
    Ev as _Ev, Step, act_nonce,
    clamp_to_viewport as _clamp,
    fit_timeline as _fit_timeline, initial_pointer, keep_in_page, landing_point,
    presses_where_it_is, path_index, plan_aimless_move, plan_approach, plan_idle,
    plan_scroll, session_hand,
    steps_from_waypoints, tail_within,
)
from invisible_core.juggler.connection import (
    ProtocolError, ReplyTimeout, TargetClosedError)
from invisible_core.juggler.deadline import Deadline
from invisible_core.juggler.injected import (
    ContextDestroyed, EvaluationError, FrameDetached)
from invisible_core.seedmix import sub_seed

from .. import _cursor
from .dispatcher import ProtocolException

# Below this much wall clock since the last event we do not fidget at all: two
# actions back to back are one continuous piece of work, and a hand does not
# stop to fiddle between them.
_IDLE_MIN_GAP_MS = 400.0
# ...and above this we stop pretending we know what happened. Half a minute of
# planned idle is plenty to draw a plausible tail from.
_IDLE_MAX_GAP_MS = 45_000.0
# Share of the movement budget an action may spend on the fidget that precedes
# it. The rest belongs to the approach, which is the part that has to work.
_IDLE_BUDGET_FRAC = 0.35

# Landing off-centre hands the automation layer a click position we chose. If
# that position turns out not to be actionable we retry with the caller's own
# arguments, so the first attempt is given a bounded slice of the time rather
# than the caller's whole timeout.
_LANDING_ATTEMPT_S = 5.0
_LANDING_MIN_BOX_PX = 12.0
# How far from the centre of a control the landing point may stray, as a
# fraction of the box: sigma of the draw and the hard clip. Tighter than the
# planner's own default because this point is also the click position.
_LANDING_SPREAD = 0.14
_LANDING_KEEP = 0.26

#: What the ENGINE and the page can legitimately answer while we are only AIMING or walking: the element went away, the frame
#: navigated or detached, the page or the browser closed (`TargetClosedError`), a command was refused or not answered. These are
#: the errors that motion never turns into the action's failure (the action meets the same state itself and raises its own).
#: Nothing else is in it on purpose: an AttributeError, a TypeError or a NameError out of the path is OUR bug, and it comes out.
_PROBE_ERRORS = (ContextDestroyed, EvaluationError, FrameDetached, ReplyTimeout,
                 ProtocolError, ProtocolException, TargetClosedError, TimeoutError)


class ViewportUnknown(ProtocolException):
    """The page reported no size and the session declared none: there is nothing to plan the hand inside, and the action runs as the
    caller wrote it (a `ProtocolException`, so it is one of `_PROBE_ERRORS`).

    ⛔ THERE IS NO NOMINAL SIZE TO FALL BACK ON. The viewport of a session is the one its screen declares (or the one it was launched
    with), and the server hands it to the hand (`Pointer(declared_viewport=)`); a constant size here was a screen no seed is bound to
    have."""


# ── the clock ───────────────────────────────────────────────────────────────
#
# Injectable so the delivered-vs-planned timing can be asserted without a
# browser and without a test that takes as long as the schedule it checks.

class _RealClock:
    __slots__ = ()

    @staticmethod
    def now() -> float:
        return time.perf_counter()

    @staticmethod
    def sleep(seconds: float) -> None:
        time.sleep(seconds)


_CLOCK: Any = _RealClock()


# ── timelines ───────────────────────────────────────────────────────────────

def _timeline(steps: Iterable[Any]) -> List[_Ev]:
    """Turn a ``_behaviour`` Step list (relative delays) into absolute times."""
    out: List[_Ev] = []
    t = 0.0
    for s in steps:
        t += max(0.0, float(s.delay_ms))
        if s.kind == "wait":  # pure elapsed time: nothing to dispatch
            continue
        out.append(_Ev(t, s.x, s.y, "wheel" if s.kind == "wheel" else "move",
                       getattr(s, "dx", 0.0), getattr(s, "dy", 0.0)))
    return out


def _normalise_waypoints(raw: Iterable[Any], max_seconds: float) -> List[Tuple[float, float, float]]:
    """Reduce whatever the generator returns to ``(x, y, delay_seconds)``.

    Three shapes are accepted: a waypoint object carrying ``x`` / ``y`` /
    ``dt_ms``, an ``(x, y, delay_seconds)`` triple, and a bare ``(x, y)`` pair
    whose pacing is then spread evenly over the cap.

    The cap from ``humanize=<seconds>`` is applied through
    ``fit_timeline``, so a tighter cap makes the movement shorter AND coarser
    rather than merely denser.
    """
    points: List[Tuple[float, float, float]] = []
    for p in raw:
        x = getattr(p, "x", None)
        if x is not None and hasattr(p, "y"):
            dt_ms = getattr(p, "dt_ms", None)
            delay = float(dt_ms) / 1000.0 if dt_ms is not None else 0.0
            points.append((float(x), float(p.y), max(0.0, delay)))
            continue
        seq = tuple(p)
        if len(seq) >= 3:
            points.append((float(seq[0]), float(seq[1]), max(0.0, float(seq[2]))))
        else:
            points.append((float(seq[0]), float(seq[1]), -1.0))
    if not points:
        return []
    if len(points) > 1 and all(d <= 0.0 for _, _, d in points):
        # Every waypoint at the same instant is not pacing, it is the absence
        # of pacing - and dispatching it would ask for the whole movement in
        # one tick. Treated exactly like the bare (x, y) case below. One
        # waypoint alone is a stroke whose end is its start: at time zero, and
        # nothing to pace.
        points = [(x, y, -1.0) for x, y, _ in points]
    if points[0][2] < 0:  # bare (x, y): no pacing supplied, spread the cap
        even = max_seconds / len(points)
        points = [(x, y, even) for x, y, _ in points]

    evs: List[_Ev] = []
    t = 0.0
    for x, y, d in points:
        t += d * 1000.0
        evs.append(_Ev(t, x, y))
    evs = _fit_timeline(evs, max_seconds)

    out: List[Tuple[float, float, float]] = []
    prev = 0.0
    for ev in evs:
        out.append((ev.x, ev.y, (ev.t_ms - prev) / 1000.0))
        prev = ev.t_ms
    return out


# ── one page's hand ─────────────────────────────────────────────────────────

class _Hand:
    """State of one page's pointer: where it is, and how it likes to move."""

    __slots__ = ("seed", "page", "paths", "max_seconds", "_profile", "persona", "x", "y",
                 "busy", "action", "last_event_at", "synced")

    def __init__(self, seed: int, page: int, max_seconds: float,
                 factory: Callable[..., Any], synced: Any) -> None:
        # The session seed: one hand for every page and every gesture.
        self.seed = int(seed)
        self.page = int(page)
        self.paths = 0
        self.max_seconds = float(max_seconds)
        self.persona, self._profile = session_hand(self.seed, factory)
        self.x: Optional[float] = None
        self.y: Optional[float] = None
        self.busy = False
        # Counts actions, so every draw that has to differ between two actions
        # of one session (the landing point, the fidget) has something to vary
        # on while staying reproducible from the seed.
        self.action = 0
        self.last_event_at: Optional[float] = None
        #: The engine-side pointer position (`Actions.position`, the object
        #: itself) as this hand last knew it. Anything else moving the pointer
        #: - an explicit `mouse.move`, the click an action ends with - replaces
        #: it with a new object, and the hand then stands where the pointer
        #: really is.
        self.synced = synced

    def start_point(self, width: Optional[float], height: Optional[float]) -> Tuple[float, float]:
        """Where the pointer is before this page's first movement.

        Never the origin, and never a constant: a session whose first movement
        departs from (0, 0) is announcing that it had no pointer state at all
        before it started, which no real navigation produces. The size is the page's, or the session's declared one
        (`Pointer._viewport` gives whichever there is); with neither there is nowhere to start from (`ViewportUnknown`).
        """
        w, h = width, height
        if not w or not h:
            raise ViewportUnknown("the pointer's start point needs a viewport, and neither the page nor the session gave one")
        fn = getattr(self._profile, "start_point", None)
        if callable(fn):
            try:
                px, py = fn(w, h)
                return float(px), float(py)
            except (TypeError, ValueError, ArithmeticError) as exc:
                _cursor._warn_once(
                    "bad-start-point",
                    "the motion generator's start_point() failed (%s: %s); "
                    "using the behaviour planner's instead."
                    % (type(exc).__name__, exc),
                )
        origin = self.seed if not self.page else sub_seed(self.seed, "page:%d" % self.page)
        return initial_pointer(origin, (float(w), float(h)))

    def path(self, fx: float, fy: float, tx: float, ty: float, *, held: bool = False) -> List[Tuple[float, float, float]]:
        """One stroke. ``held``: a button of the mouse is down, and a hand that holds one is steadier."""
        raw = self._profile.path(fx, fy, tx, ty, index=self._next_path(), **({"held": True} if held else {}))
        return _normalise_waypoints(raw, self.max_seconds)

    def renderer(self, bounds: Tuple[float, float]) -> Callable[..., List[Any]]:
        """A ``_behaviour`` renderer backed by the stroke generator.

        This is what keeps ONE stroke model in the product: the macro planner
        decides that a movement happens and where it goes, and every stroke it
        asks for is drawn by the generator.
        """
        profile = self._profile
        next_path = self._next_path
        nominal = self.persona.sample_ms

        def render(start: Tuple[float, float], end: Tuple[float, float], *,
                   kind: str, lead_ms: float, bounds: Any = bounds,
                   target_w: Optional[float] = None) -> List[Any]:
            try:
                raw = list(profile.path(start[0], start[1], end[0], end[1],
                                        index=next_path(), target_w=target_w))
            except TypeError:
                # A generator predating the target_w argument. Accepting it and
                # dropping it is better than refusing to move: pacing degrades
                # to the per-seed default, everything else still works.
                raw = list(profile.path(start[0], start[1], end[0], end[1]))
            if raw and not any(float(getattr(p, "dt_ms", 0.0) or 0.0)
                               if hasattr(p, "dt_ms") else
                               (float(p[2]) if len(tuple(p)) > 2 else 0.0)
                               for p in raw):
                # A generator that paces nothing has not said "instantly", it
                # has said nothing. Fall back to the session's own sampling
                # interval rather than asking for the whole stroke in one tick.
                raw = [(float(getattr(p, "x", None) if hasattr(p, "x") else p[0]),
                        float(getattr(p, "y", None) if hasattr(p, "y") else p[1]),
                        nominal)
                       for p in raw]
            return steps_from_waypoints(
                raw, kind=kind, lead_ms=lead_ms, bounds=bounds
            )

        return render

    def _next_path(self) -> int:
        """The `index` of the next curve of this page's hand."""
        self.paths += 1
        return path_index("hand", act_nonce(self.page, self.paths))

    def nonce(self, n: int) -> int:
        """The nonce a planner draws with: the page's, never another page's."""
        return act_nonce(self.page, n)

    def rng(self, tag: str) -> random.Random:
        """A per-(page, action, purpose) stream. Reproducible from the seed."""
        return random.Random(
            sub_seed(self.seed, "%s:%d" % (tag, act_nonce(self.page, self.action)))
        )


@dataclass
class _Aim:
    """Where this action is going, and how the caller must be adjusted for it.

    ``override`` is the position the action should run with so that it clicks
    the point we walked to rather than the element's centre; None means the
    action is left exactly as the caller wrote it.
    """

    box: Dict[str, float]
    landing: tuple
    override: Optional[Dict[str, float]]
    #: Does the point fall on the element now? A point that does not is not one to walk to before the action is ready.
    lands: bool = True
    #: The pointer already rests on the control and the action is taken from where it is: nothing to walk (`presses_where_it_is`).
    stay: bool = False

    @property
    def rect(self) -> tuple:
        return (self.box["x"], self.box["y"],
                self.box["width"], self.box["height"])


def _inside(x: float, y: float, w: Optional[float], h: Optional[float]) -> bool:
    if not w or not h:
        return True
    return 0.0 <= x < float(w) and 0.0 <= y < float(h)


class Pointer:
    """The hand of one page: what an action does with the pointer before it
    acts. Inert (`active` False) when the session did not ask for it, which
    turns every method into the plain action."""

    #: The viewport the session declares (see `__init__`); a class default so that a hand made without one has none.
    _declared_viewport: Optional[Dict[str, Any]] = None

    #: Whether the walk of the running action has sent the page at least one event (`act` clears it, `_walk` sets it): `hover` steps
    #: beside its point only for a hand that stood still (`Actions.hover`).
    walked: bool = False

    def __init__(self, actions: Any, injected: Any, number: int,
                 session_seed: Optional[int], budget_s: Optional[float],
                 viewport: Callable[[], Any], *, draws: bool = True,
                 declared_viewport: Optional[Dict[str, Any]] = None) -> None:
        self.actions = actions
        self.injected = injected
        self._viewport_of = viewport
        #: The viewport the session declares (the usable area of its screen, or the one it was launched with): the size the hand plans
        #: inside when the page cannot give its own. None when the session declared none.
        self._declared_viewport = declared_viewport
        self.hand: Optional[_Hand] = None
        if not draws or session_seed is None or not budget_s:
            return
        factory = _cursor._motion_factory()
        try:
            self.hand = _Hand(session_seed, number, budget_s, factory,
                              getattr(actions, "position", None))
        except Exception as exc:  # noqa: BLE001 - a broken generator must not break clicking
            _cursor._warn_once(
                "profile-construction",
                "the cursor motion generator could not be constructed (%s: %s); "
                "this session will not humanise its pointer. This is a broken "
                "install, not a configuration." % (type(exc).__name__, exc),
            )

    @property
    def active(self) -> bool:
        return self.hand is not None

    # -- geometry ----------------------------------------------------------

    def _viewport(self) -> Tuple[Optional[float], Optional[float]]:
        """The size the hand plans inside: the page's, else the session's declared viewport, else (None, None)."""
        for size in (self._viewport_of(), self._declared_viewport):
            if isinstance(size, dict) and size.get("width") and size.get("height"):
                return size["width"], size["height"]
        return None, None

    def _bounds(self) -> Tuple[float, float]:
        """Viewport size to plan inside (`ViewportUnknown` when there is none: the action runs as the caller wrote it)."""
        w, h = self._viewport()
        if not w or not h:
            raise ViewportUnknown("the hand has no viewport to plan inside: the page gave none and the session declared none")
        return float(w) - 1.0, float(h) - 1.0

    def _here(self) -> Tuple[float, float]:
        """Current pointer position, placing it first if it has never moved."""
        hand = self.hand
        now = getattr(self.actions, "position", None)
        if now is not hand.synced:
            # Something else moved the pointer since we last did.
            hand.synced = now
            hand.x, hand.y = float(now[0]), float(now[1])
        elif hand.x is None or hand.y is None:
            w, h = self._viewport()
            hand.x, hand.y = hand.start_point(w, h)
        return float(hand.x), float(hand.y)

    def _walk(self, evs: Sequence[_Ev], *, emit_last: bool = True) -> int:
        """Hand a planned timeline to the core, which walks it as ONE stroke: the pacer's instants on the client's clock, each point
        carrying `stroke` and `at`, no reply waited for between two points. Returns the events delivered.

        ⛔ THIS IS THE ONLY PLACE A PATH LEAVES. It used to be driven here, one point at a time through `actions.move`, and each point
        waited for the engine's reply: a slow reply was a pause in the path that the page saw, and the points after it were crowded
        together. The pacer's decisions are the core's, and so is the loop that applies them (`Actions.walk`)."""
        hand = self.hand
        sent = self.actions.walk(evs, origin=(hand.x, hand.y), emit_last=emit_last,
                                 now=_CLOCK.now, sleep=_CLOCK.sleep)
        self.walked = self.walked or sent > 0
        hand.synced = getattr(self.actions, "position", None)
        return sent

    # -- the probes --------------------------------------------------------

    def _element_box(self, frame_id: str, selector: str,
                     element: Optional[str] = None) -> Tuple[Optional[str], Optional[dict]]:
        """Resolve the element and its box, or (None, None). Never raises.

        ``element`` is a node the caller already holds (an ElementHandle's): it is
        measured as it is, never looked up again from ``selector``, and it is not
        ours to dispose.

        Deliberately non-blocking and deliberately forgiving: this is a hint
        used to aim a mouse path, never a correctness step. It resolves the
        element if it is already there and gives up otherwise, so it can
        neither add a wait to a passing call nor invent an exception on a
        failing one - the action itself still does its own waiting and raises
        its own errors.
        """
        if element is not None:
            try:
                box = self.injected.bounding_box(frame_id, element)
            except _PROBE_ERRORS:
                return None, None  # the handle's node is gone: the action meets that itself
            return (element, box) if box else (None, None)
        try:
            handle = self.injected.query_selector(frame_id, selector)
        except _PROBE_ERRORS:
            return None, None  # gone, navigated, closed, or not a selector we know
        if not handle:
            return None, None
        try:
            box = self.injected.bounding_box(frame_id, handle)
        except _PROBE_ERRORS:
            box = None
        if not box:
            self._dispose(frame_id, handle)
            return None, None
        return handle, box

    def _dispose(self, frame_id: str, handle: str) -> None:
        try:
            self.injected.dispose(frame_id, handle)
        except _PROBE_ERRORS:
            pass  # the page or the frame is already gone; nothing to release

    def _hits(self, frame_id: str, handle: str, x: float, y: float) -> bool:
        """Does (x, y), in the same main-frame space as the box, land on this
        element?

        A bounding box is not the element. An inline link that wraps across
        two lines, a rotated control, a rounded button: all of them have points
        inside their box that belong to something else. The centre is checked
        by the automation layer itself; a point we chose has to be checked by
        us, or we would be turning working clicks into hit-target failures.

        ⛔ THE ACTION'S OWN QUESTION (`Actions.hit_target`): the same frame
        shift, the same shadow-aware test, so the cursor accepts exactly the
        points the action itself would accept.
        """
        try:
            return self.actions.hit_target(frame_id, handle, (x, y)) == "done"
        except _PROBE_ERRORS:
            return False

    def _border(self, frame_id: str, handle: str) -> Tuple[float, float]:
        """The element's left and top border, where a `position` starts (`Actions._center_point`); (0, 0) if the page cannot say."""
        try:
            return self.injected.border_widths(frame_id, handle)
        except _PROBE_ERRORS:
            return 0.0, 0.0

    def _still_lands(self, frame_id: str, selector: str, element: Optional[str],
                     override: Dict[str, float]) -> bool:
        """Does the chosen landing (``override``, an offset in the element's box) still land on the element, on the box measured again now?
        The same question `_choose_landing` asked; an element that is gone or a probe the page cannot answer is a no."""
        handle, box = self._element_box(frame_id, selector, element)
        if handle is None or box is None:
            return False
        try:
            left, top = self._border(frame_id, handle)
            return self._hits(frame_id, handle, box["x"] + left + float(override["x"]), box["y"] + top + float(override["y"]))
        finally:
            if element is None:  # a node the caller holds stays the caller's
                self._dispose(frame_id, handle)

    def _choose_landing(self, frame_id: str, selector: str,
                        position: Optional[dict],
                        element: Optional[str] = None) -> Optional[_Aim]:
        """Pick the point on the element this action will land on."""
        hand = self.hand
        handle, box = self._element_box(frame_id, selector, element)
        if handle is None or box is None:
            return None
        try:
            left, top = self._border(frame_id, handle)
            rest_ms = self.actions.pointer_rest_ms()
            here = self._here() if rest_ms is not None else None
            stays = here is not None and presses_where_it_is(
                hand.persona, here, (box["x"], box["y"], box["width"], box["height"]), rest_ms)
            if isinstance(position, dict) and "x" in position and "y" in position:
                # The caller aimed explicitly. Honour it exactly and override
                # nothing: choosing our own point here would silently move a
                # click the caller had every reason to think was pinned.
                pinned = (box["x"] + left + float(position["x"]), box["y"] + top + float(position["y"]))
                return _Aim(box, pinned, None, self._hits(frame_id, handle, *pinned),
                            stay=stays and abs(pinned[0] - here[0]) < 0.5 and abs(pinned[1] - here[1]) < 0.5)
            if stays and self._hits(frame_id, handle, *here):
                return _Aim(box, here, {"x": here[0] - box["x"] - left, "y": here[1] - box["y"] - top}, stay=True)

            landing = landing_point(
                (box["x"], box["y"], box["width"], box["height"]),
                hand.rng("cursor:landing"),
                spread=_LANDING_SPREAD, keep=_LANDING_KEEP,
            )
            if (
                _cursor.landing_enabled()
                and box["width"] >= _LANDING_MIN_BOX_PX
                and box["height"] >= _LANDING_MIN_BOX_PX
                and self._hits(frame_id, handle, landing[0], landing[1])
            ):
                return _Aim(box, landing, {"x": landing[0] - box["x"] - left,
                                           "y": landing[1] - box["y"] - top})
            # The off-centre point missed the element (it is not a rectangle,
            # or it is too small for the spread to be safe). Fall back to the
            # centre and do NOT override: an override naming a point that
            # misses would turn a working click into a failing one.
            centre = (box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0)
            return _Aim(box, centre, None, self._hits(frame_id, handle, *centre))
        finally:
            if element is None:  # a node the caller holds stays the caller's
                self._dispose(frame_id, handle)

    # -- travelling --------------------------------------------------------

    def _run_steps(self, steps: Sequence[Any], *, budget_s: float, emit_last: bool = True) -> None:
        """Dispatch a planned ``_behaviour`` timeline, inside a time budget: moves and wheel notches, as one stroke."""
        hand = self.hand
        evs = _fit_timeline(_timeline(steps), budget_s)
        if not evs:
            return
        self._walk(evs, emit_last=emit_last)
        if emit_last:
            # The pointer is where the last move that went out put it (a notch leaves it where it was).
            now = getattr(self.actions, "position", None)
            if now is not None:
                hand.x, hand.y = float(now[0]), float(now[1])
        else:
            hand.x, hand.y = evs[-1].x, evs[-1].y
        hand.last_event_at = _CLOCK.now()

    def _idle_budget_ms(self) -> float:
        """How much of the movement budget this action may spend on a fidget.

        Zero when the previous event was moments ago: two calls back to back
        are one piece of work, and inserting a fidget between them would be
        both a lie and a delay.
        """
        hand = self.hand
        if hand.last_event_at is None:
            return 0.0
        gap_ms = (_CLOCK.now() - hand.last_event_at) * 1000.0
        if gap_ms < _IDLE_MIN_GAP_MS:
            return 0.0
        return min(hand.max_seconds * _IDLE_BUDGET_FRAC * 1000.0, gap_ms * 0.5)

    def _ended(self, result: Any) -> Any:
        """The action that gave `result` is over, and the idle gap is counted from here.

        The pause before the press and the hold of the button are the hand at work, not at rest. Counted from the end of the walk they
        could pass `_IDLE_MIN_GAP_MS` on their own, and a click right after a click began with an aimless detour."""
        if self.hand is not None:
            self.hand.last_event_at = _CLOCK.now()
        return result

    def _plan_fidget(self) -> List[Any]:
        """What the hand did while the caller's script was busy elsewhere.

        We cannot dispatch into the past, so the idle period is planned in full
        and only its tail is kept (`tail_within`). The alternative, inventing a
        short episode from scratch, would have a distribution of its own that no
        amount of seeding makes match the planner's.
        """
        hand = self.hand
        budget = self._idle_budget_ms()
        if budget <= 0.0:
            return []
        gap_ms = min((_CLOCK.now() - (hand.last_event_at or _CLOCK.now())) * 1000.0,
                     _IDLE_MAX_GAP_MS)
        bounds = self._bounds()
        here = self._here()
        gate = hand.rng("cursor:fidget-gate")
        if gate.random() < hand.persona.aimless_rate:
            # A movement that ends nowhere in particular. If every movement of
            # a session terminates on a control then the SET OF ENDPOINTS is a
            # signature on its own, whatever the paths between them look like.
            steps = plan_aimless_move(
                hand.seed, hand.persona, here, bounds,
                nonce=hand.nonce(hand.action), render=hand.renderer(bounds),
            )
            return tail_within(steps, budget, here, bounds)
        steps = plan_idle(
            hand.seed, hand.persona, here, bounds, gap_ms,
            nonce=hand.nonce(hand.action), render=hand.renderer(bounds),
        )
        return tail_within(steps, budget, here, bounds)

    def _walk_onto(self, aim: _Aim) -> None:
        """Spend the time budget getting the pointer to ``aim``."""
        hand = self.hand
        if aim.stay:
            hand.x, hand.y = aim.landing
            hand.last_event_at = _CLOCK.now()
            return
        bounds = self._bounds()
        budget = hand.max_seconds

        fidget = self._plan_fidget()
        if fidget:
            # The fidget spends its own share of the budget and hands the rest
            # to the approach, which is the part that has to work. The floor
            # keeps a pathological share from leaving the approach no time.
            spent = min(sum(s.delay_ms for s in fidget) / 1000.0,
                        budget * _IDLE_BUDGET_FRAC)
            self._run_steps(fidget, budget_s=spent)
            budget = max(budget - spent, 0.2)

        steps = plan_approach(
            hand.seed, hand.persona, self._here(), aim.rect, bounds,
            nonce=hand.nonce(hand.action), landing=aim.landing,
            render=hand.renderer(bounds),
        )
        if steps:
            # ``emit_last=False``: the final hop onto the landing point is left
            # to the action itself. That is the whole hover fix restated - the
            # only event inside the hit-target window is the automation layer's
            # own move, and it is on target - and it also removes what would
            # otherwise be a zero-displacement event immediately before every
            # mousedown, since the action moves to the point we just landed on.
            self._run_steps(steps, budget_s=budget, emit_last=False)
        else:
            # Sub-pixel approach: the pointer is already standing on the
            # target. Emitting a move to where it already is would be a
            # zero-displacement event, so the action's own move is left to do
            # the whole of it.
            hand.x, hand.y = aim.landing

    # -- the entry points --------------------------------------------------

    def approach(self, frame_id: str, selector: str, position: Optional[dict],
                 trial: bool = False,
                 element: Optional[str] = None,
                 ready: Optional[Callable[[], Any]] = None) -> Optional[Dict[str, float]]:
        """Walk the pointer onto the element this action is about to touch.

        Returns the `position` the action should run with, or None.

        `ready()` is the action's own loop as a `trial`. It runs when there is
        nothing to walk to (no element, a point outside the window or one that
        does not land on the element), and then the aim is taken again. What it
        raises comes out: it is the action's own error.

        ⛔ A TRIAL RUN performs the actionability checks without touching
        anything, so it must not move the pointer either. It is honoured in
        `Actions._retry`, where actionability lives; this only keeps the
        pointer still while that happens.
        """
        hand = self.hand
        if hand is None or hand.busy or trial:
            return None
        hand.busy = True
        hand.action += 1
        try:
            # A page that does not say its size, in a session that declared none, has nothing to plan inside: no trial and no walk,
            # and the action runs as the caller wrote it (the answer is `ViewportUnknown`, said once).
            if self._quietly(self._bounds) is None:
                return None
            aim = self._quietly(lambda: self._choose_landing(frame_id, selector, position, element))
            if ready is not None and not (aim is not None and self._in_window(aim) and aim.lands):
                ready()
                aim = self._quietly(lambda: self._choose_landing(frame_id, selector, position, element))

            if aim is None or not self._in_window(aim):
                return None
            # The point is chosen before the hand walks, so a walk the engine
            # stops half way does not give it back: the action goes to it from
            # where the pointer got, never to the centre of the box instead.
            self._quietly(lambda: self._walk_onto(aim))
            self._stays = aim.stay
            return aim.override
        finally:
            hand.busy = False

    def landing_offset(self, frame_id: str, element: str) -> Optional[Dict[str, float]]:
        """The `position` a hand would use on `element`, without walking there: for an action that makes its own walk (a drag).

        The click's own choice (`_choose_landing`), so it is asked on an element the action's loop has already waited for and
        scrolled into view (the core's `drag_and_drop` calls a `position` that is callable then). None where the click too
        runs with no `position`: an element too small or not a rectangle for a point off its centre, or a point outside the
        window.
        """
        hand = self.hand
        if hand is None or hand.busy:
            return None
        hand.busy = True
        hand.action += 1
        try:
            if self._quietly(self._bounds) is None:
                return None
            aim = self._quietly(lambda: self._choose_landing(frame_id, "", None, element))
            return aim.override if aim is not None and self._in_window(aim) else None
        finally:
            hand.busy = False

    def _in_window(self, aim: _Aim) -> bool:
        w, h = self._viewport()
        return _inside(aim.landing[0], aim.landing[1], w, h)

    def _quietly(self, move: Callable[[], Any]) -> Any:
        """`move()`, or None when the engine or the page refuses it: motion never fails an action for what they answer (a bug of
        ours is not that, and comes out)."""
        try:
            return move()
        except _PROBE_ERRORS as exc:
            _cursor._warn_once(
                "approach-failed",
                "the cursor approach raised (%s: %s); the action itself is "
                "unaffected and ran normally. Please report this."
                % (type(exc).__name__, exc),
            )
            return None

    def act(self, frame_id: str, selector: str, position: Optional[dict],
            timeout: Optional[float], run: Callable[..., Any],
            *, trial: bool = False, element: Optional[str] = None) -> Any:
        """Run a pointer action on an element the way a hand would.

        ``element`` is the object id of a node the caller already holds (an
        ElementHandle): the walk aims at THAT node and `selector` is not looked up.

        `run(position, timeout)` performs the plain action with those two
        arguments, and `run(position, timeout, trial=True)` runs its loop without
        acting. The approach comes first (`approach`: after that trial when the
        element is not ready to be walked to); if it chose a landing point the
        action is told to click it, within a bounded slice of the caller's
        time, and if that point is not actionable the caller's own call is made
        with what is left of its time, so a call that would have succeeded
        still does.

        The caller's time covers the trial and the action, not the walk.
        """
        left = [timeout]

        def ready() -> None:
            waiting = Deadline(timeout)
            with self._by_wheel():
                run(position, timeout, trial=True)
            left[0] = None if timeout is None else waiting.left(floor=0.05)

        self._stays = False
        self.walked = False
        override = self.approach(frame_id, selector, position, trial, element, ready)
        if not trial:  # a trial the caller asked for is no gesture
            # The page can move the element between the walk and the action: it comes back into view as before the walk.
            reaching = run

            def run(*args, **kwargs):
                with self._by_wheel():
                    return reaching(*args, **kwargs)
        if self._stays:
            plain = run

            def run(*args, **kwargs):
                with self.actions.resting():
                    return plain(*args, **kwargs)
        timeout = left[0]
        if not override:
            done = run(position, timeout)
            return done if trial else self._ended(done)  # a trial touches nothing: the hand is still at rest
        deadline = Deadline(timeout)
        first = (_LANDING_ATTEMPT_S if timeout is None
                 else min(_LANDING_ATTEMPT_S, timeout))
        try:
            return self._ended(run(override, first))
        except TimeoutError as exc:
            # The walk counts for the first attempt only: after one that went elsewhere the hand stands still (`Actions.hover`).
            self.walked = False
            # ⛔ SLOWNESS NEVER MOVES THE CLICK. The bounded slice ran out, which on a loaded machine means only that the element was slow to be
            # stable or the page slow to answer: if the chosen point still lands on the element (the same question that chose it, on the box
            # measured again), it keeps the rest of the caller's time. Only a point that no longer lands goes back to the caller's own call
            # (run 47561309148: under load the slice ran out on a point that landed, and the click went to the exact centre humanize avoids).
            if self._still_lands(frame_id, selector, element, override):
                return self._ended(run(override, None if timeout is None else deadline.left(floor=0.05)))
            _cursor._warn_once(
                "landing-retry",
                "an off-centre landing point was not actionable (%s); the "
                "action was retried with its own arguments. Set %s=off to "
                "disable off-centre landing."
                % (type(exc).__name__, _cursor.LANDING_ENV),
            )
        return self._ended(run(position,
                               None if timeout is None else deadline.left(floor=0.05)))

    # -- an element out of view ----------------------------------------------

    def _by_wheel(self):
        """While this block runs, an element out of view is brought in with the wheel (the core's `Actions.by_wheel`),
        turned by this hand: the pointer walks over the box that hides it, the notches follow `plan_scroll`, on this clock.
        When the wheel turns inside an action, the pointer then walks onto the element again (`_reach_back`)."""
        return self.actions.by_wheel(move_to=self._reach_move, plan=self._reach_plan, budget_s=self.hand.max_seconds,
                                     now=_CLOCK.now, sleep=_CLOCK.sleep, back=self._reach_back)

    def _reach_back(self, x: float, y: float) -> None:
        """Walk the pointer onto the element after the wheel of the action; the last event is the action's own."""
        self._quietly(lambda: self._travel(x, y))

    def _reach_move(self, x: float, y: float) -> None:
        """Walk the pointer to where the wheel will turn."""
        self._travel(x, y)
        self.actions.move(x, y)
        self.hand.synced = getattr(self.actions, "position", None)

    def _reach_plan(self) -> Optional[Callable[[int, int], List[Any]]]:
        """The `plan` of one series of the wheel from where the pointer is; None when the page gives no viewport."""
        bounds = self._quietly(self._bounds)
        if bounds is None:
            return None
        origin = self._here()
        self.hand.action += 1
        return self._scroll_plan(origin, bounds)

    def _scroll_plan(self, origin: Tuple[float, float], bounds: Tuple[float, float]) -> Callable[[int, int], List[Any]]:
        """`plan_scroll` with this hand, its persona and its strokes, for `Actions.wheel`."""
        hand = self.hand

        def plan(ticks: int, series: int) -> List[Any]:
            return plan_scroll(
                hand.seed, hand.persona, origin, bounds, ticks=ticks,
                nonce=hand.nonce(hand.action * 2 + series),
                render=hand.renderer(bounds),
            )

        return plan

    def without_walking(self, position: Optional[dict], timeout: Optional[float], run: Callable[..., Any],
                        *, trial: bool = False) -> Any:
        """An action whose path is the caller's (`steps`): the hand only picks the point on the element, as for a drag
        (`landing_offset`, which the action's loop asks once the element is ready), and its rest is counted from the end.
        An element out of view is brought in with the wheel, as on every other road; a trial acts on nothing."""
        if trial:
            return run(position or self.landing_offset, timeout)
        with self._by_wheel():
            done = run(position or self.landing_offset, timeout)
        return self._ended(done)

    def travel(self, x: float, y: float, what: str = "mouse.click") -> None:
        """Emit the intermediate waypoints of one plain stroke to (x, y), the
        endpoint itself left to the caller.

        Used before `Mouse.click`: the caller named the exact destination and
        the macro layer has nothing to add. The endpoint is the caller's to
        emit - it has to land on the exact coordinates it was given, unclamped -
        so this returns after waiting out the last waypoint's deadline without
        sending it.
        """
        hand = self.hand
        if hand is None or hand.busy:
            return
        hand.busy = True
        hand.action += 1
        try:
            self._travel(x, y)
        except _PROBE_ERRORS as exc:  # what the engine or the page answers, not a bug of ours (see `_PROBE_ERRORS`)
            _cursor._warn_once(
                "move-failed",
                "the cursor path raised during %s (%s: %s); the action "
                "itself is unaffected. Please report this."
                % (what, type(exc).__name__, exc),
            )
        finally:
            hand.busy = False

    def _travel(self, to_x: float, to_y: float) -> None:
        hand = self.hand
        w, h = self._viewport()
        hand.x, hand.y = self._here()
        try:
            waypoints = hand.path(hand.x, hand.y, to_x, to_y, held=getattr(self.actions, "holding", False))
        except Exception as exc:  # noqa: BLE001 - never let motion break an action
            _cursor._warn_once(
                "path-failed",
                "the cursor motion generator raised while planning a path "
                "(%s: %s); this movement is not humanised. This is a broken "
                "install, not a configuration." % (type(exc).__name__, exc),
            )
            waypoints = []

        # A path that swings past a border of the page is drawn in as a whole, as the core does for the strokes it plans: cut point
        # by point, the swing is a slide along the border. The clamp below is what holds when an end of the path is outside.
        points = [(px, py) for px, py, _ in waypoints]
        if w and h:
            points = keep_in_page(points, (w - 1.0, h - 1.0))

        evs: List[_Ev] = []
        t = 0.0
        end_key = (round(to_x), round(to_y))
        # ⛔ THE FIRST WAYPOINT OF A STROKE IS WHERE IT STARTS. When the engine
        # has already been told the pointer is on that pixel (a move that
        # stopped there, then a pause), sending it again is a zero-displacement
        # `mousemove` that no mouse reports; the stroke begins at its first
        # real step. A pointer the engine has never been told about (the
        # page's first movement, from the seeded start point) is not "there"
        # for the page, so its first waypoint is a real move and goes out.
        known = getattr(self.actions, "position", None)
        at_start = (None if known is None
                    else (round(known[0]), round(known[1])))
        for (px, py), (_, _, delay) in zip(points, waypoints):
            t += delay * 1000.0
            cx, cy = _clamp(px, py, w, h)
            if (not evs and at_start is not None
                    and (round(cx), round(cy)) == at_start
                    and (round(hand.x), round(hand.y)) == at_start):
                continue  # still standing on the start pixel: nothing moved
            # Never pre-empt the endpoint - it is the caller's to emit, once.
            #
            # Nothing else here filters the stream (the start waypoint above is not
            # a repeat of a shape, it is the position itself). Whether two consecutive
            # events may share a device pixel is a question about the SHAPE of
            # a path, and the shape belongs to the generator: a dispatcher that
            # silently removed every repeat would make "the duplicate fraction
            # is exactly zero" true no matter what the generator did.
            if (round(cx), round(cy)) == end_key:
                continue
            evs.append(_Ev(t, cx, cy))
        # The endpoint closes the schedule so its deadline is waited out even
        # though the caller is the one that emits it.
        evs.append(_Ev(max(t, evs[-1].t_ms if evs else 0.0), to_x, to_y))

        self._walk(evs, emit_last=False)
        hand.x, hand.y = to_x, to_y
        hand.last_event_at = _CLOCK.now()

    def click_at(self, x: float, y: float, run: Callable[[], Any]) -> Any:
        """`Mouse.click`: the stroke, then the click `run` makes.

        ⛔ THE ENDPOINT IS EMITTED ONCE. The stroke stops short of it
        (`travel`), and `run` is `Actions.click_at`, whose own approach is the
        one `mousemove` onto the exact point before the press. This used to send
        the endpoint as a move of its own first (as the client's `Mouse._click`
        did), so the engine got two `mousemove` with the same coordinates at the
        same instant: no mouse reports that, and a page can count it. A hand
        arrives at the button in one last motion and presses; so the last
        waypoint is the click's own approach, and nothing else lands on the
        point before the press. Every transport comes here (`op_mouse_click`),
        so the sequence is one.
        """
        if self.hand is None:
            return run()
        self.travel(x, y)
        try:
            return self._ended(run())
        finally:
            self.hand.synced = getattr(self.actions, "position", None)

    def wheel(self, dx: float, dy: float) -> bool:
        """`Mouse.wheel` with the hand on the mouse. True when it was done here;
        False means the caller sends the wheel with no hand.

        The notches are the core's (`Actions.wheel`): the hand only draws the
        rhythm and the creeping pointer of each series. An error of a wheel
        command is the call's: falling back would turn the wheel a second time."""
        hand = self.hand
        if hand is None or hand.busy:
            return False
        try:
            hand.busy = True
            hand.action += 1
            try:
                bounds = self._bounds()
                origin = self._here()
            except _PROBE_ERRORS as exc:  # what the engine or the page answers, not a bug of ours (see `_PROBE_ERRORS`)
                _cursor._warn_once(
                    "wheel-failed",
                    "the scroll planner could not read the page (%s: %s); the "
                    "scroll itself is unaffected. Please report this." % (type(exc).__name__, exc),
                )
                return False
            self.actions.wheel(dx, dy, plan=self._scroll_plan(origin, bounds), budget_s=hand.max_seconds,
                               now=_CLOCK.now, sleep=_CLOCK.sleep)
            now = getattr(self.actions, "position", None)
            hand.synced = now
            if now is not None:
                hand.x, hand.y = float(now[0]), float(now[1])
            hand.last_event_at = _CLOCK.now()
            return True
        finally:
            hand.busy = False

    def move(self, x: float, y: float) -> None:
        """An explicit `Mouse.move` the in-process client asked to be walked.
        The endpoint is emitted by the caller, exactly."""
        if self.hand is not None:
            self.travel(x, y, "mouse.move")
