"""The judge and the runner of the upstream suite (official_suite/): what is red, what is green, and what the downloaded tests are given."""
import json
import os
import subprocess
import sys
import tarfile
import types
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "official_suite"))
import judge  # noqa: E402
import ours as ours_side  # noqa: E402
import plugin_log  # noqa: E402
import remote_server  # noqa: E402
import run  # noqa: E402

pytestmark = pytest.mark.unit

GROUPS = {"F178a": {"open": "no", "message": "-"}, "F178-3x": {"open": "no", "message": "Clock"}, "F178z": {"open": "yes", "message": "-"}}
STOCK = {("linux", "m::a"): "passed", ("linux", "m::b"): "passed"}


def ours(a=("passed", ""), b=("passed", "")):
    return {("ours", "linux"): {"m::a": a, "m::b": b}}


def reds(differences, results, stock=STOCK, **flags):
    return judge.judge(stock, differences, flags.pop("groups", GROUPS), results, [], **flags)


def test_same_as_stock_is_green():
    assert reds({}, ours()) == []


def test_a_difference_is_red_unless_it_is_listed():
    failed = ours(b=("failed", "boom"))
    assert len(reds({}, failed)) == 1
    assert reds({("linux", "m::b"): "F178a"}, failed) == []


def test_a_listed_test_that_passes_is_red():
    assert "remove its line" in reds({("linux", "m::b"): "F178a"}, ours())[0]


def test_a_refused_feature_has_to_be_named():
    listed = {("linux", "m::b"): "F178-3x"}
    assert reds(listed, ours(b=("failed", "Clock is not served"))) == []
    assert "does not name" in reds(listed, ours(b=("failed", "assert 1 == 2")))[0]


@pytest.mark.parametrize("call", ["Error: load not reached in 45s", "TimeoutError: Page.goto: Timeout 30000ms exceeded."])
def test_the_teardown_names_a_refusal_when_the_call_only_timed_out(call):
    listed = {("linux", "m::b"): "F178-3x"}
    assert reds(listed, ours(b=("failed", f"{call} | teardown: Error: Clock is not served"))) == []


def test_the_teardown_does_not_name_a_refusal_when_the_call_failed_for_another_reason():
    listed = {("linux", "m::b"): "F178-3x"}
    said = reds(listed, ours(b=("failed", "assert 1 == 2 | teardown: Error: Clock is not served after Timeout 5ms exceeded")))
    assert len(said) == 1 and "does not name" in said[0], said


def test_a_race_is_not_named_by_its_teardown():
    groups = {"F215": {"class": "race", "open": "yes", "message": "theFrameName"}}
    listed = {("linux", "m::b"): "F215"}
    message = "TimeoutError: Timeout 30000ms exceeded. | teardown: AssertionError: assert '' == 'theFrameName'"
    said = judge.judge(STOCK, listed, groups, ours(b=("failed", message)), [])
    assert len(said) == 1 and "does not name" in said[0], said


def test_a_listed_race_may_end_either_way_and_only_with_its_own_message():
    groups = {"F215": {"class": "race", "open": "yes", "message": "theFrameName"}}
    listed = {("linux", "m::b"): "F215"}
    assert judge.judge(STOCK, listed, groups, ours(), []) == []
    assert judge.judge(STOCK, listed, groups, ours(b=("failed", "'' == 'theFrameName'")), []) == []
    assert "does not name" in judge.judge(STOCK, listed, groups, ours(b=("failed", "Timeout")), [])[0]
    assert "still open" in judge.judge(STOCK, listed, groups, ours(), [], release=True)[0]
    unnamed = {"F215": {"class": "race", "open": "yes", "message": "-"}}
    assert "names no message" in judge.judge(STOCK, listed, unnamed, ours(), [])[0]


def race(**over):
    return {"class": "race", "open": "yes", "message": "theFrameName", "source": "file.cpp:1", "fixed_by": "firefox-78", **over}


def fixed_later(group, engine, results=None, release=True):
    return judge.judge(STOCK, {("linux", "m::b"): "F215"}, {"F215": group}, results or ours(), [], release=release, engine=engine)


