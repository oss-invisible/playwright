"""Every message of a server leaves by one point (`way_out.WayOut`), events and replies of every transport, and a place taken there holds back
what is sent after it for the same page until it is closed. No browser and no socket: the objects a message names are registry entries that say
which page is theirs, which is all the exit asks of them."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from invisible_playwright._juggler import dispatcher, remote, transport
from invisible_playwright._juggler.way_out import WayOut

ONE = frozenset({"page@1"})
TWO = frozenset({"page@2"})


class _Way:
    """A `WayOut` whose messages say their own pages, and the names of what has left it."""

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


def test_a_message_of_no_page_waits_for_every_place_and_what_is_sent_after_it_waits_for_it():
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
    out.send("of both", ONE | TWO)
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


def _page(server, guid: str):
    page = SimpleNamespace(guid=guid)
    page.ending_page = lambda: page
    server._objects[guid] = page
    return page


def test_a_server_reads_the_pages_of_a_message_from_the_objects_it_names():
    server = dispatcher.Server()
    one = _page(server, "page@1")
    _page(server, "page@2")
    server._objects["request@1"] = SimpleNamespace(ending_page=lambda: one)
    server._objects["context@1"] = SimpleNamespace(ending_page=lambda: None)
    pages = server._pages_of
    request, second = {"guid": "request@1"}, {"guid": "page@2"}
    assert pages({"guid": "page@1", "method": "close", "params": {}}, None) == ONE
    assert pages({"guid": "context@1", "method": "request", "params": {"request": request}}, None) == ONE
    assert pages({"guid": "context@1", "method": "page", "params": {"page": second}}, None) == TWO
    assert pages({"guid": "context@1", "method": "__create__",
                  "params": {"type": "Request", "guid": "request@1", "initializer": {}}}, None) == ONE
    assert pages({"guid": "page@1", "method": "popup", "params": {"page": second}}, None) == ONE | TWO
    assert pages({"id": 1, "result": {"pages": [second]}}, "context@1") == TWO
    assert pages({"id": 2}, "page@1") == ONE
    assert pages({"guid": "context@1", "method": "close", "params": {}}, None) is None
    assert pages({"id": 3, "result": {"value": {"guid": "page@1", "other": 1}}}, "context@1") is None
    assert pages({"guid": "context@1", "method": "__adopt__", "params": {"guid": "request@1"}}, None) == ONE
    # What a call returns is not read below its top: the cost of a message does not grow with the value in it.
    assert pages({"id": 4, "result": {"value": {"a": [second], "id": 1}}}, "page@1") == ONE


def test_events_and_replies_of_the_in_process_transport_leave_by_the_way_out():
    server, sent = dispatcher.Server(), []
    _page(server, "page@1")
    pipe = transport.InProcessTransport.__new__(transport.InProcessTransport)
    pipe._server = server
    pipe.emit_message = sent.append
    server.attach(pipe)
    place = server.way_out.take(ONE)
    server.send_up({"guid": "page@1", "method": "close", "params": {}})
    pipe.reply(1, {"value": 1}, "page@1")
    pipe.reply_error(2, RuntimeError("failed"), "page@1")
    assert sent == []
    place.close()
    assert [message.get("method") or message["id"] for message in sent] == ["close", 1, 2]


@pytest.mark.parametrize("served", [False, True], ids=["in process", "served"])
def test_a_reply_keeps_the_page_of_its_object_when_the_call_ends_the_object(served):
    """A route continued, a dialog accepted, a handle disposed: the object is not there any more when the reply is sent. A reply of no page
    would wait for every place, of every page."""
    server, sent = dispatcher.Server(), []
    one = _page(server, "page@1")
    server._objects["route@1"] = SimpleNamespace(ending_page=lambda: one)

    def handle(message):
        del server._objects[message["guid"]]

    server.handle = handle
    message = {"id": 1, "guid": "route@1", "method": "continue"}
    place = server.way_out.take(TWO)
    if served:
        endpoint = SimpleNamespace(server=server, _dispatch=lambda client, asked: server.handle(asked))
        endpoint._reply = lambda *args: remote.RemoteEndpoint._reply(endpoint, *args)
        remote.RemoteEndpoint._answer(endpoint, SimpleNamespace(post_message=sent.append), message)
    else:
        pipe = transport.InProcessTransport.__new__(transport.InProcessTransport)
        pipe._server = server
        pipe.emit_message = sent.append
        pipe._answer_message(message)
    assert sent == [{"id": 1}]
    place.close()


def test_events_and_replies_of_a_served_browser_leave_by_the_way_out_and_its_clients_are_named_when_they_are_sent():
    server, got, named = remote._SharedServer(), [], []
    _page(server, "page@1")
    client = SimpleNamespace(post_message=got.append)

    def targets(message):
        named.append(message["method"])
        return [client]

    endpoint = SimpleNamespace(server=server, _targets=targets)
    endpoint.route = lambda message: remote.RemoteEndpoint.route(endpoint, message)
    server.endpoint = endpoint
    place = server.way_out.take(ONE)
    server.send_up({"guid": "page@1", "method": "close", "params": {}})
    remote.RemoteEndpoint._reply(endpoint, client, 1, {"value": 1}, "page@1")
    remote.RemoteEndpoint._reply_error(endpoint, client, 2, RuntimeError("failed"), "page@1")
    assert got == [] and named == ["close"]
    place.close()
    assert [message.get("method") or message["id"] for message in got] == ["close", 1, 2]
