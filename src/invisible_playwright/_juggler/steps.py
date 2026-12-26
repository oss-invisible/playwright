"""The caller's code as a CHAIN OF COMMANDS, so that its replies reach the client in the order the browser gave them.

⛔ WHY A CHAIN AND NOT A THREAD PER CALL. The browser answers two `evaluate` calls in the order it ran them, and a client of Playwright's server
receives them in that order. When each call waited for its reply on a thread of its own, the two threads woke in no order, and a call answered
first could reach the client second. Here ONE thread (`StepLine`) writes the commands and takes their replies as the reader hears them
(`evaluate_raw_async`), so the order of the replies is the order of the answers.

⛔ THAT THREAD NEVER WAITS. A step that has to wait (a world of a frame that is not born yet, the adoption of an element, a turn of the
connection) is a `Blocking` step and runs on a thread of the server's pool; the chain goes on when it ends.

A chain is a generator that yields `Blocking`, `Evaluate` or `Call` and receives what the step answered, or its error at the `yield`.
`run_blocking` walks it on the calling thread, `StepLine.run` walks it on the line: one definition of what is sent, two ways of waiting."""
from __future__ import annotations

import collections
import queue
import threading
from invisible_core.juggler.connection import TargetClosedError
from typing import Any, Callable, Dict, Generator, Optional

from .way_out import ANSWERING, leave_the_place

#: The methods of the protocol whose work is a chain, so whose messages a transport hands to the line in the client's order.
STEPPED_METHODS = frozenset({"evaluateExpression", "evaluateExpressionHandle", "querySelector", "querySelectorAll",
                             "queryCount", "waitForFunction"})

#: The bound of one command, as `evaluate_raw` and `call_raw` have it.
_COMMAND_TIMEOUT = 30.0


class Blocking:
    """A step that can wait."""

    def __init__(self, work: Callable[[], Any]) -> None:
        self.now = work


class World(Blocking):
    """The id of a world of a frame. It waits only for a world not born yet: walked on the line, one that is there costs no step."""

    def __init__(self, injected: Any, frame_id: str, name: str) -> None:
        super().__init__(lambda: injected.caller_context(frame_id))
        self.injected, self.key = injected, (frame_id, name)

    def ready(self) -> Optional[str]:
        return self.injected.contexts.get(self.key)


class Evaluate:
    """`Runtime.evaluate` of the caller's text in a world."""

    def __init__(self, injected: Any, context: str, expression: str) -> None:
        self.injected, self.context, self.expression = injected, context, expression

    def now(self) -> Any:
        return self.injected.evaluate_raw(self.context, self.expression)

    def begin(self, on_done: Callable[[Any], None]) -> None:
        self.injected.evaluate_raw_async(self.context, self.expression,
                                         on_done=on_done, timeout=_COMMAND_TIMEOUT)


class Call:
    """`Runtime.callFunction` in a world."""

    def __init__(self, injected: Any, context: str, declaration: str, args: list, by_value: bool) -> None:
        self.injected, self.context, self.declaration = injected, context, declaration
        self.args, self.by_value = args, by_value

    def now(self) -> Any:
        return self.injected.call_raw(self.context, self.declaration, self.args, by_value=self.by_value)

    def begin(self, on_done: Callable[[Any], None]) -> None:
        self.injected.call_raw_async(self.context, self.declaration, self.args, by_value=self.by_value,
                                     on_done=on_done, timeout=_COMMAND_TIMEOUT)


def run_blocking(chain: Generator) -> Any:
    """Walk a chain on this thread, each step waited for."""
    value: Any = None
    failure: Optional[BaseException] = None
    while True:
        try:
            step = chain.send(value) if failure is None else chain.throw(failure)
        except StopIteration as done:
            return done.value
        value, failure = step.ready() if isinstance(step, World) else None, None
        if value is not None:
            continue
        if isinstance(step, Blocking):
            leave_the_place()        # it waits: nothing is held back meanwhile
        try:
            value = step.now()
        except BaseException as error:  # noqa: BLE001 - raised inside the chain, so its `finally` blocks run
            failure = error


