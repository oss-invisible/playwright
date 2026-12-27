"""The comparison of the shadow mode of the tap (tests/_nettap_shadow.py): what it takes for the same, and what it reports."""
from __future__ import annotations

import json

import pytest

import _nettap_shadow

SESSION = "session-1"


def _event(method, request, **params):
    return json.dumps({"method": method, "params": dict(params, requestId=request), "sessionId": SESSION})


def _start(request, url="http://lab/a.js", **params):
    return _event("Network.requestWillBeSent", request, url=url, isIntercepted=False, **params)


def _response(request, status=200, headers=()):
    return _event("Network.responseReceived", request, status=status, headers=list(headers))


def _end(request):
    return _event("Network.requestFinished", request, transferSize=10)


OTHER = json.dumps({"method": "Page.eventFired", "params": {"name": "load"}, "sessionId": SESSION})


def _file(*lines):
    return "".join("%s\t%s\n" % (source, text) for source, text in lines)


def _both(text):
    return [("S", text), ("T", text)]


def test_the_records_of_the_tap_where_javascript_says_its_messages_are_one_list():
    report = _nettap_shadow.compare(_file(*_both(_start("1")), ("S", OTHER), *_both(_response("1")), *_both(_end("1"))))
    assert report.problems == []
    assert (report.tapped, report.records, report.left, report.multipart) == (1, 3, 0, 0)
    assert report.urls == ["http://lab/a.js"]


def test_the_record_of_the_tap_may_be_written_before_the_message_of_javascript():
    report = _nettap_shadow.compare(_file(("T", _start("1")), ("S", _start("1")), ("S", OTHER), ("T", _end("1")), ("S", _end("1"))))
    assert report.problems == []


def test_a_record_with_another_value_is_reported_with_the_field():
    report = _nettap_shadow.compare(_file(*_both(_start("1")), ("S", _response("1", 200)), ("T", _response("1", 304))))
    assert len(report.problems) == 1, report
    assert "another message for http://lab/a.js" in report.problems[0]
    assert "status: JavaScript 200, the tap 304" in report.problems[0]


def test_a_request_the_tap_says_nothing_of_is_reported():
    report = _nettap_shadow.compare(_file(("S", _start("1")), ("S", _end("1"))))
    assert report.problems == ["the tap said nothing of http://lab/a.js: JavaScript told Network.requestWillBeSent, Network.requestFinished"]


def test_a_record_of_a_message_javascript_does_not_say_is_reported():
    report = _nettap_shadow.compare(_file(*_both(_start("1")), ("T", _end("1"))))
    assert len(report.problems) == 1, report
    assert "JavaScript told requestWillBeSent; the tap requestWillBeSent, requestFinished" in report.problems[0]


def _held(request):
    return _start(request, url="http://lab/held").replace('"isIntercepted": false', '"isIntercepted": true')


@pytest.mark.parametrize("lines", [
    [("S", _held("1"))],
    [("S", _held("1")), ("S", _end("1")), ("S", _start("2", redirectedFrom="1")), ("S", _end("2"))],
], ids=["a request a route holds", "the hop of a request a route holds"])
def test_a_request_of_javascripts_road_has_no_record(lines):
    report = _nettap_shadow.compare(_file(*lines))
    assert report.problems == []
    assert report.left == len({json.loads(text)["params"]["requestId"] for _, text in lines})


def test_a_document_the_tap_says_nothing_of_is_reported():
    report = _nettap_shadow.compare(_file(("S", _start("1", navigationId="nav-1")), ("S", _end("1"))))
    assert report.problems == ["the tap said nothing of http://lab/a.js: JavaScript told Network.requestWillBeSent, Network.requestFinished"]


def test_a_document_is_compared_for_what_it_says_and_not_for_its_place():
    start, end = _start("1", navigationId="nav-1"), _end("1")
    report = _nettap_shadow.compare(_file(("T", start), ("S", OTHER), ("S", start), *_both(end)))
    assert report.problems == []
    assert (report.tapped, report.left) == (1, 0)
    other = _start("1", url="http://lab/b.js", navigationId="nav-1")
    report = _nettap_shadow.compare(_file(("T", other), ("S", OTHER), ("S", start), *_both(end)))
    assert len(report.problems) == 1, report
    assert report.problems[0].startswith("another message for http://lab/"), report


def test_a_record_in_another_place_is_reported():
    start, end = _start("1"), _end("1")
    report = _nettap_shadow.compare(_file(*_both(start), ("T", end), ("S", OTHER), ("S", end)))
    assert len(report.problems) == 1, report
    assert report.problems[0].startswith("another place, from message 1 of 3")


def test_two_requests_in_another_order_are_reported():
    report = _nettap_shadow.compare(_file(("S", _start("1")), ("S", _start("2")), ("T", _start("2")), ("T", _start("1"))))
    assert len(report.problems) == 1, report
    assert report.problems[0].startswith("another place, from message 0 of 2")


def test_the_parts_of_a_multipart_response_are_the_declared_difference_and_nothing_else_is():
    multipart = [{"name": "Content-Type", "value": "multipart/x-mixed-replace; boundary=frame"}]
    lines = [*_both(_start("1")), ("S", _response("1", headers=multipart)), ("T", _response("1", headers=multipart)),
             ("S", _end("1")), ("S", _end("1")), ("T", _end("1"))]
    report = _nettap_shadow.compare(_file(*lines))
    assert (report.problems, report.multipart, report.tapped) == ([], 1, 0)
    plain = [{"name": "Content-Type", "value": "multipart/mixed; boundary=frame"}]
    lines = [*_both(_start("1")), ("S", _response("1", headers=plain)), ("T", _response("1", headers=plain)),
             ("S", _end("1")), ("S", _end("1")), ("T", _end("1"))]
    report = _nettap_shadow.compare(_file(*lines))
    assert report.multipart == 0
    assert len(report.problems) == 1 and "another message for" in report.problems[0], report


def test_a_request_the_caller_says_was_asked_under_a_route_has_no_record():
    said = _file(("S", _start("1", url="http://lab/leaf?routed=3")), ("S", _end("1")))
    assert _nettap_shadow.compare(said, routed=lambda url: "routed=" in url).problems == []
    assert _nettap_shadow.compare(said).problems != []


def test_a_line_without_a_source_is_an_error():
    with pytest.raises(ValueError, match="no source"):
        _nettap_shadow.compare(OTHER + "\n")
