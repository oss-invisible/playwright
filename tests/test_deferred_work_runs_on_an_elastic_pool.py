"""The threads that work out the answers given later: one per command that waits, never a queue, gone when idle, gone with the server.

`Deferred.begin` hands its work to the server's `AnswerPool`: an idle thread if there is one, otherwise a thread started through the
server's one starter. There is no ceiling that queues work (a queue in front of waiting commands is the deadlock of issue #592), idle
threads end after `linger`, and `Server.shutdown` ends the rest. A command answered at once (`Dispatcher.AT_ONCE`) uses none of it.

No sleep, no elapsed threshold: the waits are Events and joins whose expiry raises or leaves the thread alive for the assert to name.
"""
from __future__ import annotations

import asyncio
import threading
import types
import weakref

import pytest

from _held_navigations import HeldNavigation
from invisible_core.juggler.connection import TargetClosedError
from invisible_playwright._juggler.dispatcher import ProtocolException, Server
from invisible_playwright._juggler.server import JugglerServer, PageDispatcher
from invisible_playwright._juggler.transport import InProcessTransport

pytestmark = pytest.mark.unit

NAME = "invpw-answer-later"
#: The bound of every wait of this file: its expiry is the failure, never a condition.
BOUND_S = 20.0


def _pool_threads():
    return [t for t in threading.enumerate() if t.name == NAME]


def _join_all(threads):
    for t in threads:
        t.join(BOUND_S)
    return [t for t in threads if t.is_alive()]


def test_a_hundred_waiting_commands_have_a_hundred_threads_at_once_and_none_is_left_after_the_linger():
    """A hundred contexts' worth of commands that wait, all waiting together: each has a thread, none is queued behind another. Once they
    end, the threads end after the linger, and the pool counts none."""
    server = Server()
    server.answer_pool.linger = 0.05
    count = 100
    entered = [threading.Event() for _ in range(count)]
    release = threading.Event()
    answered = [threading.Event() for _ in range(count)]
    results = {}
    before = set(threading.enumerate())
    try:
        for n in range(count):
            def work(n=n):
                entered[n].set()
                if not release.wait(BOUND_S):
                    raise TimeoutError("command %d was never released" % n)
                return n

            def done(result, failure, n=n):
                results[n] = (result, failure)
                answered[n].set()
            server.later(work).begin(done)
        waiting = [n for n in range(count) if not entered[n].wait(BOUND_S)]
        assert not waiting, "%d of %d commands that wait never began (queued behind others): %s" % (len(waiting), count, waiting[:10])
        assert server.answer_pool.alive == count, "the pool counts %d threads for %d commands waiting at once" % (server.answer_pool.alive, count)
    finally:
        release.set()
    unanswered = [n for n in range(count) if not answered[n].wait(BOUND_S)]
    assert not unanswered, "commands that never got their answer: %s" % unanswered[:10]
    assert all(results[n] == (n, None) for n in range(count)), "answers: %r" % [results[n] for n in range(count) if results[n] != (n, None)][:5]
    left = _join_all([t for t in _pool_threads() if t not in before])
    assert not left, "%d threads of the pool are still alive after the linger" % len(left)
    assert server.answer_pool.alive == 0, "after the linger the pool counts %d threads alive" % server.answer_pool.alive
    server.shutdown()


@pytest.mark.timeout(300)
def test_a_hundred_contexts_one_after_the_other_leave_no_thread_behind():
    """No thread leak across 100 contexts: each round opens a fake context with a page, issues a command that waits for the page's end (a deferred
    answer, so a thread of the pool), closes the context, and takes the answer. With a short linger the pool then counts none alive, and once the
    server is shut down the process has the threads it had before. Every wait is an Event or a join whose expiry raises or is named by the assert."""
    before = set(threading.enumerate())
    server = Server()
    server.answer_pool.linger = 0.05
    for n in range(100):
        page = object.__new__(PageDispatcher)          # the page of a context that is opened ...
        conn = types.SimpleNamespace(add_close_listener=lambda _l: None, remove_close_listener=lambda _l: None)
        page.context = types.SimpleNamespace(browser=types.SimpleNamespace(conn=conn))          # where `page.conn` reads it
        entered, answered = threading.Event(), threading.Event()
        results = []

        def work(page=page, entered=entered):
            entered.set()
            page.wait_while_open(BOUND_S)              # ... and whose command waits for the page to end, as a navigation or a waitFor does

        def done(result, failure, results=results, answered=answered):
            results.append((result, failure))
            answered.set()
        server.later(work).begin(done)
        assert entered.wait(BOUND_S), "round %d: the command that waits never began" % n
        page.released()                                # the context is closed: its pages are released
        assert answered.wait(BOUND_S), "round %d: the command of a closed context never got its answer" % n
        assert len(results) == 1 and isinstance(results[0][1], TargetClosedError), "round %d: answered %r" % (n, results)
    left = _join_all([t for t in _pool_threads() if t not in before])
    assert not left, "%d threads of the pool are still alive after 100 contexts and the linger" % len(left)
    assert server.answer_pool.alive == 0, "the pool counts %d threads alive after 100 contexts and the linger" % server.answer_pool.alive
    server.shutdown()
    extra = _join_all([t for t in threading.enumerate() if t not in before])
    assert not extra, "threads of this test outlived its server: %s" % sorted(t.name for t in extra)


