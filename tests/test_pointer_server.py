"""The server draws the pointer's walk, and draws exactly what the client did.

Nothing here launches a browser. The page is a real `PageDispatcher` over a real
`invisible_core` `Actions`, whose connection only RECORDS what the engine would
receive (`Page.dispatchMouseEvent`, `Page.dispatchWheelEvent`), on a virtual
clock that advances only when something sleeps.

THE GOLDEN. `tests/data/pointer_golden.json` is what the engine received from the
in-process client's humanised pointer at commit 5d9ad70, when the walk was the
client's (`_cursor._approach` and friends sending N `mouseMove` before the
action), for the same seeds, page numbers, boxes and idle gaps. Its origin is
written in the file and the script that made it is `tests/data/
pointer_golden_origin.py`. Its paths are drawn again whenever the core's generator
changes (revision 3 there): what is still the old client's is which acts a session
makes, on which points. The file names the core it was last drawn with and a
digest of that core's `CursorMotion`, so a red says whether the generator moved. These tests assert that a plain `Frame.click` (and
hover, dblclick, tap, check) arriving at the server draws the SAME sequence of
events - same coordinates, same instants - which is what makes a page see the
same through any client. They fail on the old server, where the one
`Frame.click` produced one `mousemove`.
"""
from __future__ import annotations

import collections
import contextlib
import hashlib
import json
import pathlib
import time
from types import SimpleNamespace

import pytest
from invisible_core.seedmix import sub_seed

from invisible_core.juggler import PageActs, PointerPersona
from invisible_core.juggler import _behaviour as core_behaviour
from invisible_core.juggler import _reach_by_wheel
from invisible_core.juggler import _stroke
from invisible_core.juggler import actions as core_actions
from invisible_core.juggler.actions import Actions
from invisible_core.juggler.connection import EventListeners
from invisible_core.juggler.lifecycle import Lifecycle

from invisible_playwright import _cursor
from invisible_playwright._juggler import pointer as pointer_mod
from invisible_playwright._juggler.dispatcher import Dispatcher
from invisible_playwright._juggler.pointer import Pointer
from invisible_playwright._juggler.server import (
    FrameDispatcher, JugglerServer, PageDispatcher, take_session_motion,
    session_draws_pointer, POINTER_PREF, SESSION_SEED_PREF, MOTION_BUDGET_PREF)

pytestmark = pytest.mark.unit

_GOLDEN_FILE = json.loads(
    (pathlib.Path(__file__).parent / "data" / "pointer_golden.json").read_text(
        encoding="utf-8"))
GOLDEN = _GOLDEN_FILE["scenarios"]


def cursor_motion_digest():
    """A digest of what the installed core's `CursorMotion` draws for the golden's seeds, short movements and long ones. Only the core is
    asked: nothing of the server is in it."""
    digest = hashlib.sha256()
    for name in sorted(GOLDEN):
        _, motion = core_behaviour.session_hand(GOLDEN[name]["spec"]["seed"])
        for index, reach in enumerate((2.0, 6.0, 12.0, 30.0, 120.0, 600.0), 1):
            for point in motion.path(100.0, 100.0, 100.0 + reach, 100.0 + reach / 3.0, index=index):
                digest.update(("%.3f %.3f %.3f;" % (point.x, point.y, point.t_ms)).encode("ascii"))
    return digest.hexdigest()[:16]


def _what_the_golden_was_drawn_with():
    """The message of a red: has the core's generator moved since the golden was drawn, or has something else?"""
    drawn, here = _GOLDEN_FILE["_origin"]["core"], cursor_motion_digest()
    again = "draw it again from that core: python tests/data/pointer_golden_origin.py --revise-generator"
    if here != drawn["cursor_motion"]:
        return ("the golden was drawn with invisible-core %s, and the CursorMotion of the core here is another one (%s, the golden's %s): %s"
                % (drawn["commit"], here, drawn["cursor_motion"], again))
    return ("CursorMotion draws what it drew for the golden (invisible-core %s): the server changed what it sends, or the core changed "
            "around the generator (planners, actions); in the second case %s" % (drawn["commit"], again))

VIEWPORT = {"width": 1280, "height": 720}


# ── the engine's side: a connection that records ────────────────────────────

class VirtualClock:
    """Advances only when something sleeps, for the pointer AND for the pauses
    the core's actions take (press settle, dwell)."""

    def __init__(self) -> None:
        self.t = 0.0
        #: The start of every stroke, on this clock, by its id: what an instant a command carries (`at`) is counted from.
        self.strokes: dict = {}

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += max(0.0, seconds)


