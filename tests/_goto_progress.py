"""`goto(wait_until="networkidle")` judged by the absence of progress, not by the total time it takes.

A total limit on a goto cannot tell a page that is stuck from a page that is slow but goes on: a runner five times slower than a developer's machine took more than 30 s to answer 100 routed requests, one after the other, and
the test was red with every request ending regularly. This module keeps the goto of the client (the thing under test, with `waitUntil="networkidle"` and its own total limit off, `timeout=0`) and watches the page's own
requests beside it. The verdict is red when, for ``limit`` seconds (30 by default, the number the tests had as a total), no request of the page starts, is answered, ends or fails AND the networkidle has not come. A real
block (a response that is never sent, a route the client never answers) is red at most ``limit`` seconds after the last event; a long navigation that keeps moving is green however long it takes.

The failure is an `AssertionError` that names every request still in flight (method, type, URL and state: ``requested`` or ``answered, body not ended``) and says for how many seconds nothing moved. Any other error of the
goto (a navigation that fails, a closed page) propagates unchanged.

* :func:`goto_until_idle` is the coroutine over the *impl* object of the stock client (``page._impl_obj``: the same class under the sync and under the async API);
* :func:`goto_networkidle` runs it for a sync client, :func:`agoto_networkidle` for an async one: the gotos of the routed-page tests call one of these two, and nothing else.

THE CLOCK. The limit and the clock are parameters, so a unit test (``test_a_goto_is_red_when_nothing_moves_not_when_it_is_slow.py``) runs a navigation of minutes on a clock of its own, with no sleep. The sync route handlers of the tests sleep on the loop's
own thread (a slow client): while one sleeps, no event of the page can be read. The wait is therefore a timer set for the exact end of the window, and a timer that fires LATE (by more than a tenth of the limit) says
that the loop was blocked: nothing could be heard in that time, so the window starts again from the wake, never from the last event heard before the block.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Callable, Dict

#: The seconds without any request starting, being answered, ending or failing, and without networkidle, after which a goto is red. The number the tests had as a total limit; it is never larger.
NO_PROGRESS_S = 30.0
#: The events of a page that mean a request moved.
MOVES = ("request", "response", "requestfinished", "requestfailed")
REQUESTED = "requested"
ANSWERED = "answered, body not ended"
#: How many requests in flight a failure lists before it says how many more there are.
LISTED = 40
#: Less than this is the rounding of a float, not a window that is over.
EPSILON = 1e-6


class Flight:
    """A request of the page that has started and not ended."""

    def __init__(self, request: Any, since: float) -> None:
        self.url = request.url
        self.method = request.method
        self.kind = request.resource_type
        self.state = REQUESTED
        self.since = since

    def render(self, now: float) -> str:
        return "%s %s %s: %s, for %.1f s" % (self.method, self.kind, self.url, self.state, now - self.since)


def _stuck(url: str, limit: float, idle: float, spent: float, flights: Dict[Any, Flight], now: float) -> str:
    head = "networkidle did not come on %s and nothing moved for %.1f s (the limit is %.1f s): no request of the page started, was answered, ended or failed (%.1f s since the goto began)." % (
        url, idle, limit, spent)
    if not flights:
        return head + " No request is in flight: the page has nothing outstanding and the networkidle still did not come."
    ordered = sorted(flights.values(), key=lambda f: f.since)
    lines = ["  " + f.render(now) for f in ordered[:LISTED]]
    if len(ordered) > LISTED:
        lines.append("  ... and %d more" % (len(ordered) - LISTED))
    return "%s Requests still in flight (%d):\n%s" % (head, len(ordered), "\n".join(lines))


async def goto_until_idle(page: Any, url: str, *, limit: float = NO_PROGRESS_S, clock: Callable[[], float] = time.monotonic,
                          sleep: Callable[[float], Any] = asyncio.sleep, wait_until: str = "networkidle", **goto_args: Any) -> None:
    """``page.goto(url, wait_until=...)`` with its own total limit off, red when nothing moves for ``limit`` seconds.

    ``page`` is the impl object of a stock client page (``page._impl_obj``): it has ``on``, ``remove_listener`` and a ``goto(url, timeout=, waitUntil=, referer=)`` coroutine. ``clock`` and ``sleep`` are the
    parameters of the tests of this function; ``goto_args`` go to the goto (``referer``). The response is not returned."""
    flights: Dict[Any, Flight] = {}
    began = clock()
    last = [began]                      # when the page last moved: the one number the verdict depends on

    def requested(request: Any) -> None:
        flights[request] = Flight(request, clock())
        last[0] = clock()

    def answered(response: Any) -> None:
        request = response.request
        flights.setdefault(request, Flight(request, clock())).state = ANSWERED
        last[0] = clock()

    def ended(request: Any) -> None:
        flights.pop(request, None)
        last[0] = clock()

    handlers = (("request", requested), ("response", answered), ("requestfinished", ended), ("requestfailed", ended))
    for event, handler in handlers:
        page.on(event, handler)
    goto = asyncio.ensure_future(page.goto(url, waitUntil=wait_until, timeout=0, **goto_args))
    grace = limit / 10.0
    try:
        while True:
            window = max(last[0] + limit - clock(), 0.0)
            due = clock() + window
            timer = asyncio.ensure_future(sleep(window))
            try:
                await asyncio.wait({goto, timer}, return_when=asyncio.FIRST_COMPLETED)
            finally:
                timer.cancel()
            if goto.done():
                goto.result()           # a goto's own error propagates unchanged
                return
            now = clock()
            if now - due > grace:       # the timer was late: the loop was blocked, and a blocked loop hears nothing
                last[0] = max(last[0], now)
                continue
            if now - last[0] >= limit - EPSILON:
                message = _stuck(url, limit, now - last[0], now - began, flights, now)
                goto.cancel()
                await asyncio.wait({goto}, timeout=limit)
                if goto.done() and not goto.cancelled():
                    goto.exception()    # read, so that it is never reported as lost
                raise AssertionError(message)
    finally:
        for event, handler in handlers:
            page.remove_listener(event, handler)
        if not goto.done():
            goto.cancel()


def goto_networkidle(page: Any, url: str, **kwargs: Any) -> None:
    """The `goto(url, wait_until="networkidle")` of a sync client page, red when the page stops moving (see the module)."""
    page._sync(goto_until_idle(page._impl_obj, url, **kwargs))


async def agoto_networkidle(page: Any, url: str, **kwargs: Any) -> None:
    """The same for an async client page."""
    await goto_until_idle(page._impl_obj, url, **kwargs)