def test_a_release_carries_a_race_that_a_newer_engine_fixes():
    assert fixed_later(race(), 77) == []
    assert fixed_later(race(), 77, ours(b=("failed", "'' == 'theFrameName'"))) == []
    assert "still open" in fixed_later(race(fixed_by=""), 77)[0]


@pytest.mark.parametrize("group,engine", [(race(), 78), (race(), 79), (race(fixed_by="firefox-77"), 77)])
def test_a_race_line_on_the_engine_that_fixes_it_is_red_in_every_round(group, engine):
    for release in (False, True):
        got = fixed_later(group, engine, release=release)
        assert len(got) == 1 and "remove its line" in got[0]


@pytest.mark.parametrize("group", [race(**{"class": "3"}), race(message="-"), race(source=""), race(fixed_by="engine 78")])
def test_fixed_by_is_taken_only_from_a_race_with_message_and_source(group):
    got = fixed_later(group, 77)
    assert any("fixed_by names the engine" in r for r in got) and any("still open" in r for r in got)


def test_a_gap_only_the_engine_closes_is_carried_until_that_engine_and_is_not_a_race():
    gap = race(**{"class": "engine"})
    failed = ours(b=("failed", "'' == 'theFrameName'"))
    assert fixed_later(gap, 77, failed) == []
    assert "remove its line" in fixed_later(gap, 78, failed)[0]
    assert "as stock: remove its line" in fixed_later(gap, 77)[0]


def test_a_gap_of_the_engine_is_not_named_by_its_teardown():
    gap = race(**{"class": "engine"})
    message = "Timeout 30000ms exceeded." + judge.TEARDOWN + "theFrameName"
    assert not judge.named(gap, message)
    assert judge.named(dict(gap, **{"class": "3"}), message)


@pytest.mark.parametrize("group", ["F178za", "F178zb"])
def test_the_gap_of_the_saved_local_storage_accepts_only_its_own_message(group):
    groups = {row["group"]: row for row in judge.table((judge.HERE / "groups.tsv").read_text(encoding="utf-8"))}
    listed = {("linux", "m::b"): group}
    real = MESSAGES_OF_THE_PROVEN_RACES[group]
    assert judge.judge(STOCK, listed, groups, ours(b=("failed", real)), [], engine=77) == []
    for other in ("assert 1 == 2 + where 1 = len([{}])", real + " and another thing"):
        assert "does not name" in judge.judge(STOCK, listed, groups, ours(b=("failed", other)), [], engine=77)[0]


@pytest.mark.parametrize("pointer,engine", [(None, 77), ("firefox-78-candidate", 78), ("firefox-76-candidate", 77)])
def test_the_engine_of_a_round_is_the_package_or_its_newer_candidate(tmp_path, monkeypatch, pointer, engine):
    (tmp_path / "pyproject.toml").write_text('version = "77.65.2"\n', encoding="utf-8")
    if pointer:
        (tmp_path / "ci").mkdir()
        (tmp_path / "ci" / "engine-candidate.json").write_text('{"seal_tag": "%s"}' % pointer, encoding="utf-8")
    monkeypatch.setattr(judge, "ROOT", tmp_path)
    assert judge.engine_in_use() == engine


def test_the_race_of_the_frame_name_accepts_only_the_empty_name():
    groups = {row["group"]: row for row in judge.table((judge.HERE / "groups.tsv").read_text(encoding="utf-8"))}
    listed = {("linux", "m::b"): "F215"}
    assert judge.judge(STOCK, listed, groups, ours(b=("failed", "AssertionError: assert '' == 'theFrameName'")), []) == []
    swapped = ours(b=("failed", "AssertionError: assert 'theFrameName' == 'theFrameId'"))
    assert "does not name" in judge.judge(STOCK, listed, groups, swapped, [])[0]


def test_a_test_that_did_not_run_and_an_unknown_one_are_red():
    results = {("ours", "linux"): {"m::a": ("passed", ""), "m::c": ("passed", "")}}
    assert [r.split(": ")[1] for r in reds({}, results)] == ["did not run on the wrapper", "ran and is not in stock.tsv"]


def test_an_open_group_is_red_only_in_a_release():
    listed = {("linux", "m::b"): "F178z"}
    failed = ours(b=("failed", "x"))
    assert reds(listed, failed) == []
    assert "still open" in reds(listed, failed, release=True)[0]