class RecordingConnection:
    def __init__(self, clock, boxes) -> None:
        self.clock = clock
        self.boxes = boxes
        self.log = []
        self.current = None
        #: How far the document can scroll and how far it has: 0 room, the default, is a page whose boxes are all in the
        #: viewport already, so there is nothing for a wheel to do.
        self.scroll_room = 0.0
        self.scrolled_by = 0.0
        #: The strokes whose check of the target (`onlyIf`) was refused: the engine sends nothing of what is left of them.
        self.refused: set = set()

    def _refuses(self, params) -> bool:
        """The check of the target a press carries, run as the engine runs it: the point must still be on the element."""
        if params.get("stroke") in self.refused:
            return True
        if "onlyIf" not in params:
            return False
        b = self.boxes[self.current]
        if b["x"] <= params["x"] <= b["x"] + b["width"] and b["y"] <= params["y"] <= b["y"] + b["height"]:
            return False
        if params.get("stroke") is not None:
            self.refused.add(params["stroke"])
        return True

    def send(self, method, params=None, session=None, timeout=None, **kw):
        if method == "Page.dispatchMouseEvent" and self._refuses(params or {}):
            return {"refused": "<div> intercepts pointer events"}   # nothing reaches the page
        if method.startswith("Page.dispatch"):
            rec = {"t": round(self.clock.t, 9), "m": method}
            rec.update({k: v for k, v in (params or {}).items()
                        if k not in ("landsOn", "onlyIf")})   # the engine's, never the page's
            self.log.append(rec)
        if method == "Page.dispatchWheelEvent" and self.scroll_room:
            # a document that scrolls: a notch is 102 px, and it goes as far as it can
            step = max(-self.scrolled_by, min(params["notchY"] * 102.0, self.scroll_room - self.scrolled_by))
            self.scrolled_by += step
            for b in self.boxes.values():
                b["y"] -= step
            return {"pixels": 102}
        if method == "Page.getContentQuads":
            b = self.boxes[self.current]
            return {"quads": [{
                "p1": {"x": b["x"], "y": b["y"]},
                "p2": {"x": b["x"] + b["width"], "y": b["y"]},
                "p3": {"x": b["x"] + b["width"], "y": b["y"] + b["height"]},
                "p4": {"x": b["x"], "y": b["y"] + b["height"]}}]}
        if method == "Page.dispatchMouseEvent" and "landsOn" in (params or {}):
            return {"landing": {"landed": True, "on": "el"}}
        return {}


class FakeInjected:
    """The page's script, answering what the actions and the hand ask."""

    def __init__(self, conn, boxes, hits="all") -> None:
        self.conn = conn
        self.boxes = boxes
        self.hits = hits
        self.queries = []
        self.disposed = []
        self.scrolled = []
        #: How long the page's log was when a box's state was first read.
        self.read_at = None

    def context_id(self, frame_id, *, timeout=30.0):
        return "utility"                                     # the world is born: nothing to wait for

    def query_selector(self, f, selector, strict=False):
        self.queries.append(selector)
        if selector in self.boxes:
            self.conn.current = selector
            return "el"
        return None

    def scroll_element(self, f, el, align):
        # the whole element is taken to `align`, in view or not: the retries' scroll. The boxes of this double are
        # already in the viewport, so the geometry stays; what was asked is kept.
        assert align in ("end", "center", "start"), align
        self.scrolled.append((el, align))

    def call(self, f, declaration, *args):
        """The two scripts of the wheel that reaches an element (`juggler._reach_by_wheel`): the boxes that clip it, here the
        document alone, and the first spot a wheel scrolls it from, here the first one offered."""
        if declaration == _reach_by_wheel.SPOT_JS:
            return 0
        assert declaration == _reach_by_wheel.BOXES_JS, declaration
        done = self.conn.scrolled_by
        return [{"left": 0.0, "top": 0.0, "width": float(VIEWPORT["width"]), "height": float(VIEWPORT["height"]),
                 "wheel": True, "up": done, "down": self.conn.scroll_room - done}]

    def hit_target_condition(self, f, el, point, *, child):
        # the check of the target the press carries (`onlyIf`): the engine runs it, so it asks this script nothing
        return {"executionContextId": "utility", "args": [{"value": float(point[0])}, {"value": float(point[1])}]}

    def element_states(self, f, el, states, unless_hidden=False):
        return {"ok": True}

    def evaluate(self, f, expr, **kw):
        if expr == "window.devicePixelRatio":
            return 1.0      # the engine answers a number: core asks it before a hover
        return {"w": VIEWPORT["width"], "h": VIEWPORT["height"]}

    def check_hit_target(self, f, el, point):
        # the engine's hit test is ONE for the hand's probe and for the
        # action's own check (`Actions.hit_target`); "centre" is a round
        # control whose only sure point is the middle
        if self.hits == "all":
            return "done"
        b = self.boxes[self.conn.current]
        near = (abs(point[0] - (b["x"] + b["width"] / 2.0)) <= 1.0
                and abs(point[1] - (b["y"] + b["height"] / 2.0)) <= 1.0)
        return "done" if near else "other"

    def element_state(self, f, el, state):
        # unchecked until a click reached the page after the first look: a refused press changes nothing
        if self.read_at is None:
            self.read_at = len(self.conn.log)
        return any(e.get("type") == "mouseup" for e in self.conn.log[self.read_at:])

    def bounding_box(self, f, el):
        b = self.boxes[self.conn.current]
        return dict(b)

    def border_widths(self, frame_id, element):
        return (0.0, 0.0)

    def dispose(self, f, el):
        self.disposed.append(el)

    def scroll_into_view(self, f, el, rect=None):
        # The client asks on every turn and the engine decides whether to move.
        # These boxes are on screen, so nothing moves; what is asked about is
        # one point inside the element.
        box = self.boxes[self.conn.current]
        assert rect is not None and rect["width"] == rect["height"] == 0, rect
        assert 0 <= rect["x"] <= box["width"] and 0 <= rect["y"] <= box["height"], rect


class Life:
    main_frame = "main"


