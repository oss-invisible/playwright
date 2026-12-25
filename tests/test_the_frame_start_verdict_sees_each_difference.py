"""The verdict of ``test_a_frame_of_another_site_starts_as_on_retail_e2e.py`` is green on what it declares and red on a difference that is gone or has grown, without a browser."""
from __future__ import annotations

import pytest

import test_a_frame_of_another_site_starts_as_on_retail_e2e as frame

pytestmark = pytest.mark.unit

#: A declaration in round figures, to test the verdict itself.
DECLARED = {name: (2, 20) for name in frame.TIMES}


def _loads(longer=0.0):
    return [{name: 10.0 + round_ % 3 + longer for name in frame.TIMES} for round_ in range(frame.LOADS)]


def test_the_declared_difference_is_green():
    assert frame._verdict(_loads(), _loads(10), DECLARED) == []


@pytest.mark.parametrize("name", list(frame.TIMES))
@pytest.mark.parametrize("longer, word", [(0, "is gone"), (2, "is gone"), (21, "has grown")], ids=["gone", "at-the-floor", "grown"])
def test_a_reading_outside_the_declaration_is_red(name, longer, word):
    ours = _loads(10)
    for load, theirs in zip(ours, _loads()):
        load[name] = theirs[name] + longer
    problems = frame._verdict(_loads(), ours, DECLARED)
    assert len(problems) == 1 and problems[0].startswith(name + " (") and word in problems[0], problems


def test_a_share_follows_the_time_of_retail():
    declared = {name: (0, frame.Share(1.0)) for name in frame.TIMES}
    assert frame._verdict(_loads(), _loads(10), declared) == []
    assert "has grown" in "\n".join(frame._verdict(_loads(), _loads(12), declared))


def test_a_missing_round_is_red():
    assert "rounds read" in frame._verdict(_loads(), _loads(10)[:-1], DECLARED)[0]


@pytest.mark.parametrize("system, warm", sorted(frame.DECLARED), ids=lambda value: str(value))
def test_each_machine_of_the_collection_is_green_with_what_is_declared(system, warm):
    for job, machine in enumerate(MACHINES[system, warm]):
        for name, (retail, longer) in zip(frame.TIMES, machine):
            floor, ceiling = (bound * retail if isinstance(bound, frame.Share) else bound for bound in frame.DECLARED[system, warm][name])
            assert floor < longer <= ceiling, (job, name, retail, longer, floor, ceiling)


