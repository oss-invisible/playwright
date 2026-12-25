"""The rule of the DNS phase of a connection over several readings: a rare reading of retail is no finding, an outcome of ours that retail never gave is one."""

from __future__ import annotations

from _dns_wait_rule import STUDIED, problems

USUAL = (12, 6)
RARE = (6, 0)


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
