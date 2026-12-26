"""`goto` resolves its address against the context's `baseURL` ([B342]).

Until this, `baseURL` was read nowhere in the server, and
`page.goto("/empty.html")` in a context created with a base failed with
"Invalid url /empty.html", where Playwright navigates to the base's
`/empty.html`. Playwright's server resolves it in `goto` with
`new URL(given, base).toString()`, keeping the given text when that throws;
this server resolves it with the same expression, run by the engine in the
utility world, so the parser that resolves the address is the parser that
navigates to it. After it, `localhost...` and `127.0.0.1...` typed with no
scheme are http addresses (`helper.completeUserURL`).

The wiring is checked here with the dispatcher's own two methods and nothing
else real. The expression is checked by running it next to Playwright's own
function under Node's WHATWG URL, on the cases where URL resolution has edges:
the two must agree on every one. No browser is involved.
"""
from __future__ import annotations

import json

import pytest

from _node import node_test, run_node
from invisible_playwright._juggler.server import FrameDispatcher


class _Injected:
    def __init__(self):
        self.calls = []

    def call(self, frame_id, declaration, *arguments, **options):
        self.calls.append((frame_id, declaration, arguments))
        return "http://resolved.test/"


class _Page:
    def __init__(self, options):
        self.context = type("Context", (), {"options": options})()
        self.injected = _Injected()

    def navigation_response(self, navigation_id):
        return None


class _Lifecycle:
    def __init__(self):
        self.urls = []

    def goto(self, url, **options):
        self.urls.append(url)
        return {"navigationId": "n"}


class _Frame:
    """What `_navigation_url` and `op_goto` read, around the real methods."""

    _navigation_url = FrameDispatcher._navigation_url
    op_goto = FrameDispatcher.op_goto

    def __init__(self, options):
        self.page = _Page(options)
        self.frame_id = "frame"
        self.lifecycle = _Lifecycle()

    @property
    def injected(self):
        return self.page.injected

    def _timeout(self, params):
        return 30.0


def test_without_a_base_the_address_is_left_alone():
    frame = _Frame({})
    frame.op_goto({"url": "/empty.html"})
    assert frame.lifecycle.urls == ["/empty.html"]
    assert frame.page.injected.calls == []


def test_with_a_base_goto_navigates_to_the_resolved_address():
    frame = _Frame({"baseURL": "http://localhost:8000/sub/"})
    frame.op_goto({"url": "/empty.html"})
    assert frame.lifecycle.urls == ["http://resolved.test/"]
    [(frame_id, _, arguments)] = frame.page.injected.calls
    assert frame_id == "frame"
    assert arguments == ("/empty.html", "http://localhost:8000/sub/")


@pytest.mark.parametrize("given, navigated", [
    ("localhost:3000", "http://localhost:3000"),
    ("127.0.0.1:8000/p?q=1", "http://127.0.0.1:8000/p?q=1"),
    ("localhost", "http://localhost"),
    ("http://localhost:3000/", "http://localhost:3000/"),
    ("example.test", "example.test"),
    ("about:blank", "about:blank"),
])
def test_an_address_of_this_machine_with_no_scheme_is_an_http_one(given, navigated):
    """`helper.completeUserURL` of Playwright's server: without it `goto("localhost:3000")` failed, the engine reading `localhost` as a scheme."""
    frame = _Frame({})
    frame.op_goto({"url": given})
    assert frame.lifecycle.urls == [navigated]


def test_the_address_is_completed_after_the_base_has_resolved_it():
    """`new URL("localhost:3000", base)` is the address as given, `localhost` being a scheme to it: the order is the base first."""
    frame = _Frame({"baseURL": "http://base.test/"})
    frame.page.injected.call = lambda frame_id, declaration, given, base: given
    frame.op_goto({"url": "localhost:3000"})
    assert frame.lifecycle.urls == ["http://localhost:3000"]


#: Playwright 1.61.0's own resolution (packages/isomorphic/urlMatch.ts,
#: `resolveBaseURL` as `constructURLBasedOnBaseURL` uses it), verbatim.
PLAYWRIGHT = """
function resolveBaseURL(baseURL, givenURL) {
  try {
    const url2 = new URL(givenURL, baseURL);
    const resolved = url2.toString();
    const caseInsensitivePrefix = url2.origin;
    return { resolved, caseInsensitivePart: caseInsensitivePrefix };
  } catch (e) {
    return { resolved: givenURL };
  }
}
"""

CASES = [
    ("/empty.html", "http://localhost:8000/sub/page"),
    ("empty.html", "http://localhost:8000/sub/page"),
    ("./a/../b", "http://localhost:8000/sub/"),
    ("../../../x", "http://localhost:8000/a/b"),
    ("?q=1", "http://localhost:8000/p?old=2"),
    ("#frag", "http://localhost:8000/p"),
    ("//other.test/p", "https://localhost:8000/"),
    ("https://absolute.test/y", "http://localhost:8000/"),
    ("/p%20q", "http://LOCALHOST:8000"),
    ("/x", "not a url"),
    ("data:text/html,hi", "http://localhost:8000/"),
    ("", "http://localhost:8000/dir/file?x#y"),
]


@node_test
def test_the_expression_resolves_exactly_as_playwright_does():
    frame = _Frame({"baseURL": "http://localhost:8000/"})
    frame._navigation_url("/x")
    [(_, declaration, _)] = frame.page.injected.calls
    script = PLAYWRIGHT + (
        "const ours = %s;\n"
        "const cases = %s;\n"
        "console.log(JSON.stringify(cases.map(([given, base]) =>"
        " [ours(null, given, base), resolveBaseURL(base, given).resolved])));\n"
        % (declaration, json.dumps(CASES)))
    out = run_node(script)
    results = json.loads(out)
    assert len(results) == len(CASES)
    for (given, base), (ours, theirs) in zip(CASES, results):
        assert ours == theirs, (given, base, ours, theirs)