def build_page(clock, boxes, *, seed, number, budget, hits="all", draws=True,
               viewport=VIEWPORT):
    """A PageDispatcher over a real Actions and a real Pointer, as
    `PageDispatcher._build` assembles them."""
    server = JugglerServer()
    messages = []
    server.attach(SimpleNamespace(emit_message=messages.append))
    context = Dispatcher(server, None)
    context.options = {"hasTouch": True}   # the golden has a tap, and stock refuses one on a context without touch
    context.browser = SimpleNamespace(viewport_outside_the_screen=lambda viewport: None)   # no screen declared: `set_viewport_size` is not held to an area
    conn = RecordingConnection(clock, boxes)
    injected = FakeInjected(conn, boxes, hits)
    actions = Actions(conn, "sess", Life(), injected, acts=PageActs(number),
                      session_seed=seed, motion_budget_s=budget, layout="us")
    page = object.__new__(PageDispatcher)
    page.context = context
    page.lifecycle = Lifecycle(EventListeners(), "session")
    page.injected = injected
    page.actions = actions
    page.viewport_size = dict(viewport)
    page.pointer = Pointer(actions, injected, number, seed, budget,
                           lambda: page.viewport_size, draws=draws)
    page._frames = {}
    page._navigation_requests = {}
    page._announced_closed = False
    Dispatcher.__init__(page, server, context)
    page.frame = FrameDispatcher(server, page, "main")
    page.log = conn.log
    page.injected_fake = injected
    return page


@pytest.fixture
def clock(monkeypatch):
    c = VirtualClock()
    monkeypatch.setattr(pointer_mod, "_CLOCK", c)
    # the core's actions pause with `time.sleep` (press settle, dwell) and a stroke counts its instants on `time.monotonic`: both
    # are THIS clock, or a stroke that waits "until instant X" waits for it again after every sleep that did not move the real one.
    # `perf_counter` is not read on this path: the pacer's clock is the `now`/`sleep` the pointer hands the core (`_CLOCK`).
    monkeypatch.setattr(core_actions, "time", SimpleNamespace(
        sleep=c.sleep, monotonic=c.now, perf_counter=time.perf_counter))
    # every stroke notes its start on this clock: a command carries its instant as an offset from it, and the engine is born at it.
    stroke_init = _stroke.Stroke.__init__

    def noting_init(self, *args, **kwargs):
        stroke_init(self, *args, **kwargs)
        c.strokes[self.id] = self.t0

    monkeypatch.setattr(_stroke.Stroke, "__init__", noting_init)
    monkeypatch.delenv(_cursor.ENGINE_ENV, raising=False)
    monkeypatch.delenv(_cursor.LANDING_ENV, raising=False)
    _cursor._reset_warnings()
    yield c
    _cursor._reset_warnings()


def _boxes_of(name):
    # the golden's boxes: see tests/data/pointer_golden_origin.py
    return {
        "#b": {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0},
        "#c": {"x": 880.5, "y": 120.25, "width": 160.0, "height": 36.0},
        "#tiny": {"x": 700.0, "y": 500.0, "width": 8.0, "height": 8.0},
    }


def _tap_the_walk(page, params):
    """The server refuses every tap; the golden session holds one, so it is drawn here as the server drew it: the frame's walk, then the core's tap."""
    frame = page.frame
    frame_id, selector = frame.enter_frames(params["selector"])
    frame._by_hand(params, frame_id, selector, lambda position, timeout, **over: page.actions.tap(
        selector, timeout=timeout, frame_id=frame_id, **{**frame._act_opts(params), **over}, position=position))


def play(page, clock, ops):
    """What a PLAIN protocol client sends, op by op, to the server."""
    for op in ops:
        kind = op[0]
        if kind == "wait":
            clock.t += op[1]
        elif kind == "tap":
            _tap_the_walk(page, {"selector": op[1], "noWaitAfter": True, **(op[2] if len(op) > 2 else {})})
        elif kind in ("click", "hover", "dblclick", "check"):
            params = {"selector": op[1], "noWaitAfter": True}
            params.update(op[2] if len(op) > 2 else {})
            getattr(page.frame, "op_" + kind)(params)
        elif kind == "move":
            # the in-process client marks its own explicit move
            page.op_mouse_move({"x": op[1], "y": op[2], "humanise": True})
        elif kind == "mouse_click":
            page.op_mouse_click({"x": op[1], "y": op[2]})
        elif kind == "wheel":
            page.op_mouse_wheel({"deltaX": op[1], "deltaY": op[2]})
        else:  # pragma: no cover
            raise ValueError(kind)


def _normalised(log, strokes):
    """The log as the golden holds it: the events, and the instant each of them reaches the page.

    JSON round trip: the golden is JSON, and a float survives it exactly. A command of a stroke carries `stroke` and `at`, which
    5d9ad70 did not send, and the engine holds it until its instant: it reaches the page at the start of its stroke plus `at`,
    however early the client wrote it (`max(0, at - EARLY_MS)`, and EARLY_MS is the installed core's, none for a core that writes
    AT the instant). So the `t` of a command that carries `at` is that instant, and the write itself is asserted on the way: it is
    never earlier than EARLY_MS before the instant, and never later than it."""
    early_ms = getattr(_stroke, "EARLY_MS", 0.0)
    out = []
    for e in json.loads(json.dumps(log)):
        if "at" in e:
            start = strokes[e["stroke"]]
            born = round(start + e["at"] / 1000.0, 9)
            earliest = round(start + max(0.0, e["at"] - early_ms) / 1000.0, 9)
            assert earliest <= e["t"] <= born, (
                "%s of the stroke %s, planned at %.3f ms of it, was written at %.6f s of a stroke that began at %.6f: that is not "
                "between %.6f and %.6f" % (e.get("type", e["m"]), e["stroke"], e["at"], e["t"], start, earliest, born))
            e["t"] = born
        out.append({k: v for k, v in e.items() if k not in ("stroke", "at")})
    return _libm_free(out)


