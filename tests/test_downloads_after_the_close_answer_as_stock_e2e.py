"""What a download answers, and what stays on disk, after its context closed: ours and Playwright's own Firefox, in the same run.

Playwright removes a context's downloads once the context is closed; `path()`, `save_as()` and `failure()` then answer that the target is
closed. The same steps on both browsers, a finished download and one the server still holds (the browser may be writing it), judged by
what stock does: the file gone, and each answer the same. One number is Firefox's and not stock's: Firefox writes a download in the
browser's temporary folder and moves it whole into the client's, so the client's folder never holds a file half written, and none is
left beside the finished one or in the temporary folder.

Known-bad input: the server before the downloads went with their context -> our file is still on disk after the close.
"""
from __future__ import annotations

import os
import re
import tempfile
import time
import warnings

import pytest

from _persona_live import stock_playwright
from _popup_geometry import in_a_thread_of_its_own
import _reference_profile
from test_download_is_intercepted_e2e import BODY, _serve_held

pytestmark = pytest.mark.e2e


def _answer(ask):
    try:
        return "answered %s" % type(ask()).__name__
    except Exception as exc:
        # The first line, without the client's own prefix of the call ("Download.save_as: ").
        return "refused: " + re.sub(r"^[A-Za-z]+\.\w+: ", "", str(exc).strip().splitlines()[0])


def _partial(temporary):
    """The partial files Firefox holds in the browser's temporary folder."""
    return sorted(path.name for path in temporary.rglob("*.part"))


def _being_written(folder, temporary=None):
    """Waits for the file of the held download to be on disk, so the close comes while it is being written: beside the finished one
    in ``folder``, where stock writes it, or as a partial file in the browser's ``temporary`` folder, where Firefox writes one."""
    deadline = time.monotonic() + 30
    while len(os.listdir(folder)) < 2 and not (temporary and _partial(temporary)):
        assert time.monotonic() < deadline, "the held download never reached the disk: %s" % os.listdir(folder)
        time.sleep(0.05)


def _temporary_of_the_browser(tmp_path, monkeypatch):
    """A folder to look at for the temporary files of the browser launched after this: the session makes the browser's temporary
    folder inside this process's own (core ``SessionFiles``), which Python reads once and keeps."""
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    return temporary


def _steps(context, url, target, before_close=None):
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
    folder = os.path.dirname(path)
    if before_close is not None:
        before_close(folder)
    context.close()
    return {
        "the file was there": before,
        "the file is left": os.path.exists(path),
        "files left beside it": len(os.listdir(folder)) if os.path.isdir(folder) else 0,
        "path": _answer(quick.path),
        "save_as": _answer(lambda: quick.save_as(target)),
        "failure": _answer(quick.failure),
        "path of the held one": _answer(held.path),
    }, folder


def _on_stock(target, before_close=None, profile=None):
    """The same steps on stock: a context of a browser, or with ``profile`` the persistent context that is the browser."""
    srv, url, release = _serve_held()
    try:
        with stock_playwright()() as p:
            if profile is not None:
                context = p.firefox.launch_persistent_context(profile, accept_downloads=True, firefox_user_prefs=_reference_profile.prefs())
                return _steps(context, url, target, before_close)[0]
            browser = p.firefox.launch(firefox_user_prefs=_reference_profile.prefs())
            try:
                return _steps(browser.new_context(accept_downloads=True), url, target, before_close)[0]
            finally:
                browser.close()
    finally:
        release.set()
        srv.shutdown()


@pytest.mark.parametrize("persistent", [False, True], ids=["new_context", "persistent_context"])
def test_the_downloads_go_with_their_context_as_on_stock(firefox_binary, tmp_path, monkeypatch, persistent):
    from invisible_playwright import InvisiblePlaywright

    stock_profile = str(tmp_path / "stock-profile") if persistent else None
    stock = in_a_thread_of_its_own(lambda: _on_stock(str(tmp_path / "stock.bin"), _being_written, profile=stock_profile))
    temporary = _temporary_of_the_browser(tmp_path, monkeypatch)
    srv, url, release = _serve_held()
    try:
        launch = {"profile_dir": tmp_path / "profile"} if persistent else {}
        with InvisiblePlaywright(seed=4261, binary_path=firefox_binary, headless=True, **launch) as running:
            context = running if persistent else running.new_context(accept_downloads=True)
            ours, folder = _steps(context, url, str(tmp_path / "ours.bin"), lambda folder: _being_written(folder, temporary))
            # Looked at while the session is still running: its end removes the root whatever the close did.
            left = os.listdir(folder) if os.path.exists(folder) else None
            partial = _partial(temporary)
    finally:
        release.set()
        srv.shutdown()
    assert ours == {**stock, "files left beside it": 0}, "ours %r, stock %r" % (ours, stock)
    assert left is None, "the folder of the closed context is left: %s" % left
    assert partial == [], "Firefox's partial file is left after the close"


def test_a_context_closed_while_a_download_is_in_progress_ends_as_on_stock(firefox_binary, tmp_path, monkeypatch):
    from invisible_playwright import InvisiblePlaywright

    stock = in_a_thread_of_its_own(lambda: _on_stock(str(tmp_path / "stock.bin"), _being_written))
    temporary = _temporary_of_the_browser(tmp_path, monkeypatch)
    srv, url, release = _serve_held()
    try:
        with InvisiblePlaywright(seed=4261, binary_path=firefox_binary, headless=True) as running:
            with warnings.catch_warnings(record=True) as said:
                warnings.simplefilter("always")
                ours, folder = _steps(running.new_context(accept_downloads=True), url, str(tmp_path / "ours.bin"),
                                      lambda folder: _being_written(folder, temporary))
            left = os.listdir(folder) if os.path.exists(folder) else None
            partial = _partial(temporary)
    finally:
        release.set()
        srv.shutdown()
    assert ours == {**stock, "files left beside it": 0}, "ours %r, stock %r" % (ours, stock)
    assert left is None, "the folder of the closed context is left: %s" % left
    assert partial == [], "Firefox's partial file is left after the close"
    assert [str(w.message) for w in said if "downloads of a closed context" in str(w.message)] == []
