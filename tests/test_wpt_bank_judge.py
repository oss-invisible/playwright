"""The judge of the web-platform-tests bank (wpt_bank/judge.py): what is red, what is green, and that the lists only shorten."""
import importlib.util
import sys
from pathlib import Path

import pytest

# Loaded under a name of its own: official_suite holds a judge.py too, and one process imports both.
_SPEC = importlib.util.spec_from_file_location("wpt_bank_judge", Path(__file__).resolve().parents[1] / "wpt_bank" / "judge.py")
judge = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = judge
_SPEC.loader.exec_module(judge)

pytestmark = pytest.mark.unit

SUITE, RETAIL = "abc", "159.0"
CLASSES = {"F1": ("F1", "F1", "no", "-"), "F2": ("F2", "F2", "yes", "-")}


def page(*subtests, harness=0):
    return judge.outcomes({"report": {"harness": [harness, None], "tests": [list(s) for s in subtests]}, "outcome": None})


def lists(muted=(), differences=(), not_comparable=(), unstable=()):
    return {"header": judge.header(SUITE, RETAIL), "unstable_header": judge.header(SUITE, RETAIL), "unstable": dict(unstable), "muted": {(s, u): "times out" for s, u in muted},
            "differences": dict(differences), "not_comparable": {(s, u): "r" for s, u in not_comparable}, "classes": CLASSES}


def round_of(ours, retail, system="windows", repeats=1, muted=()):
    key = (system, "/a.html")
    results = {("retail", n): retail for n in range(repeats + 1)}
    results.update({("ours", n): ours for n in range(repeats + 1)})
    return {"pages": {key: repeats}, "results": {key: results}, "again": {key} if ours != retail else set(), "muted": set(muted),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {system}, "left_out": {}}


def two_systems(ours, linux_retail, windows_retail, muted=()):
    """One page of Linux and the same page of Windows, one pass each; ours of Windows equals its retail."""
    keys = [("linux", "/a.html"), ("windows", "/a.html")]
    sides = {keys[0]: (ours, linux_retail), keys[1]: (windows_retail, windows_retail)}
    results = {key: {("ours", 0): a, ("retail", 0): b} for key, (a, b) in sides.items() if b is not None}
    results.update({key: {("ours", 0): a} for key, (a, b) in sides.items() if b is None})
    return {"pages": {key: 1 for key in keys}, "results": results, "again": set(), "muted": set(muted),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {"linux", "windows"}, "left_out": {}}


def reds(the_lists, got, **flags):
    return judge.judge(the_lists, got, **flags)[0]


PASS, FAIL = page(("t", 0, None)), page(("t", 1, "boom"))
LISTED = [(("windows", "/a.html", "t"), ("FAIL", "PASS", "F1"))]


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
    assert "not among the tests" in reds(lists(muted=[("windows", "/gone.html")]), round_of(PASS, PASS))[0]


def test_a_page_retail_answers_in_part_is_judged():
    partly = page(("t", 0, None), ("u", 3, None), harness=2)
    assert judge.answered(partly)
    assert not judge.answered(page(("u", 2, None), harness=2))


def test_a_missing_pass_is_red():
    got = round_of(FAIL, PASS)
    del got["results"]["windows", "/a.html"]["ours", 1]
    assert reds(lists(differences=LISTED), got)[0].startswith("missing")


def test_a_page_not_comparable_on_windows_is_judged_on_linux():
    on_linux = round_of(PASS, PASS, system="linux")
    missing_b = lists(not_comparable=[("windows", "/a.html"), ("windows", "/b.html")])
    assert "not judged on Linux" in reds(missing_b, on_linux)[0]
    assert reds(lists(not_comparable=[("windows", "/a.html")]), on_linux) == []
    both = [("windows", "/a.html"), ("windows", "/b.html"), ("linux", "/b.html")]
    assert reds(lists(not_comparable=both), on_linux) == []


def test_on_linux_the_reference_is_windows_retail():
    assert reds(lists(), two_systems(PASS, FAIL, PASS)) == []  # ours went to Windows
    found = reds(lists(), two_systems(FAIL, FAIL, PASS))  # ours is what Linux does
    assert len(found) == 1 and found[0].startswith("linux /a.html t: ours FAIL, retail PASS, not listed")


def test_on_linux_a_page_the_windows_runner_cannot_answer_is_judged_against_linux_retail():
    unfit = lists(not_comparable=[("windows", "/a.html")])
    got = two_systems(FAIL, FAIL, PASS)
    del got["pages"]["windows", "/a.html"], got["results"]["windows", "/a.html"]
    assert reds(unfit, got) == []


def test_a_page_linux_retail_is_not_asked_is_still_judged_against_windows():
    got = two_systems(FAIL, None, PASS, muted=[("linux", "/a.html")])
    assert "ours FAIL, retail PASS" in reds(lists(muted=[("linux", "/a.html")]), got)[0]


