"""The judge of the two looks (``scripts/ci_two_looks.py``) is equal, in doubt or red where it says, red on what is missing, and the numbers of the repo (``ci/two-looks.json``) see a reading
that grows or disappears. No browser: the readings are made by hand (``tests/_two_looks_records.py``)."""
from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from xml.etree import ElementTree

import _hundred_scripts
import _stroked_sentence
import pytest
import test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e as twin
import test_the_times_of_a_long_page_e2e as reading
from _two_looks_records import ROOT, VERSION, asked, commit, config, declared, entry, git, judge, look, red_of, write

pytestmark = pytest.mark.unit

CASE = "linux/same-page"
READ = "dom_content_loaded"
WHOLE = json.loads((ROOT / "ci" / "two-looks.json").read_text(encoding="utf-8"))
#: A reading of the two references, with the noise and the margin of a run of the repo.
CONFIG = config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09), "retail": entry(1.15, 0.034, 0.09)}}})
#: What three browsers read when nothing changed: the candidate is the published package and 1.15 times retail. The times are long enough that the 15% and the 30% of these cases are over 10 ms.
SAME = {"retail": {READ: 100.0}, "published": {READ: 115.0}, "candidate": {READ: 115.0}}
SLOW = dict(SAME, candidate={READ: 150.0})


@pytest.fixture(autouse=True)
def _output(tmp_path, monkeypatch):
    """The judge writes on GITHUB_OUTPUT: the one of the job that runs these tests is not ours to write."""
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))


def _first_look(folder, arms=SAME, case=CASE, cfg=CONFIG):
    for machine in range(1, 4):
        write(folder / "readings", case, "first", machine, arms, cfg["rounds"])


def _second_look(folder, arms=SAME, case=CASE, cfg=CONFIG, copy=None):
    for machine in range(4, 14):
        write(folder / "readings", case, "second", machine, dict(arms, published_bis=copy or arms["published"]), cfg["rounds"])


def test_browsers_that_read_what_is_declared_are_equal_and_ask_no_second_look(tmp_path, capsys):
    _first_look(tmp_path)
    assert look("first", tmp_path, CONFIG) == 0
    assert asked(tmp_path / "output") == []
    assert look("verdict", tmp_path, CONFIG) == 0
    assert set(capsys.readouterr().out.splitlines()) == {"%s %s against %s: equal" % (CASE, READ, name) for name in ("published", "retail")}


def test_a_doubt_asks_for_ten_more_machines_of_its_case_and_of_no_other(tmp_path, capsys):
    cfg = config(dict(CONFIG["cases"], **{"windows/new-page": CONFIG["cases"][CASE]}))
    _first_look(tmp_path, SLOW, cfg=cfg)
    _first_look(tmp_path, case="windows/new-page", cfg=cfg)
    assert look("first", tmp_path, cfg) == 0
    assert asked(tmp_path / "output") == [{"system": "linux", "case": "same-page", "machine": machine} for machine in range(4, 14)]
    assert "%s %s against published: doubt" % (CASE, READ) in capsys.readouterr().out


def test_a_doubt_that_the_ten_more_machines_confirm_is_red(tmp_path, capsys):
    _first_look(tmp_path, SLOW)
    _second_look(tmp_path, SLOW)
    assert look("verdict", tmp_path, CONFIG) == 1
    assert "%s %s against published: red" % (CASE, READ) in capsys.readouterr().out


# stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers
def test_only_the_line_of_a_red_reading_says_how_far_beyond_which_limit_and_what_to_do(tmp_path, capsys):
    do = (" To correct: compare the loads of the browsers in the artifacts two-looks-* of the run and find what this change does on the path of a load; a difference that is meant is declared in "
          "ci/two-looks.json on main (from a branch the judge takes only an entry that declares less).")
    line = "%s %s against %%s: %%s" % (CASE, READ)
    red = "red, +30.4%% from the expected value on 13 machines%s, beyond the limit of %s%%. Rule: %s."
    _first_look(tmp_path, SLOW)
    assert look("first", tmp_path, CONFIG) == 0
    assert capsys.readouterr().out.splitlines() == [line % ("published", "doubt"), line % ("retail", "doubt")]
    _second_look(tmp_path, SLOW)
    assert look("verdict", tmp_path, CONFIG) == 1
    assert capsys.readouterr().out.splitlines() == [line % ("published", red % ("", "9.0", "the candidate is not slower than the published package")) + do,
                                                    line % ("retail", red % (", with what the published package stands from its declaration there taken away",
                                                                             "10.0", "the candidate differs from retail only as declared")) + do]


def test_a_doubt_that_the_ten_more_machines_do_not_confirm_is_green(tmp_path):
    _first_look(tmp_path, dict(SAME, candidate={READ: 130.0}))
    _second_look(tmp_path)
    assert look("verdict", tmp_path, CONFIG) == 0


def test_a_doubt_with_no_second_look_is_red(tmp_path, capsys):
    _first_look(tmp_path, SLOW)
    assert look("verdict", tmp_path, CONFIG) == 1
    assert "the second look has no reading of machine 4, 5, 6, 7, 8, 9, 10, 11, 12, 13" in capsys.readouterr().out


def test_a_second_look_that_is_cut_says_the_measure_is_not_finished(tmp_path, capsys):
    """A job of the second look cut at its limit writes no reading: the verdict is red, and no line says that ours reads equal or red."""
    _first_look(tmp_path, SLOW)
    _second_look(tmp_path, SLOW)
    next((tmp_path / "readings").glob("*-second-7.json")).unlink()
    assert look("verdict", tmp_path, CONFIG) == 1
    out = capsys.readouterr().out
    assert "measure not finished, the second look has no reading of machine 7" in out
    assert "%s %s against published: in doubt, measure not finished" % (CASE, READ) in out
    assert "%s %s against published: equal" % (CASE, READ) not in out
    assert "%s %s against published: red" % (CASE, READ) not in out


def test_a_reading_faster_than_the_published_package_is_no_doubt(tmp_path, monkeypatch):
    cfg = config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09)}}})
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: {"published": {READ: 11.5}, "candidate": {READ: 8.0}})
    assert asked(tmp_path / "output") == []


def test_a_difference_under_the_margin_of_the_identical_copy_is_equal_however_small_the_noise(tmp_path, monkeypatch):
    cfg = config({CASE: {READ: {"published": entry(1.0, 0.001, 0.09)}}})
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: {"published": {READ: 100.0}, "candidate": {READ: 108.9}})
    assert asked(tmp_path / "output") == []


@pytest.mark.parametrize("machine", [1, 2, 3])
def test_a_machine_of_the_first_look_that_is_missing_is_red(tmp_path, capsys, machine):
    _first_look(tmp_path)
    next((tmp_path / "readings").glob("*-first-%d.json" % machine)).unlink()
    assert look("first", tmp_path, CONFIG) == 1
    assert "the first look has no reading of machine %d" % machine in capsys.readouterr().out


def test_fewer_loads_than_the_rounds_are_red(tmp_path, capsys):
    _first_look(tmp_path)
    write(tmp_path / "readings", CASE, "first", 2, SAME, CONFIG["rounds"] - 1)
    assert look("first", tmp_path, CONFIG) == 1
    assert "%s is missing on candidate" % READ in capsys.readouterr().out


@pytest.mark.parametrize("value", [None, "11.5", True], ids=["nothing", "a-text", "a-truth"])
def test_a_reading_that_is_not_a_number_is_red(tmp_path, capsys, value):
    _first_look(tmp_path, dict(SAME, candidate={READ: value}))
    assert look("first", tmp_path, CONFIG) == 1
    assert "%s is missing on candidate" % READ in capsys.readouterr().out


@pytest.mark.parametrize("browser", ["retail", "published", "candidate"])
def test_a_browser_that_is_missing_on_a_machine_is_red(tmp_path, capsys, browser):
    _first_look(tmp_path, {name: values for name, values in SAME.items() if name != browser})
    assert look("first", tmp_path, CONFIG) == 1
    assert "%s is missing on %s" % (READ, browser) in capsys.readouterr().out


@pytest.mark.parametrize("retail_ms, ours_ms, red", [(7.0, 7.9, False), (7.0, 8.1, False), (30.0, 30.9, False), (33.0, 35.0, False), (100.0, 104.0, False), (100.0, 106.0, False)],
                         ids=["0.9ms-on-7", "1.1ms-on-7", "0.9ms-on-30", "2ms-and-6-percent", "4ms-and-4-percent", "6ms-and-6-percent"])
