"""A press of back or forward in the user journey (tests/fakeweb/profile_p4.py) ends with the client's own answer, never with a time that the walk gives up at.

The walk pressed with `go_back(wait_until="commit", timeout=3000)` and swallowed the expiry (`except Exception: pass`), then pressed again when the URL had not changed. A client
that answered after 3 s (a slow machine) made the walk press twice, which moves the history twice, and the records that are compared with stock (`extra.presses`,
`extra.forward_available`) differed because of the speed of a machine. Now one press waits for the answer, a navigation that committed or None (no history entry), with the hang
guard as its only time; a press the client never answers is a StageTimeout (the error of the step), and the walk presses again only when the client answered and the URL did not change.

The page is a fake and time is virtual: a client whose answer takes T ms raises its own timeout when the limit it is given is below T. No sleep, no clock, no browser.
"""
from __future__ import annotations

import inspect
from types import SimpleNamespace

import pytest

from fakeweb import journey_site, profile_p4

pytestmark = pytest.mark.unit

A, O = "http://127.0.0.1:8001", "http://localhost:8002"
GUARD = profile_p4.HANG_GUARD_MS


def timeout_error(api, ms):
    return Exception("%s: Timeout %dms exceeded.\nCall log:\n  - waiting for navigation" % (api, ms))


class HistoryPage:
    """A page with a history. `answer_ms`: how long the client takes to answer a press (None: never). `moves`: whether a press that is answered moves the page (False: no entry in that
    direction, the client answers None). A press whose limit is below the answer time raises the client's timeout and moves nothing."""

    def __init__(self, answer_ms=0, moves=True):
        self.answer_ms, self.moves, self.calls, self.at = answer_ms, moves, [], 0

    @property
    def url(self):
        return A + ("/article/%d" % self.at)

    def wait_for_function(self, expression, timeout=None):
        pass

    def wait_for_load_state(self, state=None, timeout=None):
        pass

    def _press(self, name, wait_until=None, timeout=None):
        self.calls.append((name, wait_until, timeout))
        if self.answer_ms is None or timeout < self.answer_ms:
            raise timeout_error("Page." + name, timeout)
        if not self.moves:
            return None
        self.at += 1
        return object()

    def go_back(self, wait_until=None, timeout=None):
        return self._press("go_back", wait_until, timeout)

    def go_forward(self, wait_until=None, timeout=None):
        return self._press("go_forward", wait_until, timeout)


@pytest.fixture
def site(monkeypatch):
    state = journey_site.State()
    monkeypatch.setattr(journey_site, "STATE", state)
    return state


def journey(page, **kw):
    return profile_p4.Journey(SimpleNamespace(pages=[page]), page, A, O, **kw)


def outcome(j, *args, **kw):
    """What `history_step` did: (its answer, the exception it raised): never raises, so that the asserts of the tests are what fail."""
    try:
        return j.history_step(*args, **kw), None
    except Exception as exc:
        return None, exc


@pytest.mark.parametrize("direction, call", [("back", "go_back"), ("forward", "go_forward")])
def test_a_press_whose_answer_takes_longer_than_3_s_is_one_press_that_commits_and_is_not_pressed_again(site, direction, call):
    page = HistoryPage(answer_ms=5000)
    j = journey(page)
    answered, problem = outcome(j, direction)
    assert problem is None, "a client that answered after 5 s made the step fail: %r" % (problem,)
    assert answered is True and j.extra["presses"] == 1
    assert page.calls == [(call, "commit", GUARD)], "one press, whose only time is the hang guard: %r" % page.calls


@pytest.mark.parametrize("direction", ["back", "forward"])
def test_a_press_the_client_never_answers_is_a_step_error_that_names_the_press_and_the_page_and_is_pressed_once(site, direction):
    page = HistoryPage(answer_ms=None)
    j = journey(page, hang_guard_ms=7000)
    answered, problem = outcome(j, direction)
    assert isinstance(problem, profile_p4.StageTimeout), "the press that the client never answered ended as %r" % (problem,)
    assert profile_p4.first_line(problem) == "%s press did not finish in 7 s (hang guard) on A/article/0" % direction
    assert len(page.calls) == 1 and page.calls[0][2] == 7000, "it was pressed %d times: %r" % (len(page.calls), page.calls)


def test_a_client_that_answers_that_there_is_no_entry_is_pressed_again_up_to_the_cap_and_the_walk_says_so(site):
    """What stays: the walk presses again when the client answered and the URL did not change, a count and not a time."""
    page = HistoryPage(moves=False)
    j = journey(page)
    answered, problem = outcome(j, "forward", max_presses=2, required=False)
    assert problem is None and answered is False and j.extra["presses"] == 2
    assert [c[2] for c in page.calls] == [GUARD, GUARD]
    answered, problem = outcome(journey(HistoryPage(moves=False)), "back")
    assert isinstance(problem, AssertionError) and "did not change the URL after 4 presses" in str(problem)


def test_the_press_has_no_time_of_its_own_and_swallows_nothing():
    source = inspect.getsource(profile_p4.Journey._press)
    assert "except" not in source and "pass" not in source, "the press swallows an error"
    assert "timeout=3000" not in source and "3000" not in source, "the press has a time of its own"
    assert "hang_guard_ms" in source
