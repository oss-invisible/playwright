"""A context given a proxy of its own follows the exit of THAT proxy while the session is open: the zone and the position follow, the language does not (decision wrapper-08, no browser).

THE KNOWN-BAD INPUT. A context given a proxy of its own (``new_context(proxy=...)`` or ``browser.new_page(proxy=...)``) is born with the zone, the language and the
position of the exit of that proxy (``invisible_core._udp_exit.own_proxy_context``, called by ``BrowserDispatcher._apply_context_options``). Nobody looked at that exit
again: a sticky session that expires, or a proxy that changes address, put the page at another place while the context kept declaring the first one.

The rule, the one the session follows its own exit by (``_session.egress_ancora_valido``, ``_session.geo_of_exit``):

* the session of the page never ends; at most every 120 s per endpoint, a new page of a context behind that endpoint (and a new context given it) measures the exit again;
* ``regge``: the zone and the position of the birth; ``derivata``: what the core decides for the exit now, with ``invisible_core._geo.session_geo_of`` (the function that
  decides them at birth), given the zone the caller wrote or ``"auto"`` and the language already decided for the context; ``non_misurabile``: they stay what they were;
* what the caller wrote for the context stays, whatever the exit does (``invisible_core._udp_exit._written`` is the rule), and the language never changes;
* a context born after the exit changed is born with the zone and the position of the exit it is at.

The road the engine was told at birth (``Browser.setContextProxy``: the families, the UDP, the IPv6) is the birth's: a known limit (CHANGELOG, wrapper-08).

The context, the engine and the exit are stand-ins: the pipe records every command, the measurement of the exit and the core's decision are replaced by answers the test chooses
(the exits are of the documentation ranges), and the clock is the test's. Every name this module needs from the code of the change is imported INSIDE its tests, so that the
file is collected on the code before it.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from invisible_core import SessionLocale, _geo
from invisible_core.juggler.connection import EventListeners
from invisible_playwright import _session
from _browser_census import closes_with_the_test
from _lab_egress import an_exit

pytestmark = pytest.mark.unit

SEED = 20261219
PROXY_ONE = {"server": "http://192.0.2.1:8080"}
PROXY_TWO = {"server": "http://192.0.2.2:8080"}
ROME_EXIT, TOKYO_EXIT, BERLIN_EXIT = "203.0.113.5", "198.51.100.9", "198.51.100.40"
ROME, TOKYO, BERLIN = "Europe/Rome", "Asia/Tokyo", "Europe/Berlin"
POINT_ROME = {"latitude": 41.9, "longitude": 12.5, "accuracy": 50.0}
POINT_TOKYO = {"latitude": 35.7, "longitude": 139.7, "accuracy": 60.0}
POINT_BERLIN = {"latitude": 52.5, "longitude": 13.4, "accuracy": 70.0}
POINT_MINE = {"latitude": 48.8, "longitude": 2.3, "accuracy": 30.0}
#: what the core decides for each exit of this file: (zone, language, position).
DECIDED = {ROME_EXIT: (ROME, "it-IT", POINT_ROME), TOKYO_EXIT: (TOKYO, "ja-JP", POINT_TOKYO), BERLIN_EXIT: (BERLIN, "de-DE", POINT_BERLIN)}
REGGE, DERIVATA, NON_MISURABILE = "regge", "derivata", "non_misurabile"
INTERVAL = 120.0


class _Connection(EventListeners):
    """The pipe of a served browser: records every command, and answers an id for each context and each page."""

    def __init__(self):
        super().__init__()
        closes_with_the_test(self)
        self.sent = []
        self._contexts = 0
        self._pages = 0

    def startup_send(self, method, params=None):
        return self.send(method, params, timeout=None)

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append((method, params))
        if method == "Browser.createBrowserContext":
            self._contexts += 1
            return {"browserContextId": "CTX%d" % self._contexts}
        if method == "Browser.newPage":
            self._pages += 1
            return {"targetId": "TARGET%d" % self._pages}
        return {}


class _World:
    """A served browser with a clock the test moves, the exit each proxy is at, and the outcome of the next check of each endpoint."""

    def __init__(self, monkeypatch):
        from invisible_playwright._juggler.server import BrowserDispatcher, Server
        self.now = 1000.0
        monkeypatch.setattr(BrowserDispatcher, "exit_clock", staticmethod(lambda: self.now), raising=False)
        self.conn = _Connection()
        self.browser = BrowserDispatcher(Server(), None, self.conn, "151.0")
        self.browser.geo_seed = SEED
        self.browser._wait_for_page = lambda target, timeout=None: SimpleNamespace(channel=target)
        #: the exit each proxy is at when a context is born (the measurement of the birth), by its server
        self.measured = {PROXY_ONE["server"]: ROME_EXIT, PROXY_TWO["server"]: BERLIN_EXIT}
        #: what the check of an endpoint answers, by its server: (outcome, the exit address measured now)
        self.check_answers = {}
        self.checks = []
        #: what the core was asked to decide: (the address of the exit, the zone asked, the language asked)
        self.decisions = []
        monkeypatch.setattr(_geo, "measure_exit", lambda proxy=None, stun_servers=(), **kw: an_exit(v4=self.measured[proxy["server"]]))
        monkeypatch.setattr(_geo, "session_geo_of", self._session_geo_of)
        monkeypatch.setattr(_session, "egress_ancora_valido", self._egress_ancora_valido)

    def _session_geo_of(self, exit, timezone, proxy, locale="auto", *, seed=None):
        self.decisions.append((exit.seen, timezone, locale))
        zone, language, point = DECIDED[exit.seen]
        written = timezone not in (None, "", "auto")
        return SimpleNamespace(timezone=timezone if written else zone, locale=SessionLocale.of(language if locale in (None, "", "auto") else locale),
                               geolocation_override=lambda: None if point is None else dict(point))

    def _egress_ancora_valido(self, proxy, atteso, **kw):
        self.checks.append(proxy["server"])
        outcome, seen = self.check_answers.get(proxy["server"], (REGGE, None))
        return outcome, None if seen is None else an_exit(v4=seen)

    def advance(self, seconds):
        self.now += seconds

    def exit_is(self, proxy, outcome, seen=None):
        """The next check of the endpoint of ``proxy`` measures ``outcome`` (and the exit ``seen``)."""
        self.check_answers[proxy["server"]] = (outcome, seen)

    def context(self, proxy=PROXY_ONE, **written):
        """``new_context(proxy=...)`` as the served browser receives it (the protocol's spelling); the dispatcher of the context."""
        before = len(self.browser.contexts)
        self.browser.op_new_context(dict(written, proxy=proxy))
        assert len(self.browser.contexts) == before + 1
        return self.browser.contexts[-1]

    def page(self, context):
        """``context.new_page()``."""
        return context.op_new_page({"pageNumber": 0})

    def mark(self):
        return len(self.conn.sent)

    def since(self, mark, command, context=None):
        """The params of every ``command`` sent after ``mark`` (about ``context`` only, when it is given)."""
        return [p for m, p in self.conn.sent[mark:] if m == command and (context is None or p.get("browserContextId") == context.context_id)]

    def moved(self, mark, context):
        """(the zones, the positions) sent about ``context`` after ``mark``."""
        zones = [p["timezoneId"] for p in self.since(mark, "Browser.setTimezoneOverride", context)]
        positions = [p["geolocation"] for p in self.since(mark, "Browser.setGeolocationOverride", context)]
        return zones, positions


@pytest.fixture
def world(monkeypatch):
    return _World(monkeypatch)


def _born_in_rome_then_the_exit_changes(world, contexts=2, **written):
    """``contexts`` contexts behind PROXY_ONE born in Rome, the interval gone by, and the exit now at Tokyo."""
    born = [world.context(**written) for _ in range(contexts)]
    world.advance(INTERVAL + 1)
    world.exit_is(PROXY_ONE, DERIVATA, TOKYO_EXIT)
    return born


# (a) the exit changed: the new page moves the zone and the position of every context of the endpoint -------------------
def test_a_new_page_after_the_exit_changed_moves_the_zone_and_the_position_of_the_context_and_of_the_others_of_its_endpoint(world):
    first, second = _born_in_rome_then_the_exit_changes(world)
    mark = world.mark()
    world.page(first)
    for context in (first, second):
        assert world.moved(mark, context) == ([TOKYO], [POINT_TOKYO]), (
            "the context %s of the endpoint whose exit changed was sent %r" % (context.context_id, world.moved(mark, context)))
    commands = [m for m, _p in world.conn.sent[mark:]]
    assert commands.index("Browser.setTimezoneOverride") < commands.index("Browser.newPage"), "the check came after the page was asked for: %r" % (commands,)
    assert len(world.since(mark, "Browser.setTimezoneOverride")) == 2 and len(world.since(mark, "Browser.setGeolocationOverride")) == 2


def test_the_zone_and_the_position_are_decided_by_the_function_that_decides_them_at_birth(world):
    first, _second = _born_in_rome_then_the_exit_changes(world)
    births = len(world.decisions)
    world.page(first)
    follows = world.decisions[births:]
    assert follows and all(exit == TOKYO_EXIT for exit, _zone, _language in follows), "the core was asked about %r after the exit changed" % (follows,)


def test_the_place_of_the_reply_is_left_before_the_road_of_the_new_exit_is_measured(world, monkeypatch):
    """The commands of the follow are its own: none of them is the one the reply of the running call answers. The engine answering one takes the place of that reply
    (``way_out.Answer.answered``), and what comes next, the road of the new exit, is measured on the network: a place is never held across a wait (F429)."""
    from invisible_playwright._juggler.way_out import ANSWERING, Answer, Lanes, WayOut

    first, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    answer = Answer(WayOut(lambda message, about: None), lambda: Lanes(frozenset({"page@1"})))
    send = world.conn.send

    def told(method, params=None, session=None, timeout=30):
        number = answer.writing()           # what a served connection tells the answer of the running call: the command written, and its reply
        result = send(method, params, session, timeout)
        answer.answered(number)
        return result

    held = []
    monkeypatch.setattr(world.conn, "send", told)
    monkeypatch.setattr(_session, "road_to_follow", lambda *args, **kwargs: held.append(answer.place))
    mark = world.mark()
    token = ANSWERING.set(answer)
    try:
        world.browser.exit_follow.check_context(first.context_id)
    finally:
        ANSWERING.reset(token)
        answer.leave()
    assert world.moved(mark, first) == ([TOKYO], [POINT_TOKYO]), "the follow sent nothing, so nothing took a place: %r" % (world.conn.sent[mark:],)
    assert held == [None], "the road was measured %s times, with the place of the reply held: %r" % (len(held), held)


# (b) what the caller wrote stays -------------------------------------------------------------------------------------
def test_a_context_with_its_zone_written_is_sent_only_the_position(world):
    (written,) = _born_in_rome_then_the_exit_changes(world, contexts=1, timezoneId="Europe/Paris")
    mark = world.mark()
    world.page(written)
    assert world.moved(mark, written) == ([], [POINT_TOKYO]), "a context with its zone written was sent %r" % (world.moved(mark, written),)


def test_a_context_with_its_position_written_is_sent_only_the_zone(world):
    (written,) = _born_in_rome_then_the_exit_changes(world, contexts=1, geolocation=dict(POINT_MINE))
    mark = world.mark()
    world.page(written)
    assert world.moved(mark, written) == ([TOKYO], []), "a context with its position written was sent %r" % (world.moved(mark, written),)


def test_a_context_with_both_written_is_sent_nothing(world):
    (written,) = _born_in_rome_then_the_exit_changes(world, contexts=1, timezoneId="Europe/Paris", geolocation=dict(POINT_MINE))
    mark = world.mark()
    world.page(written)
    assert world.moved(mark, written) == ([], []), "a context with its zone and position written was sent %r" % (world.moved(mark, written),)


# (c) another endpoint -----------------------------------------------------------------------------------------------
def test_a_context_behind_another_endpoint_is_sent_nothing(world):
    mine, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    other = world.context(PROXY_TWO)
    mark = world.mark()
    world.page(mine)
    assert world.moved(mark, mine) == ([TOKYO], [POINT_TOKYO]), "the control: the context of the endpoint that changed moved: %r" % (world.moved(mark, mine),)
    assert world.moved(mark, other) == ([], []), "a context behind another endpoint was sent %r" % (world.moved(mark, other),)
    assert world.checks == [PROXY_ONE["server"]], "the endpoints checked were %r: only the one of the page asked for" % (world.checks,)


# (d) a context born after the change --------------------------------------------------------------------------------
def test_a_context_born_after_the_exit_changed_is_born_with_the_zone_and_the_position_of_the_exit_it_is_at(world):
    first, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    world.page(first)
    mark = world.mark()
    born = world.context()
    assert world.moved(mark, born) == ([TOKYO], [POINT_TOKYO]), (
        "a context given the endpoint after its exit changed was born with %r, not with the exit it is at" % (world.moved(mark, born),))
    commands = [m for m, _p in world.conn.sent[mark:]]
    assert commands.index("Browser.setTimezoneOverride") < commands.index("Browser.setContextProxy"), "the proxy is the last command about the context: %r" % (commands,)


def test_a_context_born_after_the_interval_asks_for_the_exit_before_it_is_born_and_is_born_where_the_exit_is(world):
    _born_in_rome_then_the_exit_changes(world, contexts=1)
    mark = world.mark()
    born = world.context()
    assert world.checks == [PROXY_ONE["server"]], "the exit of the endpoint was not asked when a context was given it after the interval: %r" % (world.checks,)
    assert world.moved(mark, born) == ([TOKYO], [POINT_TOKYO]), "the context was born with %r" % (world.moved(mark, born),)


def test_a_context_born_after_the_exit_changed_keeps_what_the_caller_wrote(world):
    first, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    world.page(first)
    mark = world.mark()
    born = world.context(timezoneId="Europe/Paris")
    assert world.moved(mark, born) == (["Europe/Paris"], [POINT_TOKYO]), "the context was born with %r" % (world.moved(mark, born),)


# (e) the exit comes back -------------------------------------------------------------------------------------------
def test_the_exit_that_comes_back_puts_back_the_zone_and_the_position_of_the_birth(world):
    first, second = _born_in_rome_then_the_exit_changes(world)
    world.page(first)
    late = world.context()
    world.advance(INTERVAL + 1)
    world.exit_is(PROXY_ONE, REGGE, ROME_EXIT)
    mark = world.mark()
    world.page(first)
    for context in (first, second, late):
        assert world.moved(mark, context) == ([ROME], [POINT_ROME]), "the context %s was sent %r when the exit came back" % (context.context_id, world.moved(mark, context))


def test_an_exit_that_holds_sends_nothing(world):
    first, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    world.exit_is(PROXY_ONE, REGGE, ROME_EXIT)
    mark = world.mark()
    world.page(first)
    assert world.checks == [PROXY_ONE["server"]], "the control: the exit was checked: %r" % (world.checks,)
    assert world.moved(mark, first) == ([], []), "an exit that holds sent %r" % (world.moved(mark, first),)


# (f) an exit that cannot be measured --------------------------------------------------------------------------------
def test_an_exit_that_cannot_be_measured_sends_nothing_and_the_page_opens(world):
    first, second = _born_in_rome_then_the_exit_changes(world)
    world.page(first)                              # moved to Tokyo
    world.advance(INTERVAL + 1)
    world.exit_is(PROXY_ONE, NON_MISURABILE, None)
    mark = world.mark()
    page = world.page(first)
    assert world.checks == [PROXY_ONE["server"]] * 2, "the control: the exit was checked twice: %r" % (world.checks,)
    assert page == {"page": "TARGET2"}, "the page did not open: %r" % (page,)
    for context in (first, second):
        assert world.moved(mark, context) == ([], []), "an exit that could not be measured sent %r to %s" % (world.moved(mark, context), context.context_id)


# (g) the language never changes ------------------------------------------------------------------------------------
def test_the_language_does_not_change_with_the_exit(world):
    first, = _born_in_rome_then_the_exit_changes(world, contexts=1)
    born_with = world.since(0, "Browser.setLocaleOverride", first)
    assert len(born_with) == 1 and born_with[0]["locale"].startswith("it-IT"), "the control: the context was born with the language of its exit: %r" % (born_with,)
    births = len(world.decisions)
    mark = world.mark()
    world.page(first)
    late = world.context()
    assert world.since(mark, "Browser.setLocaleOverride", first) == [], "the language of a live context was sent again"
    assert [p["locale"] for p in world.since(mark, "Browser.setLocaleOverride", late)] == [born_with[0]["locale"]], (
        "a context born after the exit changed was given a language other than the one the endpoint was born with")
    follows = [d for d in world.decisions[births:] if d[0] == TOKYO_EXIT]
    assert follows and all(language == "it-IT" for _exit, _zone, language in follows), (
        "the core was asked to decide the zone and the position of the new exit with the language %r, not the one already decided" % ([d[2] for d in follows],))


# (h) no more than one check per interval per endpoint ----------------------------------------------------------------
def test_the_exit_of_an_endpoint_is_checked_at_most_once_in_the_interval(world):
    first, = [world.context()]
    world.page(first)
    assert world.checks == [], "the exit that was measured at birth was measured again at once: %r" % (world.checks,)
    world.advance(INTERVAL - 1)
    world.page(first)
    assert world.checks == [], "the exit was checked before the interval: %r" % (world.checks,)
    world.advance(2)
    world.page(first)
    world.page(first)
    world.context()
    assert world.checks == [PROXY_ONE["server"]], "the exit was checked %d times in one interval: %r" % (len(world.checks), world.checks)
    world.advance(INTERVAL)
    world.page(first)
    assert world.checks == [PROXY_ONE["server"]] * 2, "the exit was not checked when the next interval was gone by: %r" % (world.checks,)


def test_a_page_of_a_context_whose_check_is_due_is_answered_from_a_thread_of_its_own(world):
    """The check waits for the measurement of the exit (up to 20 s every 120 s per endpoint), so it must not hold the worker that took the command."""
    context = world.context()
    assert context.answers_later("newPage", {"pageNumber": 0}) is True, "newPage is answered on a transport worker (it can wait)"
    world.advance(INTERVAL + 1)
    assert context.answers_later("newPage", {"pageNumber": 0}) is True, "a page whose check is due waits on the worker that took it"
    assert context.answers_later("close", {}) is True, "close is answered on a transport worker (it can wait)"


def test_a_context_without_a_proxy_of_its_own_is_never_checked(world):
    from invisible_playwright._juggler.server import BrowserContextDispatcher
    world.browser.op_new_context({})
    plain = world.browser.contexts[-1]
    assert isinstance(plain, BrowserContextDispatcher)
    world.advance(10 * INTERVAL)
    mark = world.mark()
    assert plain.answers_later("newPage", {"pageNumber": 0}) is True, "newPage is answered on a transport worker (it can wait)"
    world.page(plain)
    assert world.checks == [] and world.moved(mark, plain) == ([], [])


# a closed context leaves the registry ---------------------------------------------------------------------------------
def test_a_closed_context_is_sent_nothing(world):
    first, second = _born_in_rome_then_the_exit_changes(world)
    second.op_close({})
    mark = world.mark()
    world.page(first)
    assert world.moved(mark, first) == ([TOKYO], [POINT_TOKYO]), "the control: the live context moved: %r" % (world.moved(mark, first),)
    assert world.moved(mark, second) == ([], []), "a closed context was sent %r" % (world.moved(mark, second),)


# a check of another thread while a context is being born ------------------------------------------------------------
class _TheOtherCheck:
    """The check of ANOTHER thread, run between the moment ``born`` decides what a context is born with and the moment the dispatcher applies the options of the
    birth (``Browser.setTimezoneOverride`` ... ``Browser.setContextProxy``): the exit changes in that window. The two threads are bound by events, never by time.

    The decision is ``ExitFollow.born`` itself (the dispatcher calls it by the attribute of the browser, as it does on the real path); the check is the thread's
    ``check_context`` of a context that is already live behind the same endpoint, after the clock went past the interval and the exit moved to ``seen``."""

    def __init__(self, world, live, seen):
        self.world, self.live, self.seen = world, live, seen
        self.decided, self.checked = threading.Event(), threading.Event()
        self.errors = []
        follow = world.browser.exit_follow
        real_born = follow.born

        def born(context_id, params, options, command):
            decided = real_born(context_id, params, options, command)
            self.decided.set()
            world.advance(INTERVAL + 1)
            world.exit_is(PROXY_ONE, DERIVATA, self.seen)
            thread = threading.Thread(target=self._check, name="the-other-check")
            thread.start()
            assert self.checked.wait(10), "the check of the other thread did not end"
            thread.join(10)
            return decided

        follow.born = born

    def _check(self):
        try:
            assert self.decided.wait(10), "the birth did not decide"
            self.world.browser.exit_follow.check_context(self.live.context_id)
        except BaseException as exc:                # noqa: BLE001 - reported by the test, not lost in a thread
            self.errors.append(exc)
        finally:
            self.checked.set()


def test_an_exit_that_changes_while_a_context_is_born_is_the_exit_the_context_declares_when_it_is_born(world):
    """The check of another thread changes the exit between the decision of the birth and the options of the birth: the options of the birth must not leave the
    old zone and position as the last word (the check found the context in birth and sent it nothing, and the end of the birth sends the new exit's)."""
    first, = [world.context()]
    other = _TheOtherCheck(world, first, TOKYO_EXIT)
    mark = world.mark()
    born = world.context()
    assert other.errors == [], "the check of the other thread raised %r" % (other.errors,)
    zones, positions = world.moved(mark, born)
    assert zones and zones[-1] == TOKYO, "the last zone the context was sent is the last of %r: the exit it is at is Tokyo" % (zones,)
    assert positions and positions[-1] == POINT_TOKYO, "the last position the context was sent is the last of %r: the exit it is at is Tokyo" % (positions,)
    assert world.moved(mark, first) == ([TOKYO], [POINT_TOKYO]), "the control: the live context was moved by the check: %r" % (world.moved(mark, first),)
    assert born.context_id in world.browser.exit_follow._of_context, "the context born while the exit changed is not followed any more"


def test_a_command_that_fails_while_a_context_is_born_does_not_stop_it_from_following_the_exit_after(world):
    """The commands about a context that is not born yet fail (the engine does not know the id): the check of another thread must not forget the context for it."""
    first, = [world.context()]
    other = _TheOtherCheck(world, first, TOKYO_EXIT)
    real_send = world.conn.send

    def send(method, params=None, session=None, timeout=30):
        context_id = (params or {}).get("browserContextId")
        if threading.current_thread().name == "the-other-check" and context_id is not None and context_id != first.context_id:
            raise RuntimeError("the engine has no context %s yet" % context_id)
        return real_send(method, params, session, timeout)

    world.conn.send = send
    born = world.context()
    assert other.errors == [], "the check of the other thread raised %r" % (other.errors,)
    world.advance(INTERVAL + 1)
    world.exit_is(PROXY_ONE, DERIVATA, BERLIN_EXIT)
    mark = world.mark()
    world.page(first)
    assert world.moved(mark, born) == ([BERLIN], [POINT_BERLIN]), (
        "the context born while the exit changed was sent %r when the exit changed again: a command that failed in its birth made it stop following" % (world.moved(mark, born),))