class _Run:
    """One chain on the line."""

    def __init__(self, line: "StepLine", lane: Any, context: Any, chain: Generator,
                 finished: Callable[[Any, Optional[BaseException]], None]) -> None:
        self.line, self.lane, self.context, self.chain, self.finished = line, lane, context, chain, finished
        self.holds_lane = True
        self.done = False

    def advance(self, value: Any = None, failure: Optional[BaseException] = None) -> None:
        if self.done:
            return
        try:
            while True:
                if failure is None:
                    step = self.context.run(self.chain.send, value)
                else:
                    step = self.context.run(self.chain.throw, failure)
                value, failure = step.ready() if isinstance(step, World) else None, None
                if value is None:
                    break
        except StopIteration as done:
            self.end(done.value, None)
        except BaseException as error:  # noqa: BLE001 - the client is told; the line goes on
            self.end(None, error)
        else:
            if isinstance(step, Blocking):
                self.on_pool(step.now)
                return
            try:
                self.context.run(step.begin, self.answered)
            except BaseException as error:  # noqa: BLE001
                self.advance(None, error)
            else:
                # The command is written: the next call of this frame may write its own.
                self.release()

    def answered(self, pending: Any) -> None:
        """On the reader thread, in the order of the browser's replies: only queues."""
        self.line.post(lambda: self.settle(pending))

    def settle(self, pending: Any) -> None:
        if self.done:
            return
        try:
            if pending.closed():
                # The error of a closed connection waits for the browser's last lines: not on the line.
                self.on_pool(pending.result)
                return
            value = pending.result()
        except BaseException as error:  # noqa: BLE001
            self.advance(None, error)
        else:
            self.advance(value)

    def on_pool(self, work: Callable[[], Any]) -> None:
        answer = self.context.get(ANSWERING)
        if answer is not None:
            answer.leave()        # the chain waits: nothing is held back meanwhile

        def run() -> None:
            try:
                value = self.context.run(work)
            except BaseException as error:  # noqa: BLE001
                self.line.post(lambda failure=error: self.advance(None, failure))
            else:
                self.line.post(lambda: self.advance(value))

        def could_not_begin(why: str) -> None:
            self.line.post(lambda: self.advance(None, RuntimeError("the answer could not be started: %s" % why)))

        if not self.line.pool.submit(run, could_not_begin):
            could_not_begin("the session is ending")

    def end(self, value: Any, failure: Optional[BaseException]) -> None:
        self.done = True
        self.line.live.discard(self)
        self.release()
        self.context.run(self.finished, value, failure)

    def abandon(self) -> None:
        """The line is stopping: this chain will not be walked any further, and its call is answered now. What a step still running on the pool
        gives later is dropped."""
        self.done = True
        self.holds_lane = False
        # A copy: a step running on the pool may be inside the chain's context right now.
        context = self.context.copy()
        try:
            context.run(self.chain.close)
        except Exception:  # noqa: BLE001 - its call is answered all the same
            pass
        context.run(self.finished, None, TargetClosedError("Target page, context or browser has been closed"))

    def release(self) -> None:
        if self.holds_lane:
            self.holds_lane = False
            self.line.free(self.lane)