def test_two_times_are_equal_within_the_margin_or_under_a_step_of_the_clock(tmp_path, monkeypatch, retail_ms, ours_ms, red):
    """Differences of a few ms beside retail, over the margin of 5% and the step of 1 ms of the clock a page reads: all equal, a whole time is equal up to 10 ms or a tenth (the next tests)."""
    cfg = config({CASE: {READ: {"retail": entry(1.0, 0.001, 0.05)}}})
    arms = {"retail": {READ: retail_ms}, "published": {READ: retail_ms}, "candidate": {READ: ours_ms}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


@pytest.mark.parametrize("ours_ms, red", [(1.9, False), (2.3, False), (2.5, False)], ids=["0.5ms-on-1.4", "0.9ms-on-1.4", "1.1ms-on-1.4"])
def test_the_page_of_a_thousand_nodes_is_judged_by_the_same_step_as_every_other_time(tmp_path, monkeypatch, ours_ms, red):
    """1.4 ms to make the nodes, read in steps of 20 microseconds, and the same rule as for every whole time beside retail: at most 10 ms or a tenth, equal. What the clock can tell apart is not what a change of
    speed is: on a page of 100000 nodes the same work stands by -1.6% (run 52421247432), a fixed cost at the birth of the page and no speed."""
    cfg = config({"windows/new-page": {"nodes_made": {"retail": entry(1.0, 0.001, 0.05)}}})
    arms = {"retail": {"nodes_made": 1.4}, "published": {"nodes_made": 1.4}, "candidate": {"nodes_made": ours_ms}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


@pytest.mark.parametrize("retail_ms, ours_ms, red", [(30.0, 39.9, False), (30.0, 40.0, False), (30.0, 40.1, True), (100.0, 110.0, False), (100.0, 111.0, True), (200.0, 219.0, False),
                                                    (200.0, 220.0, False), (200.0, 221.0, True)],
                         ids=["9.9ms-on-30", "10ms-on-30", "10.1ms-on-30", "a-tenth-on-100", "11-percent-on-100", "9.5-percent-on-200", "a-tenth-on-200", "10.5-percent-on-200"])
def test_a_whole_time_beside_retail_is_equal_at_10_ms_or_a_tenth(tmp_path, monkeypatch, retail_ms, ours_ms, red):
    """Both have to be passed for two whole times to differ, and each limit is part of what is equal."""
    cfg = config({CASE: {READ: {"retail": entry(1.0, 0.001, 0.05)}}})
    arms = {"retail": {READ: retail_ms}, "published": {READ: retail_ms}, "candidate": {READ: ours_ms}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


@pytest.mark.parametrize("piece", ["stroke_new", "stroke_same", "still_script"])
def test_a_piece_a_page_repeats_is_held_to_the_margin_and_the_step_of_the_clock(tmp_path, monkeypatch, piece):
    cfg = config({"windows/same-page": {piece: {"retail": entry(1.0, 0.001, 0.05)}}})
    arms = {"retail": {piece: 8.1}, "published": {piece: 8.1}, "candidate": {piece: 14.4}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)


def test_the_published_package_is_held_to_the_margin_and_the_step_of_the_clock(tmp_path, monkeypatch):
    cfg = config({CASE: {READ: {"published": entry(1.0, 0.001, 0.05)}}})
    arms = {"published": {READ: 7.0}, "candidate": {READ: 8.1}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)


@pytest.mark.parametrize("ours, theirs, said", [(9.2, 8.2, ("yes", "+12.2", "+1.00", "3")), (15.0, 9.2, ("yes", "+63.0", "+5.80", "3")), (40.0, 30.0, ("yes", "+33.3", "+10.00", "3")),
                                                (220.0, 200.0, ("yes", "+10.0", "+20.00", "3")), (72.0, 60.0, ("no", "+20.0", "+12.00", "3"))],
                         ids=["1-ms", "5.8-ms", "exactly-10-ms", "exactly-a-tenth", "12-ms-and-20-percent"])
def test_a_whole_time_is_said_equal_to_retail_by_the_same_two_limits(tmp_path, ours, theirs, said):
    assert _both_looks(tmp_path, [_beside_retail(ours, theirs)] * 3) == (0, 0)
    assert _equality(tmp_path) == said


def test_two_copies_of_the_published_package_apart_by_more_than_the_margin_break_the_bench(tmp_path, capsys):
    _first_look(tmp_path, SLOW)
    _second_look(tmp_path, copy={READ: 130.0})
    assert look("verdict", tmp_path, CONFIG) == 1
    assert "the bench is broken" in capsys.readouterr().out


def test_two_copies_of_the_published_package_within_the_margin_on_the_mean_are_a_sound_bench(tmp_path):
    _first_look(tmp_path, dict(SAME, candidate={READ: 130.0}))
    _second_look(tmp_path)
    write(tmp_path / "readings", CASE, "second", 4, dict(SAME, published_bis={READ: 130.0}), CONFIG["rounds"])     # one machine stands by 13%, the ten by 1.3%
    assert look("verdict", tmp_path, CONFIG) == 0


def test_a_second_look_nobody_asked_for_is_red(tmp_path, capsys):
    _first_look(tmp_path)
    _second_look(tmp_path)
    assert look("verdict", tmp_path, CONFIG) == 1
    assert "was not asked for" in capsys.readouterr().out


def test_a_machine_read_twice_is_red(tmp_path, capsys):
    _first_look(tmp_path)
    write(tmp_path / "readings" / "again", CASE, "first", 1, SAME, CONFIG["rounds"])
    assert look("first", tmp_path, CONFIG) == 1
    assert "machine 1 is read twice" in capsys.readouterr().out


def test_a_file_that_is_no_reading_is_red(tmp_path, capsys):
    _first_look(tmp_path)
    (tmp_path / "readings" / "other.json").write_text("{}", encoding="utf-8")
    assert look("first", tmp_path, CONFIG) == 1
    assert "other.json is not a reading of a machine" in capsys.readouterr().out


def test_a_value_of_a_machine_is_the_mean_of_the_middle_half_of_its_loads():
    assert judge.middle_mean([1.0, 10.0, 10.0, 10.0, 12.0, 12.0, 12.0, 900.0]) == 11.0


@pytest.mark.parametrize("ms, red", [(0.0, False), (50.0, True)], ids=["none", "one-on-ours-alone"])
def test_a_reading_that_is_zero_on_both_is_judged_in_ms(tmp_path, monkeypatch, ms, red):
    zero = entry(1, 0, 0, kind="ms")
    cfg = config({CASE: {"long_tasks": {"published": zero, "retail": zero}}})
    arms = {"retail": {"long_tasks": 0}, "published": {"long_tasks": 0}, "candidate": {"long_tasks": ms}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


@pytest.mark.parametrize("change, word", [
    (lambda c: c.pop("rounds"), "rounds is not a positive whole number"),
    (lambda c: c.__setitem__("red", 0), "red is not a positive number"),
    (lambda c: c["cases"].clear(), "no case"),
    (lambda c: c["cases"][CASE][READ].__setitem__("serie", entry(1.0, 0.1, 0.1)), "is compared with"),
    (lambda c: c["cases"][CASE][READ]["retail"].pop("estimated"), "no run that estimated it"),
    (lambda c: c["cases"][CASE][READ]["retail"].pop("verified"), "no run that verified it"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("verified", []), "no run that verified it"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("verified", [2, 1]), "verified against the run that estimated it"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("margin", -0.1), "margin is not a number from 0 up"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("share", 0), "share is not a number over 0"),
    (lambda c: c["cases"][CASE][READ]["retail"].pop("fixed"), "fixed is not a number"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("expected", 1.15), "expected is not a field of an entry"),
    (lambda c: c["cases"][CASE][READ]["retail"].__setitem__("between_runs", 0.02), "between_runs and between_runs_from go together"),
    (lambda c: c["cases"][CASE][READ]["published"].update(between_runs=0.02, between_runs_from=[1, 2]), "between_runs is of a share against retail"),
    (lambda c: c["cases"][CASE][READ]["retail"].update(between_runs=-0.02, between_runs_from=[1, 2]), "between_runs is not a number from 0 up"),
    (lambda c: c["cases"][CASE][READ]["retail"].update(between_runs=0.02, between_runs_from=[1]), "between_runs_from names no two runs"),
    (lambda c: c["cases"][CASE][READ].__setitem__("bare", entry(1.0, 0.03, 0.05)), "bare_from_engine is not a positive whole number"),
], ids=["no-rounds", "no-red-factor", "no-case", "an-unknown-reference", "no-estimating-run", "no-verifying-run", "an-empty-list-of-verifying-runs", "verified-on-its-own-run",
        "a-margin-under-zero", "a-share-of-zero", "no-fixed-part", "a-field-nobody-reads", "a-shift-with-no-runs", "a-shift-against-the-published-package", "a-shift-under-zero",
        "a-shift-of-one-run", "a-bare-entry-with-no-engine-it-counts-from"])
def test_a_config_that_cannot_judge_is_red(tmp_path, capsys, change, word):
    cfg = json.loads(json.dumps(CONFIG))
    change(cfg)
    _first_look(tmp_path)
    assert look("first", tmp_path, cfg) == 1
    assert word in capsys.readouterr().out


#: The readings of the sentence stroked on a canvas, held on Windows alone.
STROKED = ("stroke_new", "stroke_same")

#: The times of the long page with a frame of its own site, read by the arm of the same page on the engine alone too.
FRAMED = tuple("frame_%s" % name for name in reading.FRAME_READINGS)


def test_the_config_of_the_repo_judges_every_reading_of_both_arms_on_both_systems():
    assert judge.check_config(WHOLE) == []
    assert set(WHOLE["cases"]) == {"%s/%s" % (system, page) for system in ("linux", "windows") for page in ("new-page", "same-page")}
    for case, readings in WHOLE["cases"].items():
        second_page = tuple(name for name in judge.NOT_NETTED if name not in (*STROKED, *FRAMED)) if case.endswith("/new-page") else ()  # the small pages are read on a new window alone
        second_page += STROKED if case == "windows/new-page" else ()                       # and the sentence stroked on a canvas on Windows alone
        alone = set(twin.TIMES) | (set() if case.endswith("/new-page") else set(FRAMED))      # what the engine alone reads
        assert set(readings) == alone | set(second_page), case
        # the engine alone reads the long page, with its frame on the arm of the same page, and no other
        for name, references in readings.items():
            assert set(references) == set(judge.REFERENCES) - (set() if name in alone else {judge.BARE}), (case, name)
        # what stands between the candidate and its own engine is declared as nothing
        assert all((references["bare"]["share"], references["bare"]["fixed"]) == (1.0, 0) for name, references in readings.items() if name in alone), case
    assert WHOLE["bare_from_engine"] == 80
    # the readings of the small pages came with engine 80, and no older one is asked for them
    assert set(STROKED) <= set(judge.NOT_NETTED)
    assert WHOLE["readings_from_engine"] == dict.fromkeys(judge.NOT_NETTED, 80)
    assert WHOLE["firefox_of_engine"] == {"80": 162}


def _entries():
    return {(case, name, reference): value for case, readings in WHOLE["cases"].items() for name, references in readings.items() for reference, value in references.items()}


def _most(name, reference):
    """What the limit of a reading is held under: a tenth for a whole time beside retail, 5% for every other (the pieces a page repeats among them)."""
    return 0.10 if reference in ("retail", judge.RAW) and name not in (*STROKED, "still_script") else 0.05


def test_the_numbers_of_the_repo_hold_every_time_to_a_tenth_against_retail_and_five_percent_against_the_others():
    """With 6 machines and 28 more, the doubt of the first look and the red of the second are at 5% of each time or under, at 10% for a whole time against retail, on every reading but those named here
    with their two limits.

    The longest gap of a new page under Windows stays at 6%: at 5% the 28 machines of ``test_the_gap_of_each_machine_of_a_new_page_under_windows_is_green`` are red for the three of them that stand
    furthest from their mean, by up to 5.9%."""
    assert (WHOLE["copies"], WHOLE["more"]) == (6, 28)
    gap = [("windows/new-page", "longest_gap", reference) for reference in judge.REFERENCES]
    assert {key: value["margin"] for key, value in _entries().items() if value["margin"] > 0.05} == dict.fromkeys(gap, 0.06)
    over = {}
    for key, value in _entries().items():
        first = judge._limit(value, WHOLE["doubt"], WHOLE["copies"], key[2], key[1])
        second = judge._limit(value, WHOLE["red"], WHOLE["copies"] + WHOLE["more"], key[2], key[1])
        if max(first, second) > _most(key[1], key[2]):
            over[key] = (round(first, 4), round(second, 4))
    # held against the published package, which is a guard on what grows from one version to the next, and against retail this reading is under 5%
    # against retail a tenth is equal, over the 6% of the gap
    assert over == {**dict.fromkeys([key for key in gap if key[2] != "retail"], (0.06, 0.06)), ("windows/new-page", "nodes_made", "published"): (0.0747, 0.0774)}


def test_the_line_of_a_release_reads_these_beyond_a_tenth_of_retail(monkeypatch):
    """The row of the line has in its limit the shift between runs, which more machines of one run do not take away: what stays over a tenth there (5% for a piece a page repeats), by name, with the two limits."""
    monkeypatch.setenv(judge.LINE, "true")
    over = {}
    for case, readings in WHOLE["cases"].items():
        for name, references in readings.items():
            for reference, value in judge._rows(case, references, True):
                if reference != judge.RAW:
                    continue
                first = judge._limit(value, WHOLE["doubt"], WHOLE["copies"], reference, name)
                second = judge._limit(value, WHOLE["red"], WHOLE["copies"] + WHOLE["more"], reference, name)
                if max(first, second) > _most(name, reference):
                    over["%s %s" % (case, name)] = (round(first, 3), round(second, 3))
    assert over == {
        "linux/new-page nodes_made": (0.1, 0.144),
        "linux/new-page nodes_layout": (0.1, 0.188),
        "windows/new-page longest_gap": (0.1, 0.133),
        "windows/new-page nodes_made": (0.1, 0.2),
        "windows/new-page nodes_layout": (0.1, 0.129),
        "windows/new-page stroke_new": (0.069, 0.155),
        "windows/new-page stroke_same": (0.05, 0.055),
        "windows/same-page frame_load": (0.1, 0.104),
    }


@pytest.mark.parametrize("case", sorted(WHOLE["cases"]), ids=lambda case: case.replace("/", "-"))
def test_the_numbers_of_the_repo_refuse_a_first_look_of_three_machines(tmp_path, case):
    cfg = declared(case, "load")
    references = cfg["cases"][case]["load"]["retail"]
    arms = {"retail": {"load": 100.0}, "published": {"load": references["fixed"] + references["share"] * 100.0}, "candidate": {"load": references["fixed"] + references["share"] * 100.0},
            "bare": {"load": references["fixed"] + references["share"] * 100.0}}
    for machine in range(1, 4):
        write(tmp_path / "readings", case, "first", machine, arms, cfg["rounds"])
    assert look("verdict", tmp_path, cfg, junit=tmp_path / "junit") == 1
    assert _machines(tmp_path, case.split("/")[0]) == {"%s load" % case: ("3", "0")}


#: The readings of the config of the repo that are ratios: (case, reading).
RATIOS = [(case, name) for case, readings in WHOLE["cases"].items() for name, references in readings.items() if references["retail"].get("kind", "ratio") == "ratio"]


def _limit(cfg, case, name, reference):
    """What the second look lets the reading stand from its expected value."""
    value = cfg["cases"][case][name][reference]
    floor = 0.10 if reference == "retail" and name not in (*STROKED, "still_script") else 0.0
    return max(cfg["red"] * value["noise"] / math.sqrt(cfg["copies"] + cfg["more"]), value["margin"], floor)


def _beyond(cfg, case, name, reference):
    """Half as much again as that."""
    return 1.5 * _limit(cfg, case, name, reference)


def _with_the_one_judged_instead(case, name):
    """The config of one reading and, when its comparison with retail is printed, of the reading judged in its place too, with what each package reads of that one: as declared."""
    said = WHOLE["cases"][case][name]["retail"].get("printed")
    if not said:
        return declared(case, name), {}
    other = said["instead"]
    of_retail = WHOLE["cases"][case][other]["retail"]
    reads = {"candidate": 100.0, "retail": (100.0 - of_retail["fixed"]) / of_retail["share"], "published": 100.0}
    return declared(case, name, other), {side: {other: value} for side, value in reads.items()}


@pytest.mark.parametrize("case, name", RATIOS, ids=["%s-%s" % (case.replace("/", "-"), name) for case, name in RATIOS])
@pytest.mark.parametrize("change", ["as-declared", "grown", "shorter-than-declared", "slower-than-published"])
def test_the_numbers_of_the_repo_see_a_reading_beyond_them(tmp_path, monkeypatch, capsys, change, case, name):
    cfg, beside = _with_the_one_judged_instead(case, name)
    printed = bool(beside)
    against_retail = {"grown": 1 + _beyond(cfg, case, name, "retail"), "shorter-than-declared": 1 - _beyond(cfg, case, name, "retail")}.get(change, 1)
    # where the published package is netted, it has to stand past the tenth of retail too; against it alone, at its margin, is the test of 7.5% below
    over = _beyond(cfg, case, name, "published") if name in judge.NOT_NETTED else max(_beyond(cfg, case, name, "published"), _beyond(cfg, case, name, "retail"))
    against_published = 1 + over if change == "slower-than-published" else 1

    of_retail = cfg["cases"][case][name]["retail"]
    retail = (100.0 / against_retail - of_retail["fixed"]) / of_retail["share"]
    # the published package as declared of it beside this retail, and in the last change that much faster than the candidate
    published = (of_retail["fixed"] + of_retail["share"] * retail) / against_published
    reads = {"candidate": 100.0, "retail": retail, "published": published}
    arms = {side: dict(beside.get(side, {}), **{name: value}) for side, value in reads.items()}
    core = ENGINE_80 if name in judge.NOT_NETTED else ENGINE_79
    judged = "retail"
    if case.startswith("linux/") and name in FRAMED:      # read from engine 80, where on Linux the engine alone stands in for retail (the module's AGAINST ITS OWN ENGINE)
        judged, arms["bare"] = "bare", {name: retail}
    # where retail is printed, a candidate shorter than retail is seen by the reading judged instead, which reads as declared here
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms, core=core) == (change != "as-declared" and not (printed and change == "shorter-than-declared"))
    out = capsys.readouterr().out
    # where nothing is netted, a published package that stands elsewhere says nothing of the candidate against retail
    of_retail_red = not printed and change != "as-declared" and not (change == "slower-than-published" and name in judge.NOT_NETTED)
    assert ("%s %s against %s: red" % (case, name, judged) in out) == of_retail_red
    # the published package stands where it was declared to, so a candidate that grew against retail grew against it too, as far as
    # that growth passes what is allowed against the published package: its arm may be the noisier one, and its limit the wider
    grown_past_published = change == "grown" and against_retail - 1 > _limit(cfg, case, name, "published")
    assert ("%s %s against published: red" % (case, name) in out) == (grown_past_published or change == "slower-than-published")


@pytest.mark.parametrize("name", ["dom_content_loaded", "load"])
def test_a_netted_reading_7_5_percent_over_the_published_package_is_red_against_it_alone(tmp_path, monkeypatch, capsys, name):
    """The published package is held at its margin and the step of 1 ms: a candidate 7.5 ms over it on 100 is red against it, and equal beside retail."""
    cfg = config({CASE: {name: {"published": entry(1.0, 0.001, 0.05), "retail": entry(1.0, 0.001, 0.05)}}})
    arms = {"retail": {name: 100.0}, "published": {name: 100.0}, "candidate": {name: 107.5}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)
    out = capsys.readouterr().out
    assert "%s %s against published: red" % (CASE, name) in out and "%s %s against retail: equal" % (CASE, name) in out


def _published_stands_apart(case, name):
    """A candidate and a retail that read alike beside a published package a half slower than both, which is what the client of 79.67.0 reads on the page of a hundred scripts and on the page of a thousand nodes."""
    return declared(case, name), {"candidate": {name: 100.0}, "retail": {name: 100.0}, "published": {name: 150.0}}


def _windows_case(name):
    """The case of Windows that declares the reading: the frame is read on the arm of the same page alone."""
    return next(case for case, readings in sorted(WHOLE["cases"].items()) if case.startswith("windows/") and name in readings)


@pytest.mark.parametrize("name", judge.NOT_NETTED)
def test_the_page_of_a_hundred_scripts_is_judged_against_retail_as_it_reads(tmp_path, monkeypatch, capsys, name):
    """Netted, a candidate that reads as retail does would be red beside a published package that does not, and one that reads as the published package does would be green."""
    case = _windows_case(name)
    cfg, arms = _published_stands_apart(case, name)
    assert not red_of(tmp_path / "as-retail", monkeypatch, cfg, lambda machine: arms, core=ENGINE_80)
    out = capsys.readouterr().out
    assert "%s %s against retail: equal" % (case, name) in out
    assert "published package 1.0.0" not in out
    arms["candidate"] = arms["published"]
    assert red_of(tmp_path / "as-published", monkeypatch, cfg, lambda machine: arms, core=ENGINE_80)
    out = capsys.readouterr().out
    assert "%s %s against retail: red" % (case, name) in out
    assert "+50.0%% from the expected value on %d machines, beyond the limit of" % (cfg["copies"] + cfg["more"]) in out


#: A comparison with retail that is printed, and the reading said to be judged instead of it.
SAID = {"why": "the text of the page is measured with other fonts", "run": 7, "instead": "still_nodes_made"}


def _with_a_printed_reading():
    pair = lambda: {"published": entry(1.0, 0.02, 0.05), "retail": entry(1.0, 0.02, 0.05)}
    cfg = config({"linux/new-page": {"still_nodes_layout": pair(), "still_nodes_made": pair()}})
    cfg["cases"]["linux/new-page"]["still_nodes_layout"]["retail"].update(printed=dict(SAID), between_runs=0.01, between_runs_from=[1, 2])
    return cfg


@pytest.mark.parametrize("line", [False, True], ids=["a-round", "the-line-of-a-release"])
def test_a_comparison_that_is_printed_gives_no_verdict_and_says_why(tmp_path, monkeypatch, capsys, line):
    apart = {"candidate": {"still_nodes_layout": 110.0, "still_nodes_made": 100.0}, "retail": {"still_nodes_layout": 100.0, "still_nodes_made": 100.0},
             "published": {"still_nodes_layout": 110.0, "still_nodes_made": 100.0}}
    assert not red_of(tmp_path, monkeypatch, _with_a_printed_reading(), lambda machine: apart, line=line, core=ENGINE_80)
    out = capsys.readouterr().out
    assert ("linux/new-page still_nodes_layout against retail: +10.0%% from the expected value on 3 machines, no verdict: %s (run 7); "
            "still_nodes_made is judged against retail in its place" % SAID["why"]) in out
    assert "still_nodes_layout against retail: red" not in out and "still_nodes_layout against retail-raw" not in out
    assert "linux/new-page still_nodes_layout against published: equal" in out


@pytest.mark.parametrize("reading, reference", [("still_nodes_layout", "published"), ("still_nodes_made", "retail")], ids=["its-own-published", "the-one-judged-instead"])
def test_beside_a_comparison_that_is_printed_the_others_are_judged(tmp_path, monkeypatch, capsys, reading, reference):
    same = {"still_nodes_layout": 100.0, "still_nodes_made": 100.0}
    arms = {"candidate": dict(same, **{reading: 111.0}), "retail": dict(same), "published": dict(same)}
    assert red_of(tmp_path, monkeypatch, _with_a_printed_reading(), lambda machine: arms, core=ENGINE_80)
    assert "linux/new-page %s against %s: red" % (reading, reference) in capsys.readouterr().out


@pytest.mark.parametrize("change, word", [
    (lambda r: r["still_nodes_layout"]["published"].update(printed=dict(SAID)), "only a comparison with retail is printed"),
    (lambda r: r["still_nodes_layout"]["retail"].update(printed=True), "printed does not say why"),
    (lambda r: r["still_nodes_layout"]["retail"]["printed"].update(why=" "), "printed does not say why"),
    (lambda r: r["still_nodes_layout"]["retail"]["printed"].pop("run"), "printed does not say why"),
    (lambda r: r["still_nodes_layout"]["retail"]["printed"].update(instead="still_script"), "said to be judged instead, is not judged against retail"),
    (lambda r: r["still_nodes_layout"]["retail"]["printed"].update(instead="still_nodes_layout"), "said to be judged instead, is not judged against retail"),
    (lambda r: r["still_nodes_made"].pop("retail"), "said to be judged instead, is not judged against retail"),
], ids=["against-published", "a-truth", "no-reason", "no-run", "instead-of-an-unknown-reading", "instead-of-itself", "instead-of-one-retail-does-not-judge"])
def test_a_comparison_is_printed_only_with_its_reason_its_run_and_another_reading_in_its_place(change, word):
    cfg = _with_a_printed_reading()
    assert judge.check_config(cfg) == []
    change(cfg["cases"]["linux/new-page"])
    assert any(word in line for line in judge.check_config(cfg)), judge.check_config(cfg)


def test_the_junit_says_which_comparison_with_retail_is_only_printed(tmp_path):
    cfg = _with_a_printed_reading()
    arms = {name: {"still_nodes_layout": 100.0, "still_nodes_made": 100.0} for name in ("candidate", "retail", "published")}
    for machine in range(1, 4):
        write(tmp_path / "readings", "linux/new-page", "first", machine, arms, cfg["rounds"], core=ENGINE_80)
    assert _verdict_junit(tmp_path, cfg, branch=cfg) == 0
    root = ElementTree.parse(tmp_path / "junit" / "result-two-looks-linux" / "two-looks.xml").getroot()
    said = {case.find("properties/property").get("value"): {item.get("name"): item.get("value") for item in case.findall("properties/property")} for case in root.iter("testcase")}
    assert said["linux/new-page still_nodes_layout"]["retail_printed"] == "no verdict: %s (run 7); still_nodes_made is judged against retail in its place" % SAID["why"]
    assert "retail_printed" not in said["linux/new-page still_nodes_made"]


def test_the_numbers_of_the_repo_print_no_comparison_that_is_not_named_here():
    """A comparison that gives no verdict is named here, one by one: a new one is a change of this test too."""
    assert {key for key, value in _entries().items() if "printed" in value} == {("linux/new-page", "still_system_nodes_layout", "retail")}


#: The readings of the page of a hundred thousand nodes: the three of the page in one web font, and the layout of the same page in the fonts of the system.
STILL = ("still_nodes_made", "still_nodes_layout", "still_script", "still_system_nodes_layout")


@pytest.mark.parametrize("case", ["linux/new-page", "windows/new-page"], ids=["linux", "windows"])
@pytest.mark.parametrize("name", STILL)
def test_the_numbers_of_the_repo_see_a_tenth_more_on_the_page_of_a_hundred_thousand_nodes(tmp_path, monkeypatch, capsys, case, name):
    """11% more than retail and the published package read is past the tenth that is equal, and red on each of the readings, on the first and the second look of a round of engine 80. In the fonts of the system on Linux retail
    is printed, so the red there is the one against the published package, which lays out the same fonts."""
    cfg, beside = _with_the_one_judged_instead(case, name)
    same = {side: dict(beside.get(side, {}), **{name: 100.0}) for side in ("candidate", "retail", "published")}
    assert not red_of(tmp_path / "equal", monkeypatch, cfg, lambda machine: same, core=ENGINE_80)
    capsys.readouterr()
    more = dict(same, candidate=dict(same["candidate"], **{name: 111.0}))
    assert red_of(tmp_path / "more", monkeypatch, cfg, lambda machine: more, core=ENGINE_80)
    printed = (case, name) == ("linux/new-page", "still_system_nodes_layout")
    assert "%s %s against %s: red" % (case, name, "published" if printed else "retail") in capsys.readouterr().out


@pytest.mark.parametrize("retail_ms", [100.0, 1000.0], ids=["a-fast-machine", "a-slow-machine"])
@pytest.mark.parametrize("longer, red", [(1.0, False), (1.2, True)], ids=["as-declared", "a-fifth-longer"])
def test_a_time_with_a_part_that_does_not_grow_with_the_machine_is_judged_alike_on_a_fast_and_a_slow_one(tmp_path, monkeypatch, retail_ms, longer, red):
    cfg = config({CASE: {READ: {"retail": entry(0.772, 0.0478, 0.05, fixed=83.9)}}})
    arms = {"retail": {READ: retail_ms}, "published": {READ: 83.9 + 0.772 * retail_ms}, "candidate": {READ: longer * (83.9 + 0.772 * retail_ms)}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms) == red


# stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers
@pytest.mark.parametrize("retail_ms, told", [(150.0, []), (400.0, ["linux/new-page dom_content_loaded against retail: this round cannot see the declared difference disappear (retail reads "
                                                        "400.0 ms, declared 392.7 ms: a candidate at the time of retail would stand +1.9% from it, within the limit of 10.0%)"])],
                         ids=["a-fast-machine", "a-slow-machine"])
def test_a_round_that_cannot_see_a_declared_difference_disappear_says_so_and_stays_green(tmp_path, monkeypatch, capsys, retail_ms, told):
    """An entry with a part that does not grow: at 150 ms of retail its difference is beyond a tenth and 10 ms, on a slow machine it is not."""
    cfg = config({"linux/new-page": {READ: {"published": entry(1.0, 0.033, 0.05), "retail": entry(0.772, 0.033, 0.05, fixed=83.9)}}})
    value = cfg["cases"]["linux/new-page"]["dom_content_loaded"]["retail"]
    expected = value["fixed"] + value["share"] * retail_ms
    arms = {"retail": {READ: retail_ms}, "published": {READ: expected}, "candidate": {READ: expected}}
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)
    assert [line for line in capsys.readouterr().out.splitlines() if "cannot see" in line] == told * 2      # once by each look


# stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers
@pytest.mark.parametrize("retail_ms, told", [(40.0, ["linux/new-page dom_content_loaded against retail: this round cannot see the declared difference disappear (retail reads 40.0 ms, declared "
                                               "48.0 ms: a candidate at the time of retail would stand -16.7% from it, at most 10 ms from it)"]), (100.0, [])],
                         ids=["a-short-time", "a-long-time"])
def test_a_declared_difference_of_at_most_10_ms_is_said_as_one_this_round_cannot_see_disappear(tmp_path, monkeypatch, capsys, retail_ms, told):
    """A fifth over retail is past the tenth, and on 40 ms it is 8 ms: a candidate at the time of retail would be equal to what is declared."""
    cfg = config({"linux/new-page": {READ: {"published": entry(1.0, 0.001, 0.05), "retail": entry(1.2, 0.001, 0.05)}}})
    arms = {"retail": {READ: retail_ms}, "published": {READ: 1.2 * retail_ms}, "candidate": {READ: 1.2 * retail_ms}}
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: arms)
    assert [line for line in capsys.readouterr().out.splitlines() if "cannot see" in line] == told * 2      # once by each look


@pytest.mark.parametrize("names", [["retail", "published", "candidate"], ["retail", "published", "candidate", "published_bis"]], ids=["first-look", "second-look"])
def test_the_rounds_let_each_browser_go_first_and_last_and_follow_each_other_one_alike(names):
    orders = reading._orders(names)
    assert all(sorted(order) == sorted(names) for order in orders)
    assert len({sum(order[0] == name for order in orders) for name in names}) == 1
    assert len({sum(order[-1] == name for order in orders) for name in names}) == 1
    assert all(len({sum(order[place] == name for order in orders) for name in names}) == 1 for place in range(len(names)))
    pairs = [pair for order in orders for pair in zip(order, order[1:])]
    assert len({pairs.count((a, b)) for a in names for b in names if a != b}) == 1
    assert len(reading._orders(names)) <= 2 * len(names)                 # the rounds of the judge stay close to the number it asks


def test_the_published_package_is_read_without_the_engine_and_the_core_of_this_round(monkeypatch):
    for name in ("INVPW_BINARY_PATH", "INVISIBLE_SEAL_FILE", "PIP_FIND_LINKS", "UV_FIND_LINKS"):
        monkeypatch.setenv(name, "of-this-round")
    assert not {"INVPW_BINARY_PATH", "INVISIBLE_SEAL_FILE", "PIP_FIND_LINKS", "UV_FIND_LINKS"} & set(reading._env(True))
    assert reading._env(False)["INVPW_BINARY_PATH"] == "of-this-round"


#: What three browsers read once the candidate reads as retail does: CONFIG declares it 1.15 times as long.
GONE = dict(SAME, candidate={READ: 100.0})
TAKEN = "taken from the branch"


def _of_the_branch(share=1.0, noise=0.034, margin=0.09, **more):
    """CONFIG as the file of a commit holds it, with another entry against retail."""
    out = json.loads(json.dumps(CONFIG))
    out["cases"][CASE][READ]["retail"] = entry(share, noise, margin, **more)
    return out


def test_a_change_that_closes_a_difference_is_red_by_the_numbers_of_main_and_green_by_those_it_tightens(tmp_path, monkeypatch, capsys):
    assert red_of(tmp_path / "main", monkeypatch, CONFIG, lambda machine: GONE)
    capsys.readouterr()
    assert not red_of(tmp_path / "branch", monkeypatch, CONFIG, lambda machine: GONE, _of_the_branch())
    assert "%s %s against retail: %s (share 1.0, fixed 0; main has share 1.15, fixed 0)" % (CASE, READ, TAKEN) in capsys.readouterr().out


def test_a_difference_closed_in_part_is_judged_by_the_part_the_branch_still_declares(tmp_path, monkeypatch):
    arms = dict(SAME, candidate={READ: 102.0})
    assert red_of(tmp_path / "main", monkeypatch, CONFIG, lambda machine: arms)
    assert not red_of(tmp_path / "branch", monkeypatch, CONFIG, lambda machine: arms, _of_the_branch(1.05))


def test_a_branch_that_tightens_a_number_and_keeps_the_difference_is_red(tmp_path, monkeypatch, capsys):
    assert not red_of(tmp_path / "main", monkeypatch, CONFIG, lambda machine: SAME)
    assert red_of(tmp_path / "branch", monkeypatch, CONFIG, lambda machine: SAME, _of_the_branch())
    assert "%s %s against retail: red" % (CASE, READ) in capsys.readouterr().out


@pytest.mark.parametrize("branch, candidate", [
    (_of_the_branch(1.4), 140.0),
    (_of_the_branch(0.9), 90.0),
    (_of_the_branch(noise=0.5), 100.0),
    (_of_the_branch(margin=0.5), 100.0),
    (_of_the_branch(margin=0.05), 100.0),
    (_of_the_branch(kind="ms"), 100.0),
    (config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09)}}}), 100.0),
    (config({CASE: {"load": CONFIG["cases"][CASE][READ]}}), 100.0),
    (config({"windows/new-page": _of_the_branch()["cases"][CASE]}), 100.0),
], ids=["farther-from-retail", "a-difference-on-the-other-side", "a-wider-noise", "a-wider-margin", "another-margin", "another-kind", "the-entry-taken-out", "the-reading-taken-out",
        "the-case-taken-out"])
