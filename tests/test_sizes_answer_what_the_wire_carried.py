"""`Request.sizes()` answers what the wire carried, not four zeros.

Juggler's `Network.requestFinished` carries the sizes the engine measured:
`transferSize` and `encodedBodySize` are typed as numbers in its protocol.
The stub answered zeros for all four fields, which a caller adding up a
bandwidth or a cost budget cannot tell from an empty exchange - a plausible
value instead of an answer, the failure mode `wrapper-01` forbids.

Firefox does not measure header bytes, so Playwright's server computes them:
the request line is 4 bytes of separators plus the method, the URL pathname
and 8 for the HTTP version; every header is `len(name) + len(value) + 4`; the
response line adds 8 for the version, 3 for the code, the status text and a
closing 2. The same arithmetic stands here (upstream `network.ts`).
"""
from __future__ import annotations

import base64

import pytest

import test_a_closed_context_leaves_nothing_in_the_registry as _registry
import test_a_request_and_a_response_are_light as _light

#: the fixture of the other module, under its own name
browser = _registry.browser
page_of = _light.page_of
HEADERS = _light.HEADERS

pytestmark = pytest.mark.unit


def headers_bytes(headers) -> int:
    return sum(len(h["name"]) + len(h["value"]) + 4 for h in headers)


def request_line(method: str, path: str, headers) -> int:
    return 4 + len(method) + len(path) + 8 + headers_bytes(headers)


def status_line(status_text: str, headers) -> int:
    return 4 + 8 + 3 + len(status_text) + headers_bytes(headers) + 2


def traffic(page, n, finished, post=None):
    """The light test's traffic, with the sizes Juggler sends on requestFinished."""
    conn = page.conn
    rid = "R%d" % n
    request = {"requestId": rid, "url": "https://example.com/%d" % n,
               "method": "POST" if post else "GET",
               "headers": HEADERS, "frameId": None, "navigationId": None,
               "resourceType": "Script"}
    if post:
        request["postData"] = post
    conn.dispatch_event("Network.requestWillBeSent", request, page.session)
    conn.dispatch_event("Network.responseReceived", {
        "requestId": rid, "status": 200, "statusText": "OK", "headers": HEADERS,
        "remoteIPAddress": "93.184.216.34", "remotePort": 443,
        "securityDetails": None}, page.session)
    conn.dispatch_event("Network.requestFinished", dict({"requestId": rid}, **finished),
                        page.session)
    return page._request_log[-1]


def test_a_finished_request_answers_the_sizes_the_engine_measured(browser):
    page = page_of(browser)[1]
    request = traffic(page, 1, {"protocolVersion": "h2", "transferSize": 1234,
                                "encodedBodySize": 987})
    assert request.response.op_sizes({}) == {
        "sizes": {"requestBodySize": 0,
                  "requestHeadersSize": request_line("GET", "/1", HEADERS),
                  "responseBodySize": 987,
                  "responseHeadersSize": status_line("OK", HEADERS),
                  "transferSize": 1234}}


def test_without_the_engine_sizes_the_body_falls_back_to_content_length(browser):
    """`transferSize` and `encodedBodySize` only arrive on requestFinished; a
    response asked about earlier reads Content-Length, as upstream does."""
    page = page_of(browser)[1]
    headers = HEADERS + [{"name": "Content-Length", "value": "1250"}]
    conn = page.conn
    request = {"requestId": "R1", "url": "https://example.com/a",
               "method": "GET", "headers": headers,
               "frameId": None, "navigationId": None, "resourceType": "Script"}
    conn.dispatch_event("Network.requestWillBeSent", request, page.session)
    conn.dispatch_event("Network.responseReceived", {
        "requestId": "R1", "status": 200, "statusText": "OK", "headers": headers,
        "remoteIPAddress": "93.184.216.34", "remotePort": 443,
        "securityDetails": None}, page.session)
    finished = page._request_log[-1]
    sizes = finished.response.op_sizes({})["sizes"]
    assert sizes["responseBodySize"] == 1250
    assert sizes["transferSize"] == status_line("OK", headers) + 1250
    assert sizes["requestBodySize"] == 0


def test_a_post_body_counts_by_its_decoded_bytes(browser):
    page = page_of(browser)[1]
    body = b"x" * 40
    request = traffic(page, 2, {"transferSize": 512, "encodedBodySize": 40,
                                "protocolVersion": "h2"},
                      post=base64.b64encode(body).decode())
    assert request.response.op_sizes({})["sizes"]["requestBodySize"] == 40