def _libm_free(events):
    """x and y held to the nine decimals of `t`: the last bit of a coordinate comes from the host's libm."""
    return [{k: round(v, 9) if k in ("x", "y") and isinstance(v, float) else v for k, v in e.items()} for e in events]


# ═══════════════════════════════════════════════════════════════════════════
# 1. Through the server, a plain action draws what the client used to draw
# ═══════════════════════════════════════════════════════════════════════════

def _as_the_golden_was_recorded(monkeypatch):
    """The golden holds the walks of 5d9ad70, whose hand was one per PAGE: seed
    mixed with the page number, curves numbered by the generator's own count.
    The session holds one hand now (`session_hand`, its own tests), so the
    golden proves what is left of it, that the server delivers what the client
    delivered for the same hand, and the old hand is rebuilt here for it."""
    real_hand = pointer_mod._Hand

    def hand_of_the_page(session_seed, number, budget_s, factory, synced):
        ordinal = int(number)
        h = (int(session_seed) & 0xFFFFFFFF) * 0x9E3779B1
        h = (h ^ ((ordinal & 0xFFFF) * 0x85EBCA6B)) & 0xFFFFFFFF
        high = ordinal >> 16
        while high > 0:
            h = ((h ^ (high & 0xFFFF)) * 0xC2B2AE35) & 0xFFFFFFFF
            high >>= 16
        h ^= h >> 16
        return real_hand(h & 0x7FFFFFFF, 0, budget_s, factory, synced)

    monkeypatch.setattr(real_hand, "_next_path", lambda self: None)
    monkeypatch.setattr(pointer_mod, "session_hand",
                        lambda seed, factory: (PointerPersona.from_seed(seed), factory(seed)))
    monkeypatch.setattr(pointer_mod, "_Hand", hand_of_the_page)
    monkeypatch.setattr(core_behaviour, "path_index", lambda act, nonce: nonce)


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_a_plain_action_draws_the_walk_the_client_used_to_draw(clock, monkeypatch, name):
    """Same seed, same page number, same targets, same idle gaps: the engine
    receives the same events at the same instants as from the client-side
    walk of 5d9ad70. One test per session of the golden: clicks, hovers, a
    double click, a tap, a check, a pinned position, an idle gap that fidgets,
    a tight cap, a landing the server refuses, an explicit move, a
    `Mouse.click` and three wheels."""
    spec = GOLDEN[name]["spec"]
    _as_the_golden_was_recorded(monkeypatch)
    page = build_page(clock, _boxes_of(name), seed=spec["seed"],
                      number=spec["number"], budget=spec["budget"],
                      hits=spec.get("hits", "all"))
    play(page, clock, spec["ops"])
    expected = _libm_free(GOLDEN[name]["engine_events"])
    got = _normalised(page.log, clock.strokes)
    assert len(got) == len(expected), _what_the_golden_was_drawn_with()
    assert got == expected, _what_the_golden_was_drawn_with()


def test_a_click_is_more_than_one_mousemove(clock):
    """The defect, stated plainly: one Frame.click and the page saw one move."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    play(page, clock, [["click", "#b"]])
    moves = [e for e in page.log if e.get("type") == "mousemove"]
    assert len(moves) > 10


# ═══════════════════════════════════════════════════════════════════════════
# 2. What the server does NOT add
# ═══════════════════════════════════════════════════════════════════════════

def _kinds(page):
    return [e.get("type", e["m"]) for e in page.log]


def test_without_humanize_the_server_adds_no_movement(clock):
    """No seed: the approach is the one event the action itself makes."""
    page = build_page(clock, _boxes_of("x"), seed=None, number=0, budget=None)
    assert not page.pointer.active
    play(page, clock, [["click", "#b"]])
    moves = [e for e in page.log if e.get("type") == "mousemove"]
    assert len(moves) == 1
    assert (moves[0]["x"], moves[0]["y"]) == (450.0, 320.0)  # the box's centre


def test_a_session_whose_pointer_is_not_the_servers_adds_nothing(clock):
    """The engine's own expansion (`binary`) or none (`off`) carries a seed and
    a budget too; the server must not draw a path on top of either."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5,
                      draws=False)
    assert not page.pointer.active
    play(page, clock, [["click", "#b"], ["hover", "#c"], ["wheel", 0.0, 900.0]])
    assert [e["type"] for e in page.log if e["m"].endswith("MouseEvent")] == [
        "mousemove", "mousedown", "mouseup", "mousemove"]
    wheels = [e for e in page.log if e["m"].endswith("WheelEvent")]
    assert [(e["notchX"], e["notchY"]) for e in wheels] == [(0, 1)] * 9, "900 px with no hand: the notches and nothing else"