#: Per (system, arm), one row per machine of the collection the declaration comes from, in the order of ``TIMES``: (median of retail, mean of the middle half of ours minus retail), in ms.
MACHINES = {
    ("linux", False): [
        ((8.5, 5.25), (11, 5.75), (2.5, 1.15)), ((9, 6.7), (11, 7.35), (3, 1.35)), ((8, 4.35), (10, 5), (2, 1.7)), ((8, 4.5), (10, 4.95), (2, 1.45)), ((9, 6.85), (11, 7.65), (3, 0.9)),
        ((8, 5.1), (10, 5.55), (2, 1.3)), ((8, 5.1), (9, 5.95), (2, 1.6)), ((8, 5.7), (10, 6.6), (2, 1.25)), ((9, 7.35), (11, 8.25), (3, 1.6)), ((9, 7.4), (12, 8.05), (3, 0.95)),
        ((8.5, 5.75), (10, 6.35), (2, 1.45)), ((8, 4.75), (10, 5.35), (2, 1.15)), ((9, 4.25), (11, 5), (2, 0.85)), ((9, 6.95), (11, 7.9), (3, 0.75)), ((8, 7.2), (10.5, 7.8), (3, 1.65)),
        ((9, 6.95), (12, 7.55), (3, 1.3)), ((8, 4.75), (10, 5.3), (2, 1)), ((8, 4.2), (10, 4.9), (2, 1.15)), ((8, 4.7), (10, 5.1), (2, 1.15)), ((7, 5.1), (9, 5.45), (2, 1.4)),
        ((8, 5.2), (10, 6), (2, 1.05)), ((9, 5.45), (10, 6.3), (2.5, 1.3)), ((8.5, 4.35), (10, 5.25), (2, 1.4)), ((8, 5.1), (10, 5.25), (2, 1)),
    ],
    ("linux", True): [
        ((5, 4.05), (5.5, 4.5), (1, 0.45)), ((6, 6), (6, 6), (1, 0.6)), ((5, 3.5), (5, 3.5), (1, 0.8)), ((4, 4.05), (4, 4.25), (1, 0.45)), ((6, 4.25), (6, 4.5), (1, 0.85)),
        ((5, 5.3), (5.5, 5.45), (1, 0.2)), ((4.5, 3.4), (5, 3.6), (1, 0.7)), ((5, 4.15), (5, 4.05), (1, 0.25)), ((6, 4.65), (7, 4.6), (1, 0.85)), ((5.5, 5.05), (6, 5.5), (1, 0.5)),
        ((5, 4.95), (6, 5.15), (1, 0.4)), ((4, 3.75), (5, 4), (1, 0.6)), ((5, 3.15), (5, 3.25), (1, 0.5)), ((5.5, 4), (6, 4.25), (1, 0.3)), ((6, 5.15), (7, 5.2), (1, 0.6)),
        ((5, 5.1), (6, 4.95), (1, 1.1)), ((4, 3.2), (5, 3.3), (1, 0.55)), ((4.5, 3.35), (5, 3.55), (1, 0.7)), ((5, 3.5), (5, 3.35), (1, 0.45)), ((5, 5.15), (5, 5.1), (1, 0.55)),
        ((5, 4.1), (5.5, 4.3), (1, 0.7)), ((5, 4.3), (6, 4.25), (1, 0.5)), ((5, 4), (6, 4.1), (1, 0.35)), ((4, 3.5), (4, 3.75), (1, 0.6)),
    ],
    ("win32", False): [
        ((15, 8.9), (17, 10.5), (3, 3.25)), ((16, 8.65), (18, 10.8), (3, 3.1)), ((15.5, 8.5), (18, 10.7), (3, 3.4)), ((16, 7.9), (17, 10.05), (3, 2.95)), ((9, 5.85), (11, 7.1), (2, 1.75)),
        ((10, 4.95), (11, 6.6), (2, 1.95)), ((14, 7.1), (16, 8.95), (3, 2.8)), ((15, 8.45), (17, 10.25), (3, 3.05)), ((9, 5.6), (10, 6.95), (2, 1.85)), ((15, 8.15), (17, 10.5), (3, 2.9)),
        ((14.5, 8.4), (16, 9.95), (3, 2.65)), ((10.5, 5.9), (12, 7.35), (2, 2.35)), ((15, 8.5), (16.5, 10.15), (3, 2.9)), ((15, 10.4), (17, 11.75), (3, 2.85)), ((15, 8.8), (17, 10.7), (3, 3.3)),
        ((16, 9.35), (18, 11.25), (3, 3.55)), ((12, 8.5), (14, 9.95), (3, 2.8)), ((10.5, 6.65), (12, 8.05), (2, 2.3)), ((15, 7.4), (17, 9.4), (3, 3.1)), ((9, 4.25), (10, 5.75), (2, 1.95)),
        ((15, 8.25), (16, 9.9), (3, 2.45)), ((15, 9.3), (16.5, 11.35), (3, 3.6)), ((9, 4.5), (10.5, 5.75), (2, 2)), ((11, 5.85), (12, 6.9), (2, 1.95)),
    ],
    ("win32", True): [
        ((9, 5.35), (9.5, 5.65), (1.5, 1.05)), ((8.5, 5.8), (9, 5.95), (2, 0.9)), ((9, 6.4), (9, 6.5), (2, 0.9)), ((9, 7.35), (9, 7.55), (2, 0.95)), ((5, 3.4), (5, 3.45), (1, 0.3)),
        ((4, 4), (5, 4.05), (1, 0.3)), ((7, 5.15), (8, 4.85), (1, 0.75)), ((8, 5.9), (9, 5.95), (2, 1.3)), ((4, 3.1), (5, 2.75), (1, 0.15)), ((8, 6.65), (9, 6.7), (2, 1.1)),
        ((7, 6.25), (8, 6.55), (1, 1.05)), ((5, 4.45), (5, 4.35), (1, 0.25)), ((8, 5.65), (9, 5.85), (2, 0.7)), ((8.5, 6.1), (9, 6), (2, 0.95)), ((9, 4.65), (10, 4.65), (2, 0.5)),
        ((9, 6.35), (9, 6.25), (2, 0.85)), ((7, 5.85), (8, 5.55), (2, 0.5)), ((6, 5.05), (6, 5.2), (1, 0.45)), ((8, 5.8), (8, 5.8), (2, 0.75)), ((4, 3.7), (4, 3.65), (1, 0.25)),
        ((9, 5.4), (9.5, 5.45), (2, 0.55)), ((8, 5.65), (8, 5.7), (2, 0.95)), ((4, 2.4), (4, 2.55), (1, 0.45)), ((5, 3.65), (5, 3.75), (1, 0.6)),
    ],
}
