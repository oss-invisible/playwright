"""The judge of the web-platform-tests bank (wpt_bank/judge.py): what is red, what is green, and that the lists only shorten."""
import importlib.util
import json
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
IMAGES = {"linux": "ubuntu24", "windows": "win25"}
CLASSES = {"F1": ("F1", "F1", "no", "-"), "F2": ("F2", "F2", "yes", "-")}


def page(*subtests, harness=0):
    return judge.outcomes({"report": {"harness": [harness, None], "tests": [list(s) for s in subtests]}, "outcome": None})


def lists(muted=(), differences=(), not_comparable=(), unstable=()):
    return {"header": judge.header(SUITE, RETAIL), "studies": {"1": (SUITE, RETAIL, IMAGES), "2": (SUITE, RETAIL, IMAGES)}, "unstable": dict(unstable), "muted": {(s, u): "times out" for s, u in muted},
            "differences": dict(differences), "not_comparable": {(s, u): "r" for s, u in not_comparable}, "classes": CLASSES}


def round_of(ours, retail, system="windows", repeats=1, muted=()):
    key = (system, "/a.html")
    results = {("retail", n): retail for n in range(repeats + 1)}
    results.update({("ours", n): ours for n in range(repeats + 1)})
    return {"pages": {key: repeats}, "results": {key: results}, "again": {key} if ours != retail else set(), "muted": set(muted),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {system}, "images": {s: {i} for s, i in IMAGES.items()}, "left_out": {}}


def two_systems(ours, linux_retail, windows_retail, muted=()):
    """One page of Linux and the same page of Windows, one pass each; ours of Windows equals its retail."""
    keys = [("linux", "/a.html"), ("windows", "/a.html")]
    sides = {keys[0]: (ours, linux_retail), keys[1]: (windows_retail, windows_retail)}
    results = {key: {("ours", 0): a, ("retail", 0): b} for key, (a, b) in sides.items() if b is not None}
    results.update({key: {("ours", 0): a} for key, (a, b) in sides.items() if b is None})
    return {"pages": {key: 1 for key in keys}, "results": results, "again": set(), "muted": set(muted),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {"linux", "windows"}, "images": {s: {i} for s, i in IMAGES.items()}, "left_out": {}}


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


HUNG = {"(harness)": ("NO_RESULT", "NO_RESULT")}


def four_passes(ours, linux_retail):
    """A borrowed page run four times on Linux, once on Windows where both sides pass."""
    got = two_systems(PASS, PASS, PASS)
    key = ("linux", "/a.html")
    got["pages"][key] = 3
    got["results"][key] = {(side, n): passes[n] for side, passes in (("ours", ours), ("retail", linux_retail)) for n in range(4)}
    got["again"] = {key}
    return got


@pytest.mark.parametrize("ours, linux_retail", [
    ([FAIL, PASS, PASS, PASS], [FAIL, FAIL, PASS, PASS]),  # F341: the interim response times, both sides over the bound at times
    ([FAIL, PASS, PASS, PASS], [FAIL, PASS, PASS, PASS]),
    ([FAIL, FAIL, FAIL, PASS], [FAIL, FAIL, FAIL, FAIL]),  # F344: the Linux retail of the runner fails it every time
])
def test_a_linux_count_the_linux_retail_shares_is_not_a_difference(ours, linux_retail):
    shared = []
    assert reds(lists(), four_passes(ours, linux_retail), shared=shared) == []
    failed = [sum(result is FAIL for result in side) for side in (ours, linux_retail)]
    counts = [f"{n}/4 (boom)" for n in failed]
    assert shared == ["linux /a.html t: ours failed {}, Linux retail {}, Windows retail PASS".format(*counts)]


@pytest.mark.parametrize("ours, linux_retail", [
    ([FAIL, FAIL, PASS, PASS], [PASS, PASS, PASS, PASS]),  # F341, the line the Linux retail never fails
    ([page(), PASS, PASS, PASS], [PASS, PASS, PASS, PASS]),  # a pass of ours without the sub-test
    ([FAIL, FAIL, FAIL, FAIL], [FAIL, FAIL, FAIL, FAIL]),  # ours never reads what Windows retail reads
    ([FAIL, FAIL, FAIL, PASS], [FAIL, PASS, PASS, PASS]),  # ours fails a larger share than the Linux retail
    ([PASS, page(), PASS, PASS], [PASS, HUNG, PASS, PASS]),  # a pass of retail without a result explains nothing
    ([page(), PASS, PASS, PASS], [page(), PASS, PASS, PASS]),  # and a missing sub-test is not explained by retail missing it too
])
def test_a_linux_outcome_the_runner_does_not_explain_stays_red(ours, linux_retail):
    found = reds(lists(), four_passes(ours, linux_retail))
    assert len(found) == 1 and "not listed" in found[0], found


@pytest.mark.parametrize("ours, linux_retail", [
    ([FAIL, FAIL, FAIL, PASS], [FAIL, PASS, page(), page()]),  # a pass of retail without the sub-test is not a failure of it
    ([page(("t", 3, None)), PASS, PASS, PASS], [FAIL, PASS, PASS, PASS]),  # an outcome neither retail gives
    ([page(("t", 2, None)), PASS, PASS, PASS], [PASS, page(("t", 2, None), harness=2), PASS, PASS]),  # nor one only a pass without a result gives
])
def test_only_a_pass_of_the_linux_retail_that_holds_the_sub_test_explains_one_of_ours(ours, linux_retail):
    found = reds(lists(), four_passes(ours, linux_retail))
    assert len(found) == 1 and "not listed" in found[0], found


def test_a_linux_retail_without_one_result_explains_nothing():
    got = four_passes([PASS] * 4, [HUNG] * 4)
    got["results"]["windows", "/a.html"]["retail", 1] = FAIL
    found = reds(lists(), got)
    assert any(red.startswith("linux /a.html t: ours PASS, retail FAIL/PASS, not listed") for red in found), found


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


KEY = ("windows", "/a.html", "t")


def row(retail="FAIL:4/11 PASS:7/11", ours="FAIL:3/11 PASS:8/11", study="1"):
    return [(KEY, {study: (retail, ours)})]


ADMITTED = row()


