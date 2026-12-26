"""A page built while its context or its opener closes names nothing the client has dropped.

NO BROWSER HERE: the real dispatchers over a scripted engine, every message the server sends recorded from the first
object on and judged by the wire oracle (`_wire_oracle.py`: a Playwright client throws on a `__create__` under a guid it
dropped, and on an initializer that names one).

The adoption thread of the page under test is stopped at a gate on `PageDispatcher._main_frame_unless_gone`, which is
reached BEFORE the page's Frame and the Page are created, and the test closes the context (or the opener) while the
thread is parked there. Then the gate opens and the build goes on:

- a popup whose context closed meanwhile is dropped silently: nothing of it on the wire, no warning of a failed
  adoption, no handler error, no recorded failure;
- a `newPage` whose context closed meanwhile fails with the error of a closed target;
- a popup whose opener was closed meanwhile is announced, and its `Page` initializer does not name the opener.

TWO MORE WINDOWS, one for each of the other ends of a build:

- the reply of a `newPage`: the page is built, announced and returned by the command, and the engine takes the target away before
  the reply is sent (the window is held by the server's `handle`, which detaches the target after the command returns its result).
  The page is disposed by then, so the reply must be the error of a closed target and not a channel the client dropped;
- the first state of the build, held by a second gate on `BrowserDispatcher._enter_building` (the first gate keeps its place): a
  target that attaches to a context that EXISTS and closes before its page is built is taken the same way as one whose page was
  refused under the disposed context: a popup is dropped in silence and a `newPage` fails with the error of a closed target. A
  context id that was never created stays a loud failure (`ProtocolException`, a warning, a handler error).
"""
from __future__ import annotations

import copy
import functools
import threading
import time
import warnings

import pytest

from _wire_oracle import wire_problems
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import Deferred
from invisible_playwright._juggler import server as server_mod
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import LocalUtilsDispatcher
from invisible_playwright._juggler.way_out import Lanes
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

POPUP = "x1"
POPUP_SESSION = "xs1"
POPUP_FRAME = "fx1"
WAIT_S = 5.0


class Engine(ScriptedJuggler):
    """The scripted engine, with the events of a popup target the way the engine sends them."""

    def attach_popup(self, opener_target, context_id):
        self.sessions[POPUP] = POPUP_SESSION
        self.dispatch_event("Browser.attachedToTarget", {
            "sessionId": POPUP_SESSION,
            "targetInfo": {"targetId": POPUP, "type": "page", "openerId": opener_target,
                           "browserContextId": context_id}}, None)

    def popup_frame(self):
        self.dispatch_event("Page.frameAttached", {"frameId": POPUP_FRAME, "parentFrameId": None}, POPUP_SESSION)
        for world in ("", "utility"):
            self.dispatch_event("Runtime.executionContextCreated", {
                "executionContextId": "e%s" % world, "auxData": {"frameId": POPUP_FRAME, "name": world}}, POPUP_SESSION)

    def popup_commit(self):
        self.dispatch_event("Page.navigationStarted",
                            {"frameId": POPUP_FRAME, "navigationId": "n1", "url": "about:blank"}, POPUP_SESSION)
        self.dispatch_event("Page.navigationCommitted",
                            {"frameId": POPUP_FRAME, "navigationId": "n1", "url": "about:blank", "name": ""}, POPUP_SESSION)

    def popup_ready(self):
        self.dispatch_event("Page.ready", {}, POPUP_SESSION)


class Gate:
    """Stops the adoption thread of one target at `PageDispatcher._main_frame_unless_gone`, until the test lets it pass."""

    def __init__(self):
        self.target = None
        self.reached = threading.Event()
        self.release = threading.Event()

    def pause(self):
        if self.target is None or threading.current_thread().name != "invpw-adopt-%s" % self.target:
            return
        self.reached.set()
        self.release.wait(WAIT_S * 2)