def test_an_explicit_mouse_move_is_not_walked(clock):
    """A client's `mouse.move` reaches the page as exactly the point it named,
    even in a session that humanises: the walk is only for the move the
    in-process client marks."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.op_mouse_move({"x": 800.0, "y": 500.0})
    assert [(e["x"], e["y"]) for e in page.log] == [(800.0, 500.0)]
    page.op_mouse_move({"x": 10.0, "y": 20.0, "steps": 1})
    assert len(page.log) == 2


def _strokes_across(clock, y, *, held=False, seeds=range(40)):
    """For each seed, the stroke of one marked `mouse.move` from (100, y) to (900, y): the points the engine received."""
    out = []
    for seed in seeds:
        page = build_page(clock, _boxes_of("x"), seed=seed, number=0, budget=1.5)
        page.op_mouse_move({"x": 100.0, "y": y})
        if held:
            page.op_mouse_down({})
        del page.log[:]
        page.op_mouse_move({"x": 900.0, "y": y, "humanise": True})
        assert {e["buttons"] for e in page.log} == {int(held)}
        out.append([(e["x"], e["y"]) for e in page.log])
        assert out[-1][-1] == (900.0, y) and len(out[-1]) > 10
    return out


def test_a_stroke_near_a_border_does_not_slide_along_it(clock):
    """A stroke that swings past the top of the page is drawn in as a whole. Cut point by point it was on one line of pixels,
    the first of the page, for event after event: in 22 of these strokes, and for people in 0.5% of the movements."""
    def slides(points):
        return any(points[i][1] < 0.5 and points[i + 1][1] < 0.5 and points[i + 2][1] < 0.5 for i in range(len(points) - 2))

    strokes = _strokes_across(clock, 12.0)
    assert sum(map(slides, strokes)) <= 1
    assert min(y for points in strokes for _, y in points) >= 0.0


def test_a_hand_that_holds_a_button_is_steadier(clock):
    """`mouse.down(); mouse.move(...)` is a drag, and people draw it 0.59 times as wide as a move of the same length."""
    def width(strokes):
        return sorted(max(abs(y - 360.0) for _, y in points) for points in strokes)[len(strokes) // 2]

    free, held = (width(_strokes_across(clock, 360.0, held=held)) for held in (False, True))
    assert 0.3 * free < held < 0.8 * free


def test_a_marked_move_with_steps_is_the_callers_own_interpolation(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.op_mouse_move({"x": 800.0, "y": 500.0, "steps": 4, "humanise": True})
    assert len(page.log) == 4


def test_a_trial_run_does_not_move_the_pointer(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    # the retry loop checks and acts on nothing under `trial`
    play(page, clock, [["click", "#b", {"trial": True}]])
    assert page.log == []
    assert page.injected_fake.queries == ["#b"]  # only the action's own query


def test_a_missing_element_adds_no_wait_and_no_movement(clock):
    """The probe gives up at once; the action does its own waiting and raises
    its own error."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    with pytest.raises(TimeoutError):
        page.frame.op_click({"selector": "#nowhere", "noWaitAfter": True,
                             "timeout": 60})
    assert page.log == []
    # one probe from the hand, then the action's own turns
    assert page.injected_fake.queries[0] == "#nowhere"


