"""Nothing is announced under a parent that is gone.

A Playwright client drops an object, and the whole subtree under it, when it is told `__dispose__`. A `__create__` that
names a dropped parent makes it throw ("Cannot find object"), so the server must refuse to announce an object whose
parent, or any ancestor, was disposed: the constructor raises `TargetClosedError`, nothing is registered and nothing is
sent.

NO BROWSER HERE: a real `Server` with a transport that records every message it is handed, and two tiny `Dispatcher`
subclasses. The cases: a child under a disposed parent; a grandchild under a parent whose own parent was disposed (the
subtree was dropped silently, so the client has no guid for the parent either); and, as the positive, a child under a
live parent, which is created, registered and announced once.

THE OTHER WAY ROUND, WHICH IS A RACE BETWEEN TWO THREADS: an event is sent under the tree lock, so it is on the wire before
the `__dispose__` of its object (or of an ancestor) or it is not sent at all; and a reply whose result names an object
disposed after the command ended and before the reply was sent is an error reply ("Target page, context or browser has been
closed"), because the client dropped the guid the reply names. The reply is driven through the three paths that send one: the
in-process transport, the same over the JSON wire, and the served endpoint (`remote.RemoteEndpoint`). A reply that names
only live objects, or a guid only the client holds (the `Playwright` object of the served `initialize`), goes unchanged.
Both windows are opened by events (a gate, a hook on the command), never by a wait of fixed length.

AN EVENT WHOSE PARAMS NAME AN OBJECT THAT IS GONE is not sent either: the `request` of a context that names a page (or a request
under a page) disposed between the decision and the send. The client dropped that guid and throws on an event that names it.
"""
from __future__ import annotations

import asyncio
import copy
import threading

import pytest

from invisible_core.juggler.connection import TargetClosedError
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import Deferred, Dispatcher, Server
from invisible_playwright._juggler.transport import InProcessTransport, JsonWireTransport

from _wire_oracle import wire_problems

pytestmark = pytest.mark.unit


class Recorder:
    """What a transport holds of the server's messages: a copy of each, in the order they were sent."""

    def __init__(self):
        self.messages = []

    def emit_message(self, message):
        self.messages.append(copy.deepcopy(message))


class Holder(Dispatcher):
    TYPE = "Holder"


class Leaf(Dispatcher):
    TYPE = "Leaf"


@pytest.fixture
def wire():
    server = Server()
    recorder = Recorder()
    server.attach(recorder)
    yield server, recorder
    server.shutdown()


def _try_to_build(server, parent, guid):
    """Build a leaf under `parent`; return (what was raised or None, the leaf or None)."""
    try:
        return None, Leaf(server, parent, {"name": guid}, guid=guid)
    except BaseException as failure:  # noqa: BLE001 - what is caught is asserted on
        return failure, None


def _what_was_seen(server, recorder, caught, guid, dispose_at):
    """The list of what is wrong, in words (empty when nothing is)."""
    seen = []
    if not isinstance(caught, TargetClosedError):
        seen.append("the constructor raised %r, not TargetClosedError" % (caught,))
    after = recorder.messages[dispose_at + 1:]
    if after:
        seen.append("%d message(s) were sent after the __dispose__: %s"
                    % (len(after), [(m.get("guid"), m.get("method")) for m in after]))
    if guid in server._objects:
        seen.append("the guid %r is in the server's registry" % guid)
    seen.extend(wire_problems(recorder.messages))
    return seen


def test_a_child_under_a_disposed_parent_is_refused_and_leaves_nothing(wire):
    server, recorder = wire
    parent = Holder(server, None, {})
    parent.dispose()
    dispose_at = len(recorder.messages) - 1
    assert recorder.messages[dispose_at]["method"] == "__dispose__"

    caught, leaf = _try_to_build(server, parent, "leaf@child")

    seen = _what_was_seen(server, recorder, caught, "leaf@child", dispose_at)
    assert not seen, "a child under a disposed parent: " + "; ".join(seen)


def test_a_grandchild_under_a_parent_whose_own_parent_is_disposed_is_refused_and_leaves_nothing(wire):
    server, recorder = wire
    grandparent = Holder(server, None, {})
    parent = Holder(server, grandparent, {})
    grandparent.dispose()          # the subtree is dropped silently: no message of its own for `parent`
    dispose_at = len(recorder.messages) - 1
    assert recorder.messages[dispose_at]["method"] == "__dispose__"
    assert recorder.messages[dispose_at]["guid"] == grandparent.guid

    caught, leaf = _try_to_build(server, parent, "leaf@grandchild")

    seen = _what_was_seen(server, recorder, caught, "leaf@grandchild", dispose_at)
    assert not seen, "a grandchild under a dropped subtree: " + "; ".join(seen)


