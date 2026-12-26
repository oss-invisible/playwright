"""`route.fulfill()` tells the page a status text, the one Playwright's server gives the status: the client sends none, and the answer went
out with an empty `response.statusText`. No browser: the command that reaches the engine is what is read.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from invisible_playwright._juggler import server as srv

pytestmark = pytest.mark.unit


def _sent_status_text(status):
    """The `statusText` of `Network.fulfillInterceptedRequest` for an answer of this status."""
    sent = []

    class Page:
        def send(self, command, params):
            sent.append((command, params))

    request = object.__new__(srv.RequestDispatcher)
    request.page, request.request_id, request.url = Page(), "r1", "http://app.test/x"
    request._headers = srv._pack_headers([])
    route = object.__new__(srv.RouteDispatcher)
    route.request, route.answered, route.dispose = request, False, lambda: None
    route.op_fulfill({"status": status, "headers": [], "body": "mocked"})
    (command, params), = sent
    assert command == "Network.fulfillInterceptedRequest"
    return params["statusText"]


@pytest.mark.parametrize("status, text", [(200, "OK"), (201, "Created"), (404, "Not Found"), (599, "Unknown")])
def test_a_mocked_answer_carries_the_text_of_its_status(status, text):
    assert _sent_status_text(status) == text


def test_the_table_is_the_one_of_the_installed_stock_driver():
    """A missing dev dependency is a red, never a skip."""
    import playwright

    from invisible_playwright._juggler.status_texts import STATUS_TEXTS

    bundle = (Path(playwright.__file__).parent / "driver" / "package" / "lib" / "coreBundle.js").read_text(encoding="utf-8")
    body = re.search(r"STATUS_TEXTS = \{(.*?)\};", bundle, re.S).group(1)
    stock = {int(code): text for code, text in re.findall(r'"(\d+)": "((?:[^"\\]|\\.)*)"', body)}
    assert stock and {int(code): text for code, text in STATUS_TEXTS.items()} == stock
