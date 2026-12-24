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
    return {"loads": loads, "gotos": twin.LOADS, "seconds": 343.0, "requests": ["/page"] * twin.LOADS, "background": 0, "neither": []}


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
    retail = _record()
    retail["background"] = 1
    assert twin._verdict(retail, _ours(), DECLARED) == []


@pytest.mark.parametrize("background, seconds", [(1, 299.0), (2, 599.0)], ids=["before-the-first-tick", "two-in-one-tick"])
def test_more_loads_in_the_background_on_retail_than_ticks_is_red(background, seconds):
    retail = _record()
    retail["background"], retail["seconds"] = background, seconds
    assert "F383 declares at most" in "\n".join(twin._verdict(retail, _ours(), DECLARED))


def test_a_goto_that_neither_browser_asks_for_is_red():
    retail, ours = _record(), _ours()
    retail["requests"].pop()
    ours["requests"].pop()
    assert "one each of 40" in "\n".join(twin._verdict(retail, ours, DECLARED))


#: The headers of the two requests of run 51609069431, the ones the grouping reads.
_GOTO = {"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "none", "sec-fetch-user": "?1"}
_BACKGROUND = {"sec-fetch-dest": "document", "sec-fetch-mode": "navigate", "sec-fetch-site": "none", "pragma": "no-cache", "cache-control": "no-cache"}


@pytest.mark.parametrize("path, headers, group", [
    ("/page", _GOTO, "goto"),
    ("/page", _BACKGROUND, "background"),
    ("/model", _GOTO, "neither"),
    ("/page", dict(_GOTO, pragma="no-cache"), "neither"),
    ("/page", dict(_BACKGROUND, cookie="a=1"), "neither"),
    ("/page", {name: value for name, value in _BACKGROUND.items() if name != "pragma"}, "neither"),
    ("/page", {name: value for name, value in _GOTO.items() if name != "sec-fetch-user"}, "neither"),
    ("/page", dict(_BACKGROUND, **{"sec-fetch-dest": "image"}), "neither"),
], ids=["goto", "background", "other-path", "goto-with-no-cache", "background-with-cookie", "background-without-pragma", "goto-without-user", "background-not-a-document"])
def test_a_request_is_of_one_group_by_its_headers(path, headers, group):
    assert twin._group(path, headers) == group
    assert twin._seen([(path, headers), ("/favicon.ico", {})])["requests"] == (["/page"] if group == "goto" else [])


@pytest.mark.parametrize("change, word", [
    (lambda r: r["requests"].append("/model"), "requests"),
    (lambda r: r.__setitem__("background", 1), "F383 declares is gone"),
    (lambda r: r["neither"].append(("/model", [])), "neither of a goto nor a load in the background"),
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
], ids=["requests", "ours-background", "neither-group", "document", "document-timed-load", "readings-missing", "readings-missing-timed", "entry-types", "other-longer", "other-shorter", "declared-shorter", "load-gone", "load-grown",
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