def test_every_other_difference_of_the_file_of_the_branch_is_ignored(tmp_path, monkeypatch, capsys, branch, candidate):
    """Readings that are red by the numbers of main and would be green by the branch's."""
    arms = {"retail": {READ: 100.0}, "published": {READ: 115.0}, "candidate": {READ: candidate}}
    assert red_of(tmp_path, monkeypatch, CONFIG, lambda machine: arms, branch)
    out = capsys.readouterr().out
    assert "%s %s against retail: red" % (CASE, READ) in out and TAKEN not in out


@pytest.mark.parametrize("name, value", [("copies", 1), ("more", 1), ("rounds", 1000), ("doubt", 100), ("red", 100)])
def test_how_the_two_looks_are_run_and_judged_is_never_taken_from_the_branch(tmp_path, capsys, name, value):
    branch = dict(json.loads(json.dumps(CONFIG)), **{name: value})
    _first_look(tmp_path, SLOW)
    assert look("first", tmp_path, CONFIG, branch) == 0
    assert [ask["machine"] for ask in asked(tmp_path / "output")] == list(range(4, 14))
    _second_look(tmp_path, SLOW)
    assert look("verdict", tmp_path, CONFIG, branch) == 1
    out = capsys.readouterr().out
    assert "%s %s against published: red" % (CASE, READ) in out and TAKEN not in out


