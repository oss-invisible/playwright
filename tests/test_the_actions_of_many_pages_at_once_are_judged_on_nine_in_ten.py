"""The load of many pages on one loop (``test_browsers_of_one_loop_finish_every_action``) ends an action only on its guard, and judges the times on what nine in ten of
each kind take. The e2e test itself runs here, on a browser whose actions take the seconds of a series on a clock of each page, and that ends an action at its own
timeout as the client does: a tail of one in ten is green, a ninth decile above what a person waits is red, an action that never ends is red."""

from __future__ import annotations

import contextlib
import contextvars
import json
from typing import Any, Dict, List, Optional

import pytest

import _load
import test_load_of_many_browsers_e2e as e2e
from invisible_playwright import async_api

#: What the client gives an action when nobody sets it.
CLIENT_DEFAULT_S = 30.0
#: The kinds of action of one page, as the e2e makes them.
KINDS = ("first goto", "second goto", "selector", "download", "popup")
PAGES = e2e.BROWSERS * e2e.CYCLES
#: A goto of the loaded runner in the median (runs 51550221064 and 51563333686).
USUAL_S = 6.0


class _Lab:
    """The browser, its contexts and its clock: ``took[kind][page]`` seconds for each action."""

    def __init__(self, took: Dict[str, List[float]]) -> None:
        self.took = took
        self.pages = 0
        self.now: contextvars.ContextVar = contextvars.ContextVar("now", default=0.0)

    def monotonic(self) -> float:
        return self.now.get()

    def launch(self, **kwargs: Any) -> "_Browser":
        return _Browser(self)


class _Browser:
    def __init__(self, lab: _Lab) -> None:
        self.lab = lab

    async def __aenter__(self) -> "_Browser":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    async def new_context(self) -> "_Context":
        self.lab.pages += 1
        return _Context(self.lab, self.lab.pages - 1)


class _Context:
    """One context with its one page, which is also the keyboard of the page."""

    def __init__(self, lab: _Lab, index: int) -> None:
        self.lab, self.index, self.timeout_s = lab, index, CLIENT_DEFAULT_S
        self.keyboard = self

    def set_default_timeout(self, milliseconds: float) -> None:
        self.timeout_s = milliseconds / 1000

    def act(self, kind: str) -> None:
        seconds = self.lab.took[kind][self.index]
        if seconds > self.timeout_s:
            raise TimeoutError("Timeout %d ms exceeded: %s of page %d" % (self.timeout_s * 1000, kind, self.index))
        self.lab.now.set(self.lab.now.get() + seconds)

    async def new_page(self) -> "_Context":
        return self

    async def route(self, pattern: str, handler: Any) -> None:
        return None

    async def goto(self, url: str) -> None:
        self.act("second goto" if url.endswith("/again") else "first goto")

    async def wait_for_selector(self, selector: str) -> None:
        self.act("selector")

    async def click(self, selector: str) -> None:
        return None

    async def focus(self, selector: str) -> None:
        return None

    async def press(self, key: str) -> None:
        return None

    def expect_download(self) -> "_Expected":
        return _Expected(self, "download")

    def expect_popup(self) -> "_Expected":
        return _Expected(self, "popup")

    async def close(self) -> None:
        return None


class _Expected:
    def __init__(self, context: _Context, kind: str) -> None:
        self.context, self.kind = context, kind

    async def __aenter__(self) -> "_Expected":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None

    @property
    def value(self) -> Any:
        async def arrive() -> "_Arrived":
            self.context.act(self.kind)
            return _Arrived()

        return arrive()


class _Arrived:
    """The download and the popup."""

    async def path(self) -> str:
        return "file"

    async def close(self) -> None:
        return None


def _series(tail: int = 0, seconds: float = USUAL_S) -> List[float]:
    """The seconds of one kind over the pages: ``tail`` of them take ``seconds``, the others the usual ones."""
    return [USUAL_S] * (PAGES - tail) + [seconds] * tail


def _red(monkeypatch: pytest.MonkeyPatch, tmp_path: Any, took: Dict[str, List[float]]) -> Optional[BaseException]:
    """What the e2e test raises on a browser that takes ``took``; None when it is green."""
    lab = _Lab(took)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(async_api, "InvisiblePlaywright", lab.launch)
    monkeypatch.setattr(_load, "Site", lambda: contextlib.nullcontext("http://127.0.0.1"))
    monkeypatch.setattr(_load, "time", lab)
    try:
        e2e.test_browsers_of_one_loop_finish_every_action("firefox")
    except Exception as error:
        return error
    return None


def test_a_tail_of_one_action_in_ten_is_green(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    tail = PAGES // 10
    assert _red(monkeypatch, tmp_path, {kind: _series(tail, CLIENT_DEFAULT_S + 1) for kind in KINDS}) is None
    kept = json.loads((tmp_path / "invpw-evidence" / "load" / "load-loop-actions.json").read_text(encoding="utf-8"))
    assert set(kept["durations"]) == set(KINDS) and kept["started"] == PAGES and kept["over"] == []
    for kind in KINDS:
        assert sorted(kept["durations"][kind]) == pytest.approx(sorted(_series(tail, CLIENT_DEFAULT_S + 1))), kind


@pytest.mark.parametrize("kind", KINDS)
def test_a_ninth_decile_above_what_a_person_waits_is_red(kind: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    took = {other: _series() for other in KINDS}
    took[kind] = _series(PAGES // 10 + 1, 37.0)
    error = _red(monkeypatch, tmp_path, took)
    assert isinstance(error, AssertionError), "the test ended with %r" % error
    kept = json.loads((tmp_path / "invpw-evidence" / "load" / "load-loop-actions.json").read_text(encoding="utf-8"))
    assert kept["over"] == ["%s: %d of %d finished within 30 s" % (kind, PAGES - PAGES // 10 - 1, PAGES)]


def test_an_action_that_never_ends_is_red(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    took = {kind: _series() for kind in KINDS}
    took["first goto"] = _series(1, float("inf"))
    error = _red(monkeypatch, tmp_path, took)
    assert isinstance(error, AssertionError) and "TimeoutError" in str(error), "the test ended with %r" % error
