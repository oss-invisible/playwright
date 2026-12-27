"""The two roads of the network of a page, compared in the shadow mode of the tap (juggler/nettap/ of the engine).

With the pref ``juggler.nettap.shadowFile`` JavaScript does everything as without the tap, and the pipe of the browser writes in that
file each message it sends to the client (``S``, a tab, the JSON) and each record of the tap (``T``). The tap is right when its records
are the messages JavaScript sends, text for text and in the same place: ``compare`` puts the records where the tap wrote them in place
of JavaScript's messages of the same requests, and the two lists have to be one.

The requests the tap leaves to JavaScript have no record: the requests of a page with a route. A request with no record that is not
one of them is a request the tap said nothing of.

A document is compared like any request, but for its place. JavaScript holds the request of a navigation the page starts until the
commit of the document it comes from (PageHandler._handleNetworkEvent), and the shadow mode writes a record as it happens. Without the
shadow mode the record of a document goes through PageHandler, which gives it that same place.

One difference is declared (F474): the parts of a ``multipart/x-mixed-replace`` response. Those requests are taken out of both lists
and counted.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

#: The messages of the network the client gets (juggler/protocol/Protocol.js).
EVENTS = ("Network.requestWillBeSent", "Network.responseReceived", "Network.requestFinished", "Network.requestFailed")

_CONTEXT = 3
_WIDTH = 600


@dataclass
class Line:
    source: str
    text: str
    #: ``(sessionId, requestId)`` for a message of the network, None for every other.
    request: tuple | None
    method: str | None
    params: dict


@dataclass
class Report:
    problems: list = field(default_factory=list)
    #: Requests the tap wrote records of.
    tapped: int = 0
    #: Requests JavaScript told the client of and the tap leaves to it.
    left: int = 0
    #: Requests of multipart responses (F474), taken out of both lists.
    multipart: int = 0
    records: int = 0
    #: The URL of each request the tap wrote records of.
    urls: list = field(default_factory=list)

    def __str__(self):
        head = "%d requests of the tap (%d records), %d left to JavaScript, %d multipart" % (
            self.tapped, self.records, self.left, self.multipart)
        return "\n".join([head] + self.problems)


def parse(data: str) -> list:
    lines = []
    for number, raw in enumerate(data.split("\n"), 1):
        if not raw:
            continue
        source, tab, text = raw.partition("\t")
        if not tab or source not in ("S", "T"):
            raise ValueError("line %d of the shadow file has no source: %r" % (number, raw[:200]))
        message = json.loads(text)
        method = message.get("method")
        params = message.get("params") or {}
        request = (message.get("sessionId"), params.get("requestId")) if method in EVENTS else None
        lines.append(Line(source, text, request, method, params))
    return lines


def _multipart(line: Line) -> bool:
    if line.method != "Network.responseReceived":
        return False
    return any(header.get("name", "").lower() == "content-type"
               and header.get("value", "").strip().lower().startswith("multipart/x-mixed-replace")
               for header in line.params.get("headers", []))


def _left_to_javascript(lines: list, routed) -> set:
    """The requests of JavaScript's road: a request a route holds, the ones whose address the caller says were asked under
    a route (``routed``), and the hops of a redirect of either."""
    left = set()
    for line in lines:
        if line.source != "S" or line.method != "Network.requestWillBeSent":
            continue
        session, params = line.request[0], line.params
        if params.get("isIntercepted") or (session, params.get("redirectedFrom")) in left or routed(params.get("url", "")):
            left.add(line.request)
    return left


def _documents(lines: list) -> set:
    """The requests of the load of a document, each hop of it: JavaScript tells them with the id of the navigation."""
    return {line.request for line in lines
            if line.source == "S" and line.method == "Network.requestWillBeSent" and line.params.get("navigationId")}


def _url(lines: list, request: tuple) -> str:
    for line in lines:
        if line.request == request and line.method == "Network.requestWillBeSent":
            return line.params.get("url", "?")
    return "? (no requestWillBeSent)"


def _short(text: str) -> str:
    return text if len(text) <= _WIDTH else text[:_WIDTH] + "... (%d characters)" % len(text)


def _fields(said: str, recorded: str) -> str:
    """Where two messages of one request differ."""
    a, b = json.loads(said), json.loads(recorded)
    out = []
    for key in sorted(set(a) | set(b) - {"params"}):
        if key != "params" and a.get(key) != b.get(key):
            out.append("%s: JavaScript %r, the tap %r" % (key, a.get(key), b.get(key)))
    x, y = a.get("params", {}), b.get("params", {})
    for key in sorted(set(x) | set(y)):
        if key not in x or key not in y or x[key] != y[key]:
            out.append("%s: JavaScript %s, the tap %s" % (key, _short(json.dumps(x.get(key, "<absent>"))), _short(json.dumps(y.get(key, "<absent>")))))
    return "; ".join(out) or "the same values, another text: JavaScript %s, the tap %s" % (_short(said), _short(recorded))


def compare(data: str, routed=lambda url: False) -> Report:
    lines = parse(data)
    report = Report()
    declared = {line.request for line in lines if line.request and _multipart(line)}
    report.multipart = len(declared)
    lines = [line for line in lines if line.request not in declared]
    tapped = {line.request for line in lines if line.source == "T"}
    for line in lines:
        if line.source == "T" and line.request is None:
            report.problems.append("the tap wrote a message that is not of the network: %s" % _short(line.text))
    report.tapped = len(tapped)
    report.records = sum(line.source == "T" for line in lines)
    report.urls = sorted(_url(lines, request) for request in tapped)

    said, recorded = {}, {}
    for line in lines:
        if line.request:
            (said if line.source == "S" else recorded).setdefault(line.request, []).append(line)
    left = _left_to_javascript(lines, routed)
    for request in said:
        if request not in tapped:
            if request in left:
                report.left += 1
            else:
                report.problems.append("the tap said nothing of %s: JavaScript told %s" % (
                    _url(lines, request), ", ".join(line.method for line in said[request])))

    contents_differ = False
    for request in sorted(tapped, key=str):
        js, tap = said.get(request, []), recorded.get(request, [])
        if [line.text for line in js] == [line.text for line in tap]:
            continue
        contents_differ = True
        names = "%s: JavaScript told %s; the tap %s" % (
            _url(lines, request), ", ".join(line.method[8:] for line in js) or "nothing", ", ".join(line.method[8:] for line in tap))
        by_method = {line.method: line for line in js}
        differences = ["%s {%s}" % (line.method[8:], _fields(by_method[line.method].text, line.text))
                       for line in tap if line.method in by_method and by_method[line.method].text != line.text]
        report.problems.append("another message for %s%s" % (names, ". " + " ".join(differences) if differences else ""))

    unplaced = _documents(lines) & tapped
    placed = [line for line in lines if line.request not in unplaced]
    old = [line for line in placed if line.source == "S"]
    new = [line for line in placed if line.source == "T" or line.request not in tapped]
    if not contents_differ and [line.text for line in old] != [line.text for line in new]:
        at = next((i for i, (a, b) in enumerate(zip(old, new)) if a.text != b.text), min(len(old), len(new)))
        window = lambda side: "\n".join("    %s %s" % (line.source, _short(line.text)) for line in side[max(0, at - _CONTEXT): at + _CONTEXT + 1])
        report.problems.append("another place, from message %d of %d\n  JavaScript:\n%s\n  with the tap:\n%s" % (
            at, len(old), window(old), window(new)))
    return report
