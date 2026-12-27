"""A request nobody listens for costs no message, and whoever listens later hears the rest of it.

As Playwright's server: `request`, `response`, `requestFinished` and `requestFailed` go up only for what the page or the context
subscribed to (`updateSubscription`), for a navigation, and for a request the client already knows. Sent for every request, they were
most of what a page with a hundred subresources waited for with no listener at all.

A request the client is told of late still says what happened to it: `responseEndTiming`, `failureText` and `finished` travel in the
`__create__`, since the event that said them is gone.

NO BROWSER HERE: the dispatchers over the scripted engine of `test_a_closed_context_leaves_nothing_in_the_registry`, and the client's
own `Request` and `Response` for what it reads out of an initializer.

Known-bad: with every request emitted, the first test fails; with the client reading neither `finished` nor `responseEndTiming` from
the initializer, the last one fails (the wait times out).
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import test_a_closed_context_leaves_nothing_in_the_registry as _registry
from invisible_playwright._pw._impl._network import Request, Response

#: the fixture of the other module, under its own name
browser = _registry.browser

pytestmark = pytest.mark.unit

HEADERS = [{"name": "Host", "value": "example.com"}]


def quiet_page(browser):
    """A context and its page that nobody listens to."""
    server = browser.server
    context = server.object(server.handle(
        {"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])
    return context, server.object(server.handle(
        {"guid": context.guid, "method": "newPage", "params": {"pageNumber": 0}})["page"]["guid"])


def listen(browser, target, *events):
    for event in events:
        browser.server.handle({"guid": target.guid, "method": "updateSubscription", "params": {"event": event, "enabled": True}})


def wire(browser):
    """Everything that goes up to the client from here on."""
    sent = []
    real = browser.server.send_up
    browser.server.send_up = lambda m: (sent.append(m), real(m))[1]
    return sent


def told(sent):
    """What went up about requests: the objects announced and the events."""
    out = []
    for message in sent:
        if message["method"] == "__create__" and message["params"]["type"] in ("Request", "Response"):
            out.append("new " + message["params"]["type"])
        elif message["method"] in ("request", "response", "requestFinished", "requestFailed"):
            out.append(message["method"])
    return out


def created(sent, kind):
    return [m["params"] for m in sent if m["method"] == "__create__" and m["params"]["type"] == kind]


def engine(page, event, rid, **params):
    page.conn.dispatch_event("Network." + event, {"requestId": rid, **params}, page.session)


def starts(page, rid, navigation=None):
    engine(page, "requestWillBeSent", rid, url="https://example.com/" + rid, method="GET", headers=HEADERS,
           frameId=None, navigationId=navigation, resourceType="Script")


def answers(page, rid):
    engine(page, "responseReceived", rid, status=200, statusText="OK", headers=HEADERS)


def finishes(page, rid):
    engine(page, "requestFinished", rid, protocolVersion="h2", responseEndTime=12.5)


def fails(page, rid):
    engine(page, "requestFailed", rid, errorCode="NS_ERROR_CONNECTION_REFUSED", responseEndTime=9.0)


def test_a_subresource_nobody_listens_for_costs_no_message(browser):
    context, page = quiet_page(browser)
    sent = wire(browser)
    starts(page, "R1")
    answers(page, "R1")
    finishes(page, "R1")
    starts(page, "R2")
    fails(page, "R2")
    assert told(sent) == []


def test_a_navigation_is_told_without_a_listener(browser):
    context, page = quiet_page(browser)
    sent = wire(browser)
    starts(page, "N1", navigation="nav1")
    answers(page, "N1")
    finishes(page, "N1")
    assert told(sent) == ["new Request", "request", "new Response", "response", "requestFinished"]


@pytest.mark.parametrize("on_the_page", [False, True])
def test_a_listener_added_after_a_request_started_hears_its_response_and_end(browser, on_the_page):
    context, page = quiet_page(browser)
    sent = wire(browser)
    starts(page, "R1")
    starts(page, "R2")
    listen(browser, page if on_the_page else context, "response", "requestFinished", "requestFailed")
    answers(page, "R1")
    finishes(page, "R1")
    fails(page, "R2")
    assert told(sent) == ["new Request", "new Response", "response", "requestFinished", "new Request", "requestFailed"]


def test_a_request_that_ended_unheard_is_announced_with_how_it_ended(browser):
    context, page = quiet_page(browser)
    starts(page, "R1")
    answers(page, "R1")
    finishes(page, "R1")
    starts(page, "R2")
    fails(page, "R2")
    done, failed = page._request_log
    sent = wire(browser)
    page.op_requests({})
    said = [c["initializer"] for c in created(sent, "Request")]
    assert [i["responseEndTiming"] for i in said] == [12.5, 9.0]
    assert [i.get("failureText") for i in said] == [None, "NS_ERROR_CONNECTION_REFUSED"]
    answer = done.op_response({})["response"]
    responses = created(sent, "Response")
    assert [r["guid"] for r in responses] == [answer["guid"]]
    assert responses[0]["initializer"]["finished"] is True
    assert failed.op_response({}) == {"response": None}


def test_a_request_of_a_closed_page_is_named_without_being_told(browser):
    context, page = quiet_page(browser)
    starts(page, "R1")
    request = page._request_log[-1]
    browser.server.handle({"guid": page.guid, "method": "close", "params": {}})
    sent = wire(browser)
    assert request.channel == {"guid": request.guid}
    assert sent == [] and request.disposed


@pytest.mark.parametrize("failure", [None, "NS_ERROR_CONNECTION_REFUSED"])
def test_the_client_reads_how_a_request_ended_out_of_its_announcement(failure):
    async def read():
        connection = SimpleNamespace(_loop=asyncio.get_running_loop(), _dispatcher_fiber=None, _objects={})
        ended = {"responseEndTiming": 12.5, **({"failureText": failure} if failure else {})}
        request = Request(connection, "Request", "request@1", {
            "url": "https://example.com/", "method": "GET", "headers": HEADERS, "isNavigationRequest": False,
            "resourceType": "script", **ended})
        assert request.failure == failure
        assert request.timing["responseEnd"] == 12.5
        if failure:
            return
        timing = {name: -1 for name in ("startTime", "domainLookupStart", "domainLookupEnd", "connectStart",
                                        "secureConnectionStart", "connectEnd", "requestStart", "responseStart")}
        response = Response(connection, "Response", "response@1", {
            "url": "https://example.com/", "status": 200, "statusText": "OK", "headers": HEADERS,
            "request": request._channel, "fromServiceWorker": False, "timing": timing, "finished": True})
        await asyncio.wait_for(response.finished(), 1)

    asyncio.run(read())
