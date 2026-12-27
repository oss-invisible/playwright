"""A page hears its web sockets, as Playwright's own server tells them.

The engine reports every WebSocket of every frame (`juggler/content/FrameTree.js`, always listening) and the handshake as a request of the network
observer. Until this file the server read neither: `page.on("websocket")` never fired and nothing said so.

NO BROWSER HERE: the real `PageDispatcher` over the scripted Juggler connection of `test_a_closed_context_leaves_nothing_in_the_registry.py`, fed the
events the engine's juggler sends. The expected messages are those of the server the client was written against (`server/frames.ts`,
`server/firefox/ffPage.ts`, `server/firefox/ffNetworkManager.ts`, `server/dispatchers/pageDispatcher.ts`). The same pages against stock Firefox
and our engine are the business of `test_a_web_socket_is_told_as_on_stock_e2e.py`.
"""
from __future__ import annotations

import pytest

import test_a_closed_context_leaves_nothing_in_the_registry as _registry

#: the fixture of the other module, under its own name
browser = _registry.browser

pytestmark = pytest.mark.unit


def page_of(browser):
    """A page whose client listens for its requests, and every message the server sends from now on."""
    server = browser.server
    context = server.object(server.handle(
        {"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
    page = server.object(server.handle(
        {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 0}})["page"]["guid"])
    for event in ("request", "response", "requestFinished", "requestFailed"):
        server.handle({"guid": page.guid, "method": "updateSubscription", "params": {"event": event, "enabled": True}})
    sent = []
    real = server.send_up
    server.send_up = lambda message: (sent.append(message), real(message))[1]
    return page, sent


def engine(page, event, **params):
    page.conn.dispatch_event(event, params, page.session)


def told(sent, page):
    """What the client hears of the page's sockets: `(guid name, method, params)`, the socket's own messages under "socket<N>"."""
    names, heard = {}, []
    for message in sent:
        method, params = message.get("method"), message.get("params") or {}
        if method == "__create__" and params.get("type") == "WebSocket":
            names[params["guid"]] = "socket%d" % (len(names) + 1)
            assert message["guid"] == page.guid, "a socket is a child of its page: %r" % message
            heard.append((names[params["guid"]], "__create__", params["initializer"]))
        elif method == "webSocket" and message["guid"] == page.guid:
            heard.append(("page", "webSocket", names[params["webSocket"]["guid"]]))
        elif message.get("guid") in names:
            heard.append((names[message["guid"]], method, params))
        elif method in ("request", "response", "requestFinished", "requestFailed"):
            heard.append(("context", method, None))
    return heard


def opened(page, wsid, url, frame=None, request="H1"):
    """The events of a socket that opens, in the engine's order."""
    frame = frame or page.frame.frame_id
    engine(page, "Page.webSocketCreated", frameId=frame, wsid=wsid, requestURL=url)
    engine(page, "Page.webSocketOpened", frameId=frame, requestId=request, wsid=wsid, effectiveURL=url)


def frame_event(page, kind, wsid, opcode, data, frame=None):
    engine(page, "Page.webSocketFrame" + kind, frameId=frame or page.frame.frame_id, wsid=wsid, opcode=opcode, data=data)


def closed(page, wsid, error="", frame=None):
    engine(page, "Page.webSocketClosed", frameId=frame or page.frame.frame_id, wsid=wsid, error=error)


def test_an_open_socket_is_told_with_its_frames_and_its_close(browser):
    page, sent = page_of(browser)
    engine(page, "Page.webSocketCreated", frameId=page.frame.frame_id, wsid="1", requestURL="ws://example.test/x?q=1#part")
    assert told(sent, page) == [], "a socket is told when it opens, not when it is made"
    engine(page, "Page.webSocketOpened", frameId=page.frame.frame_id, requestId="H1", wsid="1", effectiveURL="ws://example.test/x?q=1")
    frame_event(page, "Sent", "1", 1, "hello")
    frame_event(page, "Received", "1", 2, "AAEC")
    closed(page, "1")
    frame_event(page, "Received", "1", 1, "late")
    closed(page, "1")
    assert told(sent, page) == [
        ("socket1", "__create__", {"url": "ws://example.test/x?q=1"}),
        ("page", "webSocket", "socket1"),
        ("socket1", "frameSent", {"opcode": 1, "data": "hello"}),
        ("socket1", "frameReceived", {"opcode": 2, "data": "AAEC"}),
        ("socket1", "close", {}),
    ]


def test_a_socket_that_fails_before_it_opens_is_told_with_its_error(browser):
    page, sent = page_of(browser)
    engine(page, "Page.webSocketCreated", frameId=page.frame.frame_id, wsid="1", requestURL="ws://example.test/refused")
    closed(page, "1", error="CLOSE_ABNORMAL")
    assert told(sent, page) == [
        ("socket1", "__create__", {"url": "ws://example.test/refused"}),
        ("page", "webSocket", "socket1"),
        ("socket1", "socketError", {"error": "CLOSE_ABNORMAL"}),
        ("socket1", "close", {}),
    ]


def test_a_socket_closed_before_it_opens_is_still_told(browser):
    page, sent = page_of(browser)
    engine(page, "Page.webSocketCreated", frameId=page.frame.frame_id, wsid="1", requestURL="ws://example.test/gone")
    closed(page, "1")
    assert [(who, what) for who, what, _ in told(sent, page)] == [
        ("socket1", "__create__"), ("page", "webSocket"), ("socket1", "close")]


def test_two_frames_keep_their_sockets_apart(browser):
    page, sent = page_of(browser)
    opened(page, "1", "ws://example.test/main")
    opened(page, "1", "ws://other.test/child", frame="child", request="H2")
    frame_event(page, "Received", "1", 1, "for the child", frame="child")
    closed(page, "1")
    frame_event(page, "Received", "1", 1, "still open", frame="child")
    assert [(who, what, params.get("data") or params.get("url") if isinstance(params, dict) else params)
            for who, what, params in told(sent, page)] == [
        ("socket1", "__create__", "ws://example.test/main"), ("page", "webSocket", "socket1"),
        ("socket2", "__create__", "ws://other.test/child"), ("page", "webSocket", "socket2"),
        ("socket2", "frameReceived", "for the child"), ("socket1", "close", None),
        ("socket2", "frameReceived", "still open"),
    ]


def test_a_new_document_of_the_page_ends_what_it_hears_of_its_sockets(browser):
    """`frames.ts` forgets the sockets on a new document of the main frame, never of a child."""
    page, sent = page_of(browser)
    opened(page, "1", "ws://example.test/main")
    engine(page, "Page.navigationCommitted", frameId="child", navigationId="n1", url="http://other.test/", name="")
    frame_event(page, "Received", "1", 1, "after the child's")
    engine(page, "Page.navigationCommitted", frameId=page.frame.frame_id, navigationId="n2", url="http://example.test/", name="")
    frame_event(page, "Received", "1", 1, "after the page's")
    closed(page, "1")
    assert [params.get("data") for _, what, params in told(sent, page) if what == "frameReceived"] == ["after the child's"]
    assert [what for _, what, _ in told(sent, page)][-1] == "frameReceived", "nothing of a forgotten socket, not even its close"


def handshake(page, request_id, url):
    engine(page, "Network.requestWillBeSent", requestId=request_id, url=url, method="GET", headers=[], frameId=page.frame.frame_id,
           navigationId=None, cause="TYPE_WEBSOCKET", isIntercepted=False)


def answer(page, request_id, status, reason):
    engine(page, "Network.responseReceived", requestId=request_id, status=status, statusText=reason, headers=[])


def test_a_handshake_is_not_a_request_of_the_page(browser):
    page, sent = page_of(browser)
    handshake(page, "H1", "http://example.test/x")
    answer(page, "H1", 101, "Switching Protocols")
    engine(page, "Network.requestFinished", requestId="H1", protocolVersion="http/1.1")
    handshake(page, "H2", "http://example.test/down")
    engine(page, "Network.requestFailed", requestId="H2", errorCode="NS_ERROR_CONNECTION_REFUSED")
    assert told(sent, page) == []
    assert list(page._request_log) == [], "`page.requests()` holds no handshake"


#: how a refused handshake ends: Playwright's own Firefox (151) finishes it, our engine (Firefox 159) fails it
_REFUSED_ENDS = [("Network.requestFinished", {"protocolVersion": "http/1.1"}),
                 ("Network.requestFailed", {"errorCode": "NS_ERROR_WEBSOCKET_CONNECTION_REFUSED"})]


@pytest.mark.parametrize("end, said", _REFUSED_ENDS, ids=["finished", "failed"])
def test_a_handshake_the_server_refuses_is_a_socket_with_its_error(browser, end, said):
    """`ffPage.ts` `_onWebSocketRequestFinished`: a status of 400 or more makes a socket of the handshake. Its scheme is `ws` for https too:
    the parsed protocol keeps its colon there, so the comparison with `https` is never true."""
    page, sent = page_of(browser)
    handshake(page, "H1", "https://example.test:8443/x?y=1")
    answer(page, "H1", 403, "Forbidden")
    engine(page, end, requestId="H1", **said)
    assert told(sent, page) == [
        ("socket1", "__create__", {"url": "ws://example.test:8443/x?y=1"}),
        ("page", "webSocket", "socket1"),
        ("socket1", "socketError", {"error": "Forbidden: 403"}),
        ("socket1", "close", {}),
    ]
    assert list(page._request_log) == []


def test_a_request_that_is_not_a_handshake_is_still_told(browser):
    page, sent = page_of(browser)
    engine(page, "Network.requestWillBeSent", requestId="R1", url="http://example.test/a", method="GET", headers=[],
           frameId=page.frame.frame_id, navigationId=None, cause="TYPE_FETCH", isIntercepted=False)
    answer(page, "R1", 200, "OK")
    engine(page, "Network.requestFinished", requestId="R1", protocolVersion="http/1.1")
    assert [what for _, what, _ in told(sent, page)] == ["request", "response", "requestFinished"]
