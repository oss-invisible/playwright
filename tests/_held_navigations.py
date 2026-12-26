"""A bare page of a real server whose navigation waits for its route, and the route that releases it.

What the engine does for an intercepted page, with nothing of the engine: `lifecycle.goto` of the page signals that it was entered and
waits for the page's route to be continued; the route is a real `RouteDispatcher` whose command sets the Event the navigation waits on.
Shared by the tests that put such pages through the in-process transport and through the served browser.
"""
from __future__ import annotations

import threading
from types import SimpleNamespace

from invisible_core.juggler.connection import EventListeners
from invisible_core.juggler.lifecycle import Lifecycle
from invisible_playwright._juggler.dispatcher import Dispatcher
from invisible_playwright._juggler.server import FrameDispatcher, PageDispatcher, RouteDispatcher


class HeldNavigation:
    """One page: `frame` takes the `goto`, `route` takes the `continue` that lets it end."""

    def __init__(self, server, number, entered, route_wait_s):
        self.released = threading.Event()
        self.number = number
        context = Dispatcher(server, None)
        context.options = {}    # created without a base URL
        page = object.__new__(PageDispatcher)
        page.context = context
        page.lifecycle = Lifecycle(EventListeners(), "session")
        page.injected = None
        page.actions = None
        page._frames = {}
        page._told_attached = set()
        page._frames_lock = threading.RLock()
        page._announce_lock = threading.RLock()
        page._announced = True
        page._said_before_announcement = []
        page._navigation_requests = {}
        page._announced_closed = False
        Dispatcher.__init__(page, server, context)
        page.navigation_response = lambda navigation_id: None
        self.page = page
        self.frame = FrameDispatcher(server, page, "main")

        #: The thread that ran the navigation.
        self.navigated_by = []

        def goto(url, frame_id=None, until=None, timeout=None, referer=None,
                 decided=None):
            self.navigated_by.append(threading.current_thread().name)
            entered.append(number)
            # The bound of the wait, longer than any test's own: its expiry raises, it is never a condition of a test.
            if not self.released.wait(route_wait_s):
                raise TimeoutError("page %d: its route was never continued (the Route.continue is queued behind the navigations)" % number)
            return {"navigationId": "N%d" % number}
        page.lifecycle.goto = goto
        route = object.__new__(RouteDispatcher)
        route.answered = False
        #: The thread that wrote the answer of the route.
        self.written_by = []

        def send_async(command, params, session=None, on_done=None):
            self.written_by.append(threading.current_thread().name)
            self.released.set()
            reply = SimpleNamespace(wait=lambda timeout: ({}, None))
            if on_done is not None:
                on_done(reply)        # answered at once
            return reply

        route.request = SimpleNamespace(
            request_id="R%d" % number,
            overridden=lambda params: None,
            url="https://site.test/", raw_headers=[],
            page=SimpleNamespace(conn=SimpleNamespace(send_async=send_async), session="session",
                                 send=lambda command, params: self.released.set()))
        Dispatcher.__init__(route, server, page, {})
        self.route = route