def test_where_retail_does_not_settle_an_outcome_of_retail_passes_and_another_one_is_red():
    assert reds(lists(unstable=ADMITTED), round_of(FAIL, PASS)) == []
    assert reds(lists(unstable=ADMITTED), round_of(PASS, PASS)) == []
    assert "not listed" in reds(lists(unstable=ADMITTED), round_of(page(("t", 2, None)), PASS))[0]


def test_an_outcome_retail_gave_in_any_of_the_studies_passes():
    two = [(KEY, {"1": ("PASS:11/11", "PASS:11/11"), "2": ("FAIL:1/11 PASS:10/11", "PASS:11/11")})]
    assert reds(lists(unstable=two), round_of(FAIL, PASS)) == []


def test_a_mixed_outcome_of_ours_partly_outside_those_of_retail_is_red():
    got = round_of(PASS, PASS)
    got["results"]["windows", "/a.html"].update({("ours", 1): page(("t", 2, None)), ("retail", 1): FAIL})
    got["again"] = {("windows", "/a.html")}
    assert "not listed" in reds(lists(unstable=ADMITTED), got)[0]


def test_a_line_of_unstable_needs_two_outcomes_of_retail_counted_over_the_study_and_no_line_of_differences():
    def red_of(*value):
        return reds(lists(unstable=row(*value)), round_of(PASS, PASS))

    assert "one outcome only" in red_of("PASS:11/11", "PASS:11/11")[0]
    assert "admits MISSING" in red_of("MISSING:1/11 PASS:10/11")[0]
    for times in ("FAIL:0/11 PASS:11/11", "FAIL:1/3 PASS:2/3", "FAIL:5/11 PASS:7/11", ""):
        assert any("counts" in red for red in red_of(times)), times
        assert any("counts" in red for red in red_of("FAIL:4/11 PASS:7/11", times)), times
    both = reds(lists(unstable=ADMITTED, differences=LISTED), round_of(PASS, PASS))
    assert any("and in unstable.tsv" in red for red in both)


def test_a_line_without_its_study_is_red():
    assert "does not name its study 9" in reds(lists(unstable=row(study="9")), round_of(PASS, PASS))[0]


def test_a_study_of_another_retail_suite_or_runner_image_is_red():
    for head in ((SUITE, "158.0", IMAGES), ("other", RETAIL, IMAGES)):
        the_lists = lists(unstable=ADMITTED)
        the_lists["studies"]["1"] = head
        assert "study the pages again" in reds(the_lists, round_of(PASS, PASS))[0], head
    moved = lists(unstable=ADMITTED)
    moved["studies"]["1"] = (SUITE, RETAIL, dict(IMAGES, windows="win28"))
    assert "windows image win28" in reds(moved, round_of(PASS, PASS))[0]


def test_two_lines_of_one_study_for_one_sub_test_are_refused():
    two = {"unstable.tsv": "system\turl\tsubtest\tstudy\tretail\tours\tlinux_retail\n" + "linux\t/a.html\tt\t1\tPASS:11/11\tPASS:11/11\t-\n" * 2}
    with pytest.raises(ValueError, match="two lines of study 1"):
        judge.read_lists(lambda name: two.get(name, "column\n"))


def test_a_linux_line_judged_against_windows_retail_needs_the_windows_image_of_its_study():
    the_lists = lists(unstable=[(("linux", "/a.html", "t"), {"1": ("FAIL:4/11 PASS:7/11", "PASS:11/11")})])
    the_lists["studies"]["1"] = (SUITE, RETAIL, dict(IMAGES, windows="win28"))
    assert "windows image win28" in reds(the_lists, two_systems(PASS, PASS, PASS))[0]


def test_a_line_that_ours_fails_more_often_than_retail_is_red():
    found = reds(lists(unstable=row("FAIL:1/11 PASS:10/11", "FAIL:11/11")), round_of(FAIL, PASS))
    assert len(found) == 1 and "a defect, not unstable" in found[0]
    assert reds(lists(unstable=row("FAIL:1/11 PASS:10/11", "FAIL:6/11 PASS:5/11")), round_of(PASS, PASS)) == []
    assert reds(lists(unstable=row("FAIL:10/11 PASS:1/11", "PASS:11/11")), round_of(PASS, PASS)) == []


def test_the_exact_test_of_fisher():
    assert judge.fisher(11, 11, 0, 11) == pytest.approx(1 / 705432)
    assert judge.fisher(3, 11, 3, 11) == pytest.approx(50919 / 74613)


def test_unstable_grows_only_with_the_proof_of_a_study_of_retail():
    base = lists()
    unproven = row("PASS:11/11", "FAIL:3/11 PASS:8/11")
    assert "without its proof" in judge.shortened(base, lists(unstable=unproven))[0]
    assert judge.shortened(base, lists(unstable=ADMITTED)) == []
    # the outcomes of several studies of a new line prove it together
    both = [(KEY, {"1": ("PASS:11/11", "PASS:11/11"), "2": ("FAIL:11/11", "PASS:11/11")})]
    assert judge.shortened(base, lists(unstable=both)) == []
    # the numbers of a study the base holds do not gain an outcome; a study new to the line may count one
    wider = row("FAIL:1/11 PASS:9/11 TIMEOUT:1/11")
    assert "a new outcome" in judge.shortened(lists(unstable=ADMITTED), lists(unstable=wider))[0]
    counted = [(KEY, {"1": ADMITTED[0][1]["1"], "2": ("PASS:10/11 TIMEOUT:1/11", "PASS:11/11")})]
    assert judge.shortened(lists(unstable=ADMITTED), lists(unstable=counted)) == []
    assert judge.shortened(lists(unstable=wider), lists(unstable=ADMITTED)) == []
    base["studies"] = {}
    assert judge.shortened(base, lists(unstable=ADMITTED)) == []


def studied_of(retail, ours=None, system="windows", run="1"):
    got = round_of(PASS, PASS, system=system, repeats=10)
    got["results"][system, "/a.html"].update({("retail", n): result for n, result in enumerate(retail)})
    got["results"][system, "/a.html"].update({("ours", n): result for n, result in enumerate(ours or [PASS] * 11)})
    return run, got