def test_an_entry_against_the_published_package_is_never_taken_from_the_branch(tmp_path, monkeypatch, capsys):
    cfg = config({CASE: {READ: {"published": entry(1.3, 0.032, 0.09)}}})
    branch = config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09)}}})
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: {"published": {READ: 10.0}, "candidate": {READ: 13.0}}, branch)
    assert TAKEN not in capsys.readouterr().out


@pytest.mark.parametrize("share, fixed, taken", [(1.0, 0, True), (0.886, 41.95, True), (0.772, 60.0, False), (0.772, 140.0, False)],
                         ids=["no-difference", "half-of-it", "closer-on-some-machines-only", "farther"])
def test_a_time_with_a_fixed_part_is_taken_only_when_it_is_closer_to_retail_on_every_machine(tmp_path, monkeypatch, capsys, share, fixed, taken):
    """Readings that follow the numbers of the branch, on three machines of three speeds: red by those of main."""
    cfg = config({CASE: {READ: {"retail": entry(0.772, 0.0478, 0.05, fixed=83.9)}}})
    branch = config({CASE: {READ: {"retail": entry(share, 0.0478, 0.05, fixed=fixed)}}})

    def arms(machine):
        retail = [120.0, 200.0, 300.0][(machine - 1) % 3]
        return {"retail": {READ: retail}, "published": {READ: 83.9 + 0.772 * retail}, "candidate": {READ: fixed + share * retail}}

    assert red_of(tmp_path, monkeypatch, cfg, arms, branch) == (not taken)
    assert (TAKEN in capsys.readouterr().out) == taken


@pytest.mark.parametrize("branch", ["{", "[]", config({})], ids=["not-json", "a-list", "no-case"])
def test_a_file_of_the_branch_that_cannot_judge_leaves_the_numbers_of_main(tmp_path, monkeypatch, capsys, branch):
    assert red_of(tmp_path, monkeypatch, CONFIG, lambda machine: GONE, branch)
    assert "the numbers of the branch are not read: " in capsys.readouterr().out


#: CONFIG once main has closed the difference: the candidate is declared to read as retail does.
CLOSED = _of_the_branch()


def test_a_difference_closed_on_main_that_no_package_has_yet_is_no_red(tmp_path, monkeypatch, capsys):
    arms = {"retail": {READ: 100.0}, "published": {READ: 115.0}, "candidate": {READ: 100.0}}
    assert not red_of(tmp_path / "as-published", monkeypatch, CLOSED, lambda machine: arms, published=CONFIG)
    capsys.readouterr()
    # the same readings, had the published package been published with the numbers main has now
    assert red_of(tmp_path / "as-main", monkeypatch, CLOSED, lambda machine: arms)
    assert "%s %s against retail: the published package %s stands +15.0%% from what was declared of it on 3 machines, more than the margin of 9.0%%" % (
        CASE, READ, VERSION) in capsys.readouterr().out


def test_a_difference_main_declares_larger_than_the_published_package_has_is_no_red(tmp_path, monkeypatch):
    grown = config({CASE: {READ: {"published": entry(1.2, 0.032, 0.09), "retail": entry(1.38, 0.034, 0.09)}}})
    arms = {"retail": {READ: 100.0}, "published": {READ: 115.0}, "candidate": {READ: 138.0}}
    assert not red_of(tmp_path, monkeypatch, grown, lambda machine: arms, published=CONFIG)


def test_a_reading_the_published_package_was_published_with_nothing_for_is_expected_as_the_candidate_is_and_said(tmp_path, monkeypatch, capsys):
    before = config({CASE: {"load": CONFIG["cases"][CASE][READ]}})
    assert not red_of(tmp_path, monkeypatch, CONFIG, lambda machine: SAME, published=before)
    assert "%s %s against retail: the published package %s was published with nothing declared for it, it is expected as the candidate is" % (
        CASE, READ, VERSION) in capsys.readouterr().out


