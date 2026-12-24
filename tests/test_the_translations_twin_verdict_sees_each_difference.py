"""The verdict of ``test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py`` is green on what F372 declares alone and red on each difference it is there for, without a browser."""
from __future__ import annotations

import copy

import pytest

import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as twin

pytestmark = pytest.mark.unit


def _record():
    loads = [{"types": ["navigation"], "snapshots": ["<html>a</html>"] * len(twin.SNAPSHOTS),
              "times": {name: 100.0 + n for name in twin.TIMES}} for n in range(twin.LOADS)]
    return {"loads": loads, "requests": ["/page"] * twin.LOADS}


def _ours():
    """Ours as declared: the retail record with the readings of ``DECLARED_LONGER`` longer."""
    record = _record()
    for load in record["loads"]:
        for name in twin.DECLARED_LONGER:
            load["times"][name] += 50
    return record


def _shift(record, name, ms):
    for load in record["loads"]:
        load["times"][name] += ms


def test_the_declared_difference_alone_is_green():
    assert twin._verdict(_record(), _ours()) == []


@pytest.mark.parametrize("change, word", [
    (lambda r: r["requests"].append("/model"), "requests"),
    (lambda r: r["loads"][3]["snapshots"].__setitem__(2, "<html>b</html>"), "document"),
    (lambda r: r["loads"][0]["types"].append("longtask"), "entry types"),
    (lambda r: _shift(r, "longest_gap", 50), "longest_gap (the longest gap between two turns of the zero-delay timer chain in the first 2 s): ours is longer"),
    (lambda r: _shift(r, "long_tasks", -50), "long_tasks (the total duration of the long tasks): ours is shorter"),
    (lambda r: _shift(r, "load", -100), "load (responseEnd to loadEventEnd): ours is shorter"),
    (lambda r: _shift(r, "load", -50), "load (responseEnd to loadEventEnd): what F372 declares (run 51577868939) is gone"),
    (lambda r: _shift(r, "dom_content_loaded", -50), "dom_content_loaded (responseEnd to domContentLoadedEventEnd): what F372 declares (run 51577868939) is gone"),
], ids=["requests", "document", "entry-types", "other-longer", "other-shorter", "declared-shorter", "load-gone", "dcl-gone"])
def test_a_difference_is_red(change, word):
    ours = copy.deepcopy(_ours())
    change(ours)
    problems = twin._verdict(_record(), ours)
    assert problems and word in "\n".join(problems), problems