def test_the_threads_of_the_pool_end_with_the_server_even_when_they_would_linger():
    before = set(threading.enumerate())
    server = Server()
    answered = threading.Event()
    server.later(lambda: 1).begin(lambda result, failure: answered.set())
    assert answered.wait(BOUND_S), "the answer never came"
    assert server.answer_pool.linger >= 10, "the linger of a pool is a matter of seconds, here %s" % server.answer_pool.linger
    server.shutdown()
    left = _join_all([t for t in _pool_threads() if t not in before])
    assert not left, "%d threads of the pool outlived the shutdown of their server" % len(left)
    assert server.answer_pool.alive == 0, "the pool counts %d threads after the shutdown" % server.answer_pool.alive


def test_an_answer_asked_after_the_shutdown_is_refused_and_never_hangs():
    server = Server()
    server.shutdown()
    answered = []
    deferred = server.later(lambda: 1)
    deferred.begin(lambda result, failure: answered.append((result, failure)))
    assert deferred.finished.wait(BOUND_S), "the answer of a stopped server was neither given nor refused"
    assert not answered or isinstance(answered[0][1], ProtocolException), "answered %r" % (answered,)


def test_a_thread_waiting_for_its_next_job_holds_nothing_of_the_last_one():
    """The object, the parameters and the body of a command answered are not kept alive by the thread that answered it."""
    server = Server()
    server.answer_pool.linger = BOUND_S * 10

    class Job:
        def __call__(self):
            pass
    job = Job()
    dropped = threading.Event()
    watch = weakref.ref(job, lambda _ref: dropped.set())
    try:
        assert server.answer_pool.submit(job, lambda why: None)
        del job
        assert dropped.wait(BOUND_S), "the job is still alive while its thread waits for another: %r" % (watch(),)
    finally:
        server.shutdown()


def test_after_a_burst_only_a_few_threads_wait_for_more():
    """No ceiling on the threads at work; at most KEEP_IDLE of them stay once the work is over, however long they would linger."""
    server = Server()
    server.answer_pool.linger = BOUND_S * 10
    count, keep = 100, server.answer_pool.KEEP_IDLE
    entered = [threading.Event() for _ in range(count)]
    release = threading.Event()
    ended = threading.Semaphore(0)              # released once by every thread of the pool that ends
    run = server.answer_pool._run

    def run_and_say_so(first):
        try:
            run(first)
        finally:
            ended.release()
    server.answer_pool._run = run_and_say_so
    before = set(threading.enumerate())
    threads = []
    try:
        for n in range(count):
            def work(n=n):
                entered[n].set()
                release.wait(BOUND_S)
            assert server.answer_pool.submit(work, lambda why: None)
        assert all(e.wait(BOUND_S) for e in entered), "not every job began"
        assert server.answer_pool.alive == count, "the pool counts %d threads for %d jobs at work" % (server.answer_pool.alive, count)
        threads = [t for t in _pool_threads() if t not in before]
        release.set()
        over = sum(ended.acquire(timeout=BOUND_S) for _ in range(count - keep))
        assert over == count - keep, "%d threads ended after the burst, expected %d" % (over, count - keep)
        assert server.answer_pool.alive == keep and not ended.acquire(blocking=False), \
            "the pool counts %d waiting threads after the burst, expected %d" % (server.answer_pool.alive, keep)
    finally:
        release.set()
        server.shutdown()
    assert not _join_all(threads), "threads of the pool outlived the shutdown"