class World:
    """A real server over the scripted engine, with every message it sends recorded from the first object on."""

    def __init__(self, gate):
        self.gate = gate
        self.lock = threading.Lock()
        self.messages = []
        self.calls = 0
        self.server = remote._SharedServer()
        self.server.send_up = self._record
        browser_type = remote.SharedBrowserType(self.server)
        LocalUtilsDispatcher(self.server)
        self.conn = Engine()
        self.browser = remote.SharedBrowserDispatcher(self.server, browser_type, self.conn, "firefox/1")

    def _record(self, message):
        with self.lock:
            self.messages.append(copy.deepcopy(message))

    def wire(self):
        with self.lock:
            return list(self.messages)

    def call(self, guid, method, params=None):
        """A command of the client, and its reply on the wire when it succeeds."""
        result = self.server.handle({"guid": guid, "method": method, "params": params or {}})
        with self.lock:
            self.calls += 1
            self.messages.append({"id": self.calls, "result": copy.deepcopy(result)})
        return result

    def new_context(self):
        reply = self.call(self.browser.guid, "newContext")
        return self.server.object(reply["context"]["guid"])

    def new_page(self, context, number):
        reply = self.call(context.guid, "newPage", {"pageNumber": number})
        return self.server.object(reply["page"]["guid"])

    def adoption_thread(self, target):
        for thread in threading.enumerate():
            if thread.name == "invpw-adopt-%s" % target:
                return thread
        return None


