"""What a download answers, and what stays on disk, after its context closed: ours and Playwright's own Firefox, in the same run.

Playwright removes a context's downloads once the context is closed; `path()`, `save_as()` and `failure()` then answer that the target is
closed. The same steps on both browsers, a finished download and one the server still holds (the browser may be writing it), judged by
what stock does: the file gone, and each answer the same.

Known-bad input: the server before the downloads went with their context -> our file is still on disk after the close.
"""
from __future__ import annotations

import os
import re

import pytest

from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own
from test_download_is_intercepted_e2e import BODY, _serve_held

pytestmark = pytest.mark.e2e


def _answer(ask):
    try:
        return "answered %s" % type(ask()).__name__
    except Exception as exc:
        # The first line, without the client's own prefix of the call ("Download.save_as: ").
        return "refused: " + re.sub(r"^[A-Za-z]+\.\w+: ", "", str(exc).strip().splitlines()[0])


def _steps(context, url, target):
    """A finished download and a held one, the close, then every question the client can ask."""
    page = context.new_page()
    page.goto(url, timeout=30_000)
    with page.expect_download(timeout=30_000) as quick:
        page.click("#dl")
    quick = quick.value
    path = str(quick.path())
    with open(path, "rb") as file:
        before = file.read() == BODY
    with page.expect_download(timeout=30_000) as held:
        page.click("#slow")
    held = held.value
    context.close()
    folder = os.path.dirname(path)
    return {
        "the file was there": before,
        "the file is left": os.path.exists(path),
        "path": _answer(quick.path),
        "save_as": _answer(lambda: quick.save_as(target)),
        "failure": _answer(quick.failure),
        "path of the held one": _answer(held.path),
    }, folder


def _on_stock(target):
    srv, url, release = _serve_held()
    try:
        with stock_playwright()() as p:
            browser = p.firefox.launch()
            try:
                return _steps(browser.new_context(accept_downloads=True), url, target)[0]
            finally:
                browser.close()
    finally:
        release.set()
        srv.shutdown()


@pytest.mark.parametrize("persistent", [False, True], ids=["new_context", "persistent_context"])
def test_the_downloads_go_with_their_context_as_on_stock(firefox_binary, tmp_path, persistent):
    from invisible_playwright import InvisiblePlaywright

    stock = in_a_thread_of_its_own(lambda: _on_stock(str(tmp_path / "stock.bin")))
    srv, url, release = _serve_held()
    try:
        launch = {"profile_dir": tmp_path / "profile"} if persistent else {}
        with InvisiblePlaywright(seed=4261, binary_path=firefox_binary, headless=True, **launch) as running:
            context = running if persistent else running.new_context(accept_downloads=True)
            ours, folder = _steps(context, url, str(tmp_path / "ours.bin"))
            # Looked at while the session is still running: its end removes the root whatever the close did.
            assert not os.path.exists(folder), "the folder of the closed context is left: %s" % os.listdir(folder)
    finally:
        release.set()
        srv.shutdown()
    assert ours == stock, "ours %r, stock %r" % (ours, stock)