def test_a_study_writes_the_sub_tests_retail_does_not_settle_with_the_times_of_both():
    one = studied_of([PASS] * 10 + [FAIL], ours=[page(("t", 2, None))] + [PASS] * 10)
    assert judge.studied(lists(), [one]) == ([(*KEY, "1", "FAIL:1/11 PASS:10/11", "PASS:10/11 TIMEOUT:1/11", "-")], [])
    assert judge.studied(lists(), [studied_of([PASS] * 11)]) == ([], [])
    assert judge.studied(lists(), [studied_of([PASS] * 11, ours=[FAIL] * 5 + [PASS] * 6)]) == ([], [])


def test_studies_add_up_the_outcomes_of_retail():
    rows, notes = judge.studied(lists(), [studied_of([PASS] * 11), studied_of([FAIL] * 11, run="2")])
    assert [(found[3], found[4]) for found in rows] == [("1", "PASS:11/11"), ("2", "FAIL:11/11")] and notes == []


def test_a_study_refuses_what_ours_fails_more_often_than_retail():
    hung = {"(harness)": ("NO_RESULT", "NO_RESULT")}
    for failed in (FAIL, hung, page()):
        rows, notes = judge.studied(lists(), [studied_of([PASS] * 10 + [FAIL], ours=[failed] * 11)])
        assert rows == [] and "a defect" in notes[0], failed


def test_a_study_takes_neither_an_absent_sub_test_nor_a_pass_without_result_for_an_outcome_of_retail():
    hung = {"(harness)": ("NO_RESULT", "NO_RESULT")}
    assert judge.studied(lists(), [studied_of([PASS] * 10 + [page()])]) == ([], [])
    assert judge.studied(lists(), [studied_of([PASS] * 10 + [hung])]) == ([], [])


def test_a_study_leaves_out_a_page_that_did_not_run_every_pass():
    got = round_of(PASS, PASS, repeats=1)
    got["results"]["windows", "/a.html"]["retail", 1] = FAIL
    assert judge.studied(lists(), [("1", got)]) == ([], ["study 1 windows /a.html: 2 passes of retail, 2 of ours"])


def test_a_study_of_a_linux_page_takes_the_outcomes_of_the_retail_it_is_judged_against():
    got = two_systems(PASS, FAIL, PASS)
    for system, result in (("linux", FAIL), ("windows", PASS)):
        got["results"][system, "/a.html"].update({("retail", n): result for n in range(11)})
        got["results"][system, "/a.html"].update({("ours", n): PASS for n in range(11)})
    got["results"]["windows", "/a.html"]["retail", 10] = page(("t", 2, None))
    both = judge.studied(lists(), [("1", got)])[0]
    assert [(found[0], found[4]) for found in both] == [("linux", "PASS:10/11 TIMEOUT:1/11"), ("windows", "PASS:10/11 TIMEOUT:1/11")]
    own = judge.studied(lists(not_comparable=[("windows", "/a.html")]), [("1", got)])[0]
    assert [found[0] for found in own] == ["windows"]


LINUX_KEY = ("linux", "/a.html", "t")


def borrowed_line(retail="FAIL:1/11 PASS:10/11", ours="FAIL:10/11 PASS:1/11", linux="FAIL:8/11 PASS:3/11"):
    the_lists = lists(unstable=[(LINUX_KEY, {"1": (retail, ours)})])
    the_lists["stock"] = {(*LINUX_KEY, "1"): linux} if linux else {}
    return the_lists


def linux_study(linux_retail, ours, windows_retail, run="1"):
    keys = [("linux", "/a.html"), ("windows", "/a.html")]
    results = {key: {} for key in keys}
    for n in range(11):
        results[keys[0]][("retail", n)] = linux_retail[n]
        results[keys[0]][("ours", n)] = ours[n]
        results[keys[1]][("retail", n)] = windows_retail[n]
        results[keys[1]][("ours", n)] = windows_retail[n]
    got = two_systems(PASS, PASS, PASS)
    got.update(pages={key: 10 for key in keys}, results=results)
    return run, got


def test_the_frequency_of_a_borrowed_linux_line_is_compared_with_the_linux_retail_of_the_runner():
    assert reds(borrowed_line(), two_systems(PASS, PASS, PASS)) == []
    assert "a defect, not unstable" in reds(borrowed_line(linux=None), two_systems(PASS, PASS, PASS))[0]


def test_an_outcome_only_the_linux_retail_gives_is_red():
    hung = page(("t", 2, None))
    the_lists = borrowed_line(linux="TIMEOUT:11/11", ours="FAIL:1/11 PASS:10/11")
    found = reds(the_lists, two_systems(hung, hung, PASS))
    assert any("ours TIMEOUT, retail PASS, not listed" in red for red in found), found


def test_a_frequency_that_is_not_the_one_of_the_linux_retail_is_red():
    for ours, linux in (("FAIL:11/11", "FAIL:1/11 PASS:10/11"), ("PASS:11/11", "FAIL:11/11")):
        found = reds(borrowed_line(ours=ours, linux=linux), two_systems(PASS, PASS, PASS))
        assert len(found) == 1 and "do not fail as often" in found[0], found


def test_a_study_compares_the_linux_frequency_only_for_a_page_unstable_already_holds():
    windows, slow = [PASS] * 10 + [FAIL], [FAIL] * 10 + [PASS]
    held = lists(unstable=[(("linux", "/a.html", "other"), {"1": ("FAIL:1/11 PASS:10/11", "PASS:11/11")})])
    rows, notes = judge.studied(held, [linux_study(slow, slow, windows)])
    assert [row for row in rows if row[0] == "linux"] == [(*LINUX_KEY, "1", "FAIL:1/11 PASS:10/11", "FAIL:10/11 PASS:1/11", "FAIL:10/11 PASS:1/11")], notes
    rows, notes = judge.studied(lists(), [linux_study(slow, slow, windows)])
    assert [row for row in rows if row[0] == "linux"] == [] and "more often than retail" in notes[0]
    rows, notes = judge.studied(held, [linux_study([PASS] * 11, [FAIL] * 11, windows)])
    assert [row for row in rows if row[0] == "linux"] == [] and "not as often as the Linux retail" in notes[0]


