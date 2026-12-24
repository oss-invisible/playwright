"""A long session holds no more than stock Playwright with its own Firefox does, per action (tests/_load.py).

Three lengths of a session: many contexts in one browser, many pages in one context, many launches in one client process.
"""
from __future__ import annotations

import pytest

import _load

pytestmark = pytest.mark.e2e

WARMUP = 5
CONTEXTS = 25
PAGES = 25
LAUNCHES = 8


def _many_contexts(base):
    def use(launch):
        with launch() as browser:
            for _ in range(WARMUP):
                _load.context_cycle(browser, base)
            before = _load.sample()
            for _ in range(CONTEXTS):
                _load.context_cycle(browser, base)
            return _load.growth(before, _load.sample(), CONTEXTS)

    return use


def _many_pages(base):
    def use(launch):
        with launch() as browser:
            context = browser.new_context()

            def one():
                page = context.new_page()
                _load.visit(page, base)
                page.close()

            for _ in range(WARMUP):
                one()
            before = _load.sample()
            for _ in range(PAGES):
                one()
            grown = _load.growth(before, _load.sample(), PAGES)
            context.close()
            return grown

    return use


def _many_launches(base):
    def use(launch):
        def one():
            with launch() as browser:
                _load.context_cycle(browser, base)

        one()
        before = _load.sample()
        for _ in range(LAUNCHES):
            one()
        return _load.growth(before, _load.sample(), LAUNCHES)

    return use


@pytest.mark.parametrize("name,session", [("contexts", _many_contexts), ("pages", _many_pages), ("launches", _many_launches)],
                         ids=["contexts", "pages", "launches"])
def test_a_long_session_holds_no_more_than_stock(firefox_binary, name, session):
    with _load.Site() as base:
        runs = [_load.on_side(side, firefox_binary, session(base)) for side in _load.SIDES]
    assert _load.judge(name, runs) == []
