"""A download holds no lock of the operating system of its own (F365).

Each artifact kept an `Event` and a `Lock` for as long as its context lived, two handles of Windows for every download, where Playwright's server keeps none:
sixteen pages with downloads counted +64 handles and stock +32 (the bench of the pages). One condition of the server serves every artifact now; what an artifact
keeps is a flag and a count of its readers.

NO BROWSER HERE: the real dispatchers over the scripted Juggler connection, a download is the two events the engine sends and the file it writes.

Known-bad input: the server before this change -> `test_no_download_keeps_a_lock_of_its_own` is red. The other tests hold what one condition shared by every
download must not change: the end of one is not the end of another, and a save of one holds no other back.
"""
from __future__ import annotations

import shutil
import threading

import pytest

from test_a_context_that_closes_takes_its_downloads import _context, _download, browser  # noqa: F401 - `browser` is the fixture

pytestmark = pytest.mark.unit

#: what costs a handle of Windows when it is made
LOCKS = (type(threading.Lock()), type(threading.RLock()), threading.Condition, threading.Event, threading.Semaphore)


def _in_a_thread(call):
    """`call` on a thread of its own, and the list its result lands in."""
    said = []
    thread = threading.Thread(target=lambda: said.append(call()), daemon=True)
    thread.start()
    return thread, said


def test_no_download_keeps_a_lock_of_its_own(browser):  # noqa: F811
    context = _context(browser)
    made = [_download(browser, context, "d%d" % n)[0] for n in range(32)]
    assert [(artifact.uuid, name) for artifact in made for name, value in vars(artifact).items() if isinstance(value, LOCKS)] == []


def test_the_end_of_one_download_does_not_end_the_wait_for_another(browser):  # noqa: F811
    #: `report_finished` holds the one condition of the server while `_ends_with` and `wake` take it again: a condition of a plain `Lock` would stop every download there.
    assert type(browser.server.artifacts_changed._lock) is type(threading.RLock())
    context = _context(browser)
    first, path = _download(browser, context, "first", finished=False)
    _download(browser, context, "second", finished=False)
    waiting, said = _in_a_thread(lambda: first.op_path_after_finished({}))
    browser._on_download_finished({"uuid": "second"})
    waiting.join(0.6)
    held = waiting.is_alive()
    browser._on_download_finished({"uuid": "first"})
    waiting.join(30)
    assert held, "the wait ended with the download of another"
    assert said == [{"value": path}]


def test_a_save_in_course_holds_back_no_other_download(browser, tmp_path, monkeypatch):  # noqa: F811
    context = _context(browser)
    saved, _ = _download(browser, context, "slow")
    other, _ = _download(browser, context, "other", finished=False)
    copying, go_on = threading.Event(), threading.Event()
    real_copy = shutil.copyfile

    def slow_copy(source, target):
        copying.set()
        assert go_on.wait(30)
        return real_copy(source, target)

    monkeypatch.setattr(shutil, "copyfile", slow_copy)
    saving, _ = _in_a_thread(lambda: saved.op_save_as({"path": str(tmp_path / "saved.bin")}))
    assert copying.wait(30)
    ending, _ = _in_a_thread(lambda: (browser._on_download_finished({"uuid": "other"}), other.wait_for_readers()))
    ending.join(10)
    held = ending.is_alive()
    go_on.set()
    saving.join(30)
    ending.join(30)
    assert not held, "a save in course held the end of another download back"


def test_a_delete_of_a_download_under_way_returns_when_it_ends(browser):  # noqa: F811
    context = _context(browser)
    artifact, path = _download(browser, context, "deleted", finished=False)
    deleting, said = _in_a_thread(lambda: artifact.op_delete({}))
    deleting.join(0.6)
    held = deleting.is_alive()
    browser._on_download_finished({"uuid": "deleted"})
    deleting.join(5)
    assert held, "the delete did not wait for the end"
    assert said == [None] and not deleting.is_alive()
    with pytest.raises(OSError):
        open(path, "rb").close()
