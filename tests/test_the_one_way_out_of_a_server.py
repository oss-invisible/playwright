"""Every message of a server leaves by one point (`way_out.WayOut`), events and replies of every transport, and a place taken there holds back
what is sent after it in the same lane (a page, or a context with its pages) until it is closed. No browser and no socket: the objects a message
names are registry entries that say which page is theirs and what they lie within, which is all the exit asks of them."""

from __future__ import annotations

import ast
import contextvars
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler import dispatcher, remote, transport
from invisible_playwright._juggler.way_out import ANSWERING, Answer, Lanes, WayOut

ONE = Lanes(frozenset({"page@1"}))
TWO = Lanes(frozenset({"page@2"}))
BOTH = Lanes(ONE.own | TWO.own)


class _Way:
    """A `WayOut` whose messages say their own lanes, and the names of what has left it."""

    def __init__(self) -> None:
        self.way = WayOut(lambda message, about: message["pages"])
        self.left: list = []

    def send(self, name: str, pages) -> None:
        self.way.send(lambda message: self.left.append(message["name"]), {"name": name, "pages": pages})


def test_with_no_place_taken_a_message_leaves_as_it_is_handed_in_and_nothing_asks_what_it_says():
    def asked(message, about):
        raise AssertionError("asked the pages of a message with no place taken")

    way, left = WayOut(asked), []
    way.send(left.append, {"name": "first"})
    way.send(left.append, {"name": "second"}, "page@1")
    assert left == [{"name": "first"}, {"name": "second"}]


def test_a_place_holds_back_its_page_and_no_other_and_what_is_put_in_it_leaves_first():
    out = _Way()
    place = out.way.take(ONE)
    out.send("held", ONE)
    out.send("another page", TWO)
    assert out.left == ["another page"]
    with place.filling():
        out.send("put in the place", ONE)
        assert out.left == ["another page"]
    assert out.left == ["another page", "put in the place", "held"]
    out.send("after", ONE)
    assert out.left[-1] == "after"


def test_a_message_whose_lanes_cannot_be_told_waits_for_every_place_and_what_is_sent_after_it_waits_for_it():
    out = _Way()
    place = out.way.take(ONE)
    out.send("no page", None)
    out.send("another page", TWO)
    assert out.left == []
    place.close()
    assert out.left == ["no page", "another page"]


def test_a_message_of_two_pages_waits_for_the_place_of_either_and_holds_both():
    out = _Way()
    place = out.way.take(TWO)
    out.send("of both", BOTH)
    out.send("of the first", ONE)
    assert out.left == []
    place.close()
    assert out.left == ["of both", "of the first"]


def test_places_of_one_page_leave_in_the_order_they_were_taken_and_places_of_two_pages_do_not_wait():
    out = _Way()
    first, second, other = out.way.take(ONE), out.way.take(ONE), out.way.take(TWO)
    with other.filling():
        out.send("other page", TWO)
    assert out.left == ["other page"]
    with second.filling():
        out.send("second", ONE)
    assert out.left == ["other page"]
    with first.filling():
        out.send("first", ONE)
    assert out.left == ["other page", "first", "second"]


def test_a_place_whose_filler_raises_is_closed_and_keeps_what_was_put_in_it():
    out = _Way()
    place = out.way.take(ONE)
    out.send("held", ONE)
    with pytest.raises(RuntimeError):
        with place.filling():
            out.send("put before the error", ONE)
            raise RuntimeError("the filler")
    assert out.left == ["put before the error", "held"]


def test_what_another_thread_sends_while_a_place_is_filled_is_behind_it():
    out = _Way()
    place = out.way.take(ONE)
    with place.filling():
        other = threading.Thread(target=out.send, args=("another thread's", ONE))
        other.start()
        other.join()
        out.send("the filler's", ONE)
    assert out.left == ["the filler's", "another thread's"]


def test_a_place_closed_by_another_thread_while_it_is_filled_loses_nothing():
    out = _Way()
    place = out.way.take(ONE)
    with place.filling():
        out.send("put in the place", ONE)
        other = threading.Thread(target=place.close)
        other.start()
        other.join()
        assert out.left == ["put in the place"]
        out.send("after the close", ONE)
        assert out.left == ["put in the place", "after the close"]
    place.close()
    assert out.left == ["put in the place", "after the close"]


def _object(server, guid: str, kind: str, parent=None, page=None):
    obj = SimpleNamespace(guid=guid, TYPE=kind, parent=parent)
    obj.ending_page = (lambda: obj) if kind == "Page" else (lambda: page)
    server._objects[guid] = obj
    return obj


