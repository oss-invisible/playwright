"""The web sockets of a page, told as Playwright's own server tells them.

The engine listens to every WebSocket of every frame, always (`juggler/content/FrameTree.js`), and reports the handshake as a request of the
network observer (`juggler/NetworkObserver.js`, cause `TYPE_WEBSOCKET`). This module is `server/frames.ts` and the handlers of
`server/firefox` for the two: what is kept, when the client is told, and the handshake, which is not a request of the page.
"""
from __future__ import annotations

from typing import Dict, Optional, Union

from .dispatcher import Dispatcher


#: What the engine says of the sockets of a page. Whole names, never their common prefix:
#: `tests/test_protocol_names_are_declared.py` checks each one against the protocol of the engine.
PAGE_EVENTS = ("Page.webSocketCreated", "Page.webSocketOpened", "Page.webSocketClosed",
               "Page.webSocketFrameSent", "Page.webSocketFrameReceived")


class WebSocketDispatcher(Dispatcher):
    """One socket as the client knows it (`dispatchers/webSocketDispatcher.ts`)."""

    TYPE = "WebSocket"

    def __init__(self, server, page, url: str):
        # Before the base class, which announces the object in the lane of its page.
        self.page = page
        super().__init__(server, page, {"url": url})

    def ending_page(self):
        return self.page


class PageWebSockets:
    """What one page keeps of its sockets between the events of the engine, read and written only under the lock of the page's events
    (`PageDispatcher._deliver`)."""

    def __init__(self, page) -> None:
        self.page = page
        #: frameId---wsid: the url while the client has not been told of the socket, its dispatcher after.
        self._sockets: Dict[str, Union[str, WebSocketDispatcher]] = {}
        #: requestId of a handshake: what the network events said of it.
        self._handshakes: Dict[str, Dict] = {}

    def _make(self, key: str, url: str) -> None:
        self._sockets[key] = url.split("#", 1)[0]

    def _told(self, key: str) -> Optional[WebSocketDispatcher]:
        """The socket `key`, told to the client now if it was not; None when there is none."""
        socket = self._sockets.get(key)
        if isinstance(socket, str):
            socket = self._sockets[key] = WebSocketDispatcher(self.page.server, self.page, socket)
            self.page.emit("webSocket", {"webSocket": socket.channel})
        return socket

    def _close(self, key: str, error: str) -> None:
        socket = self._told(key)
        if socket is None:
            return
        if error:
            socket.emit("socketError", {"error": error})
        socket.emit("close", {})
        del self._sockets[key]

    def page_event(self, event: str, params: Dict) -> None:
        """`Page.webSocketCreated`, `Opened`, `Closed`, `FrameSent` or `FrameReceived`."""
        key = "%s---%s" % (params.get("frameId"), params.get("wsid"))
        if event == "Page.webSocketCreated":
            self._make(key, params.get("requestURL") or "")
        elif event == "Page.webSocketOpened":
            self._told(key)
        elif event == "Page.webSocketClosed":
            self._close(key, params.get("error") or "")
        else:
            # A frame of a socket the client was not told of reaches nobody.
            socket = self._sockets.get(key)
            if isinstance(socket, WebSocketDispatcher):
                socket.emit("frameSent" if event == "Page.webSocketFrameSent" else "frameReceived",
                            {"opcode": params.get("opcode"), "data": params.get("data")})

    def handshake_event(self, event: str, params: Dict) -> bool:
        """Whether the network event is of a handshake: it is consumed here, the requests of the page never show it."""
        request_id = params.get("requestId")
        if event == "Network.requestWillBeSent":
            if params.get("cause") != "TYPE_WEBSOCKET":
                return False
            # With no frame there is no page to tell, as `ffNetworkManager` returns before it looks at the cause.
            if params.get("frameId"):
                self._handshakes[request_id] = {"url": params.get("url") or ""}
            return True
        handshake = self._handshakes.get(request_id)
        if handshake is None:
            return False
        if event == "Network.responseReceived":
            handshake["status"], handshake["reason"] = params.get("status"), params.get("statusText")
        else:
            # Finished or failed, the same: the Firefox of stock finishes a refused handshake, our engine fails it.
            del self._handshakes[request_id]
            self._refused(request_id, handshake)
        return True

    def _refused(self, request_id: str, handshake: Dict) -> None:
        """`ffPage.ts` `_onWebSocketRequestFinished`: a handshake answered with 400 or more is a socket of its own, with that error."""
        status = handshake.get("status") or 0
        if status < 400:
            return
        url = handshake["url"]
        # Playwright compares the parsed protocol, colon included, with "https": the scheme of this socket is always "ws".
        self._make(request_id, "ws" + url[url.index(":"):])
        self._close(request_id, "%s: %s" % (handshake.get("reason"), status))

    def new_document(self) -> None:
        """A new document of the main frame (`frames.ts` `_clearWebSockets`): nothing more is told of its sockets, not even their end."""
        self._sockets.clear()