def test_a_caller_supplied_position_is_never_overridden(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    play(page, clock, [["click", "#b", {"position": {"x": 10.0, "y": 5.0}}]])
    downs = [e for e in page.log if e["type"] == "mousedown"]
    assert (downs[0]["x"], downs[0]["y"]) == (410.0, 305.0)


def test_the_landing_is_off_the_centre_and_differs_between_actions(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    # a hand that has left the control alone for a long while: after a short pause it presses where it is (the test below)
    play(page, clock, [["click", "#b"], ["wait", 30.0], ["click", "#b"]])
    downs = [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"]
    assert len(downs) == 2 and downs[0] != downs[1]
    assert (450.0, 320.0) not in downs


def test_a_second_action_on_the_control_presses_where_the_hand_is(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    play(page, clock, [["click", "#b"]])
    first = len(page.log)
    play(page, clock, [["wait", 0.1], ["click", "#b"]])
    downs = [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"]
    assert len(downs) == 2 and downs[0] == downs[1]
    assert [e for e in page.log[first:] if e.get("type") == "mousemove"] == []


def test_the_landing_can_be_switched_off(clock, monkeypatch):
    monkeypatch.setenv(_cursor.LANDING_ENV, "off")
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    play(page, clock, [["click", "#b"]])
    downs = [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"]
    assert downs == [(450.0, 320.0)]


def test_a_landing_the_page_refuses_falls_back_to_the_centre(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5,
                      hits="centre")
    play(page, clock, [["click", "#b"]])
    downs = [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"]
    assert downs == [(450.0, 320.0)]


def _moves_before_the_press(page):
    kinds = [e.get("type") for e in page.log]
    return [e for e in page.log[:kinds.index("mousedown")] if e.get("type") == "mousemove"]


def test_an_offscreen_target_is_scrolled_to_by_the_action_and_then_walked_to(clock):
    """A hand's order: the page scrolls, the hand goes, presses. The scroll is the action's own loop's, and no event
    reaches the page before it. It used to give up and let the action jump to the exact centre with one `mousemove`
    (oss-invisible/playwright#764). The page here is one the wheel cannot move (`scroll_room` 0, as under
    `overflow: hidden`), so the engine's scroll is the one that brings the element in."""
    boxes = {"#far": {"x": 400.0, "y": 5000.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    scrolled = []

    def scroll(*args, **kwargs):
        scrolled.append(list(page.log))
        boxes["#far"]["y"] = 300.0

    page.injected_fake.scroll_into_view = scroll
    page.frame.op_click({"selector": "#far", "noWaitAfter": True})
    # the loop asks the engine on every turn (a no-op in view): both turns before anything is sent, and none between the
    # walk and the press, where the page is asked nothing
    assert scrolled == [[], []], "nothing was sent before the scroll, and nothing was asked after the walk"
    assert len(_moves_before_the_press(page)) > 3
    downs = [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"]
    assert len(downs) == 1 and downs[0] != (450.0, 320.0)


@pytest.mark.parametrize("kind", ["click", "hover", "check"])
def test_an_element_below_the_view_is_reached_with_the_wheel(clock, kind):
    """A person turns the wheel toward what they cannot see (F394): the page reads `wheel` events, and then the action. The
    engine's own scroll, with no event, is not what brings the element in."""
    boxes = {"#far": {"x": 400.0, "y": 1500.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.injected_fake.conn.scroll_room = 2000.0
    moved_when_the_engine_was_asked = []
    page.injected_fake.scroll_into_view = lambda *a, **kw: moved_when_the_engine_was_asked.append(boxes["#far"]["y"])
    getattr(page.frame, "op_" + kind)({"selector": "#far", "noWaitAfter": True})
    notches = [e for e in page.log if e["m"] == "Page.dispatchWheelEvent"]
    assert notches and all(e["notchY"] == 1 and e["notchX"] == 0 for e in notches), page.log
    # the point ends up in the viewport, and the engine is only ever asked about it once it is there
    assert 0 <= boxes["#far"]["y"] + 20.0 < VIEWPORT["height"]
    assert moved_when_the_engine_was_asked
    assert all(0 <= y + 20.0 < VIEWPORT["height"] for y in moved_when_the_engine_was_asked)
    last_notch = max(i for i, e in enumerate(page.log) if e["m"] == "Page.dispatchWheelEvent")
    after = [e.get("type") for e in page.log[last_notch + 1:]]
    assert "mousemove" in after and (kind == "hover" or "mousedown" in after), after


@pytest.mark.parametrize("options", [{"steps": 4}, {"modifiers": ["Shift"]}], ids=["steps", "modifiers"])
def test_a_road_with_a_loop_of_its_own_reaches_with_the_wheel_too(clock, options):
    """`steps` is the caller's own path and `modifiers` runs the action's loop once before the keys go down: both bring
    an element out of view in with the wheel, as the walk of the hand does."""
    boxes = {"#far": {"x": 400.0, "y": 1500.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.injected_fake.conn.scroll_room = 2000.0
    moved_when_the_engine_was_asked = []
    page.injected_fake.scroll_into_view = lambda *a, **kw: moved_when_the_engine_was_asked.append(boxes["#far"]["y"])
    page.frame.op_click({"selector": "#far", "noWaitAfter": True, "timeout": 5000, **options})
    notches = [e for e in page.log if e["m"] == "Page.dispatchWheelEvent"]
    assert notches, page.log
    assert moved_when_the_engine_was_asked
    assert all(0 <= y + 20.0 < VIEWPORT["height"] for y in moved_when_the_engine_was_asked)
    pressed = next(i for i, e in enumerate(page.log) if e.get("type") == "mousedown")
    assert max(i for i, e in enumerate(page.log) if e["m"] == "Page.dispatchWheelEvent") < pressed


def _a_click_on_a_box_in_view(clock):
    """One click on a box in view: what the page got, and what the engine was asked before the press."""
    clock.t = 0.0
    clock.strokes.clear()
    boxes = {"#b": {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    conn, injected = page.injected_fake.conn, page.injected_fake
    conn.scroll_room = 2000.0
    asked, send, call, border = [], conn.send, injected.call, injected.border_widths

    def note(what):
        if not any(e.get("type") == "mousedown" for e in page.log):
            asked.append(what)

    conn.send = lambda method, params=None, **kw: (note(method), send(method, params, **kw))[1]
    injected.call = lambda f, declaration, *args: (note(declaration), call(f, declaration, *args))[1]
    injected.border_widths = lambda f, element: (note("border widths"), border(f, element))[1]
    page.frame.op_click({"selector": "#b", "noWaitAfter": True})
    names: dict = {}  # the names of the strokes count up across pages: compared by the order they are used in
    events = [{**e, "stroke": names.setdefault(e.get("stroke"), len(names))} for e in page.log]
    return events, [what for what in asked if not what.startswith("Page.dispatch")]


def test_in_view_the_wheel_around_the_action_only_reads(clock, monkeypatch):
    """With nothing to turn, the wheel around the action only looks where the element is: the page gets the same events at
    the same instants, and the engine is asked two things on top, the quad and the boxes that clip it."""
    events, asked = _a_click_on_a_box_in_view(clock)
    monkeypatch.setattr(Pointer, "_by_wheel", lambda self: contextlib.nullcontext())
    plain_events, plain_asked = _a_click_on_a_box_in_view(clock)
    assert events == plain_events
    extra = collections.Counter(asked) - collections.Counter(plain_asked)
    assert extra == {"Page.getContentQuads": 1, _reach_by_wheel.BOXES_JS: 1}, extra
    assert not collections.Counter(plain_asked) - collections.Counter(asked)


@pytest.mark.parametrize("kind", ["click", "hover", "check"])
def test_an_element_the_page_moves_away_under_the_walk_is_reached_with_the_wheel(clock, kind):
    """A page can move the element while the mouse is on its way. The press's own check refuses, the action starts over
    from looking, brings it back with the wheel and the hand walks onto it again: no scroll without a wheel, and no jump
    from where the wheel turned."""
    boxes = {"#far": {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.injected_fake.conn.scroll_room = 2000.0
    walk = page.pointer._walk_onto

    walks = []

    def moved_under_the_walk(aim):
        walk(aim)
        walks.append(aim)
        if len(walks) == 1:   # the page moves it once
            boxes["#far"]["y"] = 1500.0

    page.pointer._walk_onto = moved_under_the_walk
    moved_when_the_engine_was_asked = []
    page.injected_fake.scroll_into_view = lambda *a, **kw: moved_when_the_engine_was_asked.append(boxes["#far"]["y"])
    getattr(page.frame, "op_" + kind)({"selector": "#far", "noWaitAfter": True})
    notches = [i for i, e in enumerate(page.log) if e["m"] == "Page.dispatchWheelEvent"]
    assert notches, page.log
    assert moved_when_the_engine_was_asked
    assert all(0 <= y + 20.0 < VIEWPORT["height"] for y in moved_when_the_engine_was_asked)
    after = page.log[notches[-1] + 1:]
    if kind != "hover":
        after = after[:next(i for i, e in enumerate(after) if e.get("type") == "mousedown")]
    assert len([e for e in after if e.get("type") == "mousemove"]) > 3, after


def test_the_press_of_a_drag_reaches_with_the_wheel(clock):
    """Until the button goes down a drag is a click: a source below the view is brought in with the wheel."""
    boxes = {"#from": {"x": 400.0, "y": 1500.0, "width": 100.0, "height": 40.0},
             "#to": {"x": 700.0, "y": 1600.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.injected_fake.conn.scroll_room = 2000.0
    page.frame.op_drag_and_drop({"source": "#from", "target": "#to"})
    kinds = [e.get("type") or e["m"] for e in page.log]
    assert "Page.dispatchWheelEvent" in kinds[:kinds.index("mousedown")], kinds
    assert "mouseup" in kinds[kinds.index("mousedown"):]


def test_a_callers_own_trial_turns_no_wheel(clock):
    """`trial` is a check: it acts on nothing, and it does not scroll the page with the hand."""
    boxes = {"#far": {"x": 400.0, "y": 1500.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.injected_fake.conn.scroll_room = 2000.0
    page.frame.op_click({"selector": "#far", "trial": True, "noWaitAfter": True})
    assert page.log == []


@pytest.mark.parametrize("kind", ["click", "hover", "dblclick", "tap", "check"])
def test_an_element_that_comes_late_is_walked_to_like_one_that_was_there(clock, kind):
    """The wait is the action's own (the trial); when the element is there the hand takes its aim again and walks."""
    boxes = {}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    ask = page.injected_fake.query_selector

    def late(f, selector, strict=False):
        if len(page.injected_fake.queries) >= 3:
            boxes["#b"] = {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}
        return ask(f, selector, strict)

    page.injected_fake.query_selector = late
    if kind == "tap":   # every tap is refused, before anything is sent
        with pytest.raises(Exception, match="tap is not implemented"):
            page.frame.op_tap({"selector": "#b", "noWaitAfter": True})
        assert page.log == []
    params = {"selector": "#b", "noWaitAfter": True}
    if kind == "tap":
        _tap_the_walk(page, params)   # the server refuses the tap; the walk of a late element is what is asked here
    else:
        getattr(page.frame, "op_" + kind)(params)
    moves = [e for e in page.log if e.get("type") == "mousemove"]
    assert len(moves) > 3, "one jump instead of a walk: %r" % moves
    assert (moves[-1]["x"], moves[-1]["y"]) != (450.0, 320.0)


def test_a_point_that_is_covered_is_walked_to_only_once_the_action_is_ready(clock):
    boxes = _boxes_of("x")
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    asked = []
    hit = page.injected_fake.check_hit_target

    def covered_at_first(f, el, point):
        asked.append(len(page.log))
        return "an overlay" if len(asked) <= 4 else hit(f, el, point)

    page.injected_fake.check_hit_target = covered_at_first
    play(page, clock, [["click", "#b"]])
    assert asked[:5] == [0] * 5, "the hand walked while the element was covered"
    assert len(_moves_before_the_press(page)) > 3


def test_a_broken_planner_comes_out_of_the_action_and_an_engine_error_does_not(clock, monkeypatch):
    """Motion never fails an action for what the engine or the page answers (`_PROBE_ERRORS`); a planner that raises something else
    is a bug of ours and comes out (it used to be swallowed with a warning, as every exception was:
    tests/test_motion_never_hides_a_programming_error.py)."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)

    def boom(*a, **k):
        raise RuntimeError("planner broke")
    monkeypatch.setattr(pointer_mod, "plan_approach", boom)
    with pytest.raises(RuntimeError, match="planner broke"):
        play(page, clock, [["click", "#b"]])
    assert [e for e in page.log if e["type"] != "mousemove"] == []

    def refused(*a, **k):
        raise pointer_mod.ProtocolError("the browser refused it")
    monkeypatch.setattr(pointer_mod, "plan_approach", refused)
    with pytest.warns(RuntimeWarning, match="approach raised"):
        play(page, clock, [["click", "#b"]])
    assert [e["type"] for e in page.log if e["type"] != "mousemove"] == [
        "mousedown", "mouseup"]


def test_a_walk_the_engine_stops_half_way_still_presses_the_chosen_point(clock):
    """The point is chosen before the hand walks. When the engine does not confirm a movement the action goes to THAT point from where
    the pointer got; it used to press the exact centre of the box with no approach at all."""
    boxes = {"#b": {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}}
    walked = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    walked.frame.op_click({"selector": "#b", "noWaitAfter": True})
    chosen = [(e["x"], e["y"]) for e in walked.log if e["type"] == "mousedown"]

    stopped = build_page(clock, boxes, seed=4242, number=0, budget=1.5)

    def unconfirmed(events, **kwargs):
        half = list(events)[: len(events) // 2]
        stopped.actions.move(half[-1].x, half[-1].y)
        raise pointer_mod.ReplyTimeout("Page.dispatchMouseEvent was not answered")

    stopped.actions.walk = unconfirmed
    with pytest.warns(RuntimeWarning, match="approach raised"):
        stopped.frame.op_click({"selector": "#b", "noWaitAfter": True})
    downs = [(e["x"], e["y"]) for e in stopped.log if e["type"] == "mousedown"]
    assert downs == chosen
    assert downs != [(450.0, 320.0)]


def test_a_page_with_no_size_runs_the_action_as_written(clock):
    """With no size from the page and none declared there is nothing to plan inside: no trial, no walk, no off-centre point. The action
    goes out with the caller's own arguments, to the centre of the box, and nothing raises."""
    boxes = {"#b": {"x": 400.0, "y": 300.0, "width": 100.0, "height": 40.0}}
    page = build_page(clock, boxes, seed=4242, number=0, budget=1.5)
    page.viewport_size = None
    with pytest.warns(RuntimeWarning, match="approach raised"):
        page.frame.op_click({"selector": "#b", "noWaitAfter": True})
    assert [(e["x"], e["y"]) for e in page.log if e["type"] == "mousedown"] == [(450.0, 320.0)]
    assert [e["type"] for e in page.log] == ["mousemove", "mousedown", "mouseup"]


# ═══════════════════════════════════════════════════════════════════════════
# 3. The seed, the page, the budget
# ═══════════════════════════════════════════════════════════════════════════

def _first_move(clock, seed, number, budget=1.5):
    page = build_page(clock, _boxes_of("x"), seed=seed, number=number,
                      budget=budget)
    play(page, clock, [["click", "#b"]])
    return [(e["x"], e["y"], e["t"]) for e in page.log
            if e.get("type") == "mousemove"]


def test_the_same_seed_and_page_replay_the_walk(clock):
    a = _first_move(clock, 4242, 0)
    clock.t = 0.0
    b = _first_move(clock, 4242, 0)
    assert a == b


def test_another_seed_or_another_page_walks_differently(clock):
    base = _first_move(clock, 4242, 0)
    clock.t = 0.0
    assert _first_move(clock, 4243, 0) != base
    clock.t = 0.0
    assert _first_move(clock, 4242, 1) != base


def test_the_hand_is_the_sessions_and_the_page_keeps_its_number(clock, monkeypatch):
    """The generator takes the session seed; the page number goes to the streams."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=3, budget=0.75)
    assert page.pointer.hand._profile.seed == sub_seed(4242, "server:drag")
    assert page.pointer.hand.page == 3
    assert page.pointer.hand.max_seconds == 0.75


def test_the_budget_caps_the_whole_walk(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=0.3)
    play(page, clock, [["click", "#b"]])
    moves = [e for e in page.log if e.get("type") == "mousemove"]
    assert moves[-1]["t"] - moves[0]["t"] <= 0.3 + 0.05


# ═══════════════════════════════════════════════════════════════════════════
# 4. Who is asked to draw, and where the pointer stands
# ═══════════════════════════════════════════════════════════════════════════

def test_the_launch_prefs_carry_who_draws_and_leave_no_trace_in_the_profile():
    prefs = {SESSION_SEED_PREF: 7, MOTION_BUDGET_PREF: 1500, POINTER_PREF: True,
             "a.pref": 1}
    assert session_draws_pointer(prefs) is True
    rest, seed, budget = take_session_motion(prefs)
    assert rest == {"a.pref": 1} and seed == 7 and budget == 1.5
    assert session_draws_pointer({SESSION_SEED_PREF: 7}) is False


def test_the_pointer_starts_where_the_page_left_it(clock):
    """After an explicit move the next walk departs from there, not from the
    seeded start point of a page that never moved."""
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.op_mouse_move({"x": 640.0, "y": 360.0})
    clock.t += 0.01
    play(page, clock, [["click", "#b"]])
    first = [e for e in page.log if e.get("type") == "mousemove"][1]
    # the first waypoint is a few pixels from where the pointer stood
    assert abs(first["x"] - 640.0) < 60 and abs(first["y"] - 360.0) < 60


def test_the_viewport_follows_set_viewport_size(clock):
    page = build_page(clock, _boxes_of("x"), seed=4242, number=0, budget=1.5)
    page.send = lambda *a, **k: None
    page.op_set_viewport_size({"viewportSize": {"width": 800, "height": 600}})
    assert page.viewport_size == {"width": 800, "height": 600}
    assert page.pointer._bounds() == (799.0, 599.0)