def test_fresh_stock_has_to_be_stock_tsv():
    results = ours()
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("failed", "")}
    results[("ours", "linux")]["m::b"] = ("failed", "boom")
    assert any("stock.tsv says passed, stock gave failed" in r for r in reds({}, results, fresh_stock=True))


@pytest.mark.parametrize("stock_end", ["failed", "error"])
def test_stock_alone_failing_is_said_and_is_not_red(stock_end):
    results = ours()
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": (stock_end, "")}
    notes = []
    assert reds({}, results, fresh_stock=True, notes=notes) == []
    assert len(notes) == 1 and "m::b" in notes[0]


@pytest.mark.parametrize("our_end", ["failed", "error"])
@pytest.mark.parametrize("stock_end", ["failed", "error"])
def test_stock_failing_a_listed_failure_of_ours_is_said_and_is_not_red(stock_end, our_end):
    listed = {("linux", "m::b"): "F178z"}
    results = ours(b=(our_end, "x"))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": (stock_end, "")}
    notes = []
    assert reds(listed, results, fresh_stock=True, notes=notes) == []
    assert len(notes) == 1 and "m::b" in notes[0]
    results[("ours", "linux")]["m::b"] = ("skipped", "")
    assert any(f"stock.tsv says passed, stock gave {stock_end}" in r for r in reds(listed, results, fresh_stock=True))


def test_an_error_of_ours_that_is_not_listed_stays_red_when_stock_ends_in_error():
    results = ours(b=("error", "x"))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("error", "")}
    said = reds({}, results, fresh_stock=True)
    assert len(said) == 2 and any("stock.tsv says passed, stock gave error" in r for r in said), said


def test_a_listed_error_of_ours_still_has_to_name_the_refused_feature_when_stock_ends_in_error():
    results = ours(b=("error", "assert 1 == 2"))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("error", "")}
    said = reds({("linux", "m::b"): "F178-3x"}, results, fresh_stock=True)
    assert len(said) == 1 and "does not name" in said[0], said


@pytest.mark.parametrize("stock_end", ["skipped", "missing"])
def test_a_test_that_stock_skipped_or_did_not_run_stays_red(stock_end):
    results = ours()
    results[("stock", "linux")] = {"m::a": ("passed", "")}
    if stock_end != "missing":
        results[("stock", "linux")]["m::b"] = (stock_end, "")
    said = reds({}, results, fresh_stock=True)
    assert said == [f"linux m::b: stock.tsv says passed, stock gave {stock_end}"], said


def test_a_listed_failure_that_stock_is_recorded_to_share_stays_red_when_stock_passes():
    recorded = {("linux", "m::a"): "passed", ("linux", "m::b"): "failed"}
    results = ours(b=("passed", ""))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("passed", "")}
    assert any("stock.tsv says failed, stock gave passed" in r for r in reds({("linux", "m::b"): "F178z"}, results, stock=recorded, fresh_stock=True))


@pytest.mark.parametrize("system", ["linux", "windows"])
def test_a_stock_side_that_fails_more_tests_than_ever_seen_is_red(system):
    most = judge.MOST_STOCK_ALONE_FAILED[system]
    stock = {(system, f"m::{n}"): "passed" for n in range(most + 1)}
    mine = {f"m::{n}": ("passed", "") for n in range(most + 1)}

    def run_with(failed):
        fresh = {f"m::{n}": ("failed" if n < failed else "passed", "") for n in range(most + 1)}
        return reds({}, {("ours", system): mine, ("stock", system): fresh}, stock=stock, fresh_stock=True)

    assert run_with(most) == []
    said = run_with(most + 1)
    assert len(said) == 1 and f"stock failed this time {most + 1} tests" in said[0]


def test_the_most_tests_stock_may_fail_alone_only_goes_down():
    assert sorted(judge.MOST_STOCK_ALONE_FAILED) == sorted(judge.SYSTEMS)
    assert all(judge.MOST_STOCK_ALONE_FAILED[system] <= 1 for system in judge.SYSTEMS)


def errors(*ranges):
    return [f"error{n}" for r in ranges for n in r]