def _tree(server):
    """A browser with two contexts, two pages in the first and one in the second."""
    browser = _object(server, "browser@1", "Browser")
    first = _object(server, "browser-context@1", "BrowserContext", browser)
    second = _object(server, "browser-context@2", "BrowserContext", browser)
    return SimpleNamespace(browser=browser, first=first, second=second,
                           one=_object(server, "page@1", "Page", first),
                           two=_object(server, "page@2", "Page", second),
                           sibling=_object(server, "page@3", "Page", first))


def _served_to(server):
    sent: list = []
    server.attach(SimpleNamespace(emit_message=sent.append))
    return sent


def _named(sent):
    return [(message.get("guid"), message.get("method")) for message in sent]


def _event(server, guid: str, method: str, params=None) -> None:
    server.send_up({"guid": guid, "method": method, "params": params or {}})


def _close_answered_by_the_engine(server, of, said_behind, *ends):
    """What a `close` of `of` says after the engine answered its command: the reply's place is taken there, `said_behind` is what the
    reading thread says next (queued behind the place), `ends` what the call then says of what it closed, and its reply."""
    answer = Answer(server.way_out, lambda: server.lanes_of(of))
    token = ANSWERING.set(answer)
    try:
        answer.answered(answer.writing())
        for guid, method, *params in said_behind:
            contextvars.Context().run(_event, server, guid, method, *params)     # said by no call: not into the place
        for guid, method in ends:
            _event(server, guid, method)
        answer.say(lambda: server.send_up({"id": 1}))
    finally:
        ANSWERING.reset(token)


@pytest.mark.parametrize("ended, behind", [
    ("browser-context@1", ("page@1", "frameNavigated")),
    ("browser-context@1", ("browser-context@1", "request", {"page": {"guid": "page@1"}})),
    ("page@1", ("page@1", "frameNavigated")),
], ids=["a context, a page of it", "a context, its own event", "a page"])
@pytest.mark.parametrize("method", ["close", "__dispose__"])
def test_the_end_of_an_object_overtakes_nothing_said_of_it_while_it_lived(method, ended, behind):
    """A call holds its place from where the engine answered it, and what it says goes into that place. The reading thread has said
    something of what is closing since, so it is queued behind: the `close` and the `__dispose__` do not go into the place, ahead of
    it, or the client is told of an object it has just dropped."""
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    of = tree.first if ended.startswith("browser-context") else tree.one
    _close_answered_by_the_engine(server, of, [behind], (ended, method))
    assert [message.get("method") or "reply" for message in sent] == [behind[1], method, "reply"]


@pytest.mark.parametrize("ended, behind", [
    ("handle@1", ("page@1", "frameNavigated")),
    ("page@1", ("page@3", "frameNavigated")),
], ids=["a handle of the page", "another page of its context"])
def test_the_end_of_an_object_nothing_behind_is_about_keeps_the_place_of_its_reply(ended, behind):
    """What is queued behind is not about what ends: the end and the reply leave where the engine answered, ahead of it."""
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    _object(server, "handle@1", "ElementHandle", tree.one, page=tree.one)
    _close_answered_by_the_engine(server, tree.first, [behind], (ended, "__dispose__"))
    assert [message.get("method") or "reply" for message in sent] == ["__dispose__", "reply", behind[1]]


def test_a_server_reads_the_lanes_of_a_message_from_the_objects_it_names():
    server = dispatcher.Server()
    tree = _tree(server)
    _object(server, "request@1", "Request", tree.one, page=tree.one)
    request, second = {"guid": "request@1"}, {"guid": "page@2"}

    def own(message, about=None):
        return server._lanes_of(message, server.callee(about)).own

    first = "browser-context@1"
    assert own({"guid": "page@1", "method": "close", "params": {}}) == ONE.own
    assert own({"guid": first, "method": "request", "params": {"request": request}}) == ONE.own
    assert own({"guid": first, "method": "page", "params": {"page": second}}) == TWO.own
    assert own({"guid": first, "method": "__create__", "params": {"type": "Request", "guid": "request@1", "initializer": {}}}) == ONE.own
    assert own({"guid": "page@1", "method": "popup", "params": {"page": second}}) == BOTH.own
    assert own({"id": 1, "result": {"pages": [second]}}, first) == TWO.own
    assert own({"id": 2}, "page@1") == ONE.own
    assert own({"guid": first, "method": "close", "params": {}}) == {first}
    assert own({"id": 3, "result": {"value": {"guid": "page@1", "other": 1}}}, first) == {first}
    assert own({"guid": first, "method": "__adopt__", "params": {"guid": "request@1"}}) == ONE.own
    # What a call returns is not read below its top: the cost of a message does not grow with the value in it.
    assert own({"id": 4, "result": {"value": {"a": [second], "id": 1}}}, "page@1") == ONE.own
    # A message of the browser or above has no lane of its own, but for the end of the browser.
    assert own({"id": 5}, "browser@1") == frozenset()
    assert own({"guid": "", "method": "__create__", "params": {"type": "Playwright", "guid": "Playwright", "initializer": {}}}) == frozenset()
    assert own({"guid": "browser@1", "method": "__dispose__", "params": {}}) == {"browser@1"}
    assert server._lanes_of({"guid": "page@1", "method": "close", "params": {}}, None).within == {first, "browser@1"}
    assert server.strangers == 0