def test_a_linux_retail_that_did_not_answer_every_pass_does_not_replace_windows():
    found = reds(borrowed_line(ours="FAIL:11/11", retail="FAIL:1/11 PASS:10/11", linux="PASS:1/11"), two_systems(PASS, PASS, PASS))
    assert len(found) == 1 and "all the 11 passes" in found[0], found
    held = lists(unstable=[(("linux", "/a.html", "other"), {"1": ("FAIL:1/11 PASS:10/11", "PASS:11/11")})])
    few = [PASS] + [{"(harness)": ("NO_RESULT", "NO_RESULT")}] * 10
    rows, notes = judge.studied(held, [linux_study(few, [FAIL] * 11, [PASS] * 10 + [FAIL])])
    assert [row for row in rows if row[0] == "linux"] == [] and "more often than retail" in notes[0]


def test_a_line_of_the_base_may_not_move_its_frequency_to_the_linux_retail():
    assert "moved to the Linux retail" in judge.shortened(borrowed_line(linux=None), borrowed_line())[0]
    assert judge.shortened(borrowed_line(), borrowed_line()) == []


HALF = "FAIL:6/11 PASS:5/11"  # against FAIL:11/11 one study gives p 0.018, the sum of two p 0.0003


def test_a_difference_too_small_for_one_study_is_red_over_the_sum_of_the_studies():
    one = lists(unstable=row(HALF, "FAIL:11/11"))
    assert reds(one, round_of(FAIL, FAIL)) == []
    two = lists(unstable=[(KEY, {"1": (HALF, "FAIL:11/11"), "2": (HALF, "FAIL:11/11")})])
    found = reds(two, round_of(FAIL, FAIL))
    assert len(found) == 1 and "over its studies ours fails more often than retail, failed 22 of 22 against 12 of 22" in found[0], found


def test_studies_of_another_build_are_not_added_up():
    two = lists(unstable=[(KEY, {"1": (HALF, "FAIL:11/11"), "2": (HALF, "FAIL:11/11")})])
    two["studies"]["2"] = (SUITE, "158.0", IMAGES)
    found = reds(two, round_of(FAIL, FAIL))
    assert found and not any("over its studies" in red for red in found), found


def test_the_linux_frequency_is_added_up_over_the_studies_too():
    value = ("FAIL:1/11 PASS:10/11", "FAIL:11/11")
    two = lists(unstable=[(LINUX_KEY, {"1": value, "2": value})])
    two["stock"] = {(*LINUX_KEY, study): HALF for study in ("1", "2")}
    found = reds(two, two_systems(PASS, PASS, PASS))
    assert len(found) == 1 and "over its studies ours and the Linux retail of the runner do not fail as often" in found[0], found


def test_studies_with_and_without_the_linux_retail_are_added_up_together():
    two = lists(unstable=[(LINUX_KEY, {"1": (HALF, "FAIL:11/11"), "2": (HALF, "FAIL:11/11")})])
    two["stock"] = {(*LINUX_KEY, "1"): HALF}
    found = reds(two, two_systems(FAIL, FAIL, FAIL))
    assert any("over its studies ours fails more often than retail, failed 22 of 22 against 12 of 22" in red for red in found), found


def test_studies_with_the_linux_retail_do_not_hide_the_sum_of_those_without_it():
    plain, stocked = ("PASS:11/11", "FAIL:6/11 PASS:5/11"), ("FAIL:1/11 PASS:10/11", "FAIL:11/11")
    by_study = {study: plain if study < "3" else stocked for study in "123456"}
    the_lists = lists(unstable=[(LINUX_KEY, by_study)])
    the_lists["studies"] = {study: (SUITE, RETAIL, IMAGES) for study in "123456"}
    the_lists["stock"] = {(*LINUX_KEY, study): "FAIL:11/11" for study in "3456"}
    found = reds(the_lists, two_systems(PASS, PASS, PASS))
    assert any("over its studies ours fails more often than retail, failed 12 of 22 against 0 of 22" in red for red in found), found


def test_a_study_refuses_what_ours_fails_more_often_than_retail_over_the_sum_of_the_studies():
    half = [FAIL] * 6 + [PASS] * 5
    rows, notes = judge.studied(lists(), [studied_of(half, ours=[FAIL] * 11)])
    assert [found[3] for found in rows] == ["1"] and notes == []
    rows, notes = judge.studied(lists(), [studied_of(half, ours=[FAIL] * 11), studied_of(half, ours=[FAIL] * 11, run="2")])
    assert rows == [] and "over its studies ours fails more often than retail" in notes[0], notes


def frequency_round(ours_failed, retail_failed, passes=None, published=None):
    """One page of frequency.tsv on Windows: ours fails <ours_failed> of its passes, retail <retail_failed>, the published version
    <published> (as retail, unless said)."""
    published = retail_failed if published is None else published
    passes = judge.FREQUENCY_PASSES if passes is None else passes
    key = ("windows", "/a.html")
    results = {("ours", n): FAIL if n < ours_failed else PASS for n in range(passes)}
    results.update({("retail", n): FAIL if n < retail_failed else PASS for n in range(passes)})
    results.update({("published", n): FAIL if n < published else PASS for n in range(passes)})
    return {"pages": {}, "results": {key: results}, "again": set(), "muted": set(),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {"windows"}, "images": {s: {i} for s, i in IMAGES.items()}, "left_out": {}}


FREQUENT = dict(lists(), frequency={"/a.html"})


T = ("windows", "/a.html", "t")


def line(ours, retail, published, outcome="FAIL"):
    """The lists of the bank with the page of frequencies and one line of known-frequency.tsv for its sub-test."""
    return dict(FREQUENT, known={T: ("F290", outcome, f"{ours}/200", f"{retail}/200", f"{published}/100", "1,2")})


def judged(the_lists, ours, retail, published):
    known, unknown = [], []
    found = reds(the_lists, frequency_round(ours, retail, published=published), known=known, unknown=unknown)
    return found, known, [(entry["why"], entry["ours"], entry["retail"], entry["published"]) for entry in unknown]


@pytest.mark.parametrize("ours, retail, published", [
    (30, 0, 0), (100, 76, 76), (60, 0, 25),  # fails more often than the published version, away from retail
    (60, 96, 95), (0, 50, 45),  # fails LESS often than the published version and than retail
    (75, 50, 50),  # not apart enough from retail by itself, apart from a published version that is as retail
])
def test_ours_farther_from_retail_than_the_published_version_is_red_in_either_direction_even_with_a_line(ours, retail, published):
    found, known, _ = judged(line(60, 0, 0), ours, retail, published)
    assert [red for red in found if "farther from retail than the published version" in red], found
    assert known == []