def test_page_errors_missing_only_the_last_ones_count_as_passed_on_both_sides():
    name = judge.LATE_ERRORS_TESTS[0]
    message = plugin_log.late_errors(errors(range(78, 278)))
    results = {(side, "linux"): {name: ("failed", message)} for side in ("ours", "stock")}
    notes = []
    judge.settle(results, notes)
    assert [results[(side, "linux")][name] for side in ("ours", "stock")] == [("passed", "")] * 2
    assert len(notes) == 2


def test_any_other_list_of_page_errors_is_not_said_to_be_late():
    assert plugin_log.late_errors(errors(range(0, 250), range(251, 280))) is None  # a hole past what a cut message shows
    assert plugin_log.late_errors(errors(range(101, 301))) is None  # the last one is there
    assert plugin_log.late_errors(errors(range(177, 100, -1))) is None
    assert plugin_log.late_errors(errors(range(150, 249))) is None  # fewer than the test asks
    assert plugin_log.late_errors(errors(range(0, 200)) + ["boom"]) is None
    assert plugin_log.late_errors([]) is None


def test_any_other_ending_of_the_page_errors_test_stays_as_it_is():
    late = plugin_log.late_errors(errors(range(78, 278)))
    others = [
        (judge.LATE_ERRORS_TESTS[1], "AssertionError: should be at least 100 errors assert 0 >= 100 + where 0 = len([])"),
        (judge.LATE_ERRORS_TESTS[1], "AssertionError: should return last errors assert ['error177', 'error178'..."),
        ("m::b", late),
    ]
    for test, message in others:
        results = {("ours", "linux"): {test: ("failed", message)}}
        judge.settle(results, [])
        assert results[("ours", "linux")][test] == ("failed", message)


def test_the_plugin_reads_the_whole_list_of_the_failed_test(tmp_path):
    (tmp_path / "test_errors.py").write_text(
        "def test_page_errors_should_work():\n"
        "    messages = [f'error{i}' for i in range(0, 278)]\n"
        "    assert messages[-100:] == [f'error{i}' for i in range(201, 301)], 'should return last errors'\n", encoding="utf-8")
    log = tmp_path / "log.jsonl"
    env = dict(os.environ, OFFICIAL_LOG=str(log), PYTHONPATH=str(judge.HERE))
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "plugin_log", "-p", "no:cacheprovider", "test_errors.py"],
                   cwd=tmp_path, env=env, capture_output=True)
    assert "late page errors: error0 to error277 of 301" in log.read_text(encoding="utf-8")


def test_a_teardown_error_does_not_hide_why_the_test_failed(tmp_path):
    (tmp_path / "test_launch.py").write_text(
        "import pytest\n"
        "@pytest.fixture\n"
        "def closes():\n"
        "    yield\n"
        "    raise AssertionError('teardown')\n"
        "def test_launch(closes):\n"
        "    raise ValueError('refused by name')\n", encoding="utf-8")
    log = tmp_path / "log.jsonl"
    env = dict(os.environ, OFFICIAL_LOG=str(log), PYTHONPATH=str(judge.HERE))
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "plugin_log", "-p", "no:cacheprovider", "test_launch.py"],
                   cwd=tmp_path, env=env, capture_output=True)
    end = [line for line in map(json.loads, log.read_text(encoding="utf-8").splitlines()) if "end" in line]
    assert [(line["outcome"], line["message"]) for line in end] == [("failed", "ValueError: refused by name | teardown: AssertionError: teardown")]


def test_the_lists_only_shorten():
    listed = {("linux", "m::a"): "F178a"}
    old = {"F178a": {"open": "yes", "class": "1", "message": "-", "source": "server.py"}}
    assert judge.shortened(STOCK, STOCK, listed, {}, old, old) == []
    assert len(judge.shortened(STOCK, {}, {}, listed, old, old)) == 3


NEW = {"open": "no", "class": "3", "message": r"assert 102 == 100", "source": "retail: Study notes/wheel.md, 102 px a notch"}


def added(group, name="F236"):
    return judge.shortened(STOCK, STOCK, {}, {("linux", "m::a"): name}, {"F178a": {}}, {"F178a": {}, name: group} if group else {})


def test_a_new_line_of_a_decided_difference_comes_with_its_new_group():
    assert added(NEW) == []