def test_a_place_in_one_context_holds_neither_a_new_context_nor_a_page_of_another_and_holds_the_close_of_its_own():
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    place = server.way_out.take(server.lanes_of(tree.one))
    _object(server, "browser-context@3", "BrowserContext", tree.browser)
    _event(server, "browser@1", "__create__", {"type": "BrowserContext", "guid": "browser-context@3", "initializer": {}})
    _event(server, "page@2", "frameNavigated")
    _event(server, "page@3", "frameNavigated")
    passed = [("browser@1", "__create__"), ("page@2", "frameNavigated"), ("page@3", "frameNavigated")]
    assert _named(sent) == passed
    _event(server, "browser-context@1", "close")
    _event(server, "browser-context@1", "__dispose__")
    assert _named(sent) == passed
    place.close()
    assert _named(sent) == passed + [("browser-context@1", "close"), ("browser-context@1", "__dispose__")]


def test_what_a_context_says_holds_its_pages_and_no_page_of_another_context():
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    place = server.way_out.take(server.lanes_of(tree.one))
    _event(server, "browser-context@1", "close")
    _event(server, "page@3", "frameNavigated")
    _event(server, "page@2", "frameNavigated")
    assert _named(sent) == [("page@2", "frameNavigated")]
    place.close()
    assert _named(sent) == [("page@2", "frameNavigated"), ("browser-context@1", "close"), ("page@3", "frameNavigated")]


def test_the_end_of_a_browser_waits_for_the_places_within_it_and_what_else_it_says_does_not():
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    _object(server, "browser@2", "Browser")
    place = server.way_out.take(server.lanes_of(tree.one))
    _event(server, "browser@1", "disconnected")
    _event(server, "browser@1", "__dispose__")
    _event(server, "browser@2", "__dispose__")
    assert _named(sent) == [("browser@1", "disconnected"), ("browser@2", "__dispose__")]
    place.close()
    assert _named(sent)[-1] == ("browser@1", "__dispose__")


def test_a_message_that_names_a_guid_never_registered_holds_back_every_lane_and_is_counted(every_message_has_its_lanes):
    server = dispatcher.Server()
    tree, sent = _tree(server), _served_to(server)
    place = server.way_out.take(server.lanes_of(tree.one))
    _event(server, "page@2", "popup", {"page": {"guid": "page@77"}})
    _event(server, "page@2", "frameNavigated")
    assert sent == [] and server.strangers == 1
    place.close()
    assert _named(sent) == [("page@2", "popup"), ("page@2", "frameNavigated")]
    del every_message_has_its_lanes[:]


def test_events_and_replies_of_the_in_process_transport_leave_by_the_way_out():
    server, sent = dispatcher.Server(), []
    one = _object(server, "page@1", "Page")
    pipe = transport.InProcessTransport.__new__(transport.InProcessTransport)
    pipe._server = server
    pipe.emit_message = sent.append
    server.attach(pipe)
    place = server.way_out.take(ONE)
    server.send_up({"guid": "page@1", "method": "close", "params": {}})
    pipe.reply(1, {"value": 1}, one)
    pipe.reply_error(2, RuntimeError("failed"), one)
    assert sent == []
    place.close()
    assert [message.get("method") or message["id"] for message in sent] == ["close", 1, 2]


