"""One message of the server in one turn of the loop, as the stock pipe delivers them (`on_message`, then `await asyncio.sleep(0)`).

Whoever waits for a message runs before the next one is dispatched. Without that, two messages that were both ready reached the client
in one turn, and a wait armed on the first missed the second: `frameattached` then `framenavigated`, F234 of the upstream suite.
No browser: the transport, a server object, and messages handed to it from a thread, as the session's reader hands them.
"""
from __future__ import annotations

import asyncio
import threading

from invisible_playwright._juggler.transport import InProcessTransport
from invisible_playwright._juggler.way_out import WayOut

#: A guard against a hang, never what a case is judged by.
GUARD_S = 20


class _Server:
    """What the transport asks of its server here: to be attached, to answer at once, to shut down."""

    def __init__(self):
        self.way_out = WayOut(lambda message, about: None)     # the server's one way out: nothing is held here

    def attach(self, transport):
        pass

    def answer(self, result, send, fail):
        send()

    def shutdown(self):
        pass


def _from_a_thread(*emits):
    """Every emit made before the loop takes its next turn: the thread is joined on the loop."""
    thread = threading.Thread(target=lambda: [emit() for emit in emits])
    thread.start()
    thread.join(GUARD_S)


def _waiting_for_the_first(second):
    """What the waiter of the first message sees: whether the second had been delivered when it ran, and whether it gets it."""

    async def scenario():
        loop = asyncio.get_running_loop()
        transport = InProcessTransport(loop, _Server())
        listeners, delivered = {}, []

        def dispatch(message):
            delivered.append(message)
            future = listeners.pop(message.get("method", "reply"), None)
            if future is not None:
                future.set_result(message)

        transport.on_message = dispatch
        attached = listeners["frameattached"] = loop.create_future()

        async def waiter():
            await attached
            already = len(delivered) - 1
            wanted = listeners[second[0]] = loop.create_future()
            return already, await asyncio.wait_for(wanted, GUARD_S / 10)

        task = loop.create_task(waiter())
        await asyncio.sleep(0)
        _from_a_thread(lambda: transport.emit_message({"method": "frameattached"}), lambda: second[1](transport))
        return await task

    return asyncio.run(scenario())


def test_the_waiter_of_an_event_is_listening_before_the_next_event_is_dispatched():
    already, got = _waiting_for_the_first(
        ("framenavigated", lambda transport: transport.emit_message({"method": "framenavigated"})))
    assert already == 0
    assert got == {"method": "framenavigated"}


def test_the_waiter_of_an_event_runs_before_the_reply_behind_it_is_dispatched():
    already, got = _waiting_for_the_first(("reply", lambda transport: transport.reply(7, {"value": 1})))
    assert already == 0
    assert got == {"id": 7, "result": {"value": 1}}


def test_a_handler_that_raises_loses_no_message_behind_it():
    async def scenario():
        loop = asyncio.get_running_loop()
        reported = []
        loop.set_exception_handler(lambda _, context: reported.append(context.get("exception")))
        transport = InProcessTransport(loop, _Server())
        delivered, last = [], loop.create_future()

        def dispatch(message):
            delivered.append(message["n"])
            if message["n"] == 1:
                raise RuntimeError("the handler of message 1")
            if message["n"] == 3:
                last.set_result(None)

        transport.on_message = dispatch
        _from_a_thread(*[lambda n=n: transport.emit_message({"n": n}) for n in (1, 2, 3)])
        await asyncio.wait_for(last, GUARD_S)
        return delivered, [str(error) for error in reported]

    assert asyncio.run(scenario()) == ([1, 2, 3], ["the handler of message 1"])


def test_what_was_accepted_before_the_stop_is_delivered_before_the_stop_is_over():
    """As before the queue: every message accepted before the stop reaches the client, one accepted after it does not, and the stop
    ends."""

    async def scenario():
        transport = InProcessTransport(asyncio.get_running_loop(), _Server())
        delivered = []
        transport.on_message = lambda message: delivered.append(message["n"])
        _from_a_thread(*[lambda n=n: transport.emit_message({"n": n}) for n in range(50)])
        transport.request_stop()
        transport.emit_message({"n": "after the stop"})
        await asyncio.wait_for(transport.wait_until_stopped(), GUARD_S)
        return list(delivered)

    assert asyncio.run(scenario()) == list(range(50))
