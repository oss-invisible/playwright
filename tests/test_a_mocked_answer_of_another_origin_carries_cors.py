"""`route.fulfill()` of a request made from another origin: Playwright's server adds the three CORS headers by itself
(`_maybeAddCorsHeaders`), so a mock is read by the page that asked. No browser: the command that reaches the engine is what is read.
"""
from __future__ import annotations

import pytest

from invisible_playwright._juggler import server as srv

pytestmark = pytest.mark.unit

ADDED = [
    {"name": "access-control-allow-origin", "value": "http://app.test"},
    {"name": "access-control-allow-credentials", "value": "true"},
    {"name": "vary", "value": "Origin"},
]
OWN = {"name": "content-type", "value": "text/plain"}


def _sent_headers(url, request_headers, answer_headers):
    """The `headers` of `Network.fulfillInterceptedRequest` for a route held on `url`."""
    sent = []

    class Page:
        def send(self, command, params):
            sent.append((command, params))

    request = object.__new__(srv.RequestDispatcher)
    request.page, request.request_id, request.url = Page(), "r1", url
    request._headers = srv._pack_headers([{"name": n, "value": v} for n, v in request_headers.items()])
    route = object.__new__(srv.RouteDispatcher)
    route.request, route.answered, route.dispose = request, False, lambda: None
    route.op_fulfill({"status": 200, "headers": answer_headers, "body": "mocked"})
    (command, params), = sent
    assert command == "Network.fulfillInterceptedRequest"
    return params["headers"]


def test_an_answer_to_another_origin_gets_the_three_headers_after_its_own():
    assert _sent_headers("http://api.test/x", {"Origin": "http://app.test"}, [OWN]) == [OWN, *ADDED]


def test_an_answer_with_no_header_of_its_own_gets_them_too():
    assert _sent_headers("https://api.test/x", {"origin": "http://app.test"}, None) == ADDED


def test_another_port_is_another_origin():
    headers = _sent_headers("http://app.test:81/x", {"Origin": "http://app.test"}, [])
    assert headers == ADDED


@pytest.mark.parametrize("url, request_headers, answer_headers", [
    ("http://app.test/x", {"Origin": "http://app.test"}, [OWN]),                       # the same origin
    ("http://user:pw@app.test/x", {"Origin": "http://app.test"}, [OWN]),               # credentials are no part of an origin
    ("http://api.test/x", {"Accept": "*/*"}, [OWN]),                                   # no Origin: not a cross-origin read
    ("http://api.test/x", {"Origin": "http://app.test"},                               # the caller's own word stays alone
     [{"name": "access-control-allow-origin", "value": "*"}]),
    ("moz-extension://abc/x", {"Origin": "http://app.test"}, [OWN]),                   # not http
])
def test_any_other_answer_goes_as_it_was_written(url, request_headers, answer_headers):
    assert _sent_headers(url, request_headers, answer_headers) == answer_headers
