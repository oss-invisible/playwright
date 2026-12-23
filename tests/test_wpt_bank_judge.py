"""The judge of the web-platform-tests bank (wpt_bank/judge.py): what is red, what is green, and that the lists only shorten."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wpt_bank"))
import judge

pytestmark = pytest.mark.unit

SUITE, RETAIL = "abc", "159.0"
CLASSES = {"F1": ("F1", "F1", "no", "-"), "F2": ("F2", "F2", "yes", "-")}


def page(*subtests, harness=0):
    return judge.outcomes({"report": {"harness": [harness, None], "tests": [list(s) for s in subtests]}, "outcome": None})


def lists(muted=(), differences=(), not_comparable=()):
    return {"header": judge.header(SUITE, RETAIL), "muted": {(s, u): "times out" for s, u in muted},
            "differences": dict(differences), "not_comparable": {u: "r" for u in not_comparable}, "classes": CLASSES}


def round_of(ours, retail, system="linux", repeats=1, muted=()):
    key = (system, "/a.html")
    results = {("retail", n): retail for n in range(repeats + 1)}
    results.update({("ours", n): ours for n in range(repeats + 1)})
    return {"pages": {key: repeats}, "results": {key: results}, "again": {key} if ours != retail else set(), "muted": set(muted),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {system}, "left_out": {}}


def reds(the_lists, got, **flags):
    return judge.judge(the_lists, got, **flags)[0]


PASS, FAIL = page(("t", 0, None)), page(("t", 1, "boom"))
LISTED = [(("linux", "/a.html", "t"), ("FAIL", "PASS", "F1"))]


def test_the_same_outcomes_are_green():
    assert reds(lists(), round_of(PASS, PASS)) == []
    assert reds(lists(), round_of(FAIL, FAIL)) == []


def test_a_difference_is_red_unless_it_is_listed():
    assert "not listed" in reds(lists(), round_of(FAIL, PASS))[0]
    assert reds(lists(differences=LISTED), round_of(FAIL, PASS)) == []


def test_a_listed_difference_with_other_outcomes_is_red():
    assert "listed as" in reds(lists(differences=LISTED), round_of(page(("t", 3, None)), PASS))[0]


def test_a_listed_difference_that_is_gone_is_red():
    assert "remove its line" in reds(lists(differences=LISTED), round_of(PASS, PASS))[0]


def test_a_difference_of_an_unknown_class_is_red_and_an_open_class_only_in_a_release():
    unknown = [(LISTED[0][0], ("FAIL", "PASS", "?"))]
    assert "not in classes.tsv" in reds(lists(differences=unknown), round_of(FAIL, PASS))[0]
    open_one = [(LISTED[0][0], ("FAIL", "PASS", "F2"))]
    assert reds(lists(differences=open_one), round_of(FAIL, PASS)) == []
    assert "still open" in reds(lists(differences=open_one), round_of(FAIL, PASS), release=True)[0]


def test_a_page_that_gives_nothing_in_retail_has_to_be_listed_as_muted():
    silent = page(("t", 3, None), harness=2)
    assert "gives nothing in retail" in reds(lists(), round_of(PASS, silent))[0]


def test_a_muted_page_that_is_not_among_the_tests_is_red():
    assert "not among the tests" in reds(lists(muted=[("linux", "/gone.html")]), round_of(PASS, PASS))[0]


def test_a_page_retail_answers_in_part_is_judged():
    partly = page(("t", 0, None), ("u", 3, None), harness=2)
    assert judge.answered(partly)
    assert not judge.answered(page(("u", 2, None), harness=2))


def test_a_missing_pass_is_red():
    got = round_of(FAIL, PASS)
    del got["results"]["linux", "/a.html"]["ours", 1]
    assert reds(lists(differences=LISTED), got)[0].startswith("missing")


def test_a_page_not_comparable_on_windows_is_judged_on_linux():
    assert "not judged on Linux" in reds(lists(not_comparable=["/b.html"]), round_of(PASS, PASS))[0]
    assert reds(lists(not_comparable=["/a.html"]), round_of(PASS, PASS)) == []


def test_a_port_in_a_name_is_the_same_name_on_both_sides():
    assert page(("from port 40123", 0, None)) == page(("from port 50999", 0, None))


def test_the_lists_only_shorten_for_the_same_suite_and_retail():
    base, more = lists(), lists(differences=LISTED)
    assert judge.shortened(more, base) == []
    assert "may only shorten" in judge.shortened(base, more)[0]
    assert judge.shortened(dict(base, header="# suite old retail 1"), more) == []


def test_a_page_that_kept_retail_busy_gets_ours_the_time_too():
    page = {"url": "/a.html", "timeout": None}
    assert judge.guard(page, {}) == 30.0
    assert judge.guard(page, {"/a.html": 2.0}) == 30.0
    assert judge.guard(page, {"/a.html": 147.0}) == 294.0


def test_the_lists_of_this_tree_hold_together():
    held = judge.read_lists(lambda name: (judge.HERE / name).read_text(encoding="utf-8"))
    assert {value[2] for value in held["differences"].values()} <= set(held["classes"])
    assert all(row[2] in ("yes", "no") for row in held["classes"].values())
    assert held["header"].startswith("# suite ")
    assert set(held["not_comparable"])
