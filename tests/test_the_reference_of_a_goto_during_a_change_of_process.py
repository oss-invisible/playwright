"""What the reference of the goto e2e may say: only the rounds where its own goto succeeded.

Playwright's own Firefox has the abort the e2e is about. In CI it failed the goto of four rounds and, in one of them,
never sent ``/next``: the e2e compared ours with that reading and was red on a run where ours had every request.
"""
import collections

import pytest

import test_a_goto_during_a_change_of_process_is_not_aborted_e2e as goto

pytestmark = pytest.mark.unit

ROUNDS_ = [(round_, delay) for round_ in range(goto.ROUNDS) for delay in (goto.SETTLED,) + goto.DELAYS_MS]


def every_request():
    return collections.Counter(
        "%s?n=%d-%s" % ((address,) + which)
        for which in ROUNDS_ for address in ("127.0.0.1 /start", "localhost /moved", "127.0.0.1 /next"))


def without(*addresses):
    requests = every_request()
    for address in addresses:
        del requests[address]
    return requests


def check(ours=None, stock=None, stock_failed=(), failures=()):
    goto.check_requests(list(failures), every_request() if ours is None else ours, every_request(),
                        every_request() if stock is None else stock, set(stock_failed), ["a message"])


def test_a_request_missing_from_a_failed_goto_of_the_reference_says_nothing():
    check(stock=without("127.0.0.1 /next?n=1-1"), stock_failed=[(0, 0), (1, 1), (3, 2), (4, 2)])


def test_a_request_missing_from_ours_is_red():
    with pytest.raises(AssertionError):
        check(ours=without("127.0.0.1 /next?n=1-1"), stock=without("127.0.0.1 /next?n=1-1"), stock_failed=[(1, 1)])


def test_a_failed_goto_of_ours_is_red():
    with pytest.raises(AssertionError):
        check(failures=["1 ms: interrupted"], stock_failed=[(1, 1)])


def test_a_request_missing_from_a_goto_of_the_reference_that_succeeded_is_red():
    # n=1-10 is another round than the failed n=1-1
    with pytest.raises(AssertionError, match="stock failures"):
        check(stock=without("127.0.0.1 /next?n=1-10"), stock_failed=[(1, 1)])


def test_a_request_too_many_from_the_reference_is_red():
    with pytest.raises(AssertionError, match="stock failures"):
        check(stock=every_request() + collections.Counter(["127.0.0.1 /next?n=2-5"]))


def test_a_reference_that_fails_every_settled_round_is_broken():
    with pytest.raises(AssertionError, match="broken reference"):
        check(stock_failed=[(round_, goto.SETTLED) for round_ in range(goto.ROUNDS)])


def test_a_reference_may_fail_every_round_of_a_delay_where_the_abort_is_known():
    check(stock_failed=[(round_, 0) for round_ in range(goto.ROUNDS)])