def test_a_published_version_whose_tag_cannot_be_had_is_red(tmp_path, capsys):
    commit(tmp_path / "repo", CONFIG, "0.9.0")                 # the tag of another version only, and no origin
    _first_look(tmp_path)
    assert look("first", tmp_path, CONFIG) == 1
    assert "red: the published package %s: the tag v%s is not here and origin did not give it" % (VERSION, VERSION) in capsys.readouterr().out


def test_a_tag_that_only_origin_has_is_fetched_alone_by_the_network_script_of_the_checkout(tmp_path):
    far, near = tmp_path / "far", tmp_path / "repo"
    commit(far, CONFIG, VERSION)
    commit(far, CONFIG, "0.9.0")
    commit(near, None)
    git(near, "remote", "add", "origin", far.as_uri())
    (near / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "ci_git_network.py", near / "scripts")
    _first_look(tmp_path)
    assert look("first", tmp_path, CONFIG) == 0
    assert git(near, "tag", "--list") == "v" + VERSION


def test_a_version_published_before_the_file_is_read_by_the_numbers_named_for_it(tmp_path, monkeypatch, capsys):
    first = commit(tmp_path / "repo", CONFIG)
    commit(tmp_path / "repo", None, VERSION)                   # the published version: no ci/two-looks.json in its tree
    _first_look(tmp_path)
    monkeypatch.setattr(judge, "BEFORE_THE_FILE", {VERSION: first})
    assert look("first", tmp_path, CONFIG) == 0
    capsys.readouterr()
    monkeypatch.setattr(judge, "BEFORE_THE_FILE", {})
    assert look("first", tmp_path, CONFIG) == 1
    assert "red: the published package %s: no ci/two-looks.json can be read for v%s" % (VERSION, VERSION) in capsys.readouterr().out


def test_a_reading_that_names_no_version_of_the_published_package_is_red(tmp_path, capsys):
    _first_look(tmp_path)
    write(tmp_path / "readings", CASE, "first", 2, SAME, CONFIG["rounds"], version=None)
    assert look("first", tmp_path, CONFIG) == 1
    assert "red: %s, first look, machine 2 names no version of the published package" % CASE in capsys.readouterr().out


#: An entry against retail that says how far a run moves (ON THE LINE OF A RELEASE): the limit of the row of the line comes to 4.2% on the first look and 8.2% on all the machines with a margin of 2%, so it is the tenth of a whole time beside retail.
MOVING = config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09), "retail": entry(1.15, 0.034, 0.02, between_runs=0.02, between_runs_from=[1, 2])}}})


@pytest.mark.parametrize("line, moved, red", [(True, 1.2, True), (True, 0.8, True), (True, 1.05, False), (False, 1.2, False)],
                         ids=["line-grown", "line-gone", "line-within-the-shift-of-a-run", "any-other-round"])
def test_on_the_line_of_a_release_retail_is_judged_as_it_reads_too(tmp_path, monkeypatch, capsys, line, moved, red):
    # the published package and the candidate stand alike from what is declared of them: netted, the reading is equal everywhere
    arms = {"retail": {READ: 100.0}, "published": {READ: 115.0 * moved}, "candidate": {READ: 115.0 * moved}}
    assert red_of(tmp_path, monkeypatch, MOVING, lambda machine: arms, line=line) == red
    out = capsys.readouterr().out
    assert ("this is the line of a release" in out) == line
    assert ("%s %s against retail-raw: red" % (CASE, READ) in out) == red
    assert ("%s %s against retail-raw" % (CASE, READ) in out) == line
    assert "%s %s against retail: red" % (CASE, READ) not in out


def test_a_red_row_of_the_line_says_how_far_and_its_rule(tmp_path, monkeypatch, capsys):
    arms = {"retail": {READ: 100.0}, "published": {READ: 138.0}, "candidate": {READ: 138.0}}
    assert red_of(tmp_path, monkeypatch, MOVING, lambda machine: arms, line=True)
    assert "+20.0%% from the expected value on 13 machines as they read, beyond the limit of 10.0%%. Rule: %s." % judge.RULES[judge.RAW] in capsys.readouterr().out


def test_the_config_of_the_repo_says_how_far_a_run_moves_for_every_share_against_retail():
    for case, name in RATIOS:
        of_retail = WHOLE["cases"][case][name]["retail"]
        assert of_retail["between_runs"] > 0, (case, name)
        assert of_retail["estimated"] in of_retail["between_runs_from"], (case, name)
        assert len(set(of_retail["between_runs_from"])) == len(of_retail["between_runs_from"]) > 2, (case, name)
    for case, readings in WHOLE["cases"].items():
        assert not [name for name, references in readings.items() if "between_runs" in references["published"]], case


#: A reading against the engine alone, which counts from engine 80, beside the two references.
BARE = dict(config({CASE: {READ: {"published": entry(1.0, 0.001, 0.05), "retail": entry(1.0, 0.001, 0.05), "bare": entry(1.0, 0.001, 0.05)}}}), bare_from_engine=80,
            firefox_of_engine={"80": 162})
ENGINE_80, ENGINE_79 = "80.94.0", "79.93.0"


def _three(ours, bare=33.0, retail=None, published=None):
    """A machine where the engine alone reads ``bare``, we read ``ours``, retail and the published package ``retail`` and ``published`` (ours when not said)."""
    return {"candidate": {READ: ours}, "published": {READ: ours if published is None else published}, "retail": {READ: ours if retail is None else retail}, "bare": {READ: bare}}


@pytest.mark.parametrize("ours, red", [(33.0, False), (35.0, True)], ids=["as-the-engine-alone", "6-percent-and-2-ms-over-it"])
def test_from_engine_80_our_client_may_cost_a_page_nothing_beside_the_engine_alone(tmp_path, monkeypatch, capsys, ours, red):
    assert red_of(tmp_path, monkeypatch, BARE, lambda machine: _three(ours), core=ENGINE_80) == red
    assert ("%s %s against bare: %s" % (CASE, READ, "red" if red else "equal")) in capsys.readouterr().out


@pytest.mark.parametrize("line", [False, True], ids=["a-round", "the-line-of-a-release"])
@pytest.mark.parametrize("ours, red", [(33.0, False), (35.0, True)], ids=["as-the-engine-alone", "over-it"])
@pytest.mark.parametrize("retail", [20.0, 60.0], ids=["a-faster-retail", "a-slower-retail"])
def test_from_engine_80_the_retail_of_linux_does_not_change_the_outcome(tmp_path, monkeypatch, capsys, retail, ours, red, line):
    assert red_of(tmp_path, monkeypatch, BARE, lambda machine: _three(ours, retail=retail), line=line, core=ENGINE_80) == red
    assert "against retail" not in capsys.readouterr().out


#: The line of a reading of the engine alone on Windows, where it is printed and judges nothing.
PRINTED = "%s load against bare: %s from the expected value on 3 machines, no verdict: on Windows retail judges, and this says whose a cost is"


@pytest.mark.parametrize("ours, retail, red, equal, said", [(33.0, 33.0, False, "yes", "+0.0%"), (35.0, 35.0, False, "yes", "+6.1%"), (33.0, 46.0, True, "no", "+0.0%")],
                         ids=["equal-to-both", "over-the-engine-alone-and-as-retail", "apart-from-retail"])
def test_from_engine_80_windows_is_judged_against_retail_and_the_engine_alone_is_only_printed(tmp_path, monkeypatch, capsys, ours, retail, red, equal, said):
    case = "windows/new-page"
    cfg = dict(BARE, cases={case: {"load": BARE["cases"][CASE][READ]}})
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    # the published package stands from retail as declared, so what is left against retail is the candidate alone
    arms = {arm: {"load": values[READ]} for arm, values in _three(ours, retail=retail, published=retail).items()}
    _both_looks(tmp_path, [arms] * 3, cfg=cfg, case=case, core=ENGINE_80)
    capsys.readouterr()
    assert _verdict_junit(tmp_path, cfg) == int(red)
    out = capsys.readouterr().out.splitlines()
    assert PRINTED % (case, said) in out
    assert [line.split(" against ")[1].split(":")[0] for line in out if ": red," in line and " against " in line] == (["retail"] if red else [])
    assert not [line for line in out if "against bare: red" in line or "against bare: equal" in line]
    assert _equality(tmp_path, "windows", case, "load")[0] == equal


def test_from_engine_80_a_reading_of_the_engine_alone_that_windows_did_not_read_is_said(tmp_path, monkeypatch, capsys):
    case = "windows/new-page"
    cfg = dict(BARE, cases={case: BARE["cases"][CASE]})
    arms = _three(33.0)
    del arms["bare"]
    assert not red_of(tmp_path, monkeypatch, cfg, lambda machine: arms, core=ENGINE_80)
    assert "%s %s against bare: not read on every machine, no verdict" % (case, READ) in capsys.readouterr().out.splitlines()


@pytest.mark.parametrize("core, red", [(ENGINE_79, False), (ENGINE_80, True)], ids=["engine-79-reads-and-prints", "engine-80-judges"])
def test_the_engine_alone_is_read_and_gives_no_verdict_before_the_engine_it_counts_from(tmp_path, monkeypatch, capsys, core, red):
    arms = {"candidate": {READ: 38.28}, "published": {READ: 38.28}, "retail": {READ: 38.28}, "bare": {READ: 33.0}}                  # 16% over the engine alone
    assert red_of(tmp_path, monkeypatch, BARE, lambda machine: arms, core=core) == red
    out = capsys.readouterr().out
    said = "%s %s against bare: +16.0%% from the expected value on 3 machines, no verdict: the engine of this round is 79, the reference counts from 80" % (CASE, READ)
    assert (said in out.splitlines()) == (not red)
    assert ("%s %s against bare: red" % (CASE, READ) in out) == red


def test_a_round_whose_records_do_not_name_one_engine_is_red(tmp_path, capsys):
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _three(33.0), BARE["rounds"], core=ENGINE_80)
    write(tmp_path / "readings", CASE, "first", 2, _three(33.0), BARE["rounds"], core=None)
    assert look("first", tmp_path, BARE) == 1
    assert "red: %s, first look, machine 2 names no version of the candidate's core" % CASE in capsys.readouterr().out
    write(tmp_path / "readings", CASE, "first", 2, _three(33.0), BARE["rounds"], core=ENGINE_79)
    assert look("first", tmp_path, BARE) == 1
    assert "red: the machines of the round name cores of more than one engine: 79, 80" in capsys.readouterr().out


def test_the_file_of_a_branch_cannot_move_the_engine_the_engine_alone_counts_from(tmp_path, monkeypatch, capsys):
    assert red_of(tmp_path, monkeypatch, BARE, lambda machine: _three(35.0), branch=dict(BARE, bare_from_engine=81), core=ENGINE_80)
    assert "%s %s against bare: red" % (CASE, READ) in capsys.readouterr().out


#: Two readings, of which ``load`` counts from engine 80, which is how the two small pages of the new window came.
_HELD = {"published": entry(1.0, 0.001, 0.05), "retail": entry(1.0, 0.001, 0.05)}
LATER = dict(config({CASE: {READ: _HELD, "load": _HELD}}), readings_from_engine={"load": 80}, firefox_of_engine={"80": 162})
NO_VERDICT = "%s load: no verdict, the engine of this round is 79, the reading counts from 80" % CASE


def _two(load=None):
    """A machine where the three browsers read ``READ`` alike and, when ``load`` is said, the candidate reads it and the two others 33.0."""
    arms = {name: {READ: 33.0} for name in ("candidate", "published", "retail")}
    if load is not None:
        for name, values in arms.items():
            values["load"] = load if name == "candidate" else 33.0
    return arms


@pytest.mark.parametrize("core, load, red", [(ENGINE_79, 50.0, False), (ENGINE_80, 50.0, True), (ENGINE_80, 33.0, False)],
                         ids=["engine-79-gives-no-verdict", "engine-80-judges-it-slow", "engine-80-judges-it-equal"])
def test_a_reading_that_counts_from_an_engine_gives_no_verdict_before_it(tmp_path, monkeypatch, capsys, core, load, red):
    assert red_of(tmp_path, monkeypatch, LATER, lambda machine: _two(load), core=core) == red
    out = capsys.readouterr().out
    assert (NO_VERDICT in out.splitlines()) == (core == ENGINE_79)                             # never silent
    assert ("%s load against retail" % CASE in out) == (core == ENGINE_80)
    assert ("%s load against retail: red" % CASE in out) == red


