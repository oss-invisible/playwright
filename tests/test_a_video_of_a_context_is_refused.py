"""`record_video_dir` is refused by name instead of being taken and forgotten, and a refusal points at a page a user can open.

THE KNOWN-BAD INPUT. `new_context(record_video_dir=...)`, `new_page` with it and `launch_persistent_context` with it succeeded, no video was
ever written, `page.video` was None and nothing said why: the server never read `recordVideo`. The engine has no video encoder, which is why
`screencast.start(path=...)` is refused, and the same option one level up is refused with the same decision. Stock Playwright writes the
video; here the refusal is the declared difference (`docs/differences-from-playwright.md`).

The sentences of a refusal named an internal document (`32-stacco-da-playwright.md`) that no user has. They name the public page.

No browser: the dispatchers are built the way `test_a_selector_engine_of_the_callers_is_refused.py` builds them.
"""
from __future__ import annotations

import asyncio
import types
from pathlib import Path

import pytest

from invisible_core.juggler.connection import EventListeners
from invisible_playwright._juggler import perimeter
from invisible_playwright._juggler.dispatcher import ProtocolException
from invisible_playwright._juggler.server import BrowserDispatcher, BrowserTypeDispatcher, Server
from invisible_playwright._pw._impl._browser_type import BrowserType
from _browser_census import closes_with_the_test

pytestmark = pytest.mark.unit

PAGE = "https://github.com/oss-invisible/playwright/wiki/differences-from-playwright"


class _Connection(EventListeners):
    def __init__(self):
        super().__init__()
        closes_with_the_test(self)
        self.sent = []

    def startup_send(self, method, params=None):
        return self.send(method, params, timeout=None)

    def send(self, method, params=None, session=None, timeout=30):
        self.sent.append((method, params))
        return {"browserContextId": "CTX"}


def _browser():
    conn = _Connection()
    browser = BrowserDispatcher(Server(), None, conn, "151.0")
    conn.sent.clear()
    return browser, conn


def _video(tmp_path):
    return {"dir": str(tmp_path), "size": {"width": 800, "height": 600}}


def _sentence():
    return perimeter.REFUSED_PARAMETERS[("new_context", "recordVideo")]


@pytest.mark.parametrize("operation", ["op_new_context", "op_new_page"])
def test_a_context_with_a_video_is_refused_and_no_context_is_left(tmp_path, operation):
    browser, conn = _browser()
    with pytest.raises(ProtocolException) as refused:
        getattr(browser, operation)({"recordVideo": _video(tmp_path)})
    assert str(refused.value) == _sentence()
    assert browser.contexts == []
    assert conn.sent[-1] == ("Browser.removeBrowserContext", {"browserContextId": "CTX"})


def test_a_persistent_context_with_a_video_is_refused_before_the_browser_starts(tmp_path, monkeypatch):
    launched = []

    def launch(self, params):
        launched.append(params)
        raise AssertionError("a browser was launched for a call that is refused")

    monkeypatch.setattr(BrowserTypeDispatcher, "op_launch", launch)
    with pytest.raises(ProtocolException) as refused:
        BrowserTypeDispatcher(Server()).op_launch_persistent({"userDataDir": str(tmp_path), "recordVideo": _video(tmp_path)})
    assert str(refused.value) == _sentence()
    assert launched == []


def test_the_client_sends_the_directory_and_the_size_under_the_name_the_server_refuses(tmp_path):
    params = {"recordVideoDir": str(tmp_path), "recordVideoSize": {"width": 800, "height": 600}}
    selectors = types.SimpleNamespace(_selector_engines=[], _test_id_attribute_name="data-testid")
    client = types.SimpleNamespace(_playwright=types.SimpleNamespace(selectors=selectors))
    asyncio.run(BrowserType._prepare_browser_context_params(client, params))
    assert params["recordVideo"] == {"dir": Path(tmp_path).absolute(), "size": {"width": 800, "height": 600}}
    assert not [name for name in params if name.startswith("recordVideo") and name != "recordVideo"]


def test_a_refusal_points_at_the_public_page():
    assert perimeter.refusal("fetch").endswith("See " + PAGE)


def test_no_sentence_of_the_server_names_an_internal_document():
    package = Path(perimeter.__file__).parent
    assert [path.name for path in sorted(package.glob("*.py")) if "32-stacco" in path.read_text(encoding="utf-8")] == []


_SIZE_ALONE = {"recordVideoSize": {"width": 800, "height": 600}}


@pytest.mark.parametrize("operation", ["op_new_context", "op_new_page"])
def test_a_context_with_only_the_size_of_a_video_is_refused(operation):
    browser, conn = _browser()
    with pytest.raises(ProtocolException) as refused:
        getattr(browser, operation)(dict(_SIZE_ALONE))
    assert str(refused.value) == _sentence()
    assert browser.contexts == []


def test_a_persistent_context_with_only_the_size_of_a_video_is_refused(tmp_path, monkeypatch):
    launched = []

    def launch(self, params):
        launched.append(params)
        raise AssertionError("a browser was launched for a call that is refused")

    monkeypatch.setattr(BrowserTypeDispatcher, "op_launch", launch)
    with pytest.raises(ProtocolException) as refused:
        BrowserTypeDispatcher(Server()).op_launch_persistent(dict(_SIZE_ALONE, userDataDir=str(tmp_path)))
    assert str(refused.value) == _sentence()
    assert launched == []