@pytest.mark.parametrize("group,name,why", [
    (NEW, "F178a", "is not new"),
    (None, "F236", "is not in groups.tsv"),
    (dict(NEW, open="yes"), "F236", "is not closed"),
    (dict(NEW, message="-"), "F236", "names no message"),
    (dict(NEW, source="server.py op_wheel"), "F236", "does not say what retail does"),
    (dict(NEW, source="retail: Study notes/wheel.md"), "F236", "does not say what retail does"),
])
def test_any_other_new_line_is_red(group, name, why):
    got = added(group, name)
    assert len(got) == 1 and why in got[0]


PROVEN = {"open": "yes", "class": "race", "message": r"the page did not handle event \d+", "fixed_by": "firefox-78",
          "source": "proof: owner/repo/actions/runs/51, dom/events/EventStateManager.cpp:12"}


def raced(group, tests=("m::a",), engine=77):
    new = {("linux", test): "F236" for test in tests}
    return judge.shortened(STOCK, STOCK, {}, new, {"F178a": {}}, {"F178a": {}, "F236": group}, engine=engine)


def test_a_new_line_of_a_proven_race_comes_with_its_new_group():
    assert raced(PROVEN) == []
    listed = {("linux", "m::a"): "F236"}
    for message in ("the page did not handle event 7", "the page did not handle event 7 and another thing"):
        got = reds(listed, ours(a=("failed", message)), groups={"F236": PROVEN}, engine=77)
        assert any("does not name" in r for r in got) is message.endswith("thing")


@pytest.mark.parametrize("group,tests,engine,why", [
    (dict(PROVEN, fixed_by=""), ("m::a",), 77, "no engine newer"),
    (PROVEN, ("m::a",), 78, "no engine newer"),
    (dict(PROVEN, message="-"), ("m::a",), 77, "names no message"),
    (dict(PROVEN, source=""), ("m::a",), 77, "no engine newer"),
    (dict(PROVEN, source="dom/events/EventStateManager.cpp:12"), ("m::a",), 77, "proof of the cause"),
    (dict(PROVEN, source="proof: owner/repo/actions/runs/51, the mouse capture"), ("m::a",), 77, "proof of the cause"),
    (PROVEN, ("m::a", "m::b"), 77, "one group for one test"),
    (dict(PROVEN, **{"class": "3"}), ("m::a",), 77, "is not closed"),
    (dict(PROVEN, **{"class": "3", "open": "no"}), ("m::a",), 77, "does not say what retail does"),
])
def test_any_other_new_line_of_a_race_is_red(group, tests, engine, why):
    got = raced(group, tests, engine)
    assert got and all(why in r for r in got)


def test_the_race_of_the_press_sent_to_another_window_accepts_only_its_own_message():
    groups = {row["group"]: row for row in judge.table((judge.HERE / "groups.tsv").read_text(encoding="utf-8"))}
    listed = {("linux", "m::b"): "F280"}
    real = ("invisible_playwright._pw._impl._errors.Error: Mouse.click: Page.dispatchMouseEvent: "
            "the page did not handle mouse event 3 within 5 s")
    assert judge.judge(STOCK, listed, groups, ours(b=("failed", real)), [], engine=77) == []
    for other in (real.replace("Mouse.click", "Mouse.move"), real + " and another thing", "AssertionError: assert 0 == 1"):
        assert "does not name" in judge.judge(STOCK, listed, groups, ours(b=("failed", other)), [], engine=77)[0]


def test_a_new_line_of_a_race_whose_message_takes_anything_is_red():
    listed = {("linux", "m::a"): "F236"}
    got = judge.judge(STOCK, listed, {"F236": dict(PROVEN, message=".*")}, ours(), [], engine=77)
    assert any("accepts any failure" in r for r in got)


@pytest.mark.parametrize("source, red", [(PROVEN["source"], False), ("juggler/content/PageAgent.js:116", True)])
def test_a_line_of_the_base_that_moves_to_a_race_needs_the_proof_of_a_new_one(source, red):
    before = {("linux", "m::a"): "F178a"}
    after = {("linux", "m::a"): "F236"}
    got = judge.shortened(STOCK, STOCK, before, after, {"F178a": {}}, {"F178a": {}, "F236": dict(PROVEN, source=source)}, engine=77)
    assert [r for r in got if "moved to a race" in r] == got
    assert bool(got) == red


ENGINE_GAP = dict(PROVEN, **{"class": "engine"})