@pytest.mark.parametrize("core, red", [(ENGINE_79, False), (ENGINE_80, True)], ids=["engine-79", "engine-80"])
def test_from_the_engine_it_counts_from_a_reading_that_no_machine_read_is_red(tmp_path, capsys, core, red):
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _two(), LATER["rounds"], core=core)
    assert look("verdict", tmp_path, LATER) == int(red)
    out = capsys.readouterr().out
    assert ("load is missing on candidate" in out) == red
    assert (NO_VERDICT in out.splitlines()) == (not red)


def test_the_file_of_a_branch_cannot_move_the_engine_a_reading_counts_from(tmp_path, monkeypatch, capsys):
    later = dict(LATER, readings_from_engine={"load": 81})
    assert red_of(tmp_path, monkeypatch, LATER, lambda machine: _two(50.0), branch=later, core=ENGINE_80)
    assert "%s load against retail: red" % CASE in capsys.readouterr().out


@pytest.mark.parametrize("value", [0, "80", True, None], ids=["zero", "a-text", "a-truth-value", "nothing"])
def test_an_engine_a_reading_counts_from_that_is_no_number_is_red(tmp_path, capsys, value):
    _first_look(tmp_path)
    assert look("first", tmp_path, dict(CONFIG, readings_from_engine={READ: value})) == 1
    assert "readings_from_engine does not give each reading a positive whole number" in capsys.readouterr().out


@pytest.mark.parametrize("name", judge.NOT_NETTED)
@pytest.mark.parametrize("core, red", [(ENGINE_79, False), (ENGINE_80, True)], ids=["engine-79", "engine-80"])
def test_the_numbers_of_the_repo_ask_engine_80_for_the_readings_of_the_small_pages(tmp_path, capsys, core, red, name):
    case = _windows_case(name)
    cfg = declared(case, name)
    for machine in range(1, cfg["copies"] + 1):
        write(tmp_path / "readings", case, "first", machine, {browser: {} for browser in ("candidate", "published", "retail")}, cfg["rounds"], core=core)
    assert _verdict_junit(tmp_path, cfg) == int(red)
    out = capsys.readouterr().out
    assert ("%s is missing on candidate" % name in out) == red
    said = "%s %s: no verdict, the engine of this round is 79, the reading counts from 80" % (case, name)
    assert (said in out.splitlines()) == (not red)                                       # never silent
    root = ElementTree.parse(tmp_path / "junit" / "result-two-looks-windows" / "two-looks.xml").getroot()
    testcase, = root.iter("testcase")
    assert (testcase.find("failure") is not None) == red
    assert (testcase.find("skipped") is not None) == (not red)


def test_the_junit_skips_a_reading_the_engine_of_the_round_does_not_count_yet(tmp_path):
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _two(), LATER["rounds"], core=ENGINE_79)
    assert _verdict_junit(tmp_path, LATER, branch=LATER) == 0
    root = ElementTree.parse(tmp_path / "junit" / "result-two-looks-linux" / "two-looks.xml").getroot()
    said = {case.find("properties/property").get("value"): case for case in root.iter("testcase")}
    assert [child.tag for child in said["%s %s" % (CASE, READ)]] == ["properties"]
    skipped = said["%s load" % CASE].find("skipped")
    assert said["%s load" % CASE].find("failure") is None and "counts from engine 80" in skipped.get("message")
    assert next(root.iter("testsuite")).get("skipped") == "1"


OF_79_ON_162 = "the core is of engine 79 and the candidate's binary is Firefox 162.0.2, while engine 80 is built from Firefox 162"
OF_80_ON_159 = "the core is of engine 80 and the candidate's binary is Firefox 159.0, while engine 80 is built from Firefox 162"
NO_BINARY = "names no version of the candidate's binary"


@pytest.mark.parametrize("core, binary, said", [(ENGINE_80, "162.0.2", None), (ENGINE_79, "159.0", None), (ENGINE_79, "162.0.2", OF_79_ON_162), (ENGINE_80, "159.0", OF_80_ON_159),
                                                (ENGINE_80, None, NO_BINARY), (ENGINE_79, None, NO_BINARY), (ENGINE_80, "nightly", NO_BINARY)],
                         ids=["engine-80-on-162", "engine-79-on-159", "a-core-of-79-on-the-binary-of-80", "a-core-of-80-on-the-binary-of-79", "engine-80-and-no-binary",
                              "engine-79-and-no-binary", "a-version-that-is-no-number"])
def test_a_round_whose_core_and_binary_are_not_of_one_engine_is_red(tmp_path, capsys, core, binary, said):
    """The core says which engine the round is, and with it which readings count: a binary of another engine would leave them skipped on a green round."""
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _two(33.0), LATER["rounds"], core=core, binary=binary)
    assert look("first", tmp_path, LATER) == int(said is not None)
    assert look("verdict", tmp_path, LATER, junit=tmp_path / "junit") == int(said is not None)
    out = capsys.readouterr().out
    failed = _failures(tmp_path, "linux")
    if said is None:
        assert "binary" not in out and not any(failed.values())
    else:
        assert any(line.startswith("red: ") and said in line for line in out.splitlines())
        assert set(failed) == {"%s %s" % (CASE, READ), "%s load" % CASE} and all(said in failure for failure in failed.values())


@pytest.mark.parametrize("cfg", [BARE, LATER], ids=["the-engine-alone", "a-reading"])
def test_an_engine_a_number_counts_from_with_no_firefox_said_for_it_is_red(tmp_path, capsys, cfg):
    bare = {key: value for key, value in cfg.items() if key != "firefox_of_engine"}
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, dict(_two(33.0), bare={READ: 33.0}), cfg["rounds"], core=ENGINE_79)
    assert look("first", tmp_path, bare) == 1
    assert "red: config: firefox_of_engine does not say which Firefox engine 80 is built from" in capsys.readouterr().out.splitlines()


def test_the_file_of_a_branch_cannot_move_the_firefox_an_engine_is_built_from(tmp_path, capsys):
    moved = dict(LATER, firefox_of_engine={"80": 159})
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _two(33.0), LATER["rounds"], core=ENGINE_80, binary="159.0")
    assert look("verdict", tmp_path, LATER, branch=moved) == 1
    assert OF_80_ON_159 in capsys.readouterr().out


@pytest.mark.parametrize("value", [{"80": "162"}, {"80": 0}, {"80": True}, {"eighty": 162}, [162]], ids=["a-text", "zero", "a-truth-value", "an-engine-that-is-no-number", "a-list"])
def test_a_firefox_of_an_engine_that_is_no_number_is_red(tmp_path, capsys, value):
    _first_look(tmp_path)
    assert look("first", tmp_path, dict(CONFIG, firefox_of_engine=value)) == 1
    assert "firefox_of_engine does not give each engine a positive whole number" in capsys.readouterr().out


def test_the_reading_test_reads_the_version_of_the_binary_beside_the_executable(tmp_path):
    (tmp_path / "application.ini").write_text("; written by the build\n[App]\nVendor=Mozilla\nName=Firefox\nVersion=162.0.2\nBuildID=20261201000000\n[Gecko]\nMinVersion=162.0.2\n",
                                              encoding="utf-8")
    assert reading.binary_of(tmp_path / "firefox.exe") == {"version": "162.0.2", "build_id": "20261201000000"}


#: (case, reading) of the config of the repo whose entry against the engine alone is a ratio.
EVERY = [(case, name) for case, readings in WHOLE["cases"].items() for name, references in readings.items() if name in (*twin.TIMES, *FRAMED) and references["bare"].get("kind", "ratio") == "ratio"]


@pytest.mark.parametrize("case, name", EVERY, ids=["%s-%s" % (case.replace("/", "-"), name) for case, name in EVERY])
@pytest.mark.parametrize("change", ["as-the-engine-alone", "over-it"])
def test_the_numbers_of_the_repo_see_our_client_cost_a_page_something(tmp_path, monkeypatch, capsys, change, case, name):
    cfg = declared(case, name)
    ours = 100.0
    judges = case.startswith("linux/")                 # on Windows retail judges and the engine alone is printed
    bare = ours / (1 + _beyond(cfg, case, name, "bare")) if change == "over-it" else ours
    of_retail = cfg["cases"][case][name]["retail"]
    retail = (ours - of_retail["fixed"]) / of_retail["share"]
    arms = {"candidate": {name: ours}, "published": {name: ours}, "retail": {name: retail}, "bare": {name: bare}}
    assert red_of(tmp_path, monkeypatch, cfg, lambda machine: arms, core=ENGINE_80) == (judges and change == "over-it")
    out = capsys.readouterr().out
    assert ("%s %s against bare: red" % (case, name) in out) == (judges and change == "over-it")
    assert ("%s %s against bare: " % (case, name) in out and "no verdict: on Windows retail judges" in out) == (not judges)


def _job(workflow: str, name: str) -> str:
    """The text of one job of a workflow whose jobs are parted by an empty line."""
    return workflow.split("\n  %s:\n" % name, 1)[1].split("\n\n", 1)[0]


def _action(name: str) -> str:
    return (ROOT / ".github" / "actions" / name / "action.yml").read_text(encoding="utf-8")


def _steps(action: str) -> list:
    """The steps of a composite action, each as its own text."""
    return action.split("\n  steps:\n", 1)[1].split("\n    - ")


def test_the_workflow_reads_with_the_reading_test_and_judges_with_the_judge_and_the_numbers_of_main():
    text = (ROOT / ".github" / "workflows" / "two-looks.yml").read_text(encoding="utf-8")
    action = _action("two-looks-judge")
    assert "origin/main:scripts/ci_two_looks.py" in action and "origin/main:ci/two-looks.json" in action
    for name in ("numbers", "look", "first", "more", "verdict"):
        assert "uses: ./.github/actions/two-looks-judge" in _job(text, name), name
    look, more = _job(text, "look"), _job(text, "more")
    # the two looks read with one action, and its command is that of the reading test
    for job, which in ((look, "first"), (more, "second")):
        assert "uses: ./.github/actions/two-looks-read\n" in job and "look: %s\n" % which in job
        assert "case: ${{ matrix.case }}" in job and "machine: ${{ matrix.machine }}" in job and "fault: ${{ fromJSON(inputs.fault" in job
    read = _action("two-looks-read")
    node = "tests/%s::%s[" % (Path(reading.__file__).name, reading.test_the_times_of_a_long_page_are_read_on_the_three_browsers.__name__)
    assert node in read and read.count("python -u -m pytest") == 1
    for variable, given in (("CASE", "case"), ("INVPW_TWO_LOOKS_LOOK", "look"), ("INVPW_TWO_LOOKS_MACHINE", "machine"), ("INVPW_TWO_LOOKS_FAULT", "fault")):
        assert "%s: ${{ inputs.%s }}\n" % (variable, given) in read, variable
    # the machines of the first look are the copies of the numbers the judge counts, those of main, and no list of the commit
    assert "needs: [deps, numbers]" in look and "machine: ${{ fromJSON(needs.numbers.outputs.machines) }}" in look
    assert "machines: ${{ steps.copies.outputs.machines }}" in _job(text, "numbers")
    # the judge of main reads the file of the commit beside it, on both looks: what it tightens is taken
    verdict = _action("two-looks-verdict")
    judged = [line for line in (text + verdict).splitlines() if 'ci_two_looks.py" ' in line]
    assert len(judged) == 2 and all(line.endswith(" --branch ci/two-looks.json") for line in judged)
    assert [line.split('ci_two_looks.py" ')[1].split()[0] for line in judged] == ["first", "verdict"]
    # both are told whether the round is the one of the line of a release: the judge reads no ref
    ref = "${{ startsWith(github.ref, 'refs/heads/engine/firefox-') }}"
    assert "        env:\n          %s: %s\n%s\n" % (judge.LINE, ref, judged[0]) in text
    assert "        %s: %s\n" % (judge.LINE, "${{ inputs.line }}") in verdict and "line: %s\n" % ref in _job(text, "verdict")


