"""The commands of a page that navigate reach the engine in the order the client sent them (F514).

Commands answered on threads of the pool are written by whichever thread gets to the pipe first. For most that changes nothing. For a
navigation it does: of two `goto` made together the one written last is the one that navigates, so written backwards it is the client's
first that navigates last, nothing tells it that it was replaced, and it waits out its timeout. The same holds between a navigation and the
`close`, the `reload`, the route, the cookies or the init script sent before or after it.

`Server.admit`, on the thread that reads the client's messages and so in the client's order, gives each of these calls its `Turn`: the
turns it comes after. The call waits for them on a thread of the pool, never on a worker. A turn is left when its call writes the command
that makes it, and at the end of the call at the latest, so a call that fails, is refused or is never taken holds nobody. Every other call
(`evaluate`, `click`, `context.close`) takes no turn and waits for none.

⛔ WHO COMES AFTER WHOM, among the calls of one context (a page call and the calls of the context itself, never two different pages):
a NAVIGATION comes after every turn still open; a SETTING (a route, an init script, cookies, the viewport) after the navigations and after
the settings of the same object; a CLOSING (`close`, `runBeforeUnload`) after the navigations only.

⛔ WHAT A PAGE THAT ANSWERS NOTHING CANNOT HOLD. A `goto` against a `baseURL` and a `setContent` under `bypass_csp` ask the page something
before they can write, so no setting and no close waits behind them; and a close waits for no setting, nor for a navigation that waits
behind one: it has to get through to that page.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Dict, Optional

from invisible_core.juggler import waiting

#: What `op_set_content` marks its script with: of the commands a `setContent` writes, the one that replaces the document.
SET_CONTENT_MARKER = "--set-content--"

NAVIGATION, SETTING, CLOSING = "navigation", "setting", "closing"


def _command(name: str) -> Callable[[str, Dict], bool]:
    return lambda written, params: written == name


def _sets_the_content(written: str, params: Dict) -> bool:
    return written == "Runtime.evaluate" and SET_CONTENT_MARKER in (params.get("expression") or "")


def _closes_its_window(written: str, params: Dict) -> bool:
    return written == "Runtime.evaluate" and params.get("expression") == "window.close()"


#: (type, method) of each call that takes a turn -> (its kind, which written command makes it: None when only the end of the call does).
MEMBERS: Dict[tuple, tuple] = {
    ("Frame", "goto"): (NAVIGATION, _command("Page.navigate")),
    ("Frame", "setContent"): (NAVIGATION, _sets_the_content),
    ("Page", "reload"): (NAVIGATION, _command("Page.reload")),
    ("Page", "goBack"): (NAVIGATION, _command("Page.goBack")),
    ("Page", "goForward"): (NAVIGATION, _command("Page.goForward")),
    ("Page", "close"): (CLOSING, _command("Page.close")),
    ("Page", "runBeforeUnload"): (CLOSING, _closes_its_window),
    ("Page", "setNetworkInterceptionPatterns"): (SETTING, None),
    ("Page", "addInitScript"): (SETTING, None),
    ("Page", "exposeBinding"): (SETTING, None),
    ("Page", "setViewportSize"): (SETTING, None),
    ("Page", "emulateMedia"): (SETTING, None),
    ("BrowserContext", "setNetworkInterceptionPatterns"): (SETTING, None),
    ("BrowserContext", "addInitScript"): (SETTING, None),
    ("BrowserContext", "exposeBinding"): (SETTING, None),
    ("BrowserContext", "addCookies"): (SETTING, None),
    ("BrowserContext", "clearCookies"): (SETTING, None),
    ("BrowserContext", "setOffline"): (SETTING, None),
    ("BrowserContext", "grantPermissions"): (SETTING, None),
    ("BrowserContext", "clearPermissions"): (SETTING, None),
    ("BrowserContext", "setGeolocation"): (SETTING, None),
}
#: (method, context option): the calls that ask the page something before they can write what makes them.
ASKS_FIRST = frozenset({("goto", "baseURL"), ("setContent", "bypassCSP")})


class Turn:
    """The place of one call in the client's order: what it comes after, and the event that says it has been left."""

    def __init__(self, order: "Order", obj: Any, page: Any, context: Any, kind: str, made: Optional[Callable], asks: bool,
                 before: tuple) -> None:
        self.obj, self.page, self.context, self.kind = obj, page, context, kind
        self.left = threading.Event()
        #: Whether this call, or one it waits for, asks the page before it can write.
        self.asks = asks or any(turn.asks for turn in before)
        #: Whether a page that answers nothing may keep this turn from being left: the above, or a setting it waits for.
        self.may_be_stuck = self.asks or any(turn.kind == SETTING or turn.may_be_stuck for turn in before)
        self._order, self._made, self._before = order, made, before

    def must_wait(self) -> bool:
        return any(not turn.left.is_set() for turn in self._before)

    def wait_for_turn(self) -> None:
        """Until every turn before this one has been left. On a thread of the pool, never on a worker. With no bound of its own: each is
        left at the end of its call at the latest, and `Order.close` leaves them all."""
        for turn in self._before:
            if not turn.left.is_set():
                waiting.about_to_wait(False)
                turn.left.wait()

    def after_its_turn(self, work: Callable[[], Any]) -> Callable[[], Any]:
        def in_turn() -> Any:
            self.wait_for_turn()
            return work()
        return in_turn

    def written(self, command: str, params: Optional[Dict]) -> None:
        """The call has written `command` to the engine."""
        if self._made is not None and self._made(command, params or {}):
            self.leave()

    def leave(self) -> None:
        self._order.leave(self)
        self._before = ()          # a turn left keeps none of the ones before it alive


class Order:
    """The turns still open on one server."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._open: Dict[Turn, None] = {}      # in the client's order
        self._closed = False

    def take(self, obj: Any, method: Optional[str], page: Any) -> Optional[Turn]:
        """The turn of a call of `method` on `obj`, a call of `page` (None for a call of no page); None for a call that takes none.
        Called in the order of the client's messages."""
        member = MEMBERS.get((getattr(obj, "TYPE", None), method))
        if member is None:
            return None
        kind, made = member
        context = obj if page is None else getattr(page, "context", None)
        options = getattr(context, "options", None) or {}
        asks = any(method == asking and options.get(option) for asking, option in ASKS_FIRST)
        with self._lock:
            if self._closed:
                return None
            before = tuple(turn for turn in self._open
                           if turn.context is context and (page is None or turn.page is None or turn.page is page)
                           and self._comes_after(kind, obj, turn))
            turn = Turn(self, obj, page, context, kind, made, asks, before)
            self._open[turn] = None
        return turn

    @staticmethod
    def _comes_after(kind: str, obj: Any, earlier: Turn) -> bool:
        if kind == NAVIGATION:
            return True
        if kind == SETTING:
            return not earlier.asks and (earlier.kind == NAVIGATION or (earlier.kind == SETTING and earlier.obj is obj))
        return earlier.kind == NAVIGATION and not earlier.may_be_stuck

    def leave(self, turn: Turn) -> None:
        with self._lock:
            self._open.pop(turn, None)
        turn.left.set()

    def close(self) -> None:
        """The session is ending: nobody waits any more."""
        with self._lock:
            self._closed = True
            still_open, self._open = list(self._open), {}
        for turn in still_open:
            turn.left.set()
