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
    (lambda r: _shift(r, "load", 90), "load (responseEnd to loadEventEnd): what F372 declares has grown"),
    (lambda r: _shift(r, "dom_content_loaded", -5), "dom_content_loaded (responseEnd to domContentLoadedEventEnd): what F372 declares is gone"),
    (lambda r: _shift(r, "dom_content_loaded", 70), "dom_content_loaded (responseEnd to domContentLoadedEventEnd): what F372 declares has grown"),
    (lambda r: _shift(r, "longest_gap", -40), "longest_gap (the longest gap between two turns of the zero-delay timer chain in the first 2 s): what F372 declares is gone"),
    (lambda r: _shift(r, "longest_gap", 155), "longest_gap (the longest gap between two turns of the zero-delay timer chain in the first 2 s): what F372 declares has grown"),
], ids=["requests", "ours-background", "neither-group", "document", "document-timed-load", "readings-missing", "readings-missing-timed", "entry-types", "other-longer", "other-shorter", "declared-shorter", "load-gone", "load-grown",
        "dcl-gone", "dcl-grown", "gap-gone", "gap-grown"])
def test_a_difference_is_red(change, word):
    ours = copy.deepcopy(_ours())
    change(ours)
    problems = twin._verdict(_record(), ours, DECLARED)
    assert problems and word in "\n".join(problems), problems


@pytest.mark.parametrize("retail_ms, longer, red", [(48.0, 32.0, False), (48.0, 44.0, True), (96.0, 64.0, False), (38.0, 35.0, True)],
                         ids=["slow-machine-inside", "slow-machine-over", "twice-as-slow-inside", "engine-77"])
def test_the_ceiling_of_a_new_page_under_windows_follows_the_time_of_retail(retail_ms, longer, red):
    retail = _record()
    for load in retail["loads"]:
        load["times"]["load"] = retail_ms
    ours = copy.deepcopy(retail)
    for load in ours["loads"]:
        load["times"]["load"] += longer
        for name in ("dom_content_loaded", "longest_gap"):
            load["times"][name] += 5
    assert ("load (responseEnd to loadEventEnd): what F372 declares has grown" in "\n".join(twin._verdict(retail, ours, DECLARED))) == red


def test_the_other_ceilings_are_in_ms():
    ours = _record()
    for load in ours["loads"]:
        for name in ("dom_content_loaded", "load", "longest_gap"):
            load["times"][name] += 5
    _shift(ours, "load", 13)
    assert "ceiling 17.0 ms" in "\n".join(twin._verdict(_record(), ours, twin.DECLARED["linux", False]))


def test_the_same_page_arm_declares_no_gap():
    ours = _ours()
    _shift(ours, "longest_gap", 50)
    assert "longest_gap (" in "\n".join(twin._verdict(_record(), ours, twin.DECLARED["linux", True]))


def _machine(dom_content_loaded, load_event):
    """A record of a machine whose retail reads ``dom_content_loaded`` and ``load_event`` ms: the ceilings of the same page under Windows depend on them."""
    record = _record()
    for load in record["loads"]:
        load["times"]["dom_content_loaded"] = dom_content_loaded
        load["times"]["load"] = load_event
    return record


@pytest.mark.parametrize("name, longer, red", [("longest_gap", 0.0, False), ("longest_gap", 1.7, False), ("longest_gap", 1.9, True), ("longest_gap", -1.0, True),
                                               ("dom_content_loaded", 6.7, False), ("dom_content_loaded", 6.9, True), ("load", 7.9, False), ("load", 8.1, True)])
def test_the_same_page_arm_under_windows_keeps_floor_and_ceiling_of_the_machines(name, longer, red):
    retail = _machine(8.0, 13.0)
    ours = copy.deepcopy(retail)
    for load in ours["loads"]:
        load["times"]["dom_content_loaded"] += 5
        load["times"]["load"] += 5
    for load, theirs in zip(ours["loads"], retail["loads"]):
        load["times"][name] = theirs["times"][name] + longer
    assert any(line.startswith(name + " (") for line in twin._verdict(retail, ours, twin.DECLARED["win32", True])) == red


