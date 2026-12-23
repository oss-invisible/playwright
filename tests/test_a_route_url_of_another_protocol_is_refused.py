"""A route that sends a request on to a URL of another protocol is refused before the engine hears of it: `file:` for an `http:` request took
the whole browser down. The sentence is stock Playwright's, and the route stays unanswered. No browser.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import RouteDispatcher

pytestmark = pytest.mark.unit


def _route(url="http://site.test/a"):
    route = RouteDispatcher.__new__(RouteDispatcher)
    route.sent = []
    route.answered = False
    route.overrides = []
    route.request = SimpleNamespace(url=url, overridden=route.overrides.append)
    route._send = lambda command, params: route.sent.append((command, params))
    return route


@pytest.mark.parametrize("op,url", [
    ("op_continue", "file:///etc/hosts"), ("op_continue", "https://site.test/a"), ("op_redirect", "file:///etc/hosts"),
    ("op_redirect", "data:text/plain,a")])
def test_another_protocol_is_refused_and_nothing_reaches_the_engine(op, url):
    route = _route()
    with pytest.raises(ProtocolException) as refused:
        getattr(route, op)({"url": url})
    assert "New URL must have same protocol as overridden URL" in str(refused.value)
    assert route.sent == []
    assert route.overrides == [], "a refused URL is not the request's"


@pytest.mark.parametrize("op,url", [
    ("op_continue", "http://other.test/b"), ("op_redirect", "http://other.test/b"), ("op_redirect", "https://site.test/a")])
def test_an_http_url_goes_to_the_engine(op, url):
    route = _route()
    getattr(route, op)({"url": url})
    assert [params["url"] for _command, params in route.sent] == [url]