def test_a_page_windows_did_not_run_is_red_on_linux():
    got = two_systems(PASS, PASS, PASS)
    del got["results"]["windows", "/a.html"]
    assert any("Windows retail did not run" in line for line in reds(lists(), got))


def test_a_page_windows_retail_is_silent_on_is_judged_against_linux_retail():
    silent = [("windows", "/a.html")]
    got = two_systems(FAIL, PASS, PASS, muted=silent)
    del got["pages"]["windows", "/a.html"], got["results"]["windows", "/a.html"]
    got["systems"] = {"linux"}
    assert "ours FAIL, retail PASS" in reds(lists(muted=silent), got)[0]


def test_a_missing_pass_of_ours_on_a_borrowed_page_is_red():
    got = two_systems(PASS, PASS, PASS)
    del got["results"]["linux", "/a.html"]["ours", 0]
    assert any(line.startswith("missing: linux") for line in reds(lists(), got))


def test_a_linux_line_of_not_comparable_without_its_windows_line_is_red():
    got = round_of(PASS, PASS)
    got["systems"] = {"linux"}
    got["pages"], got["results"] = {}, {}
    assert any("and not for windows" in line for line in reds(lists(not_comparable=[("linux", "/b.html")]), got))


def test_which_pages_a_job_does_not_run():
    held = lists(muted=[("linux", "/linux-mute.html"), ("windows", "/windows-mute.html"), ("linux", "/both.html")],
                 not_comparable=[("windows", "/unfit.html"), ("windows", "/both.html"), ("linux", "/nowhere.html")])
    windows = {"/windows-mute.html", "/unfit.html", "/both.html"}
    assert judge.skipped(held, "windows", True) == (windows, windows)
    unrun, unasked = judge.skipped(held, "linux", True)
    assert unrun == {"/both.html", "/nowhere.html"}
    assert unasked == unrun | {"/linux-mute.html"}
    assert judge.skipped(held, "linux", False) == ({"/nowhere.html"}, {"/nowhere.html"})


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


def test_a_variant_with_spaces_is_one_page():
    assert judge.pages_of("/a.html?x y z\n/b.html\n\n") == ["/a.html?x y z", "/b.html"]


def test_every_browser_of_the_bank_is_the_engine_of_the_round():
    source = (Path(judge.__file__).parent / "run.py").read_text(encoding="utf-8")
    launches = [line for line in source.splitlines() if "with InvisiblePlaywright(" in line]
    assert launches and all("binary_path=ENGINE" in line for line in launches)


def test_the_lists_of_this_tree_hold_together():
    held = judge.read_lists(lambda name: (judge.HERE / name).read_text(encoding="utf-8"))
    assert {value[2] for value in held["differences"].values()} <= set(held["classes"])
    assert all(row[2] in ("yes", "no") for row in held["classes"].values())
    assert held["header"].startswith("# suite ")
    assert set(held["not_comparable"])


ADMITTED = [(("windows", "/a.html", "t"), ("FAIL/PASS", "FAIL:4/11 PASS:7/11"))]


def test_where_retail_does_not_settle_an_outcome_of_retail_passes_and_another_one_is_red():
    assert reds(lists(unstable=ADMITTED), round_of(FAIL, PASS)) == []
    assert reds(lists(unstable=ADMITTED), round_of(PASS, PASS)) == []
    assert "not listed" in reds(lists(unstable=ADMITTED), round_of(page(("t", 2, None)), PASS))[0]


def test_a_line_of_unstable_needs_two_outcomes_of_retail_and_no_line_of_differences():
    one = [(ADMITTED[0][0], ("PASS", "PASS:11/11"))]
    assert "one outcome only" in reds(lists(unstable=one), round_of(PASS, PASS))[0]
    both = reds(lists(unstable=ADMITTED, differences=LISTED), round_of(PASS, PASS))
    assert any("and in unstable.tsv" in red for red in both)


def test_unstable_may_only_shorten_once_the_base_holds_it():
    base = lists()
    assert "a new line of unstable.tsv" in judge.shortened(base, lists(unstable=ADMITTED))[0]
    base["unstable_header"] = ""
    assert judge.shortened(base, lists(unstable=ADMITTED)) == []


def test_a_study_writes_the_sub_tests_retail_does_not_settle_and_nothing_of_ours():
    got = round_of(page(("t", 2, None)), PASS, repeats=2)
    got["results"]["windows", "/a.html"]["retail", 1] = FAIL
    assert judge.studied(lists(), got) == [("windows", "/a.html", "t", "FAIL/PASS", "FAIL:1/3 PASS:2/3")]
    assert judge.studied(lists(), round_of(FAIL, PASS)) == []
