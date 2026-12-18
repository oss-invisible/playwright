"""The rounds of the twin of the response bodies are enough that one slow round of retail does not read as "the difference is closed".

``tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py`` is red on a judged reading (``load_SMALL``) when the exact one-sided rank-sum p that ours is longer than
retail, over the ``ROUNDS`` values of each browser, is above ``ALPHA`` (1/1000). With 9 rounds each, one round of retail above every round of ours is U = 9 and p = 0.002, above ``ALPHA``: the
candidate run 50132130413 and the gate-only run 49982872018 on Windows said "the difference is closed" with the medians of ours 350 ms and of retail 192 ms, because retail had one slow round. Without a
browser, with the p that the test computes (``_rank_sum_p``), this file proves what the number of rounds makes of it:

* with ``ROUNDS`` rounds each, one round of retail above every round of ours leaves p at most ``ALPHA``, and so do three;
* two equal series (a difference that is closed) still give a p above ``ALPHA``: the red that is right stays;
* the two real sets of the runs above, taken as they are (9 against 9), are above ``ALPHA``: that is what ``ROUNDS`` = 9 did, kept here as known-bad input.
"""
from __future__ import annotations

import pytest

import test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e as twin

pytestmark = pytest.mark.unit

#: A round of ours, a quick round of retail and a slow one, in ms: ours is longer than retail on every quick round, as the engine declares, and shorter than the slow round. Each series has
#: distinct values (1 ms apart), as the rounds of a run have: with every value of a series tied the p of 9 rounds would be lower than it is on real values.
OURS_MS, RETAIL_MS, RETAIL_SLOW_MS = 350.0, 190.0, 470.0

#: Known-bad input: the two sets of the runs 50132130413 (job 154621352808) and 49982872018 (job 154068533076), ``load_SMALL`` of 9 rounds each (retail, ours): with one slow round of retail
#: the p of each is above ``ALPHA``, and the verdict said that the difference was closed.
KNOWN_BAD_9_ROUNDS = {
    "50132130413": ([192.0, 219.0, 474.0, 208.0, 143.0, 143.0, 148.0, 145.0, 234.0], [409.0, 396.0, 353.0, 336.0, 350.0, 349.0, 353.0, 336.0, 342.0]),
    "49982872018": ([198.0, 277.0, 433.0, 225.0, 153.0, 150.0, 151.0, 155.0, 172.0], [363.0, 377.0, 363.0, 362.0, 361.0, 360.0, 372.0, 358.0, 332.0]),
}


def _p_with_slow_rounds(slow: int) -> float:
    """The p of ``ROUNDS`` rounds of ours (350 ms and up) against ``ROUNDS`` rounds of retail (190 ms and up) of which ``slow`` are at 470 ms and up."""
    retail = [RETAIL_MS + n for n in range(twin.ROUNDS - slow)] + [RETAIL_SLOW_MS + n for n in range(slow)]
    ours = [OURS_MS + n for n in range(twin.ROUNDS)]
    return twin._rank_sum_p(retail, ours)


def test_one_slow_round_of_retail_leaves_the_p_at_most_alpha():
    p = _p_with_slow_rounds(1)
    assert p <= twin.ALPHA, "ROUNDS = %d: one round of retail above every round of ours gives p = %.5f, above ALPHA = %.3f, and the verdict says the difference is closed" % (twin.ROUNDS, p, twin.ALPHA)


def test_three_slow_rounds_of_retail_leave_the_p_at_most_alpha():
    p = _p_with_slow_rounds(3)
    assert p <= twin.ALPHA, "ROUNDS = %d: three rounds of retail above every round of ours give p = %.5f, above ALPHA = %.3f" % (twin.ROUNDS, p, twin.ALPHA)


def test_two_equal_series_give_a_p_above_alpha_so_a_closed_difference_is_red():
    series = [OURS_MS + n for n in range(twin.ROUNDS)]
    assert twin._rank_sum_p(series, series) > twin.ALPHA
    assert twin._rank_sum_p([RETAIL_MS] * twin.ROUNDS, [RETAIL_MS] * twin.ROUNDS) > twin.ALPHA


@pytest.mark.parametrize("run", sorted(KNOWN_BAD_9_ROUNDS))
def test_the_two_sets_that_were_red_with_nine_rounds_are_above_alpha_as_they_are(run):
    retail, ours = KNOWN_BAD_9_ROUNDS[run]
    assert len(retail) == len(ours) == 9
    assert twin._rank_sum_p(retail, ours) > twin.ALPHA