def test_a_child_under_a_live_parent_is_created_registered_and_announced_once(wire):
    server, recorder = wire
    parent = Holder(server, None, {})
    caught, leaf = _try_to_build(server, parent, "leaf@live")

    assert caught is None, "a child under a live parent raised %r" % (caught,)
    assert server._objects.get("leaf@live") is leaf
    creates = [m for m in recorder.messages if m.get("method") == "__create__" and m["params"]["guid"] == "leaf@live"]
    assert len(creates) == 1, creates
    assert creates[0]["guid"] == parent.guid
    assert creates[0]["params"]["type"] == "Leaf"
    assert wire_problems(recorder.messages) == []


# -- an event and the dispose of its object: the one that is first is on the wire first, or the event is not sent ----------

GUARD_S = 10.0


class _GatedRecorder:
    """A transport that holds the "ping" event in a gate before it records it, and every message in the order it was recorded."""

    def __init__(self, in_the_gate, open_gate):
        self.messages = []
        self._lock = threading.Lock()
        self._in_the_gate = in_the_gate
        self._open_gate = open_gate
        self.gate_expired = False

    def emit_message(self, message):
        if message.get("method") == "ping":
            self._in_the_gate.set()
            if not self._open_gate.wait(GUARD_S):
                self.gate_expired = True
        with self._lock:
            self.messages.append(copy.deepcopy(message))

    def sent(self):
        with self._lock:
            return list(self.messages)


class _WatchedTreeLock:
    """The server's tree lock as the test watches it: when the named thread comes to take it and finds it held, `waiting` is set BEFORE it
    blocks (a thread that finds it free takes it and sets nothing: it is not waiting for anybody).

    On a server with no tree lock nothing reads this object, and setting the attribute is harmless."""

    def __init__(self, thread_name, waiting, settled):
        self._lock = threading.RLock()
        self._thread_name = thread_name
        self._waiting = waiting
        self._settled = settled

    def acquire(self, blocking=True, timeout=-1):
        if blocking and threading.current_thread().name == self._thread_name:
            if self._lock.acquire(False):
                return True
            self._waiting.set()
            self._settled.set()
        return self._lock.acquire(blocking, timeout)

    def release(self):
        self._lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


@pytest.mark.parametrize("disposed", ["the object itself", "its parent"], ids=["object", "parent"])
def test_an_event_is_sent_before_the_dispose_of_its_object_or_not_at_all(disposed):
    """Thread A emits an event on a leaf and is held in the transport's gate, after the check of `disposed` and inside the send. Thread
    B disposes the leaf (or its parent) meanwhile. The gate opens when B has returned (the dispose did not wait for the event) or when B
    is waiting for the tree lock (the product holding the dispose until the event is out); it cannot open earlier, so the order on the
    wire is the product's. On the old code B returns at once and the event goes out after the `__dispose__`."""
    in_the_gate = threading.Event()
    open_gate = threading.Event()
    disposer_waiting = threading.Event()
    disposer_over = threading.Event()
    settled = threading.Event()          # the dispose returned, or it waits for the tree lock: the first of the two
    recorder = _GatedRecorder(in_the_gate, open_gate)
    server = Server()
    server.attach(recorder)
    parent = Holder(server, None, {})
    leaf = Leaf(server, parent, {})
    server._tree_lock = _WatchedTreeLock("test-disposer", disposer_waiting, settled)
    failures = []

    def run(name, call):
        try:
            call()
        except BaseException as failure:  # noqa: BLE001 - reported below, with what was seen
            failures.append("%s raised %r" % (name, failure))

    def dispose():
        (leaf if disposed == "the object itself" else parent).dispose()
        disposer_over.set()
        settled.set()

    emitter = threading.Thread(target=run, args=("emit", lambda: leaf.emit("ping", {})), name="test-emitter", daemon=True)
    disposer = threading.Thread(target=run, args=("dispose", dispose), name="test-disposer", daemon=True)
    seen = []
    try:
        emitter.start()
        if not in_the_gate.wait(GUARD_S):
            seen.append("the event never reached the transport's gate in %.0f s" % GUARD_S)
        else:
            disposer.start()
            if not settled.wait(GUARD_S):
                seen.append("the dispose neither returned nor waited for the tree lock in %.0f s" % GUARD_S)
    finally:
        open_gate.set()
        emitter.join(GUARD_S)
        if disposer.ident is not None:
            disposer.join(GUARD_S)
    if emitter.is_alive() or disposer.is_alive():
        seen.append("a thread did not finish in %.0f s" % GUARD_S)
    if recorder.gate_expired:
        seen.append("the gate of the transport was never opened")
    seen.extend(failures)
    wire = recorder.sent()
    seen.extend(wire_problems(wire))
    kinds = [(m.get("guid"), m.get("method")) for m in wire]
    pings = [i for i, m in enumerate(wire) if m.get("method") == "ping"]
    disposes = [i for i, m in enumerate(wire) if m.get("method") == "__dispose__"]
    if pings and disposes and pings[0] > disposes[0]:
        seen.append("the ping went out after the __dispose__ of %s" % disposed)
    assert not seen, "an event and the dispose of %s: %s (wire: %s)" % (disposed, "; ".join(seen), kinds)


