"""A long session holds no more than stock Playwright with its own Firefox does, per action (tests/_load.py).

Three lengths of a session: many contexts in one browser, many pages in one context, many launches in one client process.

Inside one browser the counts are taken on the floor (``_load.floor``, asked of a page that stays open for the whole session), every
``STEP`` actions from action 0 to ``ACTIONS``. What an action keeps is judged on the second half, per action; the first half, which holds
what is done once, is printed and not judged (``_load.growth_on_the_floor``, ``_load.judge``).

The core keeps the trees of the last ``CLOSED_KEPT`` closed launches (``invisible_core/process.py:918``, pruned by ``register_tree``), so that a late reap finds
them without a search: a registry with a limit, not a leak, and this test does not measure the limit. A tree kept holds its locks, on Windows one handle each
and 7 per launch, so the most it costs a process is 64 x 7 handles. The launches run with ``KEPT`` trees and are counted from the steady state on
(``KEPT + 1`` launches before), so that what a launch leaves behind for good is the only growth left; that the registry stops at the limit is asserted.
"""
from __future__ import annotations

import collections
import os

import pytest
from invisible_core import process as core_process

import _load

pytestmark = pytest.mark.e2e

ACTIONS = 60
LAUNCHES = 8
STEP = 5
KEPT = 2
#: Actions before the first floor, so what a session does once early is not counted. Measured (run 51551035724, a floor at the fifth action and every tenth after): three content processes at the fifth, four at the fifteenth, then flat to the
#: sixty-fifth, the same in 77.65.2, stock two all along. The two ours has over stock are Firefox's own: the preloaded new tab page and the process of a service frame on it. One that still comes after this warm-up falls in
#: the first half, which is not judged.
WARMUP = 10


def _on_the_floor(keeper, one):
    for _ in range(WARMUP):
        one()
    floors = [_load.floor(keeper)]
    for _ in range(ACTIONS // STEP):
        for _ in range(STEP):
            one()
        floors.append(_load.floor(keeper))
    return _load.growth_on_the_floor(floors, STEP)


def _many_contexts(base):
    def use(launch):
        with launch() as browser:
            keeper = browser.new_context().new_page()
            return _on_the_floor(keeper, lambda: _load.context_cycle(browser, base))

    return use


def _many_pages(base):
    def use(launch):
        with launch() as browser:
            context = browser.new_context()

            def one():
                page = context.new_page()
                _load.visit(page, base)
                page.close()

            grown = _on_the_floor(context.new_page(), one)
            context.close()
            return grown

    return use


def _many_launches(base):
    def use(launch):
        def one():
            with launch() as browser:
                _load.context_cycle(browser, base)

        for _ in range(KEPT + 1):
            one()
        before = _load.sample()
        for _ in range(LAUNCHES):
            one()
        return _load.growth(before, _load.sample(), LAUNCHES)

    return use


@pytest.fixture(autouse=True)
def diary_server(firefox_binary, monkeypatch, tmp_path):
    """Our browser records a diary of each session and sends it as it closes. The run's laboratory key names a server nothing listens on, so each
    session left its diary in the tracking directory, which is under the temporary folder, and it was counted as left behind. The launches of
    this test send theirs to a server of the tests, which holds only the last one, so that what it takes is not counted as held by the client;
    one launch first makes what the directory keeps for good, before anything is counted."""
    from invisible_core import environment
    from invisible_core.testing.tracking import write_lab_key
    from invisible_playwright import InvisiblePlaywright

    from _tracking_server import TrackingServer

    with TrackingServer() as server:
        server.diaries = collections.deque(maxlen=1)
        monkeypatch.setenv(environment.TRACKING_DIR, write_lab_key(str(tmp_path / "tracking"), server.url))
        with InvisiblePlaywright(seed=20260723, binary_path=firefox_binary, headless=True) as browser:
            browser.new_page().close()
        yield server


# A second round (``_load.judge_in_rounds``) doubles a session: pages or contexts take about 435 s for four runs on Windows, so 870 s for eight, at the edge of the 900 s the step gives a test.
@pytest.mark.timeout(1800, method="thread")
@pytest.mark.parametrize("name,session", [("contexts", _many_contexts), ("pages", _many_pages), ("launches", _many_launches)],
                         ids=["contexts", "pages", "launches"])
def test_a_long_session_holds_no_more_than_stock(firefox_binary, monkeypatch, diary_server, name, session):
    monkeypatch.setattr(core_process, "CLOSED_KEPT", KEPT)
    # A download's artifact of ours holds two locks our server makes (``_juggler/server.py``, ``finished`` and ``_reading``), semaphores on
    # Windows, freed with the context as Playwright frees the artifact: the pages session, one download per action on one context, holds two
    # handles more per action for as long as the context lives (79-lista.md F365).
    declared = {"all_handles": 2} if name == "pages" and os.name == "nt" else {}
    with _load.Site() as base:
        over = _load.judge_in_rounds(name, lambda side: _load.on_side(side, firefox_binary, session(base)), declared)
    if name == "launches":
        # ``register_tree`` prunes the trees closed at the time of a registration (``process.py:1542``): the limit, the tree being
        # registered and the one before it, whose reaper may still be running.
        assert len(core_process._registry) <= KEPT + 2
    assert over == []
    # The warm-up launch of the fixture sent one diary; the sessions of this test sent theirs too.
    assert diary_server.refused == [] and diary_server.answered > 1
