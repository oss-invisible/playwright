"""The files a context downloaded go when the context closes, as with Playwright.

Playwright's server removes a context's downloads once the context is closed (`server/browserContext.ts`, `_deleteAllDownloads`); this
server kept them in one folder per context under a root that only the END OF THE SESSION removed, so a program that opens and closes
contexts for hours kept every file it ever downloaded (found by the bench of long sessions: 23 to 25 files left for 25 contexts, 0 stock).

NO BROWSER HERE: the real dispatchers over the scripted Juggler connection of the census of closed contexts; a download is the two events
the engine sends and the file it writes in the folder the context was given.

Known-bad input: the server before this change -> every test here is red (the folder stays, and a late save copies the file).
"""
from __future__ import annotations

import os
import shutil
import threading
import warnings

import pytest

from invisible_playwright._juggler import server as juggler_server
from invisible_playwright._juggler import remote
from invisible_playwright._juggler.dispatcher import TargetClosedError
from invisible_playwright._juggler.server import LocalUtilsDispatcher
from test_a_closed_context_leaves_nothing_in_the_registry import ScriptedJuggler

pytestmark = pytest.mark.unit

BODY = b"downloaded" * 64


@pytest.fixture
def browser():
    server = remote._SharedServer()
    browser_type = remote.SharedBrowserType(server)
    LocalUtilsDispatcher(server)
    yield remote.SharedBrowserDispatcher(server, browser_type, ScriptedJuggler(), "firefox/1")
    server.shutdown()


def _context(browser):
    server = browser.server
    return server.object(server.handle({"guid": browser.guid, "method": "newContext", "params": {}})["context"]["guid"])


def _download(browser, context, uuid, *, finished=True):
    """What the engine does for one download: the announcement, the file in the context's folder, the end."""
    folder = browser._downloads_dir(context.context_id)
    browser._on_download_created({"uuid": uuid, "browserContextId": context.context_id, "pageTargetId": None,
                                  "url": "http://x/f", "suggestedFileName": "f.bin"})
    path = os.path.join(folder, uuid)
    with open(path, "wb") as out:
        out.write(BODY)
    if finished:
        browser._on_download_finished({"uuid": uuid})
    return browser._artifacts[uuid], path


def _close(browser, context):
    browser.server.handle({"guid": context.guid, "method": "close", "params": {}})


def test_the_downloads_of_a_context_go_when_it_closes_and_only_its_own(browser):
    closed, kept = _context(browser), _context(browser)
    _, gone = _download(browser, closed, "one")
    _, unfinished = _download(browser, closed, "two", finished=False)
    _, stays = _download(browser, kept, "three")
    _close(browser, closed)
    assert not os.path.exists(gone) and not os.path.exists(unfinished)
    assert not os.path.exists(os.path.dirname(gone))
    assert os.path.exists(stays)
    assert os.path.isdir(browser._downloads_root)


def test_a_save_in_course_ends_before_the_file_goes(browser, tmp_path, monkeypatch):
    context = _context(browser)
    artifact, path = _download(browser, context, "slow")
    copying, go_on = threading.Event(), threading.Event()
    real_copy = shutil.copyfile

    def slow_copy(source, target):
        copying.set()
        assert go_on.wait(30)
        return real_copy(source, target)

    monkeypatch.setattr(shutil, "copyfile", slow_copy)
    target = str(tmp_path / "saved.bin")
    failures = []

    def save():
        try:
            artifact.op_save_as({"path": target})
        except Exception as exc:  # judged below, on the test's thread
            failures.append(exc)

    saving = threading.Thread(target=save, daemon=True)
    saving.start()
    assert copying.wait(30)
    closing = threading.Thread(target=_close, args=(browser, context), daemon=True)
    closing.start()
    closing.join(1)
    held = closing.is_alive(), os.path.exists(path)
    go_on.set()
    saving.join(30)
    closing.join(30)
    assert held == (True, True), "the close did not wait for the save"
    assert failures == []
    with open(target, "rb") as saved:
        assert saved.read() == BODY
    assert not os.path.exists(path)


def test_a_save_asked_after_the_close_is_refused_as_a_closed_target(browser, tmp_path):
    context = _context(browser)
    artifact, _ = _download(browser, context, "late")
    _close(browser, context)
    for ask in (lambda: artifact.op_save_as({"path": str(tmp_path / "x")}), lambda: artifact.op_save_as_stream({})):
        with pytest.raises(juggler_server.ProtocolException, match="Target page, context or browser has been closed"):
            ask()


def test_what_a_client_asks_of_a_download_after_the_close_is_answered_as_a_closed_target(browser):
    context = _context(browser)
    artifact, _ = _download(browser, context, "asked")
    _close(browser, context)
    for method in ("pathAfterFinished", "saveAsStream", "failure"):
        with pytest.raises(TargetClosedError, match="Target page, context or browser has been closed"):
            browser.server.handle({"guid": artifact.guid, "method": method, "params": {}})


def test_an_open_stream_does_not_keep_the_file(browser):
    context = _context(browser)
    artifact, path = _download(browser, context, "streamed")
    stream = browser.server.object(artifact.op_save_as_stream({})["stream"]["guid"])
    _close(browser, context)
    assert stream._file.closed
    assert not os.path.exists(path)


def test_a_folder_that_does_not_go_is_said_at_the_close_after_and_the_close_returns(browser, monkeypatch):
    stuck, next_one = _context(browser), _context(browser)
    _, path = _download(browser, stuck, "stuck")
    monkeypatch.setattr(shutil, "rmtree", lambda folder, ignore_errors=False: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _close(browser, stuck)
    assert stuck.disposed and os.path.exists(path)
    with pytest.warns(RuntimeWarning, match="downloads of a closed context were not all removed"):
        _close(browser, next_one)
    assert next_one.disposed


def test_a_folder_that_goes_at_the_close_after_is_never_said(browser, monkeypatch):
    busy, next_one = _context(browser), _context(browser)
    _, path = _download(browser, busy, "busy")
    real_rmtree = shutil.rmtree
    monkeypatch.setattr(shutil, "rmtree", lambda folder, ignore_errors=False: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        _close(browser, busy)
        monkeypatch.setattr(shutil, "rmtree", real_rmtree)
        _close(browser, next_one)
    assert not os.path.exists(os.path.dirname(path))
