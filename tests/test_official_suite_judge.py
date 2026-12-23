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
import engine_proof  # noqa: E402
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


def test_stock_alone_failing_is_said_and_is_not_red():
    results = ours()
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("failed", "")}
    notes = []
    assert reds({}, results, fresh_stock=True, notes=notes) == []
    assert len(notes) == 1 and "m::b" in notes[0]


def test_stock_failing_a_listed_failure_of_ours_is_said_and_is_not_red():
    listed = {("linux", "m::b"): "F178z"}
    results = ours(b=("failed", "x"))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("failed", "")}
    notes = []
    assert reds(listed, results, fresh_stock=True, notes=notes) == []
    assert len(notes) == 1 and "m::b" in notes[0]
    results[("ours", "linux")]["m::b"] = ("skipped", "")
    assert any("stock.tsv says passed, stock gave failed" in r for r in reds(listed, results, fresh_stock=True))


def test_a_listed_failure_that_stock_is_recorded_to_share_stays_red_when_stock_passes():
    recorded = {("linux", "m::a"): "passed", ("linux", "m::b"): "failed"}
    results = ours(b=("passed", ""))
    results[("stock", "linux")] = {"m::a": ("passed", ""), "m::b": ("passed", "")}
    assert any("stock.tsv says failed, stock gave passed" in r for r in reds({("linux", "m::b"): "F178z"}, results, stock=recorded, fresh_stock=True))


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
    (dict(NEW, **{"class": "race"}), "F236", "is not closed"),
    (dict(NEW, message="-"), "F236", "names no message"),
    (dict(NEW, source="server.py op_wheel"), "F236", "does not say what retail does"),
    (dict(NEW, source="retail: Study notes/wheel.md"), "F236", "does not say what retail does"),
])
def test_any_other_new_line_is_red(group, name, why):
    got = added(group, name)
    assert len(got) == 1 and why in got[0]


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


def test_the_lists_of_this_tree_hold_together():
    stock = judge.read_stock((judge.HERE / "stock.tsv").read_text(encoding="utf-8"))
    differences = judge.read_differences((judge.HERE / "differences.tsv").read_text(encoding="utf-8"))
    groups = {row["group"]: row for row in judge.table((judge.HERE / "groups.tsv").read_text(encoding="utf-8"))}
    assert len(stock) > 4000 and differences
    assert not set(differences) - set(stock)
    assert set(differences.values()) <= set(groups)
    assert all(row["open"] in ("yes", "no") and row["source"] and row["reason"] for row in groups.values())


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
