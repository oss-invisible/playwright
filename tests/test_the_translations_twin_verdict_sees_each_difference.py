"""The verdict of ``test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py`` is green on what F372 declares alone and red on each difference it is there for, without a browser."""
from __future__ import annotations

import copy

import pytest

import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as twin

pytestmark = pytest.mark.unit


DECLARED = twin.DECLARED["win32", False]


def _record():
    loads = [{"types": ["navigation"], "snapshots": ["<html>a</html>"] * (len(twin.SNAPSHOTS) if n < twin.DOCUMENT_LOADS else 2),
              "times": {name: 100.0 + n for name in twin.TIMES}} for n in range(twin.LOADS)]
    return {"loads": loads, "requests": ["/page"] * twin.LOADS}


def _ours():
    """Ours as declared: the retail record with each declared reading 5 ms longer."""
    record = _record()
    for load in record["loads"]:
        for name in DECLARED:
            load["times"][name] += 5
    return record


def _shift(record, name, ms):
    for load in record["loads"]:
        load["times"][name] += ms


def test_the_declared_difference_alone_is_green():
    assert twin._verdict(_record(), _ours(), DECLARED) == []


@pytest.mark.parametrize("change, word", [
    (lambda r: r["requests"].append("/model"), "requests"),
    (lambda r: r["loads"][3]["snapshots"].__setitem__(2, "<html>b</html>"), "document"),
    (lambda r: r["loads"][30]["snapshots"].__setitem__(1, "<html>b</html>"), "load 31: the document"),
    (lambda r: r["loads"][3]["snapshots"].pop(), "load 4: the page read its document 2 times (3 expected)"),
    (lambda r: r["loads"][30]["snapshots"].pop(), "load 31: the page read its document 1 times (2 expected)"),
    (lambda r: r["loads"][0]["types"].append("longtask"), "entry types"),
    (lambda r: _shift(r, "long_tasks", 50), "long_tasks (the total duration of the long tasks): ours is longer"),
    (lambda r: _shift(r, "long_tasks", -50), "long_tasks (the total duration of the long tasks): ours is shorter"),
    (lambda r: _shift(r, "load", -100), "load (responseEnd to loadEventEnd): what F372 declares is gone"),
    (lambda r: _shift(r, "load", -5), "load (responseEnd to loadEventEnd): what F372 declares is gone"),
    (lambda r: _shift(r, "load", 9), "load (responseEnd to loadEventEnd): what F372 declares has grown"),
    (lambda r: _shift(r, "dom_content_loaded", -5), "dom_content_loaded (responseEnd to domContentLoadedEventEnd): what F372 declares is gone"),
    (lambda r: _shift(r, "dom_content_loaded", 9), "dom_content_loaded (responseEnd to domContentLoadedEventEnd): what F372 declares has grown"),
    (lambda r: _shift(r, "longest_gap", -5), "longest_gap (the longest gap between two turns of the zero-delay timer chain in the first 2 s): what F372 declares is gone"),
    (lambda r: _shift(r, "longest_gap", 3), "longest_gap (the longest gap between two turns of the zero-delay timer chain in the first 2 s): what F372 declares has grown"),
], ids=["requests", "document", "document-timed-load", "readings-missing", "readings-missing-timed", "entry-types", "other-longer", "other-shorter", "declared-shorter", "load-gone", "load-grown",
        "dcl-gone", "dcl-grown", "gap-gone", "gap-grown"])
def test_a_difference_is_red(change, word):
    ours = copy.deepcopy(_ours())
    change(ours)
    problems = twin._verdict(_record(), ours, DECLARED)
    assert problems and word in "\n".join(problems), problems


def test_the_same_page_arm_declares_no_gap():
    ours = _ours()
    _shift(ours, "longest_gap", 50)
    assert "longest_gap (" in "\n".join(twin._verdict(_record(), ours, twin.DECLARED["linux", True]))