@pytest.mark.parametrize("state", ["yes", "no"])
def test_a_new_line_of_a_proven_gap_of_the_engine_comes_with_its_new_group(state):
    assert raced(dict(ENGINE_GAP, open=state)) == []


def test_a_new_line_of_a_gap_of_the_engine_without_its_proof_is_red():
    got = raced(dict(ENGINE_GAP, open="no", source="juggler/content/PageAgent.js:116"))
    assert len(got) == 1 and "proof of the cause" in got[0]


def test_a_line_of_the_base_that_moves_to_a_gap_of_the_engine_needs_the_proof_of_a_new_one():
    before = {("linux", "m::a"): "F178a"}
    after = {("linux", "m::a"): "F236"}
    bad = dict(ENGINE_GAP, source="juggler/content/PageAgent.js:116")
    got = judge.shortened(STOCK, STOCK, before, after, {"F178a": {}}, {"F178a": {}, "F236": bad}, engine=77)
    assert len(got) == 1 and "moved to an engine gap" in got[0]


@pytest.mark.parametrize("was, red", [("3", True), ("engine", False)])
def test_a_group_of_the_base_that_becomes_a_gap_of_the_engine_is_judged_again(was, red):
    listed = {("linux", "m::a"): "F236"}
    before = {"F236": dict(ENGINE_GAP, **{"class": was})}
    got = judge.shortened(STOCK, STOCK, listed, listed, before, {"F236": ENGINE_GAP}, engine=77)
    assert bool(got) == red


def test_a_new_line_of_a_race_in_a_group_of_the_base_is_red():
    got = judge.shortened(STOCK, STOCK, {}, {("linux", "m::a"): "F236"}, {"F236": PROVEN}, {"F236": PROVEN}, engine=77)
    assert len(got) == 1 and "is not new" in got[0]


def test_a_new_line_is_red_when_the_test_fails_with_another_message():
    listed = {("linux", "m::a"): "F236"}
    assert not any("m::a" in r for r in reds(listed, ours(a=("failed", "assert 102 == 100")), groups={"F236": NEW}))
    for message in ("assert 0 == 100", "assert 102 == 100 and then another thing"):
        assert any("does not name" in r for r in reds(listed, ours(a=("failed", message)), groups={"F236": NEW}))


@pytest.mark.parametrize(
    "message, refused",
    [
        (".*", True),
        (".+", True),
        (".", True),
        ("", True),
        ("(?s).*|theFrameName", True),
        ("-", False),
        ("assert 0 == 1|^AssertionError$", False),
        ("theFrameName", False),
    ],
)
def test_a_message_that_takes_two_unrelated_failures_is_refused(message, refused):
    groups = {"F300": {"class": "", "open": "no", "message": message, "source": ""}}
    assert any("accepts any failure" in r for r in judge.judge(STOCK, {}, groups, ours(), [])) is refused


# The whole message the suite wrote for each proven race, copied from a run: `named` reads such a group with a full match, so a part is not enough.
MESSAGES_OF_THE_PROVEN_RACES = {
    "F229b": "assert [True] == [] Left contains one more item: True Full diff: - [] + [ + True, + ]",
    "F280": ("invisible_playwright._pw._impl._errors.Error: Mouse.click: Page.dispatchMouseEvent: "
             "the page did not handle mouse event 3 within 5 s"),
    "F229c": "assert None",
    "F229d": "AssertionError",
    "F178za": "assert 0 == 2 + where 0 = len([])",
    "F178zb": "assert []",
}


def test_the_lists_of_this_tree_hold_together():
    stock = judge.read_stock((judge.HERE / "stock.tsv").read_text(encoding="utf-8"))
    differences = judge.read_differences((judge.HERE / "differences.tsv").read_text(encoding="utf-8"))
    groups = {row["group"]: row for row in judge.table((judge.HERE / "groups.tsv").read_text(encoding="utf-8"))}
    assert len(stock) > 4000 and differences
    assert not set(differences) - set(stock)
    assert set(differences.values()) <= set(groups)
    assert all(row["open"] in ("yes", "no") and row["source"] and row["reason"] for row in groups.values())
    proven = {name for name, group in groups.items() if judge.RACE_PROOF.match(group["source"])}
    assert proven == set(MESSAGES_OF_THE_PROVEN_RACES)
    assert [name for name in sorted(proven) if not judge.named(groups[name], MESSAGES_OF_THE_PROVEN_RACES[name])] == []