# -- a reply that names an object disposed between the end of its command and the sending of the reply --------------------------

CLOSED = "Target page, context or browser has been closed"


class Maker(Dispatcher):
    """An object with one command, `make`, whose result is whatever the test says."""

    TYPE = "Maker"
    METHODS = {"make": "op_make"}

    def __init__(self, server, parent, initializer=None):
        super().__init__(server, parent, initializer)
        self.result = lambda: {}

    def op_make(self, params):
        return self.result()


class _Window:
    """A server whose command has its answer and has not yet handed it over: `hook` runs in between (the dispose of the object
    the answer names), on the thread that answers, so the object is gone before the transport sends the reply.

    The answer of a command that can wait comes later (`Deferred`): `handle` returns before the command has run, and the window
    is between the end of its work and the callback that sends it."""

    hook = None

    def handle(self, message):
        result = super().handle(message)
        if self.hook is None:
            return result
        if not isinstance(result, Deferred):
            self.hook()
            return result
        begin = result.begin

        def begin_with_the_window(done):
            def ended(value, failure):
                self.hook()
                done(value, failure)
            begin(ended)

        result.begin = begin_with_the_window
        return result


class _WindowServer(_Window, Server):
    pass


class _WindowSharedServer(_Window, remote._SharedServer):
    pass


class _Client:
    """What a served endpoint hands its replies to."""

    alive = True

    def __init__(self, record):
        self._record = record

    def post_message(self, message):
        self._record(message)


class _Wire:
    """Every message of one run, in the order it reached the client."""

    def __init__(self):
        self._lock = threading.Lock()
        self.messages = []

    def record(self, message):
        with self._lock:
            self.messages.append(copy.deepcopy(message))

    def snapshot(self):
        with self._lock:
            return list(self.messages)


def _run_a_make(path, dispose_the_leaf, result_of):
    """Send `make` to a Maker through `path` and return the wire (every message, in order).

    `result_of(leaf)` is what the command returns; `dispose_the_leaf` opens the window between the command's end and the reply."""
    disposed_at_the_command = []

    def command_of(leaf):
        def make():
            disposed_at_the_command.append(leaf.disposed)
            return result_of(leaf)
        return make

    if path == "served":
        wire = _make_served(dispose_the_leaf, command_of)
    else:
        wire = _make_through_a_transport(path, dispose_the_leaf, command_of)
    assert disposed_at_the_command == [False], (
        "the leaf was disposed before the command ran (%s): the window is between the end of the command and its reply"
        % disposed_at_the_command)
    return wire


def _make_through_a_transport(path, dispose_the_leaf, command_of):
    transport_class = InProcessTransport if path == "in-process" else JsonWireTransport

    async def go():
        loop = asyncio.get_running_loop()
        server = _WindowServer()
        wire = _Wire()
        transport = transport_class(loop, server)
        answered = asyncio.Event()

        def on_message(message):
            wire.record(message)
            if message.get("id") == 1:
                answered.set()

        transport.on_message = on_message
        try:
            maker = Maker(server, None, {})
            leaf = Leaf(server, maker, {})
            maker.result = command_of(leaf)
            if dispose_the_leaf:
                server.hook = leaf.dispose
            await transport.connect()
            transport.send({"id": 1, "guid": maker.guid, "method": "make", "params": {}})
            try:
                await asyncio.wait_for(answered.wait(), GUARD_S)
            except asyncio.TimeoutError:
                raise AssertionError("no reply with id 1 reached the client in %.0f s (wire: %s)"
                                     % (GUARD_S, [(m.get("guid"), m.get("method"), m.get("id")) for m in wire.snapshot()]))
            transport.request_stop()
            await transport.wait_until_stopped()
        finally:
            server.shutdown()
        return wire.snapshot()

    return asyncio.run(go())