@pytest.mark.parametrize("served", [False, True], ids=["in process", "served"])
def test_a_reply_keeps_the_page_of_its_object_when_the_call_ends_the_object(served):
    """A route continued, a dialog accepted, a handle disposed: the object is not there any more when the reply is sent. The reply waits
    for the place of its page, and for no other."""
    server, sent = dispatcher.Server(), []
    one = _object(server, "page@1", "Page")
    _object(server, "route@1", "Route", one, page=one)

    def handle(message):
        del server._objects[message["guid"]]

    server.handle = handle
    message = {"id": 1, "guid": "route@1", "method": "continue"}
    other, own = server.way_out.take(TWO), server.way_out.take(ONE)
    if served:
        endpoint = SimpleNamespace(server=server, _dispatch=lambda client, asked: server.handle(asked))
        endpoint._reply = lambda *args: remote.RemoteEndpoint._reply(endpoint, *args)
        remote.RemoteEndpoint._answer(endpoint, SimpleNamespace(post_message=sent.append), message)
    else:
        pipe = transport.InProcessTransport.__new__(transport.InProcessTransport)
        pipe._server = server
        pipe.emit_message = sent.append
        pipe._answer_message(message)
    assert sent == []
    own.close()
    assert sent == [{"id": 1}]
    other.close()


def test_events_and_replies_of_a_served_browser_leave_by_the_way_out_and_its_clients_are_named_when_they_are_sent():
    server, got, named = remote._SharedServer(), [], []
    one = _object(server, "page@1", "Page")
    client = SimpleNamespace(post_message=got.append)

    def targets(message):
        named.append(message["method"])
        return [client]

    endpoint = SimpleNamespace(server=server, _targets=targets)
    endpoint.route = lambda message: remote.RemoteEndpoint.route(endpoint, message)
    server.endpoint = endpoint
    place = server.way_out.take(ONE)
    server.send_up({"guid": "page@1", "method": "close", "params": {}})
    remote.RemoteEndpoint._reply(endpoint, client, 1, {"value": 1}, one)
    remote.RemoteEndpoint._reply_error(endpoint, client, 2, RuntimeError("failed"), one)
    assert got == [] and named == ["close"]
    place.close()
    assert [message.get("method") or message["id"] for message in got] == ["close", 1, 2]


# -- nothing goes round the way out ------------------------------------------------------------------------------------------------------
#: What hands a message to a client. Each is only given to `way_out.send`, or called by another of them.
SINKS = {"emit_message", "post_message", "_tell"}
ALSO_SINKS = {"dispatcher.py": {"_deliver"}}       # `Server._deliver`; the pages of `server.py` have a `_deliver` of their own
#: What lies beneath the sinks, reached only by the functions that are its own.
BENEATH = {"transport.py": {"on_message": {"emit_message"}},
           "remote.py": {"post": {"post_message"}, "_outbox": {"__init__", "post", "pump", "stop_pump"}}}


def _dotted(node) -> str:
    if isinstance(node, ast.Attribute):
        return _dotted(node.value) + "." + node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _ways_round(source: str, module: str):
    """The places of `source` that reach a client by another road than `way_out.send`, and how many deliveries it hands to it."""
    tree = ast.parse(source)
    sinks = SINKS | ALSO_SINKS.get(module, set())
    handed, sends = set(), 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _dotted(node.func).endswith("way_out.send") and node.args:
            sends += 1
            handed.update(ast.walk(node.args[0]))
    found = []

    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
        if name in sinks and node not in handed and function not in sinks:
            found.append("%s:%d %s in %s" % (module, node.lineno, name, function))
        allowed = BENEATH.get(module, {}).get(name) if isinstance(node, ast.Attribute) else None
        if allowed is not None and function not in allowed:
            found.append("%s:%d %s in %s" % (module, node.lineno, name, function))
        if isinstance(node, ast.Attribute) and _dotted(node).endswith("ws.send") and function != "pump":
            found.append("%s:%d ws.send in %s" % (module, node.lineno, function))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, None)
    return found, sends


def test_nothing_reaches_a_client_but_through_the_way_out():
    found, sends = [], 0
    for path in sorted(Path(dispatcher.__file__).parent.glob("*.py")):
        here, handed = _ways_round(path.read_text(encoding="utf-8"), path.name)
        found += here
        sends += handed
    assert found == []
    assert sends >= 8, "the rule reads the handovers it allows: %d seen" % sends


@pytest.mark.parametrize("module, source", [
    ("server.py", "def announce(self):\n    self.transport.emit_message({})\n"),
    ("remote.py", "def _initialize(self, client):\n    client.post_message({})\n"),
    ("remote.py", "def shortcut(client, text):\n    client.post(text)\n"),
    ("remote.py", "async def shortcut(client, text):\n    await client.ws.send(text)\n"),
    ("transport.py", "def reply(self, out):\n    self.on_message(out)\n"),
    ("dispatcher.py", "def send_up(self, message):\n    self._deliver(message)\n"),
], ids=["a sink called", "a client told directly", "a text queued", "the socket written", "the connection told", "the wrapper called"])
def test_the_rule_sees_each_road_round_the_way_out(module, source):
    assert len(_ways_round(source, module)[0]) == 1