def test_every_file_is_in_one_part():
    names = [f"tests/sync/test_{i}.py" for i in range(30)]
    parts = run.split(names, 4, dict({n: 1 for n in names}, **{names[0]: 500}))
    assert sorted(n for part in parts for n in part) == sorted(names)
    assert parts[0] == [names[0]]


def test_the_name_is_that_of_junit():
    assert run.test_name("tests/async/test_a.py::TestX::test_b[firefox]") == "tests.async.test_a.TestX::test_b[firefox]"


def test_a_killed_process_loses_no_test(tmp_path):
    # A stand-in for pytest: it starts the tests it was not told to skip, and dies in the second.
    fake = tmp_path / "fake.py"
    fake.write_text(
        "import json, os\n"
        "skip = os.environ['OFFICIAL_SKIP']\n"
        "done = json.load(open(skip)) if os.path.exists(skip) else []\n"
        "log = open(os.environ['OFFICIAL_LOG'], 'a')\n"
        "for n in ['t.py::a', 't.py::b', 't.py::c']:\n"
        "    if n in done: continue\n"
        "    log.write(json.dumps({'start': n}) + '\\n'); log.flush()\n"
        "    if n == 't.py::b': os._exit(1)\n"
        "    log.write(json.dumps({'end': n, 'outcome': 'passed', 'message': ''}) + '\\n'); log.flush()\n"
        "log.write(json.dumps({'done': True}) + '\\n')\n")
    results, why = run.run_file("t.py", [sys.executable, str(fake)], tmp_path, {**os.environ}, tmp_path)
    assert why is None
    assert {name: value[0] for name, value in results.items()} == {"t::a": "passed", "t::b": "failed", "t::c": "passed"}


def test_the_downloaded_tests_get_no_token_of_the_job():
    assert run.without_tokens({"GITHUB_TOKEN": "a", "GH_TOKEN": "b", "Github_Token": "c", "PATH": "p"}) == {"PATH": "p"}

# Every launch of the `ours` side starts the engine the job names: a round of the candidate of a new engine has a local seal with
# no published assets, so a launch that does not pass the binary cannot start at all.
@pytest.mark.parametrize("named", ["/engine/firefox", None])
@pytest.mark.parametrize("launch", ["session", "server"])
def test_a_launch_of_the_suite_starts_the_engine_the_job_names(monkeypatch, tmp_path, launch, named):
    given = []

    def launched(*args, **options):
        given.append(options)
        return types.SimpleNamespace(ws_endpoint="ws://127.0.0.1:1/x")

    fake = types.ModuleType("invisible_playwright")
    fake.InvisiblePlaywright = fake.launch_server = launched
    monkeypatch.setitem(sys.modules, "invisible_playwright", fake)
    if named:
        monkeypatch.setenv("INVPW_BINARY_PATH", named)
    else:
        monkeypatch.delenv("INVPW_BINARY_PATH", raising=False)
    if launch == "session":
        ours_side._session(True, None, None)
    else:
        monkeypatch.setattr(ours_side, "install", lambda: None)
        monkeypatch.setattr(remote_server.threading, "Event", lambda: types.SimpleNamespace(wait=lambda: None))
        options = tmp_path / "options.json"
        options.write_text(json.dumps({}), encoding="utf-8")
        remote_server.main(str(options))
    assert given[0].get("binary_path") == named


def _browser(folder, build="20990101000000"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "application.ini").write_text(f"[App]\nName=Firefox\nBuildID={build}\n", encoding="utf-8", newline="\n")
    return folder / "firefox"


def _archives(tmp_path):
    ini = _browser(tmp_path / "candidate").parent / "application.ini"
    linux, windows = tmp_path / "firefox-linux.tar.gz", tmp_path / "firefox-win.zip"
    with tarfile.open(linux, "w:gz") as packed:
        packed.add(ini, "application.ini")
    with zipfile.ZipFile(windows, "w") as packed:
        packed.write(ini, "application.ini")
    return {"linux": linux, "windows": windows}