def _make_served(dispose_the_leaf, command_of):
    server = _WindowSharedServer()
    wire = _Wire()
    server.send_up = wire.record
    try:
        maker = Maker(server, None, {})
        leaf = Leaf(server, maker, {})
        maker.result = command_of(leaf)
        if dispose_the_leaf:
            server.hook = leaf.dispose
        endpoint = remote.RemoteEndpoint.__new__(remote.RemoteEndpoint)
        endpoint.server = server
        endpoint._answer(_Client(wire.record), {"id": 1, "guid": maker.guid, "method": "make", "params": {}})
    finally:
        server.shutdown()
    return wire.snapshot()


def _reply_with_id_1(wire):
    return [m for m in wire if m.get("id") == 1 and m.get("method") is None]


PATHS = ["in-process", "json wire", "served"]


@pytest.mark.parametrize("path", PATHS, ids=["in-process", "json-wire", "served"])
def test_a_reply_that_names_an_object_disposed_before_it_is_sent_fails_as_a_closed_target(path):
    wire = _run_a_make(path, True, lambda leaf: {"leaf": leaf.channel})

    seen = list(wire_problems(wire))
    replies = _reply_with_id_1(wire)
    if len(replies) != 1:
        seen.append("%d replies with id 1" % len(replies))
    elif "error" not in replies[0]:
        seen.append("the reply is not an error: %r" % (replies[0],))
    elif CLOSED not in replies[0]["error"]["error"]["message"]:
        seen.append("the error says %r, not %r" % (replies[0]["error"]["error"]["message"], CLOSED))
    assert not seen, "a reply naming an object disposed before it was sent (%s): %s" % (path, "; ".join(seen))


@pytest.mark.parametrize("path", PATHS, ids=["in-process", "json-wire", "served"])
def test_a_reply_that_names_a_live_object_or_one_only_the_client_holds_is_sent_as_it_is(path):
    """The control: the reply names a live object and the `Playwright` object only the client holds (the served `initialize` names it)."""
    wire = _run_a_make(path, False, lambda leaf: {"leaf": leaf.channel, "playwright": {"guid": "Playwright"}})

    seen = list(wire_problems(wire, known=("", "Playwright")))
    replies = _reply_with_id_1(wire)
    expected = None
    if len(replies) != 1:
        seen.append("%d replies with id 1" % len(replies))
    else:
        got = replies[0].get("result")
        expected = {"leaf": {"guid": next(m["params"]["guid"] for m in wire if m.get("method") == "__create__"
                                         and m["params"]["type"] == "Leaf")},
                    "playwright": {"guid": "Playwright"}}
        if got != expected:
            seen.append("the reply is %r, not %r" % (replies[0], expected))
    assert not seen, "a reply naming a live object (%s): %s" % (path, "; ".join(seen))


# -- an event whose params name an object disposed between the decision and the send ---------------------------------------

@pytest.mark.parametrize("names", ["page", "request"], ids=["named", "dropped-with-its-parent"])
def test_an_event_that_names_an_object_disposed_before_it_is_sent_is_not_sent(wire, names):
    """The `request` of a context on the real server names the request and the page it was made under. The page is disposed after the
    params were taken and before the event is sent: the client holds neither guid any more (the request was dropped with its page,
    with no `__dispose__` of its own), and it throws on an event that names one of them."""
    server, recorder = wire
    context = Holder(server, None, {})
    page = Holder(server, context, {})
    request = Leaf(server, page, {})
    params = {"page": page.channel} if names == "page" else {"request": request.channel}   # taken with everything alive
    page.dispose()
    dispose_at = len(recorder.messages) - 1
    assert recorder.messages[dispose_at]["method"] == "__dispose__"
    assert recorder.messages[dispose_at]["guid"] == page.guid

    context.emit("request", params)

    seen = ["%s sent after the __dispose__ of the page" % ((m.get("guid"), m.get("method")),)
            for m in recorder.messages[dispose_at + 1:]]
    seen.extend(wire_problems(recorder.messages))
    assert not seen, "an event naming %s of a disposed page: " % names + "; ".join(seen)


def test_an_event_that_names_live_objects_is_sent_as_it_is(wire):
    """The control: the same tree, a sibling page disposed before the send, and an event that names only live objects."""
    server, recorder = wire
    context = Holder(server, None, {})
    page = Holder(server, context, {})
    request = Leaf(server, page, {})
    other = Holder(server, context, {})
    other.dispose()
    params = {"request": request.channel, "page": page.channel}

    context.emit("request", params)

    sent = [m for m in recorder.messages if m.get("method") == "request"]
    assert len(sent) == 1, sent
    assert sent[0]["guid"] == context.guid
    assert sent[0]["params"] == params
    assert wire_problems(recorder.messages) == []