def test_the_verdict_of_the_two_looks_is_one_action_which_refuses_a_job_that_did_not_run():
    text = (ROOT / ".github" / "workflows" / "two-looks.yml").read_text(encoding="utf-8")
    job = _job(text, "verdict")
    assert "uses: ./.github/actions/two-looks-verdict\n" in job and "if: always()" in job
    for given, said in (("deps", "needs.deps.result"), ("look", "needs.look.result"), ("first", "needs.first.result"), ("more", "needs.more.result"), ("asked", "needs.first.outputs.more")):
        assert "%s: ${{ %s }}\n" % (given, said) in job, given
    steps = _steps(_action("two-looks-verdict"))
    refusal = next(step for step in steps if "id: every" in step)
    assert "if: always()" in refusal and "exit 1" in refusal
    assert refusal.count('echo "measure not finished: ') == refusal.count("exit 1") == 2      # a cut round says it, never "slower"
    for variable, given in (("DEPS", "deps"), ("LOOK", "look"), ("FIRST", "first"), ("MORE", "more"), ("ASKED", "asked")):
        assert "%s: ${{ inputs.%s }}\n" % (variable, given) in refusal, variable


def test_a_caller_that_brings_the_engine_gets_the_other_two_browsers_and_nothing_of_this_tree():
    """A round that has its own archives (the gate of a candidate) installs its package and sets FF itself; the action adds the published package and retail."""
    steps = _steps(_action("two-looks-arms"))
    of_the_round = ("actions/setup-python", "./.github/actions/core-from-branch", 'pip install ".[dev]"', "ci_lab_security_state.py", "./.github/actions/engine\n")
    for mark in of_the_round:
        step = next(step for step in steps if mark in step)
        assert "if: inputs.caller-engine != 'true'\n" in step, mark
    for mark in ("pip install -q invisible-playwright", "./.github/actions/retail-firefox"):
        step = next(step for step in steps if mark in step)
        assert "caller-engine" not in step, mark
    refusal = next(step for step in steps if "if: inputs.caller-engine == 'true'\n" in step)
    assert '[ -x "$FF" ]' in refusal and "exit 1" in refusal
    assert _action("two-looks-arms").count("caller-engine:") == 1


