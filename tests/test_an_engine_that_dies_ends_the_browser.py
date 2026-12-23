"""An engine that dies ends the browser: the client is told, and nothing that waits keeps waiting.

NO BROWSER HERE: the real `BrowserDispatcher` over a scripted Juggler connection that ends the way a dead engine ends it,
`announce_closed()`, with no detach and no reply.

The fault: nothing listened for the end of the connection on the browser's side, so `browser.on("disconnected")` never fired and
`download.path()` never returned. The order and the text are stock Playwright's (`Browser._didClose`: pages close, contexts close,
`disconnected`; a download under way fails with the target-closed text).
"""
from __future__ import annotations

import pytest

from invisible_playwright._juggler import remote
from invisible_playwright._juggler.server import (
    ArtifactDispatcher, BrowserContextDispatcher, BrowserDispatcher,
    LocalUtilsDispatcher)
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

TEXT = "Target page, context or browser has been closed"


class Served:
    def __init__(self, dispatcher):
        self.server = remote._SharedServer()
        self.sent = []
        self.server.send_up = self.sent.append
        LocalUtilsDispatcher(self.server)
        self.conn = ScriptedJuggler()
        self.browser = dispatcher(self.server, remote.SharedBrowserType(self.server), self.conn, "firefox/1")

    def command(self, guid, method, **params):
        return self.server.handle({"guid": guid, "method": method, "params": params})

    def context_with_a_page(self):
        context = self.server.object(self.command(self.browser.guid, "newContext")["context"]["guid"])
        page = self.server.object(self.command(context.guid, "newPage", pageNumber=0)["page"]["guid"])
        return context, page

    def download(self, context, uuid="u1"):
        artifact = ArtifactDispatcher(self.server, context, uuid, "nowhere")
        self.browser._artifacts[uuid] = artifact
        return artifact

    def closes(self):
        return [m["guid"] for m in self.sent if m["method"] == "close"]


@pytest.fixture(params=[BrowserDispatcher, remote.SharedBrowserDispatcher], ids=["launched", "served"])
def served(request):
    made = Served(request.param)
    yield made
    made.server.shutdown()


def test_the_client_is_told_the_page_the_context_and_the_browser_closed_in_that_order(served):
    context, page = served.context_with_a_page()
    served.conn.announce_closed()
    assert served.closes() == [page.guid, context.guid, served.browser.guid]


def test_a_persistent_context_closes_with_the_engine_too(served):
    context = BrowserContextDispatcher(served.server, served.browser, {}, None)
    served.browser.contexts.append(context)
    served.conn.announce_closed()
    assert served.closes() == [context.guid, served.browser.guid]


def test_a_download_under_way_fails_with_the_text_of_stock(served):
    context, _page = served.context_with_a_page()
    artifact = served.download(context)
    served.conn.announce_closed()
    assert artifact.finished.is_set() and artifact.error == TEXT


def test_a_download_already_finished_keeps_its_end(served):
    context, _page = served.context_with_a_page()
    artifact = served.download(context)
    artifact.report_finished(None)
    served.conn.announce_closed()
    assert artifact.error is None


def test_a_close_of_the_browser_and_the_end_of_the_engine_announce_it_once():
    made = Served(BrowserDispatcher)
    try:
        context, page = made.context_with_a_page()
        # `op_close` ends the connection itself, and a real one then fires its close listeners
        made.conn.close = made.conn.announce_closed
        made.command(made.browser.guid, "close")
        made.conn.announce_closed()
        assert made.closes() == [page.guid, context.guid, made.browser.guid]
    finally:
        made.server.shutdown()
