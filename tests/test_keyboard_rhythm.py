"""The engine keyboard obeys a rhythm instead of emitting at pipe speed.

⛔ WHAT IT LOOKED LIKE BEFORE. `press` sent `keydown` and `keyup` back to back,
so a page measured a hold of about 2.4 ms - the cost of one protocol round trip
- against the 60-120 ms a finger takes. `type` did the same per character with
nothing in between, so eight letters went by in about 40 ms instead of a second
or more. No probe is needed to collect that: a site only has to listen.
"""
from __future__ import annotations

import statistics

import pytest

from invisible_core.juggler import _stroke
from invisible_core.juggler import keyboard as keyboard_module
from invisible_core.juggler._behaviour import PageActs, TypingPersona
from invisible_core.juggler.keyboard import Keyboard

from _input_clock import STEP_MS


class _Conn:
    def __init__(self):
        self.sent: list = []
        #: For every command: the instant it carries (`at`, in ms from the start of its stroke) and the second it was written at, on
        #: the clock of the `slept` fixture (the keyboard's `time`).
        self.stamped: list = []

    def send(self, method, params=None, **kw):
        self.sent.append((method, (params or {}).get("type")))
        self.stamped.append(((params or {}).get("at"), keyboard_module.time.monotonic()))
        return {}


class _Clock:
    """The keyboard's clock without real time: a sleep advances it by what was asked. The keyboard sends each key at its
    planned time measured from the start of the action (invisible-core 64.69.0), so a clock that does not move would make
    every later wait carry the earlier ones."""

    def __init__(self):
        self.t = 1000.0
        self.taken: list = []

    def monotonic(self):
        return self.t

    def sleep(self, seconds):
        self.taken.append(seconds)
        self.t += seconds


@pytest.fixture()
def clock(monkeypatch):
    """The keyboard's clock: it moves only when something sleeps."""
    clock = _Clock()
    monkeypatch.setattr("invisible_core.juggler.keyboard.time", clock)
    return clock


@pytest.fixture()
def slept(clock):
    """Every sleep the keyboard asks for, in SECONDS, without taking any (the clock moves by each one)."""
    return clock.taken


def _planned_intervals_ms(k, t0):
    """The planned interval between each pair of consecutive commands the keyboard sent since `t0`, in ms: the `at` they carry.

    The engine holds a command for its `at`, so the page sees the intervals the plan gave, whenever the client wrote the commands
    (a client that sleeps measures nothing of them). Each command is written at `max(0, at - EARLY_MS)` of the gesture, which is also
    asserted here; EARLY_MS is the installed core's, and a core that writes AT the instant has none. The commands are taken."""
    early_ms = getattr(_stroke, "EARLY_MS", 0.0)
    stamped, k.c.stamped = k.c.stamped, []
    for at, wrote in stamped:
        assert at is not None, "a command went out without the instant of the plan"
        expected_s = max(0.0, at - early_ms) / 1000.0
        assert (wrote - t0) == pytest.approx(expected_s, abs=1e-9), (
            "a command planned at %.1f ms was written at %.3f ms of the gesture, not at %.3f ms"
            % (at, (wrote - t0) * 1000.0, expected_s * 1000.0))
    ats = [at for at, _ in stamped]
    return [later - sooner for sooner, later in zip(ats, ats[1:])]


def _keyboard(persona=None):
    return Keyboard(_Conn(), "session", persona, acts=PageActs())


def test_without_a_persona_nothing_waits(clock, slept):
    """Turning humanising off has to keep meaning what it meant: no rhythm,
    not a default one. The commands carry no interval either: with the core
    that holds them in the engine, a client that sleeps for nothing proves
    nothing about the plan."""
    k = _keyboard()
    t0 = clock.t
    k.type("hello")
    assert slept == []
    assert _planned_intervals_ms(k, t0) == [0.0] * 9


def test_a_key_is_held_for_as_long_as_a_finger_holds_it(clock):
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.press("a")
    intervals = _planned_intervals_ms(k, t0)
    assert len(intervals) == 1, "a press planned %d intervals" % len(intervals)
    held_ms = intervals[0]
    assert 20.0 < held_ms < 400.0, "held for %.1f ms" % held_ms


def test_typing_waits_between_every_pair_and_inside_every_key(clock):
    """N dwells and N-1 gaps: the pause after the last key belongs to whatever
    happens next, not to typing."""
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.type("hello")
    intervals = _planned_intervals_ms(k, t0)
    assert len(intervals) == 5 + 4
    total_ms = sum(intervals)
    assert 250.0 < total_ms < 6000.0, "five letters took %.0f ms" % total_ms


