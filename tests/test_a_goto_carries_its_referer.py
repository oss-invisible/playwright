"""`goto(referer=...)` reaches the engine: the server read every parameter of `goto` but this one, so the page was asked for with no `Referer` and nobody said.

NO BROWSER HERE: the real `FrameDispatcher` over the scripted Juggler connection of `test_a_closed_context_leaves_nothing_in_the_registry.py`, stopped at
the command it writes. What the engine does with it, against stock Firefox, is the business of `test_a_goto_referer_reaches_the_server_as_on_stock_e2e.py`.

Playwright refuses a `referer` that differs from a `referer` of the PAGE's extra HTTP headers (`server/frames.ts`, `gotoImpl`); this product refuses
those headers on the page, so there is nothing to disagree with.
"""
from __future__ import annotations

import pytest

import test_a_closed_context_leaves_nothing_in_the_registry as _registry

#: the fixture of the other module, under its own name
browser = _registry.browser

pytestmark = pytest.mark.unit


class _Written(Exception):
    """The command reached the connection: nothing after it is under test."""


def navigations(browser, params):
    """The `Page.navigate` commands a `goto` of the main frame writes for `params`."""
    server = browser.server
    context = server.object(server.handle(
        {"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
    page = server.object(server.handle(
        {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 0}})["page"]["guid"])
    written = []

    def send_placed(method, command, **kwargs):
        written.append((method, command))
        raise _Written()

    page.conn.send_placed = send_placed
    with pytest.raises(_Written):
        page.frame.call("goto", dict(params, url="http://example.test/", timeout=1000))
    return [(method, {k: v for k, v in command.items() if k != "frameId"}) for method, command in written]


def test_the_referer_of_goto_is_the_referer_of_the_navigation(browser):
    assert navigations(browser, {"referer": "http://from.test/a?b=1"}) == [
        ("Page.navigate", {"url": "http://example.test/", "referer": "http://from.test/a?b=1"})]


def test_a_goto_with_no_referer_names_none(browser):
    assert navigations(browser, {}) == [("Page.navigate", {"url": "http://example.test/"})]
