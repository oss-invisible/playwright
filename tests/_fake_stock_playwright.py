"""A stock Playwright client that launches nothing and records what ``p.firefox.launch`` was called with, for the unit tests of the stock twins (no browser, no display)."""
from __future__ import annotations

from typing import Any, Dict, List

import _stock_twin


class _Page:
    pass


class _Context:
    def new_page(self) -> _Page:
        return _Page()


class _Browser:
    def __init__(self, events: List[str], contexts: List[Dict[str, Any]]) -> None:
        self._events, self._contexts = events, contexts

    def new_context(self, **kwargs: Any) -> _Context:
        self._contexts.append(kwargs)
        return _Context()

    def close(self) -> None:
        self._events.append("browser closed")


class _Firefox:
    def __init__(self, launches: List[Dict[str, Any]], events: List[str], fail: bool, contexts: List[Dict[str, Any]]) -> None:
        self._launches, self._events, self._fail, self._contexts = launches, events, fail, contexts

    def launch(self, **kwargs: Any) -> _Browser:
        self._events.append("launch")
        self._launches.append(kwargs)
        if self._fail:
            raise RuntimeError("the launch fails")
        return _Browser(self._events, self._contexts)


class _Playwright:
    def __init__(self, launches: List[Dict[str, Any]], events: List[str], fail: bool, contexts: List[Dict[str, Any]]) -> None:
        self.firefox = _Firefox(launches, events, fail, contexts)

    def __enter__(self) -> "_Playwright":
        return self

    def __exit__(self, *exc: Any) -> bool:
        return False


def install(monkeypatch, events: List[str] = None, fail: bool = False, contexts: List[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """``_stock_twin._on_stock`` on a client that records its launches (the keywords of each) in the list returned, and its steps in ``events``, the keywords of each context in ``contexts``."""
    launches: List[Dict[str, Any]] = []
    events = [] if events is None else events
    contexts = [] if contexts is None else contexts
    monkeypatch.setattr(_stock_twin, "stock_client", lambda: (lambda: _Playwright(launches, events, fail, contexts)))
    monkeypatch.setattr(_stock_twin, "Chrome", type("FakeChrome", (), {"__init__": lambda self, page: None, "close": lambda self: None}))
    return launches
