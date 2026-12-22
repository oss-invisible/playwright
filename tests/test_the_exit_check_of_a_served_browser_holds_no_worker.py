"""The check of the exit before `newPage` and `newContext` measures through the proxy, up to 20 s. A served browser answers with eight
workers for all its clients, so that check is part of the work of the answer (`dispatcher.PREPARE`), not of the worker that took the command."""
import itertools
import threading

from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import Dispatcher, Server

GUARD_S = 10.0


class _Maker(Dispatcher):
    TYPE = "Maker"
    METHODS = {"newPage": "op_new_page"}

    def op_new_page(self, params):
        return {"pageNumber": params["pageNumber"]}


class _Client:
    alive = True

    def __init__(self):
        self.replies, self.answered = [], threading.Event()

    def post_message(self, message):
        self.replies.append(message)
        self.answered.set()


def test_the_worker_of_a_new_page_is_free_while_the_exit_is_checked():
    server = Server()
    client = _Client()
    server.send_up = lambda message: None
    maker = _Maker(server, None, {})
    endpoint = remote.RemoteEndpoint.__new__(remote.RemoteEndpoint)
    endpoint.server, endpoint._pages = server, itertools.count(7)
    endpoint.browser = type("Other", (), {"guid": "browser@0"})()
    checking, release = threading.Event(), threading.Event()

    def follow_exit():
        checking.set()
        release.wait(GUARD_S)

    endpoint._follow_exit = follow_exit
    worker = threading.Thread(target=endpoint._answer, args=(client, {"id": 1, "guid": maker.guid, "method": "newPage", "params": {}}), daemon=True)
    try:
        worker.start()
        assert checking.wait(GUARD_S), "the exit was not checked"
        worker.join(GUARD_S / 2)
        assert not worker.is_alive(), "the worker is held by the check of the exit"
        assert not client.answered.is_set(), "newPage was answered before the check ended"
        release.set()
        assert client.answered.wait(GUARD_S), "newPage was never answered"
    finally:
        release.set()
        server.shutdown()
    assert client.replies[-1]["result"] == {"pageNumber": 7}