def wait_for(condition, seconds=WAIT_S):
    """A bounded wait on a condition (never a verdict by itself): its last value."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.002)
    return bool(condition())


@pytest.fixture
def world(monkeypatch):
    gate = Gate()
    original = server_mod.PageDispatcher._main_frame_unless_gone

    def gated(self_page):
        gate.pause()
        return original(self_page)

    monkeypatch.setattr(server_mod.PageDispatcher, "_main_frame_unless_gone", gated)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        built = World(gate)
        built.warnings = caught
        try:
            yield built
        finally:
            gate.release.set()
            try:
                built.server.shutdown()
            except Exception:
                pass


def _adoption_warnings(world):
    return [str(w.message) for w in world.warnings if "adoption" in str(w.message)]


def _stop_popup_at_the_gate(world, context, opener):
    """The engine attaches a popup of `opener` and sends its frame; its adoption thread is parked at the gate."""
    world.gate.target = POPUP
    world.conn.attach_popup(opener.target_id, context.context_id)
    world.conn.popup_frame()
    assert world.gate.reached.wait(WAIT_S), "the adoption thread of the popup never reached the gate"


def test_a_page_with_no_race_names_nothing_that_is_gone(world):
    """The control: the oracle finds nothing on a context, a page and a popup that nobody closes."""
    context = world.new_context()
    opener = world.new_page(context, 1)
    world.gate.target = POPUP
    world.conn.attach_popup(opener.target_id, context.context_id)
    world.conn.popup_frame()
    assert world.gate.reached.wait(WAIT_S)
    world.conn.popup_commit()
    world.conn.popup_ready()
    world.gate.release.set()
    assert wait_for(lambda: len([m for m in world.wire() if m.get("method") == "page"]) == 2), \
        "the popup was never announced"
    assert wire_problems(world.wire()) == []


def test_a_popup_whose_context_closes_while_it_is_built_is_dropped_and_names_nothing_that_is_gone(world):
    context = world.new_context()
    opener = world.new_page(context, 1)
    _stop_popup_at_the_gate(world, context, opener)

    world.call(context.guid, "close")
    world.gate.release.set()
    ended = wait_for(lambda: world.adoption_thread(POPUP) is None)

    seen = []
    if not ended:
        seen.append("the adoption thread of the popup did not end in %.0f s" % WAIT_S)
    seen.extend(wire_problems(world.wire()))
    dropped = [trace for target, trace in world.browser._dropped if target == POPUP]
    if not dropped:
        seen.append("the popup is not in browser._dropped")
    elif "dropped: its context closed" not in dropped[0]:
        seen.append("its trace does not say 'dropped: its context closed': %r" % dropped[0])
    if _adoption_warnings(world):
        seen.append("a warning of a failed adoption: %s" % _adoption_warnings(world))
    if world.conn.handler_errors:
        seen.append("conn.handler_errors: %s" % world.conn.handler_errors)
    if POPUP in world.browser._adopt_errors:
        seen.append("browser._adopt_errors holds %r" % (world.browser._adopt_errors[POPUP],))
    assert not seen, "a popup whose context closed during its build: " + "; ".join(seen)


def test_a_new_page_whose_context_closes_while_it_is_built_fails_as_a_closed_target_and_names_nothing_that_is_gone(world):
    context = world.new_context()
    world.new_page(context, 1)
    world.gate.target = "t2"                      # the second page the scripted engine makes
    outcome = {}

    def second_new_page():
        try:
            outcome["result"] = world.call(context.guid, "newPage", {"pageNumber": 2})
        except BaseException as failure:  # noqa: BLE001 - what was raised is asserted on
            outcome["failure"] = failure

    caller = threading.Thread(target=second_new_page, name="test-new-page", daemon=True)
    caller.start()
    assert world.gate.reached.wait(WAIT_S), "the adoption thread of the second page never reached the gate"

    world.call(context.guid, "close")
    world.gate.release.set()
    caller.join(WAIT_S)
    ended = wait_for(lambda: world.adoption_thread("t2") is None)

    seen = []
    if caller.is_alive():
        seen.append("newPage did not return in %.0f s" % WAIT_S)
    elif "failure" not in outcome:
        seen.append("newPage returned %r instead of failing" % (outcome.get("result"),))
    elif "Target page, context or browser has been closed" not in str(outcome["failure"]):
        seen.append("newPage failed with %s: %s" % (type(outcome["failure"]).__name__, outcome["failure"]))
    if not ended:
        seen.append("the adoption thread of the second page did not end in %.0f s" % WAIT_S)
    seen.extend(wire_problems(world.wire()))
    if _adoption_warnings(world):
        seen.append("a warning of a failed adoption: %s" % _adoption_warnings(world))
    if world.conn.handler_errors:
        seen.append("conn.handler_errors: %s" % world.conn.handler_errors)
    assert not seen, "a newPage whose context closed during its build: " + "; ".join(seen)


def test_a_popup_whose_opener_closes_while_it_is_built_is_announced_without_its_opener(world):
    context = world.new_context()
    opener = world.new_page(context, 1)
    _stop_popup_at_the_gate(world, context, opener)

    # the opener is closed as the client closes it: the engine detaches its target, `close` and `__dispose__` follow
    world.call(opener.guid, "close")
    world.conn.popup_commit()
    world.conn.popup_ready()
    world.gate.release.set()

    def announced():
        return any(m.get("method") == "page" and m.get("guid") == context.guid
                   and m["params"]["page"]["guid"] != opener.guid for m in world.wire())

    got_it = wait_for(announced)
    ended = wait_for(lambda: world.adoption_thread(POPUP) is None)

    wire = world.wire()
    seen = []
    if not got_it:
        seen.append("the context never announced the popup (the `page` event)")
    pages = [m for m in wire if m.get("method") == "__create__" and m["params"]["type"] == "Page"
             and m["params"]["guid"] != opener.guid]
    if len(pages) != 1:
        seen.append("%d Page objects were created for the popup" % len(pages))
    elif "opener" in pages[0]["params"]["initializer"]:
        seen.append("the popup's Page initializer names its opener %r, which was disposed"
                    % (pages[0]["params"]["initializer"]["opener"],))
    if not ended:
        seen.append("the adoption thread of the popup did not end in %.0f s" % WAIT_S)
    seen.extend(wire_problems(wire))
    assert not seen, "a popup whose opener closed during its build: " + "; ".join(seen)


CLOSED = "Target page, context or browser has been closed"


class _Client:
    """What a served endpoint hands its replies to: the same record as the server's own messages."""

    alive = True

    def __init__(self, world):
        self._world = world

    def post_message(self, message):
        self._world._record(message)


