"""The rule of the DNS phase of a connection over several readings: a rare reading of retail is no finding, an outcome of ours that retail never gave is one. And how the e2e reads one reading from the delays of its
lab: a queued request whose lookup is written late still reads its wait, a lookup that holds the request up to its connection does not; and a stall of the machine turns no request
into one that reads a tunnel, or out of it."""

from __future__ import annotations

from typing import Any, Dict, List

import test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e as e2e
from _dns_wait_rule import STUDIED, problems

USUAL = (12, 6)
RARE = (6, 0)
#: The time by which a busy main thread wrote the end of a lookup late (run 51876814581, job 160386732642).
STALL_MS = 200
#: When one of the six connections of the host is free again: the lookup held by the lab, then the request the site holds.
FREE_MS = (e2e.DELAY_S + e2e.HOLD_S) * 1000


def _reading(queued_dns: float, queued_wait: float) -> List[Dict[str, Any]]:
    """The requests of one new name as the page reads them: six open a connection when the lookup ends, the others wait for one of those six."""
    first = {"opened": True, "dns": e2e.DELAY_S * 1000, "wait": 0}
    queued = {"opened": True, "dns": queued_dns, "wait": queued_wait}
    return [first] * 6 + [queued] * (e2e.REQUESTS - 6)


def test_a_queued_request_whose_lookup_is_written_late_still_reads_its_wait() -> None:
    late = e2e.DELAY_S * 1000 + STALL_MS
    assert e2e._outcome(_reading(late, FREE_MS - late)) == USUAL


def test_a_lookup_that_holds_the_request_up_to_its_connection_is_red() -> None:
    held = e2e._outcome(_reading(FREE_MS, 0))
    assert held == (12, 0)
    assert problems([held] * 5, [USUAL] * 5, STUDIED["linux"])


def _stamps(connect_ms: float, answer_ms: float) -> List[Dict[str, Any]]:
    """The requests of new names as the second e2e test reads them, each on a connection of its own: ``held`` as its page computes it from the time of the answer."""
    one = {"opened": True, "before": False, "dns": e2e.DELAY_S * 1000, "connect": connect_ms, "answer": answer_ms, "held": answer_ms >= e2e.CONNECT_S * 1000 / 2}
    return [one] * e2e.NAMES


def test_an_answer_a_stall_delays_is_not_read_as_a_tunnel() -> None:
    assert e2e._as_direct(_stamps(e2e.CONNECT_S * 1000, STALL_MS))


def test_a_connection_phase_a_stall_stretches_still_reads_the_tunnel_after_request_start() -> None:
    assert e2e._as_a_proxy(_stamps(STALL_MS, e2e.CONNECT_S * 1000))


def test_a_tunnel_after_request_start_is_not_the_reading_of_a_direct_connection() -> None:
    assert not e2e._as_direct(_stamps(0, e2e.CONNECT_S * 1000))


def test_a_rare_reading_of_retail_is_green() -> None:
    assert problems([USUAL] * 5, [USUAL] * 4 + [RARE], STUDIED["linux"]) == []


def test_an_outcome_retail_never_gave_is_red_even_once() -> None:
    found = problems([USUAL] * 4 + [(12, 11)], [USUAL] * 5, STUDIED["win32"])
    assert len(found) == 1 and "(12, 11)" in found[0]


def test_an_outcome_of_the_windows_study_is_green_on_windows_and_red_on_linux() -> None:
    mine = [USUAL] * 4 + [RARE]
    assert problems(mine, [USUAL] * 5, STUDIED["win32"]) == []
    assert problems(mine, [USUAL] * 5, STUDIED["linux"])


def test_another_most_frequent_outcome_is_red() -> None:
    found = problems([RARE] * 3 + [USUAL] * 2, [USUAL] * 4 + [RARE], STUDIED["win32"])
    assert len(found) == 1 and "most frequent" in found[0]