@pytest.mark.parametrize("ours, retail, published", [(96, 96, 60), (50, 50, 90), (25, 0, 60)])
def test_ours_that_comes_closer_to_retail_than_the_published_version_is_not_red(ours, retail, published):
    found, _, _ = judged(line(50, 0, 120), ours, retail, published)
    assert found == [], found


@pytest.mark.parametrize("ours, retail, published", [(40, 0, 40), (0, 40, 0), (100, 50, 100)])
def test_a_page_of_frequencies_far_from_retail_without_a_line_is_red_though_the_published_version_has_it(ours, retail, published):
    found, known, unknown = judged(FREQUENT, ours, retail, published)
    assert [red for red in found if "known-frequency.tsv has no line for it" in red], found
    assert known == [] and unknown == []


@pytest.mark.parametrize("ours, retail, published", [(19, 0, 25), (0, 19, 0), (100, 81, 100)])
def test_a_page_of_frequencies_a_little_apart_without_a_line_is_written_to_be_listed_and_not_red(ours, retail, published):
    found, known, unknown = judged(FREQUENT, ours, retail, published)
    assert found == [] and known == []
    assert unknown == [("to list", f"{ours}/100", f"{retail}/100", f"{published}/100")]


@pytest.mark.parametrize("ours, retail, published", [(40, 0, 40), (25, 0, 60)])
def test_a_page_of_frequencies_under_its_line_is_written_with_its_defect_and_not_red(ours, retail, published):
    found, known, unknown = judged(line(80, 2, 80), ours, retail, published)
    assert found == [] and unknown == []
    assert [row[:-1] for row in known] == [(*T, "F290", "FAIL", f"{ours}/100", f"{retail}/100", f"{published}/100")], known


def test_a_line_that_todays_counts_reject_on_a_page_as_retail_is_to_be_looked_at_and_not_red():
    found, known, unknown = judged(line(130, 40, 60), 20, 22, 30)
    assert found == [] and known == []
    assert unknown == [("line to look at", "20/100", "22/100", "30/100")]


def test_a_line_that_todays_counts_do_not_reject_says_nothing():
    assert judged(line(130, 90, 130), 60, 56, 60) == ([], [], [])


@pytest.mark.parametrize("ours, retail, published", [(30, 36, 30), (40, 40, 40), (10, 10, 10), (0, 0, 0)])
def test_a_page_of_frequencies_as_retail_and_as_the_published_version_says_nothing(ours, retail, published):
    assert judged(FREQUENT, ours, retail, published) == ([], [], [])


@pytest.mark.parametrize("ours, retail, published", [(0, 100, 0), (100, 0, 100)])
def test_a_page_of_frequencies_with_one_outcome_each_side_is_red_even_with_a_line(ours, retail, published):
    found, _, _ = judged(line(ours * 2, retail * 2, published), ours, retail, published)
    assert [red for red in found if red.endswith(", every time")], found


def test_a_page_of_frequencies_without_the_published_arm_is_red():
    got = frequency_round(0, 0)
    key = ("windows", "/a.html")
    got["results"][key] = {(side, n): value for (side, n), value in got["results"][key].items() if side != "published"}
    assert [line for line in reds(FREQUENT, got) if line.startswith("missing:")]
    second = reds(lists(), first_round(3), settled=got)
    assert [line for line in second if line.startswith("missing in the second round")], second


def test_two_outcomes_that_are_both_failures_are_not_as_often():
    got = frequency_round(100, 0)
    got["results"][("windows", "/a.html")].update({("retail", n): page(("t", 2, None)) for n in range(judge.FREQUENCY_PASSES)})
    assert reds(FREQUENT, got)


def test_a_page_of_frequencies_without_all_its_passes_is_red():
    assert [line for line in reds(FREQUENT, frequency_round(0, 0, passes=90)) if line.startswith("missing:")]


def test_a_gap_too_small_for_one_round_shows_in_the_sum_of_rounds():
    one = frequency_round(25, 8)
    assert reds(FREQUENT, one) == []
    assert judge.summed(FREQUENT, [one, one, one])
    assert judge.summed(FREQUENT, [frequency_round(30, 36)] * 3) == []