def test_a_new_page_whose_page_closes_before_its_reply_is_sent_fails_as_a_closed_target_and_names_nothing_that_is_gone(world):
    """The page is built, announced and returned by `newPage`; the engine detaches its target in the window between the end of the
    command and the sending of the reply, so the page is disposed when the reply that names it is sent."""
    context = world.new_context()
    world.new_page(context, 1)
    window = {}
    original = world.server.handle

    def detach(result):
        window["guid"] = result["page"]["guid"]
        world.conn.dispatch_event("Browser.detachedFromTarget", {"targetId": "t2", "sessionId": "s2"}, None)
        window["disposed"] = wait_for(lambda: window["guid"] in world.server._disposed)

    def handle(message):
        result = original(message)
        if message.get("method") == "newPage" and (message.get("params") or {}).get("pageNumber") == 2:
            # `newPage` answers later (`Deferred`): the window is between the end of its work and the reply it is handed to.
            assert isinstance(result, Deferred), "newPage was answered on the worker: %r" % (result,)
            begin = result.begin

            def begin_and_detach(done):
                def after_the_command(value, failure):
                    if failure is None:
                        detach(value)
                    done(value, failure)
                begin(after_the_command)

            result.begin = begin_and_detach
        return result

    world.server.handle = handle
    try:
        endpoint = remote.RemoteEndpoint.__new__(remote.RemoteEndpoint)
        endpoint.server = world.server
        endpoint.browser = world.browser
        endpoint._answer(_Client(world), {"id": 99, "guid": context.guid, "method": "newPage", "params": {"pageNumber": 2}})
        assert wait_for(lambda: any(m.get("id") == 99 for m in world.wire())), "newPage was never answered"
    finally:
        del world.server.handle

    wire = world.wire()
    seen = []
    if not window.get("disposed"):
        seen.append("the page %r was not disposed in %.0f s after its target was detached" % (window.get("guid"), WAIT_S))
    replies = [m for m in wire if m.get("id") == 99]
    if len(replies) != 1:
        seen.append("%d replies with id 99" % len(replies))
    elif "error" not in replies[0]:
        seen.append("the reply is not an error: %r" % (replies[0],))
    elif CLOSED not in replies[0]["error"]["error"]["message"]:
        seen.append("the error says %r, not %r" % (replies[0]["error"]["error"]["message"], CLOSED))
    seen.extend(wire_problems(wire))
    if _adoption_warnings(world):
        seen.append("a warning of a failed adoption: %s" % _adoption_warnings(world))
    if world.conn.handler_errors:
        seen.append("conn.handler_errors: %s" % world.conn.handler_errors)
    assert not seen, "a newPage whose page closed before its reply was sent: " + "; ".join(seen)


@pytest.fixture
def building_gate(world, monkeypatch):
    """A second gate, on the first state of an adoption (`_enter_building`, after the record is `building`): the target of the gate
    is parked there. The gate of the `world` fixture, on `_main_frame_unless_gone`, keeps no target and pauses nobody."""
    gate = Gate()
    original = server_mod.BrowserDispatcher._enter_building

    def gated(self_browser, adoption, requested):
        original(self_browser, adoption, requested)
        gate.pause()

    monkeypatch.setattr(server_mod.BrowserDispatcher, "_enter_building", gated)
    yield gate
    gate.release.set()


def test_a_popup_whose_context_is_closed_before_its_page_is_built_is_dropped_in_silence(world, building_gate):
    context = world.new_context()
    opener = world.new_page(context, 1)
    building_gate.target = POPUP
    world.conn.attach_popup(opener.target_id, context.context_id)
    assert building_gate.reached.wait(WAIT_S), "the adoption thread of the popup never reached the gate of its first state"

    world.call(context.guid, "close")
    building_gate.release.set()
    ended = wait_for(lambda: world.adoption_thread(POPUP) is None)

    seen = []
    if not ended:
        seen.append("the adoption thread of the popup did not end in %.0f s" % WAIT_S)
    seen.extend(wire_problems(world.wire()))
    dropped = [trace for target, trace in world.browser._dropped if target == POPUP]
    if not dropped:
        seen.append("the popup is not in browser._dropped")
    elif "dropped: its context closed" not in dropped[0]:
        seen.append("its trace does not say 'dropped: its context closed': %r" % dropped[0])
    if _adoption_warnings(world):
        seen.append("a warning of a failed adoption: %s" % _adoption_warnings(world))
    if world.conn.handler_errors:
        seen.append("conn.handler_errors: %s" % world.conn.handler_errors)
    if POPUP in world.browser._adopt_errors:
        seen.append("browser._adopt_errors holds %r" % (world.browser._adopt_errors[POPUP],))
    assert not seen, "a popup whose context closed before its page was built: " + "; ".join(seen)