def test_the_delay_a_caller_passes_is_MILLISECONDS(clock):
    """⛔ THE KNOWN-BAD INPUT OF THIS FILE, and it was a live defect.

    The public API documents `delay` in milliseconds and the one server path
    that forwarded it handed the number straight to `time.sleep`, which takes
    SECONDS. `type("abc", delay=100)` therefore waited five minutes instead of
    0.3 seconds. The six paths that dropped the value were accidentally
    protected from the bug the seventh had.

    To watch this fail, divide by one instead of by a thousand.
    """
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.type("abc", delay_ms=120.0)
    intervals = _planned_intervals_ms(k, t0)
    gaps = [ms for ms in intervals if abs(ms - 120.0) < 1e-6]
    assert len(gaps) == 2, "the caller's gap appeared %d times" % len(gaps)
    assert sum(intervals) < 2000.0, (
        "three characters took %.1f seconds: the unit is wrong" % (sum(intervals) / 1000.0))


def test_a_caller_who_asks_for_nothing_gets_the_session_hand(clock):
    """The override is an override. Before, the parameter WAS the defence, so
    every install that passed the same number shared one flat rhythm."""
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.type("abc")
    gaps = _planned_intervals_ms(k, t0)[1::2]
    assert gaps, "no gap was planned between the keys: nothing was measured"
    assert len(set(gaps)) == len(gaps), "the gaps are all the same value"


def test_a_press_dwell_can_be_overridden_and_is_also_milliseconds(clock):
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.press("a", dwell_ms=250.0)
    assert _planned_intervals_ms(k, t0) == [250.0]


def test_two_words_are_not_typed_with_the_same_intervals(clock):
    """⛔ One stream per keyboard, not one per call. Without the nonce a page
    could match the sequence of gaps between two form fields and know the two
    were typed by the same automation."""
    k = _keyboard(TypingPersona.from_seed(42))
    t0 = clock.t
    k.type("hello")
    first = _planned_intervals_ms(k, t0)
    t0 = clock.t
    k.type("hello")
    assert first != _planned_intervals_ms(k, t0)


def test_the_keys_still_come_out_in_the_right_order(slept):
    """⛔ A rhythm that broke the events would be worse than no rhythm, and a
    test that only measures waits would not notice."""
    k = _keyboard(TypingPersona.from_seed(42))
    k.type("ab")
    kinds = [t for _, t in k.c.sent]
    assert kinds == ["keydown", "keyup", "keydown", "keyup"]


def test_the_rhythm_is_the_seeds_and_not_a_constant(clock):
    """Two sessions, two hands. Measured on the medians so one lucky draw
    cannot make it pass."""
    def medians(seed):
        taken: list = []
        k = Keyboard(_Conn(), "s", TypingPersona.from_seed(seed), acts=PageActs())
        for _ in range(40):
            t0 = clock.t
            k.type("the quick brown fox")
            taken.extend(_planned_intervals_ms(k, t0))
        assert taken, "no interval was planned: nothing was measured"
        return statistics.median(taken)

    assert medians(1) != medians(2)


# ── with a browser ──────────────────────────────────────────────────────────

@pytest.mark.e2e
def test_a_real_page_measures_a_human_rhythm(firefox_binary):
    """The proof, and the only thing that exercises the whole chain.

    Everything above runs against doubles: it shows the keyboard obeys a plan.
    This shows the plan reaches a browser at all - launcher, prefs, op_launch,
    browser, page, actions, keyboard - and that what a page measures is a hand.

    Before the fix the dwell was the cost of one protocol round trip, about
    2.4 ms, and the gaps about 5 ms.
    """
    import urllib.parse
    from invisible_playwright import InvisiblePlaywright

    html = ("<input id='f'>"
            "<script>window.__e=[];"
            "for (const t of ['keydown','keyup'])"
            " document.getElementById('f').addEventListener(t,"
            "  e => window.__e.push([t, e.key, e.timeStamp]));</script>")
    # The US keyboard, named: the persona's keyboard follows the session's language, which the runner's address decides.
    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, locale="en-US") as browser:
        page = browser.new_page()
        page.goto("data:text/html," + urllib.parse.quote(html))
        page.click("#f")
        page.type("#f", "password123")
        events = page.evaluate("window.__e")

    downs = [e for e in events if e[0] == "keydown"]
    ups = [e for e in events if e[0] == "keyup"]
    assert len(downs) == 11 and len(ups) == 11, (
        "expected eleven of each, saw %d and %d" % (len(downs), len(ups)))

    dwells = [u[2] - d[2] for d, u in zip(downs, ups)]
    gaps = [downs[i + 1][2] - ups[i][2] for i in range(len(downs) - 1)]

    median_dwell = statistics.median(dwells)
    median_gap = statistics.median(gaps)
    assert median_dwell > 20.0, (
        "median hold was %.1f ms, which is a protocol round trip and not a "
        "finger" % median_dwell)
    assert median_gap > 20.0, (
        "median gap was %.1f ms" % median_gap)
    # ⛔ And a spread, because a constant rhythm is still a tell. The stamps are on the clock of the input messages (_input_clock): a constant
    # gap read on it takes two values one step apart, with a deviation of at most half a step, so a metronome is below this.
    assert statistics.pstdev(gaps) > STEP_MS / 2 + 1, (
        "the gaps vary by %.1f ms: that is a metronome"
        % statistics.pstdev(gaps))
