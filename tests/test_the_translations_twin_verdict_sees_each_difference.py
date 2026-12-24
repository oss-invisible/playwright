"""The verdict of ``test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py`` is green on two equal records and red on each difference it is there for, without a browser."""
from __future__ import annotations

import copy

import pytest

import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as twin

pytestmark = pytest.mark.unit


def _record():
    loads = [{"types": ["navigation"], "snapshots": ["<html>a</html>"] * len(twin.SNAPSHOTS),
              "times": {name: 100.0 + n for name in twin.TIMES}} for n in range(twin.LOADS)]
    return {"loads": loads, "requests": ["/page"] * twin.LOADS}


def test_two_equal_records_are_green():
    assert twin._verdict(_record(), _record()) == []


@pytest.mark.parametrize("change, word", [
    (lambda r: r["requests"].append("/model"), "requests"),
    (lambda r: r["loads"][3]["snapshots"].__setitem__(2, "<html>b</html>"), "document"),
    (lambda r: r["loads"][0]["types"].append("longtask"), "entry types"),
    (lambda r: [load["times"].__setitem__("load", load["times"]["load"] + 50) for load in r["loads"]], "longer"),
    (lambda r: [load["times"].__setitem__("load", load["times"]["load"] - 50) for load in r["loads"]], "shorter"),
], ids=["requests", "document", "entry-types", "longer", "shorter"])
def test_a_difference_is_red(change, word):
    ours = copy.deepcopy(_record())
    change(ours)
    problems = twin._verdict(_record(), ours)
    assert problems and word in "\n".join(problems), problems
