"""Protocol objects: guids, parentage, `__create__`, and method routing.

This is the other half of `transport.py`. The transport moves messages; this
decides what answers them.

**THE MODEL, WHICH IS SMALLER THAN IT LOOKS.** The Playwright protocol is not
RPC on a flat namespace: every message names a `guid`, and that guid is an
OBJECT with a type, a parent and an initializer. The client mirrors that tree
locally - `Connection._objects` - and builds a `ChannelOwner` for each one the
moment it sees a `__create__`. So a server that answers correctly has to do
three things and only three:

1. Hand out guids and remember what each one is.
2. Announce every new object with `__create__` BEFORE anything names it,
   parented to an object the client already knows.
3. Route `{guid, method, params}` to the object that owns it.

⛔ **ORDER IS PART OF THE PROTOCOL, NOT AN OPTIMISATION.** `__create__` for a
child must reach the client before the reply that returns a channel to it, and
before any event fired on it. `Connection.dispatch` looks the guid up in a plain
dict and raises `Cannot find object` if it is not there yet - so an out-of-order
create is not a race that usually works, it is a hard failure. Everything that
creates an object therefore emits the create first and returns the channel
after, in that order, from the same thread.

⛔ **AND A CHANNEL IS `{"guid": ...}`, NOT THE OBJECT.** `_connection.py`
replaces guids with channels on the way in and channels with guids on the way
out. A server that returns a bare guid string where a channel is expected does
not fail at the seam: the client stores a string where a `ChannelOwner` should
be, and the failure surfaces later, in a property access far from the cause.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import itertools
import os
import threading
import time
from typing import Any, Callable, Dict, FrozenSet, List, Optional

from . import params as protocol_params
from . import client_order, perimeter, steps, variants
from ._reaped import after_the_reapers
from ._threads import AnswerPool, ThreadStarter
from .slow_mo_commands import SLOW_MO_COMMANDS
from .way_out import ANSWERING, ENDS, Answer, Lanes, WayOut, leave_the_place
# One class for a target that is gone, raised here for a disposed object and
# by the connection for a closed pipe. Defined there, the lower layer.
from invisible_core.juggler import waiting
from invisible_core.juggler.connection import ProtocolError, TargetClosedError  # noqa: F401 - re-exported on purpose




#: HOW MANY DISPATCHERS OF ONE BUCKET THE REGISTRY KEEPS, AS PLAYWRIGHT'S SERVER DOES
#: (1.62, `dispatchers/dispatcher.ts` `maxDispatchersForBucket`): a bucket is the object's
#: type - a Frame is 'MainFrame' or 'Frame' - and past its limit the oldest tenth of the
#: bucket is disposed with `__dispose__` {reason: "gc"}, which a client reads as "collected
#: to prevent unbounded heap growth". ONE VALUE PER TYPE, here, so it can be lowered in one
#: place; `INVPW_GC_LIMITS="Request=1000,Response=1000"` lowers some without editing code
#: ("default=N" changes the default).
#:
#: TWO DIFFERENCES FROM PLAYWRIGHT, and the only two. (1) Request, Response and Route are
#: 2000, not 10000: a context that lives through a hundred navigations of real pages
#: (~100 subresources each, ~200 objects per navigation) held 18,000 of them, and with real
#: headers that is 190 MB of process (measured on a real browser, 95 navigations, one
#: context, objects already light) against 70 MB with 2000. A client reads a request in the
#: callback of its event (the Go client keeps none beyond it) and 2000 is ten navigations.
#: (2) An object younger than GC_MIN_AGE_S is never collected, so what a client was just
#: handed is valid for the length of any callback however fast the bucket fills: Playwright
#: collects the oldest tenth whatever its age.
GC_LIMIT_DEFAULT = 10000
GC_LIMITS: Dict[str, int] = {"JSHandle": 100000, "ElementHandle": 100000,
                             "Request": 2000, "Response": 2000, "Route": 2000}
GC_MIN_AGE_S = 10.0

#: The methods a client sends with no reply (`send_no_reply`: the fork's `_pw/_impl` and the stock client send exactly these), the ones
#: a transport must apply, up to the return of their handler, before it starts the next message of the same connection (`transport.Turns`):
#: the client does not wait for them, so the next message follows at once and, on a pool of workers, could be applied first. The
#: `send` and `close` of `_json_pipe.py` are left out on purpose: they are the channel the driver's local process uses to talk to a
#: remote server, and this server never creates a `JsonPipe` object, so no client sends them here (a test reads the clients' code and
#: holds this set to what they send).
NO_REPLY_METHODS = frozenset({"updateSubscription", "__waitInfo__", "unregisterLocatorHandler",
                              "setTestIdAttributeName", "addStackToTracingNoReply"})

#: The answers to what the browser is holding (an intercepted request, an open dialog). The client's next messages start only once the handler
#: of one of these has returned on its worker (`transport.Turns`): see the principle of the order there.
ORDERED_METHODS = frozenset({"abort", "continue", "fulfill", "redirectNavigationRequest", "accept", "dismiss"})


def gc_limits_from_env(environ: Optional[Dict[str, str]] = None) -> Dict[str, int]:
    """`GC_LIMITS` with the default under "default", and what `INVPW_GC_LIMITS` overrides."""
    environ = os.environ if environ is None else environ
    limits = dict(GC_LIMITS)
    limits["default"] = GC_LIMIT_DEFAULT
    for item in (environ.get("INVPW_GC_LIMITS") or "").split(","):
        name, _, value = item.partition("=")
        try:
            limits[name.strip()] = max(1, int(value))
        except ValueError:
            continue
    return limits


class ProtocolException(Exception):
    """A failure the client should see as a protocol error, with its reason.

    ⛔ Prefer this over a bare `Exception` for anything the caller could have
    caused: the message travels all the way to the user, and "Element is not
    visible" is a different day than "TypeError".
    """


class ExpectNotMet(ProtocolException):
    """An `expect()` whose condition did not hold within its timeout.

    `details` travels as the reply's `errorDetails`, which is what the client
    reads (`_frame.py` `_expect`) to build its AssertionError: `received` is
    the last value seen, serialized, and `timedOut` says the wait ran out."""

    def __init__(self, message: str, details: Dict,
                 log: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.details = details
        #: The call's log, which the reply carries as `log` ([B341]).
        self.log = list(log or [])


class Deferred:
    """An answer that comes LATER: what a command returns when it can wait for something and must not hold the worker that took it.

    ⛔ THE TRANSPORT'S WORKERS ARE FEW (`InProcessTransport.WORKERS` is 4, the remote server's 8) and shared by every command of a
    client, and a command that waits may wait for ANOTHER command of the same client: a navigation of a page with a route waits for the
    `Route.continue` that answers the held request (issue #592). A command that waited on its worker left none for the command it was
    waiting for. So every command that is not on the short list of `Dispatcher.AT_ONCE` hands its work to a thread of the server's pool
    (`AnswerPool`: an idle thread, or one started by the server's one starter) and returns this object at once; the worker is free, and
    the transport posts the reply when the work ends, the way a worker posts it (`begin`). Nothing else changes: the object that answers
    is still the one the client addressed, and the reply is still the one with the client's id.

    The work runs in the context the call had (`contextvars`: the call's log, the remote server's client). It is counted by the server, and
    `Server.shutdown` waits for it (bounded) after the engine's connection is closed, so a session that ends leaves none behind."""

    def __init__(self, server: "Server", work: Callable[[], Any]) -> None:
        self._server = server
        self._work = work
        self._context = contextvars.copy_context()
        #: Set when the work has ended and its answer has been handed over (or when it could never begin).
        self.finished = threading.Event()
        #: Called once, when the work has ended.
        self.on_end: Optional[Callable[[], None]] = None
        #: The place of the reply in the order of the engine (`way_out.Answer`), for a call whose reply is the answer of a command.
        self._answer: Optional[Answer] = self._context.get(ANSWERING)

    def _say(self, done: Callable[[Any, Optional[BaseException]], None], result: Any, failure: Optional[BaseException]) -> None:
        """Hand `done` the end of the call, in the place of its answer."""
        if self._answer is None:
            done(result, failure)
        else:
            self._answer.say(functools.partial(done, result, failure))

    def _run(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        """Do the work on this thread and hand `done` its end."""
        try:
            try:
                result = self._context.run(self._work)
            except Exception as failure:  # noqa: BLE001 - the client is told, as for a command answered at once
                self._say(done, None, failure)
            else:
                self._say(done, result, None)
        finally:
            if self._answer is not None:
                self._answer.leave()        # a call that ended some other way holds nothing back
            self._server._deferred_ended(self)

    def begin(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        """Run the work on a thread of the server's pool and hand `done(result, failure)` its end. Called by the worker that took the
        command: it returns at once (the thread is only queued to the starter, or handed to an idle one)."""
        server = self._server

        def could_not_begin(why: str) -> None:
            try:
                self._say(done, None, ProtocolException("the answer could not be started: %s" % why))
            finally:
                server._deferred_ended(self)

        if not server._deferred_begun(self):
            self.finished.set()        # the session is ending: there is nobody to answer
            return
        if not server.answer_pool.submit(functools.partial(self._run, done), could_not_begin):
            could_not_begin("the session is ending")


class HeldForSlowMo(Deferred):
    """The reply of a command the protocol flags `slowMo`, held for the launch's `slow_mo` once the command has ended, on an error too,
    as Playwright's dispatcher holds it (`dispatcher.ts`, `_doSlowMo`).

    The command runs as it would without it; only its reply waits, on a thread of the server's pool, in a context of its own and after
    the command has given up its place in the order of the engine: no place of the way out is held across the wait, and no worker of a
    transport is."""

    def __init__(self, server: "Server", seconds: float, command: Any, failure: Optional[BaseException] = None) -> None:
        super().__init__(server, lambda: None)
        self._seconds = seconds
        self._command = command        # the `Deferred` of the command, or its result when it has ended
        self._failure = failure

    def begin(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        if isinstance(self._command, Deferred):
            self._command.on_end = self.on_end
            self._command.begin(functools.partial(self._hold, done))
            return
        if self.on_end is not None:
            self.on_end()
        self._hold(done, self._command, self._failure)

    def _hold(self, done: Callable[[Any, Optional[BaseException]], None], result: Any, failure: Optional[BaseException]) -> None:
        if self._server._is_shut_down:
            done(result, failure)      # the session is ending: nothing is left to slow down
            return

        def wait() -> Any:
            waiting.about_to_wait(False)
            time.sleep(self._seconds)
            if failure is not None:
                raise failure
            return result

        contextvars.Context().run(Deferred, self._server, wait).begin(done)


class SaidByTheWorker(Deferred):
    """An answer the worker that took the command already has, and hands over itself: a call answered at once whose reply is the answer of
    a command leaves in the place of that answer, as a reply worked out later does."""

    def begin(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        self._run(done)


class Stepped(Deferred):
    """A `Deferred` whose work is a chain of commands (`steps`), walked on the server's one line instead of a thread of its own, so the replies
    of such calls reach the client in the order the browser answered them (`steps.StepLine`). Everything else is the `Deferred`: it is counted by
    the server, the error is said as the client says it, and the reply waits for the events the page owes."""

    def __init__(self, server: "Server", obj: "Dispatcher", lane: Any, chain: Callable[[], Any]) -> None:
        # With no line to walk on, the same chain on a thread of the pool.
        super().__init__(server, lambda: server._after_the_events(obj, lambda: steps.run_blocking(chain()))())
        self._obj = obj
        self._lane = lane
        self._chain = chain

    def begin(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        server = self._server
        if not server._deferred_begun(self):
            self.finished.set()
            # The session is ending. A call of the line says so: one held behind a turn starts only when the line stops.
            done(None, _as_the_client_says_it(TargetClosedError("Target page, context or browser has been closed")))
            return

        def answer(value: Any, failure: Optional[BaseException]) -> None:
            try:
                done(value, failure)
            finally:
                server._deferred_ended(self)

        def finished(value: Any, failure: Optional[BaseException]) -> None:
            try:
                if failure is not None:
                    failure = _as_the_client_says_it(failure)
                # A reply that is queued holds no place: what it waits for is said by other threads.
                server.steps.say_in_order(getattr(self._lane, "page", self._lane), self._obj.events_owed(),
                                          lambda: self._say(answer, value, failure),
                                          on_queued=None if self._answer is None else self._answer.leave)
            except BaseException:
                # The line goes on without this call: the place of its answer goes with it.
                if self._answer is not None:
                    self._answer.leave()
                raise

        if not server.steps.run(self._lane, self._context, self._context.run(self._chain), finished):
            server._deferred_ended(self)
            super().begin(done)


class AnsweredByTheReader(Deferred):
    """A `Deferred` for one command already decided, whose reply is said by the thread that HEARS the engine answer it: the reader, in the
    order of the engine's messages. A thread of the pool that waited for that answer said the reply whenever it woke, so an event of the
    page, or the reply of a command the engine answered later, reached the client first (F427: the client raised the error of a route
    handler one call late).

    `write(on_done=...)` writes the command, with `on_done` in place before it leaves (`Connection.send_async`), so no answer is missed.
    Without `then` the answer is not read: the command is may-fail (the engine's error, a page gone, a closed pipe), and what follows is
    `obj.dispose()` and the reply. With `then(answer)` the answer IS read and the client is told what it raises, as `Connection.send`
    raises it (a dialog that could not be answered); what could not be written is told too.

    ⛔ THE READER NEVER WAITS. An answer that has an event of the page still owed (`obj.events_owed`), or that is a closed pipe (whose
    error waits for the browser's last lines), is read and said from a thread of the pool.

    `before` is what must pass before the command is written (the pause of a dialog): a thread of the pool runs it and then writes."""

    def __init__(self, server: "Server", obj: "Dispatcher", write: Callable[..., Any],
                 then: Optional[Callable[[Any], Any]] = None, before: Optional[Callable[[], None]] = None) -> None:
        super().__init__(server, obj.dispose)
        self._obj = obj
        self._write = write
        self._then = then
        self._before = before

    def begin(self, done: Callable[[Any, Optional[BaseException]], None]) -> None:
        server = self._server
        if not server._deferred_begun(self):
            self.finished.set()        # the session is ending: there is nobody to answer
            # Written all the same: the command releases what the engine holds.
            with contextlib.suppress(ProtocolError, TargetClosedError):
                self._context.run(self._write)
            return
        then = self._then
        over = functools.partial(_raise, TargetClosedError("Target page, context or browser has been closed"))

        def say(work: Callable[[], Any]) -> None:
            try:
                try:
                    result = work()
                except Exception as failure:  # noqa: BLE001 - the client is told, as for a command answered at once
                    done(None, _as_the_client_says_it(failure))
                else:
                    done(result, None)
            finally:
                server._deferred_ended(self)

        def heard(answer: Any = None) -> None:
            if then is None:
                say(self._work)
                return
            owed = self._obj.events_owed()
            if owed is None and not answer.closed():
                say(functools.partial(then, answer))
                return

            def read() -> Any:
                if owed is not None:
                    owed()
                return then(answer)

            def could_not_read(why: str) -> None:
                say(over)

            if not server.answer_pool.submit(functools.partial(say, read), could_not_read):
                say(over)

        def write() -> None:
            try:
                self._context.run(self._write, on_done=heard)
            except Exception as failure:  # noqa: BLE001 - the client is told
                if then is None and isinstance(failure, (ProtocolError, TargetClosedError)):
                    heard()            # may-fail: nothing was written, and nothing is held any more
                else:
                    say(functools.partial(_raise, failure))

        if self._before is None:
            write()
            return

        def paused() -> None:
            self._before()
            write()

        # ⛔ THE COMMAND ALWAYS GOES OUT (a dialog left open blocks the page's script for good): with no thread to pause on, at once.
        if not server.answer_pool.submit(paused, lambda why: write()):
            write()


class CallLog:
    """What one call did, line by line: the log Playwright's server keeps per
    call (its progress, `metadata.log`) and sends with a failure, where the
    client prints it under "Call log:" ([B341]). `title` is the one the
    client sent in the call's metadata, as Playwright's `renderTitleForCall`
    reads it, or the method's name."""

    def __init__(self, title: str) -> None:
        self.title = title
        self.lines: List[str] = []
        #: Whether this call has written a command to the engine (`PageDispatcher.may_send_now`).
        self.written = False
        #: Its place in the client's order, for a call that keeps it (`client_order.MEMBERS`).
        self.turn: Optional[client_order.Turn] = None

    def log(self, line: str) -> None:
        self.lines.append(line)


#: The call this thread is answering. Set by `Server.handle` around the
#: dispatch; each worker thread answers one call at a time.
_CURRENT_CALL: "contextvars.ContextVar[CallLog]" = contextvars.ContextVar("call")


#: Set by the transport's worker (and the served browser's) around `Server.handle`: this caller can take a `Deferred` and post its reply.
#: A caller that does not set it (a test, a tool) is answered with the result, as it always was.
_CAN_ANSWER_LATER: "contextvars.ContextVar[bool]" = contextvars.ContextVar("can_answer_later", default=False)


@contextlib.contextmanager
def may_answer_later():
    """Around a `Server.handle` whose caller posts the reply of a `Deferred` (see `_CAN_ANSWER_LATER`)."""
    token = _CAN_ANSWER_LATER.set(True)
    try:
        yield
    finally:
        _CAN_ANSWER_LATER.reset(token)


def _target_is_gone(error: BaseException) -> bool:
    """Whether a failed command failed because the target or its session no longer exists (the engine closed the tab under it).

    Not a context that a navigation destroyed or a frame that went away (`juggler/content/Runtime.js`: "Failed to find execution
    context", "Execution context was destroyed"): those keep their own error."""
    if isinstance(error, TargetClosedError):
        return True
    text = str(error).lower()
    return "cannot find session" in text or "target closed" in text or "session closed" in text


def _as_the_client_says_it(failure: BaseException) -> BaseException:
    """The error of a reply: a command whose target is gone answers Playwright's `TargetClosedError`, with its message. What the
    connection knows of why (exit code, last output of a browser that died) stays after it."""
    closed = "Target page, context or browser has been closed"
    if not _target_is_gone(failure) or str(failure).startswith(closed):
        return failure
    why = "\n" + str(failure) if isinstance(failure, TargetClosedError) else ""
    return TargetClosedError(closed + why)


def with_close_reason(failure: BaseException, about: Any) -> BaseException:
    """The error an error reply carries: a call ended by a `close(reason=...)` says that reason in place of the general text, as Playwright's
    server rewrites every closed-target error of what was closed with one. `about` is the object the call was made on."""
    reason = about.why_closed() if isinstance(about, Dispatcher) and _target_is_gone(failure) else None
    if not reason:
        return failure
    said = TargetClosedError(reason).with_traceback(failure.__traceback__)
    for kept in ("details", "log"):     # what `expect` and the call log hand the client stays
        if hasattr(failure, kept):
            setattr(said, kept, getattr(failure, kept))
    return said


#: A key of a message no client can write (it is not a string): what the server's own endpoint puts under it is a `prepare(message) -> message`
#: that can wait (a served browser measures the exit through the proxy before a page or a context). `Server.handle` runs it as part of the work
#: of the answer, so it is on the thread of a `Deferred` when there is one and never holds the worker.
PREPARE = object()


def _raise(failure: BaseException) -> None:
    raise failure


def _check_parameters(obj: "Dispatcher", method: Optional[str], params: Dict) -> None:
    """Refuse a parameter the served command does not serve (`params.py`). A method the object does not answer is left to
    `call`, which says so."""
    if method in obj.METHODS:
        protocol_params.check(obj.TYPE, method, params)


#: Where `Server.admit` leaves in a message the call it will be: its log, the page it is of (None for a call of no page), and the
#: object it is a call of.
ADMITTED = "__admitted__"


def note_written(command: str = "", params: Optional[Dict] = None) -> None:
    """The call being answered has written `command` to the engine."""
    call = _CURRENT_CALL.get(None)
    if call is not None:
        call.written = True
        if call.turn is not None:
            call.turn.written(command, params)


def current_call() -> CallLog:
    """The log of the call being answered, or a fresh one outside a call."""
    return _CURRENT_CALL.get(None) or CallLog("")


class Announcements:
    """The events of a page that a thread of their own says, and not the engine's reader (`fileChooser`).

    The engine writes what a command caused BEFORE the reply of that command, and a client of Playwright's server receives it in that
    order. An event the reader says keeps the order by itself; one that waits for the engine before it can be said is left behind by the
    reply. So each one takes a number when the reader hears it, and the reply of a command of the page waits until every number taken
    by then has been said (`Server.handle`). Saying an event never waits for the client, so this wait cannot hold what it waits for."""

    def __init__(self) -> None:
        self._arrived = 0
        self._pending: set = set()
        self._said = threading.Condition()

    def arrived(self) -> int:
        with self._said:
            self._arrived += 1
            self._pending.add(self._arrived)
            return self._arrived

    def said(self, number: int) -> None:
        """The event has been said, or will never be."""
        with self._said:
            self._pending.discard(number)
            self._said.notify_all()

    def owed(self) -> Optional[int]:
        """The last number taken, when some event up to it is still to be said; else None."""
        with self._said:
            return self._arrived if self._pending else None

    def wait_for(self, last: int, over: Callable[[], bool]) -> None:
        """Until every event up to `last` is said, or `over()`: nothing more will be said."""
        sleeping = waiting.Sleeps(self._said)
        with self._said:
            while any(number <= last for number in self._pending) and not over():
                sleeping.sleep(0.05)


class Dispatcher:
    """One protocol object.

    A subclass declares its type and the methods it answers. Methods are looked
    up by name in `METHODS`, which is explicit on purpose: routing by
    `getattr(self, method)` would expose every attribute of the object to
    anything that can put a string in a message.
    """

    #: The protocol type name, e.g. "Page". Must match what `_connection.py`'s
    #: object factory knows, or the client raises on `__create__`.
    TYPE = "Unknown"

    #: name -> bound-method-name. ⛔ EXPLICIT. See the class docstring.
    METHODS: Dict[str, str] = {}

    #: None until `__init__` gives it: what is said of an object still being built (`Server._merge`) reads it.
    guid: Optional[str] = None

    def __init__(self, server: "Server", parent: Optional["Dispatcher"],
                 initializer: Optional[Dict] = None,
                 guid: Optional[str] = None) -> None:
        self.server = server
        self.parent = parent
        self.initializer = initializer or {}
        self.guid = guid or server.new_guid(self.TYPE)
        self.disposed = False
        # ⛔ Registered and announced BEFORE anyone can name it, in ONE step of the server
        # (see the module docstring), which refuses an object whose parent is gone: then
        # the constructor raises and nothing of the object is registered.
        server.announce(self)
        self.announced()
        # And only then, as Playwright does: past the limit of its bucket the oldest are let go.
        server.collect_stale(self._gc_bucket)

    def announced(self) -> None:
        """The `__create__` has gone: where an object lets go of what only the
        announcement needed (a leaf's headers, a POST body). Runs once, from
        the constructor."""

    def initializer_at_create(self) -> Dict:
        """The initializer to send. Called by `Server.announce` under the tree lock right before the `__create__`: a subclass whose
        initializer names another object decides there whether that object can still be named, and sets `self.initializer` to what
        it returns, so the object keeps the initializer it sent."""
        return self.initializer

    def gc_bucket(self) -> str:
        """The bucket this object is counted in (`GC_LIMITS`): its type."""
        return self.TYPE

    # ── what the protocol needs ─────────────────────────────────────────────
    @property
    def channel(self) -> Dict[str, str]:
        """How this object is referred to inside a result or an initializer."""
        return {"guid": self.guid}

    def emit(self, method: str, params: Optional[Dict] = None) -> None:
        """Fire a protocol event on this object. One that is already disposed says
        nothing: the client has dropped the guid, and naming it is an error there
        (Playwright's server ignores it too, outside its own tests).

        The check and the send are one step under the tree lock, the lock `dispose` holds for its flag and its `__dispose__`, so an
        event is sent before the `__dispose__` of its object or of an ancestor, or not at all.

        An event whose params name an object that is gone is not sent either: the `request` of a context that names a page closed
        between the decision and the send. The client dropped that guid and throws on an event that names it. It is the check of
        `Server.answer`, in the same step under the tree lock: one place for every event."""
        server = self.server
        with server._tree_lock:
            if self.disposed or server._names_a_gone_object(params):
                return
            server.send_up({"guid": self.guid, "method": method,
                            "params": params or {}})

    def dispose(self, reason: Optional[str] = None) -> None:
        """Tell the client this object is gone, and forget its whole subtree.

        ⛔ ONE MESSAGE, MANY OBJECTS, AND THAT ASYMMETRY IS THE PROTOCOL. The
        client drops the children of a disposed object by itself - a
        `__dispose__` per child would be traffic saying what the guid tree
        already says, and the driver does not send it either: measured
        2026-08-28, it disposes Page, BrowserContext, Browser, ElementHandle
        and APIRequestContext, and never a Frame. So the children are dropped
        HERE, silently, and the wire stays identical.

        ⛔ FORGETTING THEM IS NOT OPTIONAL. Without the cascade this server's
        guid registry kept every frame of every closed page: measured at one
        `FrameDispatcher` per page, for the life of the browser. Nothing
        crashed, which is why it outlived the subscriber leak it was found
        beside - and why `test_a_long_session_does_not_accumulate_subscribers`
        now asserts on both registries rather than the noisy one.

        ⛔ THE FLAG, THE MESSAGE AND THE MARKING OF THE SUBTREE HAPPEN UNDER THE
        SERVER'S TREE LOCK, so a `__create__` under this object or under any
        descendant is either sent before the `__dispose__` or refused. `released()`
        runs after the lock, the parent's first while its descendants are still
        registered, as before - `BrowserContextDispatcher._remove_upload_folders`
        finds its streams through `descendants_of`.
        """
        server = self.server
        with server._tree_lock:
            if self.disposed:
                return
            self.disposed = True
            params = {"reason": reason} if reason else {}
            server.send_up({"guid": self.guid, "method": "__dispose__",
                            "params": params})
            server.unregister(self)
            descendants = server.descendants_of(self)
            for child in descendants:
                child.disposed = True
        self.released()
        for child in descendants:
            server.unregister(child)
            child.released()

    def released(self) -> None:
        """The object has left the registry, by its own `dispose` or by an
        ancestor's cascade (which does not call `dispose` on a descendant):
        where it lets go of what OTHER objects hold of it - an index, a list,
        a file. Runs once."""

    def events_owed(self) -> Optional[Callable[[], None]]:
        """The wait the reply of a command on this object owes to the events of its page, or None when there is nothing to wait for
        (`Announcements`). A page overrides it; a frame, an element, a route or a dialog asks its page."""
        page = getattr(self, "page", None)
        return page.events_owed() if isinstance(page, Dispatcher) and page is not self else None

    # ── routing ─────────────────────────────────────────────────────────────
    def call(self, method: str, params: Dict) -> Any:
        name = self.METHODS.get(method)
        if name is None:
            # ⛔ NAME THE FEATURE, not just the missing method. "Page has no
            # method X" reads like a bug in this package; "X is part of HAR,
            # which is outside the perimeter by decision" is something the
            # caller can act on. The two cases are genuinely different and the
            # message has to say which one this is.
            outside = perimeter.refusal(method)
            raise ProtocolException(
                outside or
                ("%s has no method %r, and %r is INSIDE the perimeter this "
                 "package covers - so this is a gap, not a decision."
                 % (self.TYPE, method, method)))
        return getattr(self, name)(params)

    #: The protocol methods of this type that answer on the worker that took them, each with why (a dict, method -> reason): the whole of
    #: such a method is ONE immediate reply of the engine or bookkeeping, and nothing in it waits for a thing a later command of the client
    #: brings. Everything else in `METHODS` answers LATER (`answers_later`, `Deferred`). The short list is this one and the default is the
    #: other way round on purpose: a method that can wait and is not named holds a worker, which is a deadlock at as many pages as the
    #: transport has workers (issue #592). tests/test_no_command_that_waits_holds_a_worker.py walks the closure of every entry and fails at a wait.
    AT_ONCE: Dict[str, str] = {}

    #: The methods of `METHODS` whose command the worker that takes them WRITES itself, the answer being given later, each with why
    #: (method -> reason). Such a method is not in `AT_ONCE`: `send_now` writes without waiting and the wait is what it hands back. For a
    #: command that must leave on the worker that takes it, without waiting for a thread of the pool, which may get the processor late.
    SENT_AT_ONCE: Dict[str, str] = {}

    #: The methods of `METHODS` whose reply the engine decides, and what the engine said, each with its place: the reply reaches the client
    #: there, before what the engine said after it (`way_out.Answer`). Either the answer of the last command they write decides it, or the
    #: message that ends what they wait for (a load, a page that closed, a request's end), which whoever waits tells the answer
    #: (`way_out.keeping_the_place`). Named one by one: a method that waits for something no message of the engine decides (a time, a
    #: file, another call of the client) is not one of them.
    IN_ENGINE_ORDER: FrozenSet[str] = frozenset()

    def send_now(self, method: str, params: Dict) -> Callable[[], Any]:
        """Run by the worker that took a `SENT_AT_ONCE` call. It waits for nothing and returns the rest of the call: a function for a thread
        of the pool, with the command written, or a `Deferred` of its own that writes it as it begins, still on the worker
        (`AnsweredByTheReader`)."""
        raise NotImplementedError("%s names %r in SENT_AT_ONCE and does not send it" % (self.TYPE, method))

    #: The `reason` of the `close` that closed this object, when one was given (`why_closed`).
    close_reason: Optional[str] = None

    def of_page(self) -> "Optional[Dispatcher]":
        """The page this object's calls are calls of (the page, its frames, its elements), or None."""
        return None

    def ending_page(self) -> "Optional[Dispatcher]":
        """The page whose end is this object's end (its own page, a request of it, a dialog of it), or None."""
        return self.of_page()

    def why_closed(self) -> Optional[str]:
        """The `reason` a `close` gave for the end of this object: that of its page, else of what holds it (its context, then its browser), the
        order of Playwright's `SdkObject.closeReason`."""
        walker = self.ending_page() or self
        while walker is not None:
            if walker.close_reason:
                return walker.close_reason
            walker = walker.parent
        return None

    def gone_error(self) -> Exception:
        """What a call says that was asked of this object while it was there and finds it gone: the crash of its page, which is told
        before the page goes (`Page.crashed`), else the closed target."""
        page = self.ending_page()
        if page is not None and page.crashed:
            return ProtocolException("Page crashed")
        return TargetClosedError("Target page, context or browser has been closed")

    def may_send_now(self, method: str) -> bool:
        """Whether a `SENT_AT_ONCE` call may be written by the worker that takes it, asked when it takes it."""
        return True

    def take_place(self, method: str) -> None:
        """Run by the worker that took a call answered later, before the next message of the client may start (`ORDERED_METHODS`):
        where an object notes what it has been told and has not written yet."""

    def chain_for(self, method: str, params: Dict) -> Optional[tuple]:
        """`(lane, chain)` for a call whose work is a chain of commands (`steps.STEPPED_METHODS`): `lane` is the frame it runs in, `chain` makes
        the generator. None for every other call."""
        return None

    def answers_later(self, method: str, params: Dict) -> bool:
        """Whether this call is answered from a thread of the server's pool (`Deferred`), not by the worker that took it: every method
        of `METHODS` that is not in `AT_ONCE`. A method the type does not have is refused at once, by the call itself.

        ⛔ A MESSAGE SENT WITH NO REPLY (`NO_REPLY_METHODS`) IS NEVER ANSWERED LATER, named in `AT_ONCE` or not. The next message of the
        connection may start when the worker is done with this one (`transport.Turns.done`): a handler run on another thread would return
        after that, and the next message could enter its handler first. A type of the package still names it in `AT_ONCE`, where the audit
        reads its handler for a wait (tests/test_no_command_that_waits_holds_a_worker.py)."""
        return method in self.METHODS and method not in self.AT_ONCE and method not in NO_REPLY_METHODS


#: Guids that stand above every lane of the way out: the Root, which the client makes on its own side, and the Playwright object each client
#: of a served browser is told of on its own and this server never registers (`remote.RemoteEndpoint._initialize`).
ABOVE_EVERY_LANE = ("", "Playwright")
#: A call or a message that names a guid this server never registered (`Server.callee`).
STRANGER = object()


class Server:
    """The guid registry, and the entry point the transport calls."""

    def __init__(self) -> None:
        self._objects: Dict[str, Dispatcher] = {}
        #: The guids this server has disposed, newest last.
        #:
        #: ⛔ REMEMBERED, BECAUSE FORGETTING THEM LOSES THE DIFFERENCE BETWEEN
        #: TWO ERRORS THAT ARE NOT THE SAME. A call naming a guid that was
        #: disposed is a race the client is built to swallow; a call naming a
        #: guid that never existed is a defect here, and answering both with
        #: the same message either hides the second or breaks the first.
        #:
        #: Bounded: past the cap the oldest are dropped and a very old guid
        #: reads as "never created" again. That is the right way round - the
        #: window that matters is the one between a dispose and the calls
        #: already in flight behind it.
        self._disposed: Dict[str, None] = {}
        self._counters: Dict[str, itertools.count] = {}
        #: bucket -> the guids of its live objects, oldest first (a dict keeps the order).
        self._buckets: Dict[str, Dict[str, None]] = {}
        #: What is registered under each object: the guid of a parent -> its registered children by guid, oldest first. A row is here while
        #: it holds a child. Written with the registry, under its lock.
        self._below: Dict[str, Dict[str, Dispatcher]] = {}
        self.gc_limits = gc_limits_from_env()
        self.gc_min_age = GC_MIN_AGE_S
        self._lock = threading.Lock()
        #: The one condition of the artifacts (downloads) of this server: what each keeps is a flag and a count of its readers, so a download costs no
        #: lock of the operating system of its own. Held for that bookkeeping only, never while a file is copied or opened.
        self.artifacts_changed = threading.Condition()
        #: ⛔ THE LOCK OF THE GUID TREE. `announce` (the check of the parent, the registration, the `__create__`), `emit` (the check of the
        #: object and of every channel of its params, and the event), `answer` (the check and the reply) and `dispose` / `dispose_many`
        #: (the flag, the `__dispose__`, the marking of the subtree) hold it. Under it only leaf locks are taken (`self._lock`; a
        #: served browser's `RemoteEndpoint._lock` inside `send_up`), and the transport's `emit_message` and a served client's
        #: `post_message` only queue; nothing under it waits for another thread; `released()` runs after it.
        self._tree_lock = threading.RLock()
        self._transport: Any = None
        #: Every message to the client leaves here: events (`send_up`) and replies (the transports). Taken under the tree lock or
        #: without it, and nothing under it takes another lock of the server than a transport's or a served client's own.
        self.way_out = WayOut(self._lanes_of)
        #: How many messages named a guid this server never registered and so held back every lane (`_lanes_of`). None is expected.
        self.strangers = 0
        #: Guid "" is the Root the client creates on its own side. Nothing is
        #: registered for it here: it is only ever a PARENT.
        self.root_guid = ""
        self._on_shutdown: list = []
        #: What `shutdown` runs after every hook. See `after_shutdown`.
        self._after_shutdown: list = []
        #: Guards the two lists and the marks saying `shutdown` has taken each: a step registered after that is run at once by whoever
        #: registers it, so there is no moment where it is neither in the list `shutdown` runs nor run.
        self._steps_lock = threading.Lock()
        self._hooks_taken = False
        self._steps_taken = False
        #: The session tokens of the launches this server made, in order: what `after_reapers` waits for.
        self._session_tokens: list = []
        self._starter: Optional[ThreadStarter] = None
        self._starter_lock = threading.Lock()
        self._is_shut_down = False
        #: The answers that are being worked out on a thread of their own (`later`), until each ends.
        self._deferred: set = set()
        #: The turns of the calls that reach the engine in the client's order (`admit`).
        self.client_order = client_order.Order()
        #: Why a thread the starter was handed could not be started (the last few).
        self.start_errors: list = []
        #: The threads that work out the answers that come later (`later`).
        self.answer_pool = AnswerPool(lambda: self.thread_starter)
        #: The one thread that walks the chains of commands (`Stepped`), started at the first of them.
        self.steps = steps.StepLine(lambda: self.thread_starter, self.answer_pool)

    # ── plumbing ────────────────────────────────────────────────────────────
    @property
    def thread_starter(self) -> ThreadStarter:
        """The ONE thread that starts threads for this connection: the transport's workers and every browser's reader hand theirs to it.

        Built on first use, ended by `shutdown`. Served by several clients (`remote._SharedServer`) it is the same one: the server
        is the connection's owner there too, and its browser's contexts come and go under it."""
        with self._starter_lock:
            if self._starter is None:
                self._starter = ThreadStarter(self._start_failed)
                if self._is_shut_down:
                    self._starter.stop()
            return self._starter

    def _start_failed(self, why: str) -> None:
        if len(self.start_errors) < 32:
            self.start_errors.append(why)

    #: How long `shutdown` waits for the answers still being worked out (`later`) once the engine's connection is closed: the longest wait of
    #: a command (a proxy's UDP verdict ends at nICEr's schedule, ~11 s after the TCP exit is known) with a margin. Their threads are daemons:
    #: past this the process is not held.
    DEFERRED_WAIT_S = 15.0

    def later(self, work: Callable[[], Any]) -> Deferred:
        """The answer of a command that can wait: `handle` returns this instead of the result and the transport posts the reply when
        `work` ends (see `Deferred`). Called from the worker that took the command."""
        return Deferred(self, work)

    def _deferred_begun(self, deferred: Deferred) -> bool:
        with self._starter_lock:
            if self._is_shut_down:
                return False
            # The starter exists from here: one first asked for after `shutdown` has marked the server would be born stopped, and the
            # work just taken would never begin.
            if self._starter is None:
                self._starter = ThreadStarter(self._start_failed)
            self._deferred.add(deferred)
            return True

    def _deferred_ended(self, deferred: Deferred) -> None:
        with self._starter_lock:
            self._deferred.discard(deferred)
        if deferred.on_end is not None:
            deferred.on_end()
        deferred.finished.set()

    def _wait_for_deferred(self) -> None:
        deadline = time.monotonic() + self.DEFERRED_WAIT_S
        # Marked and read in one step: a command that begins after this is refused, so the list read here is the last.
        with self._starter_lock:
            self._is_shut_down = True
            pending = list(self._deferred)
        waiting.about_to_wait(False)
        for deferred in pending:
            deferred.finished.wait(max(0.0, deadline - time.monotonic()))

    def attach(self, transport: Any) -> None:
        self._transport = transport

    def send_up(self, message: Dict) -> None:
        self.way_out.send(self._deliver, message)

    def _deliver(self, message: Dict) -> None:
        if self._transport is not None:
            self._transport.emit_message(message)

    def callee(self, guid: Optional[str]) -> Any:
        """The object a call is made on, read when the call arrives: a call can end its own object (a route continued, a dialog accepted,
        a handle disposed) before its reply is sent. None for one that stands above every lane or is gone, `STRANGER` for a guid this
        server never registered."""
        if guid is None or guid in ABOVE_EVERY_LANE:
            return None
        obj = self._objects.get(guid)
        if obj is not None:
            return obj
        return None if guid in self._disposed else STRANGER

    def lanes_of(self, obj: Dispatcher) -> Lanes:
        """The lanes of what `obj` says, for a place of `way_out`."""
        return self._merge([obj])

    def _lanes_of(self, message: Dict, about: Any) -> Optional[Lanes]:
        """The lanes `message` speaks of, for `way_out`: those of the object of the call it answers (`about`), of the object that says it, and
        of every object named at the top of what it carries (its `params` or its `result`): the one it creates or adopts (`guid`), a
        channel, a list of channels. Nothing deeper is read, so the cost does not grow with the value a call returns. A `close` and a
        `__dispose__` are also about the very object they end, so they wait for all that lies within it: a browser is said to be closed
        after its pages. None, and then it waits for every place, only when it names a guid this server never registered: it is counted
        (`strangers`)."""
        guids = [message.get("guid")]
        body = message.get("params") if "method" in message else message.get("result")
        if isinstance(body, dict):
            guids.append(body.get("guid"))
            for value in body.values():
                for item in value if isinstance(value, (list, tuple)) else (value,):
                    if isinstance(item, dict) and len(item) == 1:
                        guids.append(item.get("guid"))
        named = [about] if about is not None else []
        for guid in guids:
            if not isinstance(guid, str) or guid in ABOVE_EVERY_LANE:
                continue
            obj = self._objects.get(guid)
            if obj is not None:
                named.append(obj)
            elif guid not in self._disposed:
                named.append(STRANGER)
        if STRANGER in named:
            self.strangers += 1
            return None
        return self._merge(named, message["guid"] if message.get("method") in ENDS else None)

    @staticmethod
    def _merge(named: list, ended: Optional[str] = None) -> Lanes:
        """The lanes of the objects `named`: the pages they are of, or when none is of a page the contexts they lie within, and above each
        everything it lies within. A page's lanes win over a context's: what a context says of one of its pages is that page's."""
        pages, contexts, within = set(), set(), set()
        for obj in named:
            page = obj.ending_page()
            # A page still being built has no guid, and so no lane of its own: what is said before it is registered (the `__create__`
            # of its main frame, announced first) is its context's.
            if page is not None and page.guid is None:
                page = None
            if page is not None:
                pages.add(page.guid)
            node = page.parent if page is not None else obj
            while node is not None:
                if page is None and node.TYPE == "BrowserContext":
                    contexts.add(node.guid)
                within.add(node.guid)
                node = node.parent
        own = pages or contexts
        if ended is not None:
            own.add(ended)
        return Lanes(frozenset(own), frozenset(within))

    def new_guid(self, type_name: str) -> str:
        with self._lock:
            counter = self._counters.setdefault(type_name, itertools.count(1))
            return "%s@%d" % (type_name.lower(), next(counter))

    def register(self, obj: Dispatcher) -> None:
        obj._born = time.monotonic()
        bucket = obj._gc_bucket = getattr(obj, "TYPE", "Unknown")
        if hasattr(obj, "gc_bucket"):
            bucket = obj._gc_bucket = obj.gc_bucket()
        with self._lock:
            self._objects[obj.guid] = obj
            self._buckets.setdefault(bucket, {})[obj.guid] = None
            self._put_below(obj)

    #: How many disposed guids are remembered. Large enough for any burst of
    #: in-flight calls, small enough to be free.
    DISPOSED_MEMORY = 4096

    def unregister(self, obj: Dispatcher) -> None:
        with self._lock:
            self._objects.pop(obj.guid, None)
            self._take_from_below(obj)
            members = self._buckets.get(getattr(obj, "_gc_bucket", None))
            if members is not None:
                members.pop(obj.guid, None)
            self._disposed[obj.guid] = None
            while len(self._disposed) > self.DISPOSED_MEMORY:
                self._disposed.pop(next(iter(self._disposed)))

    def _put_below(self, obj: Dispatcher) -> None:
        """Under `_lock`: `obj` is under its parent."""
        if obj.parent is not None:
            self._below.setdefault(obj.parent.guid, {})[obj.guid] = obj

    def _take_from_below(self, obj: Dispatcher) -> None:
        """Under `_lock`: `obj` is no longer under its parent."""
        if obj.parent is None:
            return
        below = self._below.get(obj.parent.guid)
        if below is not None and below.pop(obj.guid, None) is not None and not below:
            del self._below[obj.parent.guid]

    def adopt(self, child: Dispatcher, parent: Dispatcher) -> None:
        """`child`, announced under another object, lies within `parent` from now on, as the client is told with `__adopt__`. ⛔ The one
        place that changes the parent of a registered object: what is under each object is written when its `parent` is."""
        with self._lock:
            self._take_from_below(child)
            child.parent = parent
            if child.guid in self._objects:
                self._put_below(child)

    def descendants_of(self, obj: Dispatcher) -> list:
        """Everything registered whose parent chain reaches `obj`: an object, then what is under it, then the next one, the order in which
        Playwright's server lets them go.

        ⛔ READ FROM WHAT IS UNDER EACH OBJECT, never by walking the registry: a page whose frames change asks this once a frame, every handle
        let go and every route answered once more, and the registry of a long session holds thousands of requests and frames. Walked, twenty
        frames cost 52 ms of this process at the fortieth navigation of one tab, and 11 at the first (F589)."""
        out: list = []
        with self._lock:
            still = [obj]
            while still:
                one = still.pop()
                if one is not obj:
                    out.append(one)
                still.extend(reversed(list(self._below.get(one.guid, {}).values())))
        return out

    def gc_limit(self, bucket: str) -> int:
        return self.gc_limits.get(bucket, self.gc_limits["default"])

    def collect_stale(self, bucket: str) -> None:
        """Playwright's `maybeDisposeStaleDispatchers`: a bucket past its limit loses its
        oldest tenth, each with `__dispose__` {reason: "gc"} and the whole subtree silently
        (a client drops the children of a disposed object by itself)."""
        limit = self.gc_limit(bucket)
        with self._lock:
            members = self._buckets.get(bucket)
            if not members or len(members) <= limit:
                return
            oldest = list(itertools.islice(members, max(1, limit // 10)))
            young = time.monotonic() - self.gc_min_age
            victims = []
            for guid in oldest:
                obj = self._objects.get(guid)
                if obj is None:
                    continue
                if obj._born > young:
                    break  # the bucket is in birth order: the rest are younger
                victims.append(obj)
        self.dispose_many(victims, "gc")

    def dispose_many(self, victims: list, reason: Optional[str]) -> None:
        """Dispose objects and their subtrees. A victim under another victim
        is dropped by the cascade and says nothing of its own: the client would have no
        guid for it. The flags and the messages are under the tree lock (see `dispose`); `released()` runs after it."""
        ids = {id(v) for v in victims}
        params = {"reason": reason} if reason else {}
        told = []
        cascade = []
        with self._tree_lock:
            for victim in victims:
                walker, covered = victim.parent, False
                while walker is not None:
                    if id(walker) in ids:
                        covered = True
                        break
                    walker = walker.parent
                if covered or victim.disposed:
                    continue
                victim.disposed = True
                self.send_up({"guid": victim.guid, "method": "__dispose__", "params": params})
                self.unregister(victim)
                told.append(victim)
                cascade.extend(self.descendants_of(victim))
            for candidate in cascade:
                candidate.disposed = True
        for victim in told:
            victim.released()
        for candidate in cascade:
            self.unregister(candidate)
            candidate.released()

    def announce(self, obj: Dispatcher) -> None:
        """Register a new object and emit its `__create__`, parented where the client can already find it.

        ⛔ THE CHECK OF THE PARENT, THE REGISTRATION AND THE `__create__` ARE ONE STEP under the tree lock, the same lock `dispose`
        holds for its `__dispose__`, so the client never receives a create under a parent it was told is gone (playwright-go and the
        Python client fail on it). The registration still precedes the message: a client may call the object as soon as it hears of
        it. Playwright's server does the same by construction: a disposed dispatcher no longer listens for the events that create
        children.

        A parent, or an ancestor, that is disposed refuses the object with `TargetClosedError`: nothing is registered and nothing is
        sent."""
        with self._tree_lock:
            walker, seen = obj.parent, set()
            while walker is not None and id(walker) not in seen:
                if walker.disposed:
                    raise TargetClosedError("Target page, context or browser has been closed")
                seen.add(id(walker))
                walker = walker.parent
            self.register(obj)
            initializer = obj.initializer_at_create()
            parent_guid = obj.parent.guid if obj.parent is not None else self.root_guid
            self.send_up({
                "guid": parent_guid,
                "method": "__create__",
                "params": {"type": obj.TYPE, "guid": obj.guid,
                           "initializer": initializer},
            })

    def answer(self, result: Any, post: Callable[[], None], refuse: Callable[[BaseException], None]) -> None:
        """Send the reply that carries `result` (`post`), or an error reply instead (`refuse`) when `result` names an object that is gone.

        A call that waited (newPage waits for its page's Page.ready) can return the channel of an object that was disposed
        meanwhile; the client dropped that guid and throws on a reply that names it. Playwright fails such a call as a closed target.

        ⛔ THE CHECK AND THE SEND ARE ONE STEP under the tree lock, so a reply that names an object is sent before that object's
        `__dispose__` or refused.

        ⛔ ONE PLACE FOR EVERY TRANSPORT: `InProcessTransport.reply` (the JSON wire inherits it) and `RemoteEndpoint._reply` call it.

        A guid this server never registered is not gone: the served `initialize` reply names "Playwright", which only the client
        holds."""
        with self._tree_lock:
            if not self._names_a_gone_object(result):
                post()
                return
        refuse(TargetClosedError("Target page, context or browser has been closed"))

    def _names_a_gone_object(self, result: Any) -> bool:
        """Whether a channel (a dict whose only key is "guid", a str) anywhere inside `result` names an object that is gone. Walks with
        a stack of its own: a result can be deep. It serves the result of a reply and the params of an event."""
        stack = [result]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                guid = node.get("guid")
                if len(node) == 1 and isinstance(guid, str):
                    with self._lock:
                        obj = self._objects.get(guid)
                        if obj is not None:
                            gone = obj.disposed
                        else:
                            gone = guid in self._disposed
                    if gone:
                        return True
                    continue
                stack.extend(node.values())
            elif isinstance(node, (list, tuple)):
                stack.extend(node)
        return False

    def on_shutdown(self, hook: Callable[[], None]) -> None:
        """Run ``hook`` when the session ends, the last registered first.

        ⛔ A LAUNCH CAN OUTLIVE THE SHUTDOWN: its caller was cancelled, and what it starts is registered after the hooks have run. It is
        run then and there, or nothing ever stops it (a persona watcher thread stayed for the life of the process)."""
        with self._steps_lock:
            if not self._hooks_taken:
                self._on_shutdown.append(hook)
                return
        self._run_step(hook)

    @property
    def ending(self) -> bool:
        """Whether `shutdown` has begun: a launch that finds it so starts nothing."""
        return self._hooks_taken

    @staticmethod
    def _run_step(step: Callable[[], None]) -> None:
        try:
            step()
        except Exception:
            # ⛔ One failing step must not stop the others: this runs while
            # the session is already going away, and a browser left alive
            # here is a process nobody will ever kill.
            pass

    def after_shutdown(self, step: Callable[[], None]) -> None:
        """Run ``step`` when the session ends, after every hook, in the order
        registered.

        ⛔ FOR WHAT THE BROWSER READS, and that is why it is not a hook: the
        hooks run in reverse, and the browser is the reader of the session's
        files. The profile is made BEFORE the browser starts and the upload
        directory after it, so as hooks the profile went while the browser
        still ran - and the comment beside it said the opposite (B223,
        measured on Windows: 6,091 profiles left in one %TEMP%). A step here
        runs once nothing registered as a hook is running any more, whenever
        it was registered.
        """
        with self._steps_lock:
            if not self._steps_taken:
                self._after_shutdown.append(step)
                return
        self._run_step(step)

    def note_session_token(self, token: Any) -> None:
        """A launch was made under ``token`` (a `SessionToken` or its value): its reaper is one of those `after_reapers` waits for."""
        value = getattr(token, "value", token)
        if value and value not in self._session_tokens:
            self._session_tokens.append(value)

    def after_reapers(self, step: Callable[[], None]) -> None:
        """Like `after_shutdown`, for a step that is slow or waits for something (a folder's removal): it is run once the
        session's reapers are done with the launches (`_reaped.after_the_reapers`), never on the shutdown thread that the user's
        stop waits for. With no reaper it runs there, as `after_shutdown` runs it.

        ⛔ THE TOKENS ARE READ WHEN THE SHUTDOWN RUNS THE STEP, not now: the folders are made by a context, after the launch
        that gives the reaper its token, and the reaper itself exists only once the hooks have closed the connection."""
        self.after_shutdown(lambda: after_the_reapers(step, *self._session_tokens))

    def shutdown(self) -> None:
        with self._steps_lock:
            hooks, self._on_shutdown = self._on_shutdown, []
            self._hooks_taken = True
        for hook in reversed(hooks):
            self._run_step(hook)
        with self._steps_lock:
            steps, self._after_shutdown = self._after_shutdown, []
            self._steps_taken = True
        for step in steps:
            self._run_step(step)
        # The engine's connection is closed (the hooks above): an answer still being worked out fails at its next command, and the wait
        # of its own (a measurement) is the only thing left to wait for. A call whose turn has not come waits no more.
        self.client_order.close()
        self._wait_for_deferred()
        # Stopped only now: the work taken before the mark has been waited for, so its threads have been started.
        with self._starter_lock:
            starter = self._starter
        self.steps.stop()
        self.answer_pool.stop()
        if starter is not None:
            starter.stop()

    # ── the entry point ─────────────────────────────────────────────────────
    def admit(self, message: Dict) -> None:
        """Called by the thread that reads a connection's messages, IN THE CLIENT'S ORDER, before any worker takes `message`: a call of a
        page is among that page's `unwritten` ones from here to its end, so a later `Page.close` sees it whichever worker is first, and a
        call that reaches the engine in the client's order is given its turn (`client_order`).

        The object a call is of is noted here too: a call that arrived while its object was there and was taken after it had gone is
        refused by that object (`gone_error`), as Playwright's server ends the operations in progress on a page that crashes."""
        with self._lock:
            obj = self._objects.get(message.get("guid"))
        if obj is None:
            return
        method = message.get("method")
        log = CallLog((message.get("metadata") or {}).get("title") or method or "")
        page = obj.of_page()
        if page is not None and not (obj is page and method == "close"):
            page.unwritten.add(log)
        log.turn = self.client_order.take(obj, method, page)
        message[ADMITTED] = (log, page, obj)

    def handle(self, message: Dict) -> Any:
        if ADMITTED not in message:
            self.admit(message)        # a caller with no queue of its own
        log, page, admitted = message.pop(ADMITTED, None) or (None, None, None)
        seconds = self._slow_mo(admitted, message.get("method"))
        answer = None
        try:
            if seconds:
                answer = self._handle_slowed(message, log, admitted, seconds)
            else:
                answer = self._handle(message, log, admitted)
            return answer
        finally:
            if log is not None:
                if isinstance(answer, Deferred):
                    answer.on_end = functools.partial(self._call_ended, log, page)
                else:
                    self._call_ended(log, page)

    def dismiss(self, message: Dict) -> None:
        """For a message no `handle` will take: the call it was admitted as ends here. Nothing for a message `handle` has taken."""
        log, page, _obj = message.pop(ADMITTED, None) or (None, None, None)
        if log is not None:
            self._call_ended(log, page)

    def _call_ended(self, log: CallLog, page: "Optional[Dispatcher]") -> None:
        if page is not None:
            page.unwritten.discard(log)
        if log.turn is not None:
            log.turn.leave()

    def _slow_mo(self, obj: "Optional[Dispatcher]", method: Optional[str]) -> float:
        """The seconds the launch's `slow_mo` holds the reply of this command: 0 for a command it does not delay, and for a caller that
        posts no reply of its own (`may_answer_later`; both transports do), which is given the answer itself."""
        if not _CAN_ANSWER_LATER.get() or obj is None or (obj.TYPE, method) not in SLOW_MO_COMMANDS:
            return 0.0
        while obj is not None:
            milliseconds = getattr(obj, "slow_mo_ms", None)
            if milliseconds is not None:
                return max(0.0, milliseconds) / 1000.0
            obj = obj.parent
        return 0.0

    def _handle_slowed(self, message: Dict, log: Optional[CallLog], admitted: "Dispatcher", seconds: float) -> "HeldForSlowMo":
        """`_handle` for a command `slow_mo` holds: its result, or its error, is said `seconds` after the command has ended."""
        try:
            return HeldForSlowMo(self, seconds, self._handle(message, log, admitted))
        except Exception as raised:  # noqa: BLE001 - said after the wait, as a result is
            return HeldForSlowMo(self, seconds, None, raised)

    def _handle(self, message: Dict, log: Optional[CallLog], admitted: "Optional[Dispatcher]" = None) -> Any:
        guid = message.get("guid")
        method = message.get("method")
        params = message.get("params") or {}
        if guid == self.root_guid:
            return self.handle_root(method, params)
        with self._lock:
            obj = self._objects.get(guid)
        if obj is None:
            # A close asked of what has gone meanwhile stays the closed-target error, which the client's `close` takes as done.
            if admitted is not None and method != "close":
                raise admitted.gone_error()
            # A guid this server made and disposed is a closed target whatever is asked of it: an artifact's `pathAfterFinished` after its
            # context closed is one, and its name is also on the perimeter (tracing hands back an artifact too).
            with self._lock:
                gone = guid in self._disposed
            if gone:
                raise TargetClosedError(
                    "Target page, context or browser has been closed")
            # ⛔ THEN THE PERIMETER, and this is the case the
            # refusal layer exists for. An out-of-perimeter call lands on a
            # guid that was never created, so without this the answer is `no
            # object 'artifact@3' to answer 'read'` - true, unreadable, and
            # indistinguishable from a bug here.
            outside = perimeter.refusal(method)
            if outside:
                raise ProtocolException(outside)
            raise ProtocolException(
                "no object %r to answer %r: it was never created"
                % (guid, method))
        metadata = message.get("metadata") or {}
        # ⛔ THE VERSIONS OF THE PROTOCOL ARE FOLDED HERE, once, before any
        # operation reads a parameter: see `variants.py`. A refusal of a
        # command this server does not serve is raised from there. With a
        # `PREPARE` the parameters are folded after it, on what it returns.
        # ⛔ AND THE PARAMETERS ARE CHECKED HERE, before the handler: see
        # `params.py`. `call`, `chain_for` and `send_now` all start below.
        prepare = message.get(PREPARE)
        if prepare is None:
            params = variants.to_internal(method, params, metadata)
            _check_parameters(obj, method, params)

            def work() -> Any:
                return obj.call(method, params)
        else:
            def work() -> Any:
                prepared = prepare(message).get("params") or {}
                folded = variants.to_internal(method, prepared, metadata)
                _check_parameters(obj, method, folded)
                return obj.call(method, folded)
        # A call whose turn has not come waits for it where it may wait: it is answered later, whatever its method (`client_order`).
        turn = log.turn if log is not None else None
        waits_its_turn = turn is not None and turn.must_wait()
        if waits_its_turn:
            work = turn.after_its_turn(work)
        # Only a caller that can post a reply from another thread (a transport's worker) is given a `Deferred`; a direct caller
        # gets the answer itself. And the work of a `Deferred` is never itself one: the flag is down while it runs.
        defers = _CAN_ANSWER_LATER.get()
        flag = _CAN_ANSWER_LATER.set(False)
        token = _CURRENT_CALL.set(log or CallLog(metadata.get("title") or method or ""))
        answering = ANSWERING.set(
            Answer(self.way_out, functools.partial(self.lanes_of, obj))
            if defers and method in obj.IN_ENGINE_ORDER and method not in NO_REPLY_METHODS else None)
        try:
            if defers and (waits_its_turn or obj.answers_later(method, params)):
                chain = obj.chain_for(method, params) if prepare is None else None
                if chain is not None:
                    return Stepped(self, obj, *chain)
                if not waits_its_turn and prepare is None and method in obj.SENT_AT_ONCE and obj.may_send_now(method):
                    try:
                        rest = obj.send_now(method, params)
                    except Exception as refused:  # noqa: BLE001 - an error reply, after the events like every other
                        rest = functools.partial(_raise, refused)
                    if isinstance(rest, Deferred):
                        return rest
                    return self.later(lambda: self._after_the_events(obj, rest)())
                obj.take_place(method)
                return self.later(lambda: self._after_the_events(obj, work)())
            if method in NO_REPLY_METHODS:
                return work()
            say = self._after_the_events(obj, work)
            # A worker does not hold the wait (`Deferred`): a command answered at once whose page still owes an event is answered later.
            if defers and say.waits:
                return self.later(say)
            return say() if ANSWERING.get() is None else SaidByTheWorker(self, say)
        except BaseException:
            leave_the_place()        # the call ends here: nobody is left to fill the place of its answer
            raise
        finally:
            ANSWERING.reset(answering)
            _CURRENT_CALL.reset(token)
            _CAN_ANSWER_LATER.reset(flag)

    def _after_the_events(self, obj: Dispatcher, work: Callable[[], Any]) -> Callable[[], Any]:
        """Do the call, and hand back its answer (result or error) as something to be said after the events the page owes by NOW, the
        moment the engine has answered. `waits` says whether there is anything to wait for."""
        result: Any = None
        failure: Optional[BaseException] = None
        try:
            result = work()
        except Exception as caught:  # noqa: BLE001 - raised again below: an error reply comes after the events too
            failure = _as_the_client_says_it(caught)
        wait = obj.events_owed()
        if wait is not None:
            # The reply waits: nothing is held back meanwhile, not even while a thread is found to wait on.
            leave_the_place()

        def say() -> Any:
            if wait is not None:
                wait()
            if failure is not None:
                raise failure
            return result

        say.waits = wait is not None  # type: ignore[attr-defined]
        return say

    def handle_root(self, method: str, params: Dict) -> Any:
        raise ProtocolException("the root has no method %r" % method)