def _shutting_down_once_the_list_is_read(server, deferred):
    """Call `server.shutdown` on a thread and return it once the shutdown is waiting for `deferred`: its list has been read."""
    waiting = threading.Event()
    real_wait = deferred.finished.wait

    def wait(timeout=None):
        if threading.current_thread() is closer:
            waiting.set()
        return real_wait(timeout)
    deferred.finished.wait = wait
    closer = threading.Thread(target=server.shutdown, name="the-closer", daemon=True)
    closer.start()
    assert waiting.wait(BOUND_S), "the shutdown never waited for the answer in flight"
    return closer


def test_a_command_that_begins_while_the_server_waits_for_the_others_is_refused():
    """The list the shutdown waits for is the last one: nothing begins behind its back and is waited for by nobody."""
    server = Server()
    release = threading.Event()
    first = server.later(lambda: release.wait(BOUND_S))
    first.begin(lambda result, failure: None)
    closer = _shutting_down_once_the_list_is_read(server, first)
    ran = threading.Event()
    late = server.later(ran.set)
    try:
        late.begin(lambda result, failure: None)
        refused = late.finished.is_set() and late not in server._deferred
    finally:
        release.set()
    closer.join(BOUND_S)
    assert not closer.is_alive(), "the shutdown never ended"
    assert refused and not ran.is_set(), "a command begun during the shutdown was taken (ran: %s)" % ran.is_set()


def test_a_command_taken_before_the_shutdown_still_begins_and_is_waited_for():
    """The first answer of a server that has started no thread yet, taken just before the shutdown: its thread is still made."""
    server = Server()
    answered = threading.Event()
    deferred = server.later(lambda: 1)
    submit = server.answer_pool.submit
    closers = []

    def submit_after_the_mark(job, could_not_start):
        closers.append(_shutting_down_once_the_list_is_read(server, deferred))
        return submit(job, could_not_start)
    server.answer_pool.submit = submit_after_the_mark
    deferred.begin(lambda result, failure: answered.set())
    assert answered.wait(BOUND_S), "the command taken before the shutdown never began"
    closers[0].join(BOUND_S)
    assert not closers[0].is_alive(), "the shutdown never ended"


def _through_a_transport(requests, written_by=None, navigated_by=None):
    """Send `requests(page)` ((message id, guid, method, params)) of one held page through a real transport; return (replies, threads the pool started)."""
    written_by = [] if written_by is None else written_by

    async def scenario():
        loop = asyncio.get_running_loop()
        server = JugglerServer()
        transport = InProcessTransport(loop, server)
        replies, got = {}, {}

        def on_message(message):
            if message.get("id") is not None:
                replies[message["id"]] = message
                if message["id"] in got:
                    got[message["id"]].set()
        transport.on_message = on_message
        await transport.connect()
        page = HeldNavigation(server, 1, [], BOUND_S)
        started = None
        try:
            wanted = []
            for msg_id, guid, method, params in requests(page):
                got[msg_id] = asyncio.Event()
                transport.send({"id": msg_id, "guid": guid, "method": method, "params": params})
                wanted.append(msg_id)
            await asyncio.wait_for(asyncio.gather(*[got[i].wait() for i in wanted]), BOUND_S)
            started = server.answer_pool.started
            written_by.extend(page.written_by)
            if navigated_by is not None:
                navigated_by.extend(page.navigated_by)
        finally:
            page.released.set()
            transport.request_stop()
            await asyncio.wait_for(transport.wait_until_stopped(), 30)
        return replies, started
    return asyncio.run(scenario())


@pytest.mark.timeout(120)
def test_a_route_command_is_written_by_the_transport_worker_that_takes_it():
    written_by = []
    replies, _started = _through_a_transport(lambda page: [(1, page.route.guid, "continue", {})], written_by)
    assert "error" not in replies[1], "Route.continue failed: %r" % replies[1]
    assert len(written_by) == 1 and written_by[0].rsplit("-", 1)[0] == "juggler" and written_by[0].rsplit("-", 1)[1].isdigit(), (
        "the answer of the route was written by %r, not by a transport worker: a navigation could hold it" % written_by)


@pytest.mark.timeout(120)
def test_a_navigation_is_answered_from_a_thread_of_the_pool():
    navigated_by = []
    replies, started = _through_a_transport(lambda page: [
        (1, page.frame.guid, "goto", {"url": "http://localhost/"}), (2, page.route.guid, "continue", {})],
        navigated_by=navigated_by)
    assert len(navigated_by) == 1 and not navigated_by[0].rsplit("-", 1)[-1].isdigit(), (
        "Frame.goto ran on a transport worker: %r" % navigated_by)
    assert replies[1].get("result") == {"response": None}, "Frame.goto replied %r" % replies[1]
    assert started >= 1, "Frame.goto was answered on a transport worker: no thread of the pool was ever started"