def test_a_launch_of_the_ours_side_is_recorded_with_the_identity_of_its_browser(tmp_path, monkeypatch):
    import engine_proof  # in the body: a code before the engine proof has to fail a test, not the collection

    from invisible_playwright._juggler import remote

    exe = _browser(tmp_path / "ff")
    log = tmp_path / "out" / "engine.jsonl"
    monkeypatch.setenv(engine_proof.LOG, str(log))
    monkeypatch.setattr(ours_side, "_session", lambda *a: None)
    monkeypatch.setattr(remote, "_launch_params", lambda *a, **k: {
        "executablePath": str(exe), "headless": True, "firefoxUserPrefs": {}, "args": [], "env": []})
    ours_side._compose({})
    (line,) = log.read_text(encoding="utf-8").splitlines()
    assert json.loads(line) == {"executable": str(exe), **engine_proof.identity(exe)}
    assert engine_proof.identity(exe)["buildid"] == "20990101000000"


def test_every_ours_part_has_to_prove_it_ran_the_candidate(tmp_path, monkeypatch):
    import engine_proof  # in the body: a code before the engine proof has to fail a test, not the collection

    archives = _archives(tmp_path)
    reports = tmp_path / "reports"
    good = _browser(tmp_path / "good")
    for system in archives:
        for part in range(2):
            monkeypatch.setenv(engine_proof.LOG, str(reports / f"r-ours-{system}-{part}" / engine_proof.FILE))
            engine_proof.record(good)
    assert engine_proof.check(reports, archives, 2) == []
    assert [r.split(":")[0] for r in engine_proof.check(reports, archives, 3)] == ["r-ours-linux-2", "r-ours-windows-2"]
    monkeypatch.setenv(engine_proof.LOG, str(reports / "r-ours-linux-1" / engine_proof.FILE))
    engine_proof.record(_browser(tmp_path / "other", build="20000101000000"))
    (red,) = engine_proof.check(reports, archives, 2)
    assert red.startswith("r-ours-linux-1: ran BuildID 20000101000000")


def test_a_push_of_a_release_line_is_compared_with_the_commit_it_had():
    """main has no lists of the suite until a release is merged, so a push of release/* compared with main checks nothing."""
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "official-suite.yml").read_text(encoding="utf-8")
    assert ("REF: ${{ inputs.wrapper_base || github.event.pull_request.base.sha || ((github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/heads/release/'))"
            " && github.event.before) || 'main' }}") in text


@pytest.mark.parametrize("flags, red", [(["--lists-required"], True), ([], False)], ids=["release line", "main"])
def test_a_base_without_the_lists_is_red_where_the_base_has_to_hold_them(tmp_path, monkeypatch, flags, red):
    monkeypatch.setattr(judge, "at", lambda base, path: None)
    monkeypatch.setattr(judge, "raises_the_version", lambda base: False)
    monkeypatch.setattr(judge, "read_reports", lambda root: ({}, []))
    judge.main(["judge", str(tmp_path), str(tmp_path), "--base", "abc", *flags])
    assert ("holds no official_suite lists" in (tmp_path / "red.txt").read_text(encoding="utf-8")) is red


def test_a_red_whose_message_holds_a_lone_surrogate_is_written_and_printed(tmp_path, monkeypatch, capsys):
    """A test of the suite fails with such a message; the verdict has to name its reds, not die on writing them."""
    monkeypatch.setattr(judge, "read_reports", lambda root: ({}, []))
    monkeypatch.setattr(judge, "judge", lambda *a: ["linux t::a: failed, stock passed, not listed: got '\uda7e'"])
    assert judge.main(["judge", str(tmp_path), str(tmp_path)]) == 1
    assert "got '\\uda7e'" in (tmp_path / "red.txt").read_text(encoding="utf-8")
    assert "got '\\uda7e'" in capsys.readouterr().out


def test_the_workflow_asks_for_the_lists_on_a_release_line_and_takes_the_parent_on_its_first_push():
    text = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "official-suite.yml").read_text(encoding="utf-8")
    assert 'case "${GITHUB_BASE_REF:-$GITHUB_REF_NAME}" in release/*) FLAGS+=(--lists-required) ;; esac' in text
    assert 'git fetch --quiet --depth=2 origin "$GITHUB_SHA"' in text and "REF=FETCH_HEAD^" in text