@pytest.mark.parametrize("copies", [3, 6])
def test_the_workflow_asks_as_many_machines_for_the_first_look_as_the_numbers_of_main_say(tmp_path, copies):
    numbers = _job((ROOT / ".github" / "workflows" / "two-looks.yml").read_text(encoding="utf-8"), "numbers")
    assert """python3 - "$RUNNER_TEMP/judge/two-looks.json" >> "$GITHUB_OUTPUT" <<'PY'""" in numbers
    script = textwrap.dedent(numbers.split("<<'PY'\n", 1)[1].split("\n          PY", 1)[0])
    path = tmp_path / "two-looks.json"
    path.write_text(json.dumps(dict(CONFIG, copies=copies)), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-c", script, str(path)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "machines=[%s]" % ",".join(map(str, range(1, copies + 1)))


def test_the_gate_of_the_line_waits_for_the_two_looks_and_reads_their_result():
    calls = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    job = _job(calls, "two-looks")
    assert "uses: ./.github/workflows/two-looks.yml" in job and "fault" not in job
    gate = calls.split("\n  gate:\n", 1)[1]
    needs = next(line for line in gate.splitlines() if line.startswith("    needs:"))
    assert "two-looks]" in needs or "two-looks," in needs
    assert "needs.two-looks.result" in gate and "two-looks / more*" in gate


def test_the_list_of_rounds_of_the_two_looks_names_what_its_workflow_runs():
    """The check of the differences takes a test of this list as run: the two looks run each, on each system the row names."""
    rows = json.loads((ROOT / "ci" / "two-looks-rounds.json").read_text(encoding="utf-8"))
    text = (ROOT / ".github" / "workflows" / "two-looks.yml").read_text(encoding="utf-8")
    look = _job(text, "look")
    runners = {"linux": "ubuntu-", "windows": "windows-"}
    matrix = next(line for line in look.splitlines() if line.strip().startswith("os: ["))
    assert "uses: ./.github/actions/two-looks-read\n" in look
    assert rows
    for row in rows:
        assert set(row["os"]) == {system for system, runner in runners.items() if runner in matrix}, row["id"]
        for test in row["tests"]:
            assert "python -u -m pytest \"%s::" % test in _action("two-looks-read"), test


# -- the junit of the verdict: a testcase per reading, which a registry row names through the reading test --------------------------------------------

MEASURED = reading.test_the_times_of_a_long_page_are_read_on_the_three_browsers.__name__
MODULE = "tests.%s" % Path(reading.__file__).stem
OTHER = "windows/new-page"
BOTH_SYSTEMS = config(dict(CONFIG["cases"], **{OTHER: CONFIG["cases"][CASE]}))
TWO_READINGS = config({CASE: {READ: CONFIG["cases"][CASE][READ], "load": CONFIG["cases"][CASE][READ]}})


def _with_load(arms):
    """``arms`` with a second reading, ``load``, that is as declared on every browser."""
    return {name: {READ: values[READ], "load": SAME[name][READ]} for name, values in arms.items()}


def _verdict_junit(folder, cfg=CONFIG, branch=None):
    return look("verdict", folder, cfg, branch, junit=folder / "junit")


def _cases(folder, system):
    """(classname, name, reading, what the failure says or None) of each testcase of the junit of one system."""
    root = ElementTree.parse(folder / "junit" / ("result-two-looks-%s" % system) / "two-looks.xml").getroot()
    out = []
    for case in root.iter("testcase"):
        failure = case.find("failure")
        out.append((case.get("classname"), case.get("name"), case.find("properties/property").get("value"), None if failure is None else failure.get("message")))
    return out


def _failures(folder, system):
    return {said: failure for _, _, said, failure in _cases(folder, system)}


def _machines(folder, system):
    """reading -> the machines of the first and of the second look that the testcase says read its case."""
    root = ElementTree.parse(folder / "junit" / ("result-two-looks-%s" % system) / "two-looks.xml").getroot()
    out = {}
    for case in root.iter("testcase"):
        said = {item.get("name"): item.get("value") for item in case.findall("properties/property")}
        out[said["reading"]] = (said.get("first_look_machines"), said.get("second_look_machines"))
    return out


def test_the_junit_says_how_many_machines_read_each_case(tmp_path):
    _first_look(tmp_path, SLOW, cfg=BOTH_SYSTEMS)
    _first_look(tmp_path, case=OTHER, cfg=BOTH_SYSTEMS)
    _second_look(tmp_path, SAME)
    assert _verdict_junit(tmp_path, BOTH_SYSTEMS) == 0
    assert _machines(tmp_path, "linux") == {"%s %s" % (CASE, READ): ("3", "10")}
    assert _machines(tmp_path, "windows") == {"%s %s" % (OTHER, READ): ("3", "0")}


def test_the_junit_names_every_reading_of_every_system_after_the_reading_test(tmp_path):
    _first_look(tmp_path, cfg=BOTH_SYSTEMS)
    _first_look(tmp_path, case=OTHER, cfg=BOTH_SYSTEMS)
    assert _verdict_junit(tmp_path, BOTH_SYSTEMS) == 0
    assert _cases(tmp_path, "linux") == [(MODULE, MEASURED + "[same-page]", "%s %s" % (CASE, READ), None)]
    assert _cases(tmp_path, "windows") == [(MODULE, MEASURED + "[new-page]", "%s %s" % (OTHER, READ), None)]


def test_a_reading_red_after_the_second_look_fails_its_testcase_and_no_other(tmp_path):
    slow = _with_load(SLOW)
    _first_look(tmp_path, slow, cfg=TWO_READINGS)
    _second_look(tmp_path, slow, cfg=TWO_READINGS)
    assert _verdict_junit(tmp_path, TWO_READINGS) == 1
    said = _failures(tmp_path, "linux")
    assert said["%s load" % CASE] is None
    assert "red against published" in said["%s %s" % (CASE, READ)] and "red against retail" in said["%s %s" % (CASE, READ)]


def test_a_doubt_the_second_look_does_not_confirm_passes(tmp_path):
    _first_look(tmp_path, SLOW)
    _second_look(tmp_path, SAME)
    assert _verdict_junit(tmp_path) == 0
    assert _failures(tmp_path, "linux") == {"%s %s" % (CASE, READ): None}


@pytest.mark.parametrize("missing", ["the-second-look", "a-machine", "a-system", "a-reading"])
def test_what_a_round_did_not_read_fails_the_testcases(tmp_path, missing):
    cfg = BOTH_SYSTEMS
    _first_look(tmp_path, SLOW if missing == "the-second-look" else SAME, cfg=cfg)
    if missing != "a-system":
        _first_look(tmp_path, {name: {} for name in SAME} if missing == "a-reading" else SAME, case=OTHER, cfg=cfg)
    if missing == "a-machine":
        next((tmp_path / "readings").glob("times-windows-*-2.json")).unlink()
    assert _verdict_junit(tmp_path, cfg) == 1
    for system, case in (("linux", CASE), ("windows", OTHER)):
        # a machine that is missing takes the trust away from the round; a reading a machine did not take, from that reading alone
        fails = missing != "a-reading" or system == "windows"
        assert (_failures(tmp_path, system)["%s %s" % (case, READ)] is not None) == fails, system


def test_a_broken_bench_fails_the_testcase_of_its_reading_and_no_other(tmp_path, capsys):
    cfg = config({CASE: TWO_READINGS["cases"][CASE], OTHER: CONFIG["cases"][CASE]})
    slow = _with_load(SLOW)
    _first_look(tmp_path, slow, cfg=cfg)
    _first_look(tmp_path, case=OTHER, cfg=cfg)
    _second_look(tmp_path, slow, cfg=cfg, copy={READ: 130.0, "load": SAME["published"][READ]})
    assert _verdict_junit(tmp_path, cfg) == 1
    assert "red: %s %s: the bench is broken" % (CASE, READ) in capsys.readouterr().out
    linux = _failures(tmp_path, "linux")
    assert "the bench is broken" in linux["%s %s" % (CASE, READ)]
    assert linux["%s load" % CASE] is None
    assert _failures(tmp_path, "windows") == {"%s %s" % (OTHER, READ): None}


def test_a_fault_of_the_round_beside_a_broken_bench_fails_every_testcase(tmp_path):
    slow = _with_load(SLOW)
    _first_look(tmp_path, slow, cfg=TWO_READINGS)
    _second_look(tmp_path, slow, cfg=TWO_READINGS, copy={READ: 130.0, "load": SAME["published"][READ]})
    (tmp_path / "readings" / "other.json").write_text("{}", encoding="utf-8")
    assert _verdict_junit(tmp_path, TWO_READINGS) == 1
    said = _failures(tmp_path, "linux")
    assert all("other.json is not a reading of a machine" in failure for failure in said.values())
    assert "the bench is broken" not in said["%s load" % CASE]


def test_a_reading_of_the_commit_that_the_numbers_of_main_do_not_judge_fails_its_testcase(tmp_path):
    _first_look(tmp_path, _with_load(SAME), cfg=TWO_READINGS)
    assert _verdict_junit(tmp_path, CONFIG, branch=TWO_READINGS) == 0
    said = _failures(tmp_path, "linux")
    assert said["%s %s" % (CASE, READ)] is None
    assert "not judged against published" in said["%s load" % CASE]


def test_numbers_of_the_commit_that_cannot_be_read_fail_every_testcase(tmp_path):
    _first_look(tmp_path)
    assert _verdict_junit(tmp_path, CONFIG, branch="{") == 0
    assert "the numbers of the commit are not read" in _failures(tmp_path, "linux")["%s %s" % (CASE, READ)]


def test_the_first_look_writes_no_junit(tmp_path):
    _first_look(tmp_path, SLOW)
    with pytest.raises(SystemExit):
        look("first", tmp_path, CONFIG, junit=tmp_path / "junit")
    assert not (tmp_path / "junit").exists()


def test_the_verdict_job_keeps_the_junit_of_each_system_only_when_every_job_ran():
    verdict = _action("two-looks-verdict")
    assert ' --junit "$RUNNER_TEMP/two-looks-junit" --branch ci/two-looks.json\n' in verdict
    steps = _steps(verdict)
    refuse = next(step for step in steps if step.startswith("name: refuse unless every job ran"))
    assert "id: every\n" in refuse
    for system in ("linux", "windows"):
        keep = next(step for step in steps if "name: result-two-looks-%s\n" % system in step)
        assert "if: always() && steps.every.outcome == 'success'\n" in keep, system
        assert "path: ${{ runner.temp }}/two-looks-junit/result-two-looks-%s/\n" % system in keep, system
        assert "if-no-files-found: error\n" in keep, system
        assert steps.index(keep) > steps.index(refuse), system


#: A reading declared equal to retail: whether the testcase may say ``equal`` is asked of it as it reads, whatever the margin of the verdict (0.09: none of these is in doubt).
ALIKE = config({CASE: {READ: {"published": entry(1.0, 0.032, 0.09), "retail": entry(1.0, 0.034, 0.09)}}})


def _beside_retail(ours, retail=100.0, reading=READ):
    """The three browsers of a machine where the candidate and the published package read ``ours`` beside a retail of ``retail``."""
    return {"retail": {reading: retail}, "published": {reading: ours}, "candidate": {reading: ours}}


def _both_looks(folder, first, second=None, cfg=ALIKE, case=CASE, core="79.93.0"):
    """The two looks, ``first`` being the arms of each machine of the first one and ``second`` of every machine of the second one the first asks for: (machines asked, exit of the verdict)."""
    for machine, arms in enumerate(first, 1):
        write(folder / "readings", case, "first", machine, arms, cfg["rounds"], core=core)
    assert look("first", folder, cfg) == 0
    wanted = asked(folder / "output")
    for ask in wanted:
        arms = dict(second or first[0])
        arms.setdefault("published_bis", arms["published"])
        write(folder / "readings", case, "second", ask["machine"], arms, cfg["rounds"], core=core)
    return len(wanted), _verdict_junit(folder, cfg)


def _said(folder, system="linux"):
    """reading -> the properties of its testcase."""
    root = ElementTree.parse(folder / "junit" / ("result-two-looks-%s" % system) / "two-looks.xml").getroot()
    out = {}
    for case in root.iter("testcase"):
        said = {item.get("name"): item.get("value") for item in case.findall("properties/property")}
        out[said["reading"]] = said
    return out


def _equality(folder, system="linux", case=CASE, read=READ):
    said = _said(folder, system)["%s %s" % (case, read)]
    return tuple(said.get(name) for name in ("equal", "deviation", "deviation_ms", "machines"))


@pytest.mark.parametrize("values, expected", [((100.0, 100.0, 100.0), ("yes", "+0.0", "+0.00", "3")),
                                              ((101.0, 102.0, 103.0), ("yes", "+2.0", "+2.00", "3")),
                                              ((97.0, 98.0, 99.0), ("yes", "-2.0", "-2.00", "3"))], ids=["the-same", "a-little-over", "a-little-under"])
def test_equal_is_yes_from_the_first_look_when_the_whole_interval_is_under_the_rule(tmp_path, values, expected):
    assert _both_looks(tmp_path, [_beside_retail(value) for value in values]) == (0, 0)
    assert _equality(tmp_path) == expected


@pytest.mark.parametrize("values, expected", [((112.0, 112.0, 112.0), ("no", "+12.0", "+12.00", "3")),
                                              ((88.0, 88.0, 88.0), ("no", "-12.0", "-12.00", "3"))], ids=["over", "under"])
def test_equal_is_no_from_the_first_look_when_the_whole_interval_is_over_the_rule(tmp_path, values, expected):
    assert _both_looks(tmp_path, [_beside_retail(value) for value in values]) == (0, 0)          # no second look: it could not say yes
    assert _equality(tmp_path) == expected                                                       # and the round is not red for it


@pytest.mark.parametrize("values", [(102.0, 108.0, 114.0), (106.0, 112.0, 118.0)], ids=["its-mean-under-the-rule", "its-mean-over-it"])
@pytest.mark.parametrize("then, expected", [(101.0, "yes"), (118.0, "no")], ids=["the-second-look-finds-it-equal", "the-second-look-finds-it-apart"])
def test_an_interval_that_straddles_the_rule_takes_the_second_look_and_is_said_on_all_the_machines(tmp_path, capsys, values, then, expected):
    assert _both_looks(tmp_path, [_beside_retail(value) for value in values], second=_beside_retail(then)) == (10, 0)
    mean = (sum(values) + 10 * then) / 13 - 100
    assert _equality(tmp_path) == (expected, "%+.1f" % mean, "%+.2f" % mean, "13")
    assert "%s %s against retail: the first look cannot say whether it is equal, it takes the second" % (CASE, READ) in capsys.readouterr().out


def test_two_times_under_a_step_of_the_page_clock_are_equal_whatever_their_share(tmp_path):
    assert _both_looks(tmp_path, [_beside_retail(10.6, 10.0)] * 3) == (0, 0)                      # 6% and 0.6 ms
    assert _equality(tmp_path) == ("yes", "+6.0", "+0.60", "3")


@pytest.mark.parametrize("ours, theirs, said", [(0.53, 0.5, ("yes", "+6.0", "+0.03", "3")), (21.4, 20.0, ("no", "+7.0", "+1.40", "3"))], ids=["6-percent-and-30-us", "7-percent-and-1.4-ms"])
def test_a_piece_a_page_repeats_is_said_equal_by_the_1_ms_step_of_the_clock(tmp_path, ours, theirs, said):
    cfg = config({CASE: {"still_script": {"published": entry(1.0, 0.032, 0.09), "retail": entry(1.0, 0.034, 0.09)}}})
    assert _both_looks(tmp_path, [_beside_retail(ours, theirs, "still_script")] * 3, cfg=cfg) == (0, 0)  # inside the margin of 9%: no red either way
    assert _equality(tmp_path, read="still_script") == said


def test_a_count_that_is_0_on_both_is_equal(tmp_path):
    zero = {"kind": "ms", "share": 1, "fixed": 0, "noise": 0, "margin": 0, "estimated": 1, "verified": [2]}
    cfg = config({CASE: {"long_tasks": {"published": zero, "retail": zero}}})
    assert _both_looks(tmp_path, [_beside_retail(0.0, 0.0, "long_tasks")] * 3, cfg=cfg) == (0, 0)
    assert _equality(tmp_path, read="long_tasks") == ("yes", "+0.0", "+0.00", "3")


@pytest.mark.parametrize("case, against", [("linux/same-page", "bare"), ("windows/same-page", "retail")])
def test_from_engine_80_linux_is_said_equal_to_the_engine_alone_and_windows_to_retail(tmp_path, case, against):
    cfg = dict(BARE, cases={case: BARE["cases"][CASE]})
    arms = _three(100.0, bare=100.0 if against == "bare" else 120.0, retail=100.0 if against == "retail" else 120.0, published=100.0)
    # on windows the engine alone reads 20% over us: printed, and it takes no equal away from a reading that is the one of retail
    assert _both_looks(tmp_path, [arms] * 3, cfg=cfg, case=case, core=ENGINE_80) == (0, 0)
    assert _equality(tmp_path, case.split("/")[0], case)[:2] == ("yes", "+0.0")


def test_a_round_with_a_red_line_says_equal_of_nothing(tmp_path):
    _first_look(tmp_path, _beside_retail(100.0), cfg=ALIKE)
    next((tmp_path / "readings").glob("*-2.json")).unlink()
    assert _verdict_junit(tmp_path, ALIKE) == 1
    assert _said(tmp_path)["%s %s" % (CASE, READ)]["equal"] == "no"


def test_a_reading_whose_bench_is_broken_is_never_said_equal(tmp_path):
    for machine, value in enumerate((101.0, 104.0, 107.0), 1):
        write(tmp_path / "readings", CASE, "first", machine, _beside_retail(value), ALIKE["rounds"])
    assert look("first", tmp_path, ALIKE) == 0
    _second_look(tmp_path, _beside_retail(101.0), cfg=ALIKE, copy={READ: 130.0})
    assert _verdict_junit(tmp_path, ALIKE) == 1
    assert "the bench is broken" in _failures(tmp_path, "linux")["%s %s" % (CASE, READ)]
    assert _said(tmp_path)["%s %s" % (CASE, READ)]["equal"] == "no"


#: Two readings of one case, ``dom_content_loaded`` before ``load`` in the order the junit is built.
TWO_ALIKE = config({CASE: {READ: ALIKE["cases"][CASE][READ], "load": ALIKE["cases"][CASE][READ]}})


def _two_readings(read, load):
    """``_beside_retail`` for the two readings of TWO_ALIKE, ours being ``read`` and ``load``."""
    return {name: {READ: values[READ], "load": other[name]["load"]} for other in [_beside_retail(load, reading="load")] for name, values in _beside_retail(read).items()}


@pytest.mark.parametrize("sick, healthy", [(READ, "load"), ("load", READ)], ids=["sick_first", "sick_last"])
def test_a_broken_bench_says_no_equality_for_its_reading_and_for_no_other(tmp_path, sick, healthy):
    for machine, value in enumerate((101.0, 104.0, 107.0), 1):
        write(tmp_path / "readings", CASE, "first", machine, _two_readings(value, value), TWO_ALIKE["rounds"])
    _second_look(tmp_path, _two_readings(101.0, 101.0), cfg=TWO_ALIKE, copy={sick: 130.0, healthy: 101.0})
    assert _verdict_junit(tmp_path, TWO_ALIKE) == 1
    said, failures = _said(tmp_path), _failures(tmp_path, "linux")
    assert "the bench is broken" in failures["%s %s" % (CASE, sick)]
    assert failures["%s %s" % (CASE, healthy)] is None
    assert said["%s %s" % (CASE, sick)]["equal"] == "no"
    assert said["%s %s" % (CASE, healthy)]["equal"] == "yes"


@pytest.mark.parametrize("sick, healthy", [(READ, "load"), ("load", READ)], ids=["sick_first", "sick_last"])
def test_a_missing_value_says_no_equality_for_its_reading_and_for_no_other(tmp_path, sick, healthy):
    for machine in (1, 2, 3):
        arms = _two_readings(101.0, 101.0)
        if machine == 2:
            del arms["published"][sick]          # equality is read beside retail, which is all there
        write(tmp_path / "readings", CASE, "first", machine, arms, TWO_ALIKE["rounds"])
    assert _verdict_junit(tmp_path, TWO_ALIKE) == 1
    said, failures = _said(tmp_path), _failures(tmp_path, "linux")
    assert failures["%s %s" % (CASE, sick)] is not None
    assert failures["%s %s" % (CASE, healthy)] is None
    assert said["%s %s" % (CASE, sick)]["equal"] == "no"
    assert said["%s %s" % (CASE, healthy)]["equal"] == "yes"


def test_a_testcase_that_fails_is_never_said_equal(tmp_path):
    arms = dict(_beside_retail(103.0), published={READ: 90.0})          # 3% from retail, 14% from the published package
    for machine in (1, 2, 3):
        write(tmp_path / "readings", CASE, "first", machine, arms, ALIKE["rounds"])
    _second_look(tmp_path, arms, cfg=ALIKE)
    assert _verdict_junit(tmp_path, ALIKE) == 1
    assert "red against published" in _failures(tmp_path, "linux")["%s %s" % (CASE, READ)]
    assert _said(tmp_path)["%s %s" % (CASE, READ)]["equal"] == "no"


def test_a_second_look_asked_for_equality_alone_that_does_not_come_is_red(tmp_path, capsys):
    for machine, value in enumerate((101.0, 104.0, 107.0), 1):
        write(tmp_path / "readings", CASE, "first", machine, _beside_retail(value), ALIKE["rounds"])
    assert _verdict_junit(tmp_path, ALIKE) == 1
    assert "measure not finished" in capsys.readouterr().out
    assert _said(tmp_path)["%s %s" % (CASE, READ)]["equal"] == "no"


def test_a_reading_that_gives_no_verdict_yet_says_nothing_of_equality(tmp_path):
    for machine in range(1, 4):
        write(tmp_path / "readings", CASE, "first", machine, _two(33.0), LATER["rounds"], core=ENGINE_79)
    assert _verdict_junit(tmp_path, LATER) == 0
    said = _said(tmp_path)
    assert said["%s %s" % (CASE, READ)]["equal"] == "yes"
    assert not {"equal", "deviation", "deviation_ms", "machines"} & set(said["%s load" % CASE])