@pytest.mark.parametrize("name, retail_ms, longer, red", [
    ("dom_content_loaded", 6.0, 5.45, False), ("dom_content_loaded", 6.0, 6.9, True),
    ("dom_content_loaded", 16.0, 13.5, False), ("dom_content_loaded", 16.0, 13.7, True), ("load", 26.0, 15.5, False), ("load", 26.0, 15.7, True),
    ("dom_content_loaded", 9.5, 7.95, False), ("load", 16.0, 8.6, False), ("dom_content_loaded", 8.0, 0.0, True), ("load", 13.0, 0.0, True)],
    ids=["dcl-fast-job-51749191450", "dcl-fast-job-over", "dcl-twice-as-slow-inside", "dcl-twice-as-slow-over", "load-twice-as-slow-inside", "load-twice-as-slow-over",
         "dcl-slow-job-51823879333", "load-slow-job-51823879333", "dcl-gone", "load-gone"])
def test_the_ceilings_of_the_same_page_under_windows_follow_the_time_of_retail(name, retail_ms, longer, red):
    times = {"dom_content_loaded": 8.0, "load": 13.0, name: retail_ms}
    retail = _machine(times["dom_content_loaded"], times["load"])
    ours = copy.deepcopy(retail)
    for load in ours["loads"]:
        load["times"]["dom_content_loaded"] += 5
        load["times"]["load"] += 5
    for load in ours["loads"]:
        load["times"][name] = retail_ms + longer
    assert any(line.startswith(name + " (") for line in twin._verdict(retail, ours, twin.DECLARED["win32", True])) == red


def test_the_longer_gap_the_published_version_has_on_the_same_page_under_windows_is_green():
    retail = _record()
    for load in retail["loads"]:
        load["times"]["longest_gap"] = 6.0
    ours = copy.deepcopy(retail)
    for load in ours["loads"]:
        load["times"]["dom_content_loaded"] += 5
        load["times"]["load"] += 5
        load["times"]["longest_gap"] += 1
    assert twin._verdict(retail, ours, twin.DECLARED["win32", True]) == []


#: (median of retail, mean of the middle half of ours minus retail) of the longest gap in ms, of the 28 Windows jobs of a new page the floor comes from (the e2e's docstring names the runs).
GAP_NEW_PAGE_WIN = [(11, 3.65), (10, 4.2), (15, 7.55), (14, 12.75), (12, 3.95), (11.5, 4.25), (14, 9.75), (11, 1.4), (14.5, 9.5), (11, 3.35), (14, 6.45), (14, 11.25), (11, 3.55), (12, 4.1),
                    (15, 8.45), (15, 14.1), (14, 6.6), (15, 11.3), (10.5, 2.45), (13, 9.3), (10, 3.7), (11, 4.5), (15, 4.35), (14, 6.6), (9, 2.25), (10.5, 3.1), (15, 6.85), (11, -0.15)]


def _gap_is_red(retail_gap, longer):
    """Whether the verdict of a new page under Windows names the longest gap, with retail at ``retail_gap`` ms and ours ``longer`` ms above it in each round."""
    retail = _record()
    for load in retail["loads"]:
        load["times"]["longest_gap"] = float(retail_gap)
    ours = copy.deepcopy(retail)
    for load in ours["loads"]:
        load["times"]["dom_content_loaded"] += 5
        load["times"]["load"] += 5
        load["times"]["longest_gap"] += longer
    return any(line.startswith("longest_gap (") for line in twin._verdict(retail, ours, DECLARED))


def test_the_gap_of_each_machine_of_a_new_page_under_windows_is_green():
    assert [(retail, longer) for retail, longer in GAP_NEW_PAGE_WIN if _gap_is_red(retail, longer)] == []


@pytest.mark.parametrize("longer, red", [(-2.7, False), (-2.8, True), (14.2, False), (14.4, True)], ids=["at-the-floor-inside", "under-the-floor", "at-the-ceiling-inside", "over-the-ceiling"])
def test_the_gap_of_a_new_page_under_windows_has_floor_and_ceiling_as_shares_of_retail(longer, red):
    assert _gap_is_red(11, longer) == red