class StepLine:
    """The one thread of a server that writes the commands of the chains and takes their replies, first in, first out.

    ⛔ A LANE IS A FRAME: the calls of a frame write their first command in the order the client made them, so while one is still preparing
    (a `Blocking` step before its first command) the ones behind it wait in its lane, and every other frame goes on."""

    def __init__(self, starter: Callable[[], Any], pool: Any) -> None:
        self._starter = starter
        self.pool = pool
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._stopped = False
        #: The chains not ended yet. Touched only on the line.
        self.live: set = set()
        #: lane -> the chains waiting behind the one that holds it. Touched only on the line.
        self._lanes: Dict[Any, collections.deque] = {}
        #: page -> the answers waiting behind one whose events are still owed. Touched only on the line.
        self._outboxes: Dict[Any, collections.deque] = {}
        #: The messages waiting behind a turn of the connection; None when there is none. Touched only on the line.
        self._held: Optional[collections.deque] = None

    def start_thread(self, on_failure: Optional[Callable[[str], None]] = None) -> None:
        with self._lock:
            if self._thread is not None or self._stopped:
                return
            self._thread = threading.Thread(target=self._loop, name="juggler-steps", daemon=True)

            def could_not_start(why: str) -> None:
                self._stopped = True
                if on_failure is not None:
                    on_failure(why)

            self._starter().start_built(self._thread, could_not_start)

    def post(self, job: Callable[[], None]) -> bool:
        """Queue `job` for the line. Never waits. False when there is no line."""
        self.start_thread()
        with self._lock:
            if self._stopped:
                return False
            self._queue.put(job)
        return True

    def stop(self) -> None:
        """What is queued is walked, then every chain still waiting is answered with the error of a closed target."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            self._queue.put(self._abandon)
            self._queue.put(None)

    def _abandon(self) -> None:
        # The messages an open turn holds are calls too: nothing resumes them after the stop. They start here, and end with the rest.
        self._resume()
        live, self.live = self.live, set()
        self._lanes.clear()
        for run in live:
            try:
                run.abandon()
            except Exception:  # noqa: BLE001 - the others are still answered
                pass
        boxes, self._outboxes = self._outboxes, {}
        for box in boxes.values():
            for _, say in box:
                try:
                    say()
                except Exception:  # noqa: BLE001
                    pass

    def _loop(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                return
            try:
                job()
            except Exception:  # noqa: BLE001 - one job does not take the line with it
                pass

    # ── the messages, in the client's order ─────────────────────────────────
    def take(self, message_job: Callable[[], None]) -> bool:
        """A message of the client, behind the ones held by a turn."""
        def intake() -> None:
            if self._held is not None:
                self._held.append(message_job)
            else:
                message_job()

        return self.post(intake)

    def hold(self, turn: threading.Event, message_job: Callable[[], None]) -> bool:
        """On the line: `message_job`, and every message after it, waits until `turn` is closed. The waiting is on the pool.
        False once the line stops: nothing is held then, and the caller goes on."""
        if self._stopped:
            return False
        self._held = collections.deque([message_job])

        def wait() -> None:
            turn.wait()
            self.post(self._resume)

        if not self.pool.submit(wait, lambda why: self.post(self._resume)):
            self.post(self._resume)
        return True

    def _resume(self) -> None:
        held, self._held = self._held or (), None
        for message_job in held:
            if self._held is not None:
                self._held.append(message_job)
                continue
            try:
                message_job()
            except Exception:  # noqa: BLE001
                pass

    # ── the answers, in order ───────────────────────────────────────────────
    def say_in_order(self, page: Any, wait: Optional[Callable[[], None]], say: Callable[[], None],
                     on_queued: Optional[Callable[[], None]] = None) -> None:
        """On the line: `say()` after `wait()` (the events the page owes), and never before an answer of the same page that came first. A thread
        of the pool waits each `wait`; two of them end in no order, so the answers leave from here, in the order they arrived. An answer that
        is not said at once is told so (`on_queued`) before anything waits for it."""
        if self._stopped:
            say()        # nothing more to keep in order: the session is ending
            return
        box = self._outboxes.get(page)
        if box is None:
            if wait is None:
                say()
                return
            box = self._outboxes[page] = collections.deque()
        if on_queued is not None:
            on_queued()
        entry = [wait is None, say]
        box.append(entry)
        if wait is None:
            return

        def ready() -> None:
            entry[0] = True
            self._flush(page)

        def wait_then_ready() -> None:
            try:
                wait()
            finally:
                self.post(ready)

        if not self.pool.submit(wait_then_ready, lambda why: self.post(ready)):
            ready()

    def _flush(self, page: Any) -> None:
        box = self._outboxes.get(page)
        while box and box[0][0]:
            try:
                box.popleft()[1]()
            except Exception:  # noqa: BLE001 - the answers behind it are still said
                pass
        if not box:
            self._outboxes.pop(page, None)

    # ── the chains ──────────────────────────────────────────────────────────
    def run(self, lane: Any, context: Any, chain: Generator,
            finished: Callable[[Any, Optional[BaseException]], None]) -> bool:
        """Walk `chain` on the line, and call `finished(result, failure)` there when it ends."""
        entry = _Run(self, lane, context, chain, finished)
        if threading.current_thread() is self._thread:
            self._enter(entry)
            return True
        return self.post(lambda: self._enter(entry))

    def _enter(self, entry: _Run) -> None:
        self.live.add(entry)
        waiting = self._lanes.get(entry.lane)
        if waiting is not None:
            waiting.append(entry)
            return
        self._lanes[entry.lane] = collections.deque()
        entry.advance()

    def free(self, lane: Any) -> None:
        """On the line: the holder of `lane` has written its first command, or ended."""
        waiting = self._lanes.get(lane)
        if waiting:
            entry = waiting.popleft()
            self._queue.put(entry.advance)
        else:
            self._lanes.pop(lane, None)