def test_a_new_page_whose_context_is_closed_before_its_page_is_built_fails_as_a_closed_target(world, building_gate):
    context = world.new_context()
    world.new_page(context, 1)
    building_gate.target = "t2"                   # the second page the scripted engine makes
    outcome = {}

    def second_new_page():
        try:
            outcome["result"] = world.call(context.guid, "newPage", {"pageNumber": 2})
        except BaseException as failure:  # noqa: BLE001 - what was raised is asserted on
            outcome["failure"] = failure

    caller = threading.Thread(target=second_new_page, name="test-new-page", daemon=True)
    caller.start()
    assert building_gate.reached.wait(WAIT_S), "the adoption thread of the second page never reached the gate of its first state"

    world.call(context.guid, "close")
    building_gate.release.set()
    caller.join(WAIT_S)
    ended = wait_for(lambda: world.adoption_thread("t2") is None)

    seen = []
    if caller.is_alive():
        seen.append("newPage did not return in %.0f s" % WAIT_S)
    elif "failure" not in outcome:
        seen.append("newPage returned %r instead of failing" % (outcome.get("result"),))
    elif CLOSED not in str(outcome["failure"]):
        seen.append("newPage failed with %s: %s" % (type(outcome["failure"]).__name__, outcome["failure"]))
    if not ended:
        seen.append("the adoption thread of the second page did not end in %.0f s" % WAIT_S)
    seen.extend(wire_problems(world.wire()))
    if _adoption_warnings(world):
        seen.append("a warning of a failed adoption: %s" % _adoption_warnings(world))
    if world.conn.handler_errors:
        seen.append("conn.handler_errors: %s" % world.conn.handler_errors)
    assert not seen, "a newPage whose context closed before its page was built: " + "; ".join(seen)


def test_a_popup_of_a_context_that_never_existed_here_fails_loudly(world, building_gate):
    """The control: only a context that existed and is gone is a silent drop; an id nobody created is a defect that is said."""
    context = world.new_context()
    opener = world.new_page(context, 1)
    world.conn.attach_popup(opener.target_id, "c-never")
    failed = wait_for(lambda: POPUP in world.browser._adopt_errors)
    ended = wait_for(lambda: world.adoption_thread(POPUP) is None)

    seen = []
    if not failed:
        seen.append("the adoption of the popup did not fail in %.0f s" % WAIT_S)
    if not ended:
        seen.append("the adoption thread of the popup did not end in %.0f s" % WAIT_S)
    if not [w for w in _adoption_warnings(world) if POPUP in w]:
        seen.append("no warning of a failed adoption names the popup: %s" % _adoption_warnings(world))
    if not [e for e in world.conn.handler_errors if POPUP in e]:
        seen.append("no handler error names the popup: %s" % world.conn.handler_errors)
    failure = world.browser._adopt_errors.get(POPUP)
    if not isinstance(failure, ProtocolException):
        seen.append("browser._adopt_errors holds %r, not a ProtocolException" % (failure,))
    seen.extend(wire_problems(world.wire()))
    assert not seen, "a popup of a context that never existed: " + "; ".join(seen)


def test_a_page_built_while_a_reply_holds_its_place_is_announced_in_the_turn_of_its_context(world):
    """The main frame of a page is announced before its page is registered: the page has no guid yet, and what is said then is its
    context's. With a place of the way out held, reading that guid was an `AttributeError` that failed the `newPage` (load and first
    click e2e, 26/12)."""
    world.server.send_up = functools.partial(world.server.way_out.send, world._record)
    context = world.new_context()
    first = world.new_page(context, 1)
    # The reply of a call of the first page, on its way.
    place = world.server.way_out.take(Lanes(frozenset({first.guid}), frozenset({context.guid, world.browser.guid})))
    before = len(world.wire())

    def created():
        return [m["params"]["type"] for m in world.wire()[before:] if m.get("method") == "__create__"]

    world.new_page(context, 2)
    assert created() == [], "the second page went ahead of the reply that holds its place"
    place.close()
    assert created()[:2] == ["Frame", "Page"]