def first_round(ours_failed, retail_failed=0, pages=("/a.html",), passes=11):
    """Pages of Windows that are not in frequency.tsv: ours fails the sub-test in <ours_failed> of its passes, retail in <retail_failed>."""
    results, keys = {}, [("windows", url) for url in pages]
    for key in keys:
        results[key] = {("ours", n): FAIL if n < ours_failed else PASS for n in range(passes)}
        results[key].update({("retail", n): FAIL if n < retail_failed else PASS for n in range(passes)})
    return {"pages": {key: passes - 1 for key in keys}, "results": results, "again": set(keys), "muted": set(),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": {"windows"}, "images": {s: {i} for s, i in IMAGES.items()}, "left_out": {}}


def nothing_ran():
    return {"pages": {}, "results": {}, "again": set(), "muted": set(), "suite": set(), "retail": set(), "systems": set(), "images": {}, "left_out": {}}


def pages_to_settle(the_lists, got):
    return judge.settle_pages(the_lists, judge.compare(got, the_lists)[0])


def of_t(counted):
    return [row[3:] for row in counted if row[2] == "t"]


def test_a_difference_with_one_outcome_on_each_side_stays_red_and_has_no_second_round():
    got = first_round(11)
    assert pages_to_settle(lists(), got) == []
    assert "not listed" in reds(lists(), got, settled=frequency_round(0, 0))[0]


def test_a_mixed_difference_that_the_second_round_does_not_see_is_green_with_its_counts():
    got, counted = first_round(3), []
    assert pages_to_settle(lists(), got) == [("windows", "/a.html")]
    assert reds(lists(), got, settled=frequency_round(0, 0), counted=counted) == []
    assert of_t(counted) == [("PASS:100", "PASS:100", "PASS:100")]


def test_the_first_sample_is_not_counted_with_the_second():
    counted = []
    assert reds(lists(), first_round(10), settled=frequency_round(0, 0), counted=counted) == []
    assert of_t(counted) == [("PASS:100", "PASS:100", "PASS:100")]


def test_ours_that_fails_more_often_in_the_second_round_is_red():
    found = reds(lists(), first_round(3), settled=frequency_round(15, 0))
    assert [line for line in found if "ours is farther from retail than the published version: FAIL comes 15 of 100 times in ours" in line], found


def test_the_second_round_is_judged_against_the_published_version_too():
    listed = dict(lists(), known={T: ("F290", "FAIL", "60/200", "0/200", "60/100", "1,2")})
    known = []
    assert reds(listed, first_round(3), settled=frequency_round(30, 0, published=30), known=known) == []
    assert [row[1] for row in known] == ["/a.html"], known
    found = reds(listed, first_round(3), settled=frequency_round(30, 0, published=0))
    assert [line for line in found if line.startswith("second round, windows /a.html t")], found


def test_a_pass_missing_from_the_second_round_is_red():
    found = reds(lists(), first_round(3), settled=frequency_round(0, 0, passes=99))
    assert [line for line in found if line.startswith("missing in the second round")], found


def test_a_list_of_the_second_round_without_its_round_is_red():
    assert [line for line in reds(lists(), first_round(3), settled=nothing_ran()) if line.startswith("missing in the second round")]
    assert "not listed" in reds(lists(), first_round(3))[0]


def test_more_than_forty_pages_stay_red_without_a_second_round():
    pages = tuple(f"/p{n:02d}.html" for n in range(judge.SETTLE_PAGES + 1))
    assert len(pages_to_settle(lists(), first_round(3, pages=pages[:-1]))) == 40
    got = first_round(3, pages=pages)
    assert pages_to_settle(lists(), got) == []
    found = reds(lists(), got, settled=nothing_ran())
    assert len(found) == 41 and all("not listed" in line for line in found), found


def test_a_listed_difference_is_neither_listed_for_the_second_round_nor_judged_on_it():
    listed = lists(differences=LISTED)
    assert pages_to_settle(listed, first_round(3)) == []
    assert "listed as" in reds(listed, first_round(3), settled=frequency_round(0, 0))[0]
    two = first_round(3)
    for side in ("ours", "retail"):
        for number in range(11):
            two["results"]["windows", "/a.html"][side, number] = page(("t", int(side == "ours"), None), ("u", int(side == "ours" and number < 3), None))
    second = frequency_round(0, 0)
    for side in ("ours", "retail", "published"):
        for number in range(judge.FREQUENCY_PASSES):
            second["results"]["windows", "/a.html"][side, number] = page(("t", int(side != "retail"), None), ("u", 0, None))
    assert pages_to_settle(listed, two) == [("windows", "/a.html")]
    assert reds(listed, two, settled=second) == []


def test_a_page_mixed_on_linux_alone_asks_no_pass_of_windows():
    the_lists = lists(not_comparable=[("windows", "/a.html")])
    got = first_round(3)
    got["pages"] = {("linux", url): repeats for (_, url), repeats in got["pages"].items()}
    got["results"] = {("linux", url): found for (_, url), found in got["results"].items()}
    got["again"] = set(got["pages"])
    got["systems"] = {"linux", "windows"}
    assert pages_to_settle(the_lists, got) == [("linux", "/a.html")]
    assert judge.settle_urls("linux\t/a.html\n", "linux") == ["/a.html"]
    assert judge.settle_urls("linux\t/a.html\n", "windows") == []
    second = frequency_round(0, 0)
    second["results"] = {("linux", url): found for (_, url), found in second["results"].items()}
    second["systems"] = {"linux"}
    counted = []
    assert reds(the_lists, got, settled=second, counted=counted) == []
    assert [row[0] for row in counted] == ["linux", "linux"]


def test_a_second_round_of_another_retail_is_red():
    other = dict(frequency_round(0, 0), retail={"160.0"})
    assert [line for line in reds(lists(), first_round(3), settled=other) if "not of the suite and retail" in line]


def test_the_command_writes_the_list_of_the_second_round(tmp_path):
    got = first_round(3)
    (tmp_path / "list-windows-0.json").write_text(json.dumps({"system": "windows", "suite": SUITE, "retail": RETAIL, "image": "i", "tests": ["/a.html"],
                                                             "muted": [], "repeats": 10, "left_out": {}}), encoding="utf-8")
    lines = [json.dumps({"system": "windows", "side": side, "pass": n, "url": "/a.html", "seconds": 1, "outcome": None,
                         "report": {"harness": [0, None], "tests": [["t", int(result == FAIL), None]]}})
             for (side, n), result in got["results"]["windows", "/a.html"].items()]
    (tmp_path / "results-windows-0.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "again-windows-0.json").write_text(json.dumps({"system": "windows", "tests": ["/a.html"]}), encoding="utf-8")
    assert judge.main(["--settle-list", str(tmp_path), str(tmp_path / "settle.txt")]) == 0
    assert (tmp_path / "settle.txt").read_text(encoding="utf-8") == "windows\t/a.html\n"


SILENT_PAGE = {"(harness)": ("NO_RESULT", "")}


def silent_round(systems=("windows",)):
    """Retail gives nothing in the one pass that leads the page, so no other pass of it says more: ours answers."""
    keys = [(system, "/a.html") for system in systems]
    results = {key: {("retail", 0): SILENT_PAGE, ("ours", 0): PASS} for key in keys}
    return {"pages": {key: 0 for key in keys}, "results": results, "again": set(), "muted": set(),
            "suite": {SUITE}, "retail": {RETAIL}, "systems": set(systems), "images": {s: {i} for s, i in IMAGES.items()}, "left_out": {}}


def second_of(ours_silent, retail_silent, systems=("windows",), passes=judge.FREQUENCY_PASSES):
    got = nothing_ran() | {"suite": {SUITE}, "retail": {RETAIL}, "systems": set(systems)}
    for system in systems:
        got["results"][system, "/a.html"] = {(side, n): SILENT_PAGE if n < silent else PASS
                                             for side, silent in (("ours", ours_silent), ("retail", retail_silent), ("published", retail_silent))
                                             for n in range(passes)}
    return got


def test_a_page_silent_in_one_pass_of_retail_goes_to_the_second_round():
    got = silent_round()
    assert judge.unheard(lists(), got) == {("windows", "/a.html")}
    assert judge.unheard(lists(muted=[("windows", "/a.html")]), got) == set()
    assert [line for line in reds(lists(), got) if "gives nothing in retail" in line]
    counted = []
    assert reds(lists(), got, settled=second_of(3, 5), counted=counted) == []
    assert ("(harness)" in [row[2] for row in counted])


def test_a_page_silent_in_all_the_passes_of_the_second_round_is_red_as_giving_nothing():
    assert reds(lists(), silent_round(), settled=second_of(0, judge.FREQUENCY_PASSES)) == ["windows /a.html: gives nothing in retail and muted.tsv does not list it"]
    found = reds(lists(), silent_round(), settled=second_of(0, 0, passes=99))
    assert [line for line in found if "gives nothing" in line] and [line for line in found if line.startswith("missing in the second round")], found


def test_a_silent_page_is_judged_on_the_harness_as_often_as_it_comes():
    found = reds(lists(), silent_round(), settled=second_of(40, 2))
    assert [line for line in found if "(harness)" in line and "NO_RESULT comes 40 of 100" in line], found


def test_a_linux_page_judged_against_a_silent_windows_retail_runs_again_with_it():
    got = silent_round(("windows", "linux"))
    got["results"]["linux", "/a.html"]["retail", 0] = PASS
    assert judge.unheard(lists(), got) == {("windows", "/a.html"), ("linux", "/a.html")}
    assert reds(lists(), got, settled=second_of(0, 0, ("windows", "linux"))) == []
    assert [line for line in reds(lists(), got, settled=second_of(30, 0, ("windows", "linux"))) if line.startswith("second round, linux")]


def silent_on_linux():
    """The Linux retail of the job and ours give nothing in their one pass, the Windows retail the page is judged against answers:
    the two passes of Linux differ from it, one outcome on each side."""
    got = silent_round(("windows", "linux"))
    got["results"]["windows", "/a.html"] = {("retail", 0): PASS, ("ours", 0): PASS}
    got["results"]["linux", "/a.html"] = {("retail", 0): SILENT_PAGE, ("ours", 0): SILENT_PAGE}
    return got


def test_a_page_silent_in_the_first_round_is_judged_on_the_second_in_whatever_it_differed():
    got = silent_on_linux()
    assert judge.settle_pages(lists(), judge.compare(got, lists())[0], judge.unheard(lists(), got)) == [("linux", "/a.html")]
    assert reds(lists(), got, settled=second_of(4, 3, ("linux",))) == []


def test_a_silent_linux_page_keeps_what_ours_does_not_give_as_windows_retail():
    got = silent_on_linux()
    got["results"]["windows", "/a.html"] = {("retail", 0): PASS, ("ours", 0): PASS}
    second = second_of(0, 0, ("linux",))
    for run in second["results"]["linux", "/a.html"]:
        second["results"]["linux", "/a.html"][run] = FAIL  # ours as the Linux retail of the job, never as Windows retail
    found = reds(lists(), got, settled=second)
    assert [line.split(":")[0] for line in found] == ["linux /a.html t"], found


def test_a_silent_page_that_only_ours_keeps_silent_in_the_second_round_is_red():
    found = reds(lists(), silent_on_linux(), settled=second_of(judge.FREQUENCY_PASSES, 0, ("linux",)))
    assert found and all(line.startswith("second round, linux /a.html") for line in found), found


@pytest.mark.parametrize("second", [None, nothing_ran(), second_of(0, 0, ("linux",), passes=99)], ids=["none", "nothing", "a pass short"])
def test_a_silent_page_without_its_whole_second_round_keeps_the_reds_of_the_first(second):
    found = reds(lists(), silent_on_linux(), settled=second)
    assert [line for line in found if "not listed" in line] and [line for line in found if "gives nothing in retail" in line], found


def test_a_page_there_for_a_mixed_difference_keeps_the_one_with_one_outcome_each_side():
    got = first_round(3)
    for number in range(11):
        got["results"]["windows", "/a.html"]["ours", number] = page(("t", int(number < 3), None), ("u", 1, None))
        got["results"]["windows", "/a.html"]["retail", number] = page(("t", 0, None), ("u", 0, None))
    second = frequency_round(0, 0)
    for key in second["results"]:
        second["results"][key] = {run: page(("t", 0, None), ("u", 0, None)) for run in second["results"][key]}
    assert [line.split(":")[0] for line in reds(lists(), got, settled=second)] == ["windows /a.html u"]


def timed(seconds, pages=1, system="windows"):
    """<pages> pages of the second round that took <seconds> a pass on each side in the first."""
    keys = [(system, f"/{n}.html") for n in range(pages)]
    return keys, {"seconds": {key: {"ours": [seconds], "retail": [seconds]} for key in keys}}


@pytest.mark.parametrize("seconds, pages, jobs", [(1, 1, 20), (24, 1, 20), (30, 1, 25), (20, 2, 34), (30, 3, 50)])
def test_the_second_round_takes_as_many_jobs_as_the_seconds_of_its_pages_ask(seconds, pages, jobs):
    keys, got = timed(seconds, pages)
    assert judge.second_jobs(got, keys) == ({"windows": jobs}, {})


@pytest.mark.parametrize("jobs", [20, 34, 41, 50])
def test_every_pass_of_the_second_round_falls_to_one_job(jobs):
    assert [number for job in range(jobs) for number in judge.passes_of(job, jobs)] == list(range(judge.FREQUENCY_PASSES))


def test_a_page_that_does_not_fit_the_most_jobs_is_red_by_its_name():
    keys, got = timed(60, 4)
    keys, got["seconds"][keys[0]] = keys, {"ours": [90], "retail": [90]}
    jobs, slow = judge.second_jobs(got, keys)
    assert jobs == {"windows": 50} and list(slow) == [keys[0]], (jobs, slow)
    first = first_round(3)
    first["seconds"] = {("windows", "/a.html"): {"ours": [400], "retail": [400]}}
    found = reds(lists(), first, settled=nothing_ran())
    assert any("too slow for the second round" in line and line.startswith("windows /a.html") for line in found), found
    assert any("not listed" in line for line in found), found


def test_the_command_writes_the_jobs_and_the_matrix_of_the_second_round(tmp_path):
    got = first_round(3)
    (tmp_path / "list-windows-0.json").write_text(json.dumps({"system": "windows", "suite": SUITE, "retail": RETAIL, "image": "i", "tests": ["/a.html"],
                                                             "muted": [], "repeats": 10, "left_out": {}}), encoding="utf-8")
    lines = [json.dumps({"system": "windows", "side": side, "pass": n, "url": "/a.html", "seconds": 45, "outcome": None,
                         "report": {"harness": [0, None], "tests": [["t", int(result == FAIL), None]]}})
             for (side, n), result in got["results"]["windows", "/a.html"].items()]
    (tmp_path / "results-windows-0.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "again-windows-0.json").write_text(json.dumps({"system": "windows", "tests": ["/a.html"]}), encoding="utf-8")
    outputs = tmp_path / "outputs"
    assert judge.main(["--settle-list", str(tmp_path), str(tmp_path / "settle.txt"), str(outputs)]) == 0
    written = dict(line.split("=", 1) for line in outputs.read_text(encoding="utf-8").splitlines())
    assert written["pages"] == "1" and json.loads(written["jobs"]) == {"linux": 0, "windows": 38}
    assert len(json.loads(written["shards"])) == 38 and json.loads(written["exclude"]) == [{"os": "ubuntu-24.04", "shard": f"f{n}"} for n in range(38)]


def addresses(count, under="/page"):
    return [{"url": f"{under}{n}.html", "timeout": None} for n in range(count)]


def per_job():
    """Addresses that answer a job of the first round takes. Read inside the tests, never at import: a tree without these two names has to import
    this file and fail on the test that needs them (scripts/ci_regressions_prove.py)."""
    return int(judge.PART_S / judge.ADDRESS_S)


def test_the_parts_of_the_first_round_grow_with_the_addresses():
    assert hasattr(judge, "parts"), "the number of jobs of the first round does not come from the addresses: the judge cannot say it"
    the_lists = dict(lists(), frequency=set())
    for system in judge.SYSTEMS:
        assert judge.parts(the_lists, addresses(1), system, True) == 1
        assert judge.parts(the_lists, addresses(per_job()), system, True) == 1
        assert judge.parts(the_lists, addresses(per_job() + 1), system, True) == 2
        assert judge.parts(the_lists, addresses(10 * per_job()), system, True) == 10
    assert judge.parts(dict(lists(), frequency={test["url"] for test in addresses(1000)}), addresses(1000), "linux", True) == 1


def test_a_page_of_muted_tsv_the_round_runs_takes_the_guard_of_every_side_that_runs_it():
    assert hasattr(judge, "silent_seconds"), "a page of muted.tsv that the round runs is not given the guard of the sides that run it"
    test = [{"url": "/a.html", "timeout": None}]
    both = dict(lists(muted=[("linux", "/a.html"), ("windows", "/a.html")]), frequency=set())
    # muted.tsv of another suite or retail: the pages run again, on Linux by both sides and on Windows by retail alone
    assert judge.silent_seconds(both, test, "linux", False) == {"/a.html": 2 * judge.GUARD_S[None]}
    assert judge.silent_seconds(both, test, "windows", False) == {"/a.html": judge.GUARD_S[None]}
    assert judge.silent_seconds(both, [{"url": "/a.html", "timeout": "long"}], "linux", False) == {"/a.html": 2 * judge.GUARD_S["long"]}
    # a page silent on the Linux retail alone, muted.tsv of this round: ours runs it, retail is not asked
    linux_only = dict(lists(muted=[("linux", "/a.html")]), frequency=set())
    assert judge.silent_seconds(linux_only, test, "linux", True) == {"/a.html": judge.GUARD_S[None]}
    silent = addresses(200, "/silent")
    muted = dict(lists(muted=[(system, page["url"]) for system in judge.SYSTEMS for page in silent]), frequency=set())
    assert judge.parts(muted, silent, "linux", False) == 17 and judge.parts(muted, silent, "windows", False) == 9
    assert judge.parts(muted, silent, "linux", True) == 1


def test_the_matrix_of_a_round_excludes_the_jobs_a_system_does_not_have():
    assert judge.matrix({"linux": 3, "windows": 1}, int) == ([0, 1, 2], [{"os": "windows-latest", "shard": 1}, {"os": "windows-latest", "shard": 2}])


def test_a_first_round_that_one_matrix_cannot_hold_is_red():
    with pytest.raises(SystemExit, match="one matrix holds"):
        judge.first_round(dict(lists(), frequency=set()), addresses(150 * per_job()), True)


def test_the_command_writes_the_jobs_and_the_matrix_of_the_first_round(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(judge.HERE))
    import folders

    tree = {}
    node = tree
    for name in folders.run_folders()[0].split("/"):
        node = node.setdefault(name, {})
    node.update({f"p{n}.html": ["hash", [None, {}]] for n in range(per_job() + 1)})
    (tmp_path / "MANIFEST.json").write_text(json.dumps({"items": {"testharness": tree}}), encoding="utf-8")
    (tmp_path / "application.ini").write_text("[App]\nVersion=1.0\n", encoding="utf-8")
    monkeypatch.setenv("INVPW_RETAIL_FIREFOX", str(tmp_path / "firefox"))
    outputs = tmp_path / "outputs"
    assert judge.main(["--parts", str(tmp_path / "MANIFEST.json"), str(outputs)]) == 0
    written = dict(line.split("=", 1) for line in outputs.read_text(encoding="utf-8").splitlines())
    assert json.loads(written["counts"]) == {"linux": 2, "windows": 2}
    assert json.loads(written["shards"]) == [0, 1] and json.loads(written["exclude"]) == []


def test_the_jobs_of_the_first_round_come_from_the_judge_and_not_from_the_workflow():
    workflow = (judge.ROOT / ".github" / "workflows" / "web-tests-part.yml").read_text(encoding="utf-8")
    assert "judge.py --parts" in workflow
    assert "needs.plan.outputs.shards" in workflow and "needs.plan.outputs.exclude" in workflow and "needs.plan.outputs.counts" in workflow
