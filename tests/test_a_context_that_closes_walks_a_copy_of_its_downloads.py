"""A context closes while the reader thread announces a download.

`_forget_downloads_of` runs on the thread that closes the context and walked
`_download_contexts` itself, which the reader thread writes at every
`downloadCreated`: the close answered "dictionary changed size during
iteration".

The download is announced from inside the walk, by the comparison of a context
id, so the two overlap on every run.
"""
from __future__ import annotations

import threading

import pytest

from invisible_playwright._juggler.server import BrowserDispatcher

pytestmark = pytest.mark.unit


class _Browser:
    def __init__(self):
        self._download_contexts = {}


def test_a_download_announced_during_the_walk_does_not_break_the_close():
    browser = _Browser()

    class _Id(str):
        announced = False

        def __eq__(self, other):
            if not _Id.announced:
                _Id.announced = True
                reader = threading.Thread(
                    target=browser._download_contexts.__setitem__,
                    args=("new", "ctx-2"))
                reader.start()
                reader.join()
            return str.__eq__(self, other)

        __hash__ = str.__hash__

    browser._download_contexts["old"] = _Id("ctx-1")
    browser._download_contexts["other"] = "ctx-2"
    BrowserDispatcher._forget_downloads_of(browser, "ctx-1")
    assert browser._download_contexts == {"other": "ctx-2", "new": "ctx-2"}
