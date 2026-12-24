"""``_navigation_ends.the_page_fell_back_last`` accepts one end of a ``goto`` that the page interrupts, and no other.

The first seven events are the ones Juggler sent in run 51575405219 (Windows, ``socks5-mute-link``): the page's own navigation, cancelled by the fall back of ``goto``, fell back too, and came
last. The log of that run ends there: the eighth, the commit of the page, is the one that end has to have.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit

GOTO, PAGE, GOTO_BACK, PAGE_BACK = "nav-23", "nav-12884901889", "nav-24", "nav-25"
SITE = "http://page-a.example.com/"
AWAY = SITE + "elsewhere"
ABORTED = "NS_BINDING_ABORTED"


def _events(*steps):
    return [(number / 10, kind, nav, what) for number, (kind, nav, what) in enumerate(steps)]


SEEN = (("Started", GOTO, None), ("Started", PAGE, None), ("Aborted", GOTO, ABORTED), ("Started", GOTO_BACK, None), ("Aborted", PAGE, ABORTED), ("Started", PAGE_BACK, None),
        ("Aborted", GOTO_BACK, ABORTED), ("Committed", PAGE_BACK, AWAY))


def test_the_fall_back_of_the_page_that_comes_last_is_an_end_of_goto():
    from _navigation_ends import the_page_fell_back_last

    assert the_page_fell_back_last(_events(*SEEN), AWAY)


@pytest.mark.parametrize("steps", (
    (("Started", GOTO, None), ("Started", PAGE, None), ("Aborted", GOTO, ABORTED), ("Committed", PAGE, AWAY)),
    (("Started", GOTO, None), ("Started", PAGE, None), ("Aborted", GOTO, ABORTED), ("Started", GOTO_BACK, None), ("Aborted", GOTO_BACK, ABORTED), ("Committed", PAGE, AWAY)),
    SEEN[:-1] + (("Committed", PAGE_BACK, SITE),),
    SEEN[:-1],
), ids=("goto-had-no-fall-back", "the-page-was-not-cancelled", "the-address-of-goto", "nothing-committed"))
def test_no_other_end_is_accepted(steps):
    from _navigation_ends import the_page_fell_back_last

    assert not the_page_fell_back_last(_events(*steps), AWAY)
