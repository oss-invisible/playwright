"""A browser whose output says that a request of a page was held back for its context failing the e2e tests that launched it.

Juggler's proxy filter keeps off the network a request whose loading or triggering principal, or BrowsingContext, is of another context than the channel's own, and writes ``Juggler: held back a request born outside the context of
its page`` (``juggler/NetworkObserver.js``). ``tests/_browser_log.py`` holds that line among the ones that fail a test, and ``tests/conftest.py`` reads every browser's output around each e2e test and around each module that holds one, so
that a browser a module-scoped fixture started is read too. This test runs the real ``ProcessOutput`` of the core over a pipe that holds a log.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import pytest

import _browser_log
from invisible_core.juggler.connection import ProcessOutput

#: The line as the engine writes it (NetworkObserver.js, ``_keepOffTheNetworkARequestOfAnotherContext``).
HELD = "Juggler: held back a request born outside the context of its page"


def _output(lines):
    """The real reader of the core over ``lines``, once it has reached the end."""
    output = ProcessOutput(io.BytesIO(("\n".join(lines) + "\n").encode()))
    output._thread.join(5)
    assert not output._thread.is_alive(), "the reader of the output did not reach the end of the log"
    return output


def test_a_held_back_request_fails_the_test_and_names_the_line(monkeypatch):
    sink = _browser_log.Sink()
    _browser_log.install(monkeypatch, sink)
    lines = ["console.warn: something else", HELD, "popup shown"]
    output = _output(lines)
    with pytest.raises(pytest.fail.Exception) as failed:
        sink.fail_if_any()
    assert HELD in str(failed.value) and "1 line(s)" in str(failed.value)
    assert output.tail(20) == lines
    assert not _browser_log.failing("Juggler: a proxy answer failed: a request born in the context of its page")


def test_the_reader_of_a_module_sees_what_is_written_when_no_test_is_running():
    """A browser of a module-scoped fixture: launched with only the module's reader in place, and still written to after a test's reader is gone."""
    with pytest.MonkeyPatch.context() as module_patch:
        module_sink, test_sink = _browser_log.Sink(), _browser_log.Sink()
        _browser_log.install(module_patch, module_sink)
        _output([HELD])
        with pytest.MonkeyPatch.context() as test_patch:
            _browser_log.install(test_patch, test_sink)
            _output([HELD])
        _output(["another line", HELD])
    assert len(module_sink.lines) == 3 and len(test_sink.lines) == 1
    _output([HELD])
    assert len(module_sink.lines) == 3, "the reader is still in place after the module"


def test_the_conftest_reads_every_module_that_holds_an_e2e_test():
    text = (Path(__file__).parent / "conftest.py").read_text(encoding="utf-8")
    at = text.index("def _the_browser_log_of_a_module_holds_no_line_that_fails_it")
    assert '@pytest.fixture(scope="module", autouse=True)' in text[at - 80:at]
    body = text[at:]
    body = body[:body.index("\n\n\n")]
    assert re.search(r'get_closest_marker\("e2e"\) is not None', body)
    assert "_browser_log.install(patch, sink)" in body and "sink.fail_if_any()" in body
