"""The page oracle (scripts/ci_ab_oracle.py) excuses a difference of value ONLY when it is a known Mozilla defect of the kind `reading` (ci/mozilla-defects.json, D45) AND the
browser log of the launch that read the value, on the side that read it, holds the log lines of the row consecutive on one thread.

D45: the audio/opus capability of Firefox 159 reads [false, false, false] instead of [true, true, true] on a launch where the Utility WMF decoder answered twice (run 49951965644,
the Windows A/A: seed 11 dpr 1.5, [true, true, true] against [false, false, false]). Before the oracle logged the engine, that A/A was red for it, and a threshold, a skip or a rerun
was not an answer. The judge is the matcher of the core's main (`match_reading`, `verdict_readings`): a copy of it lies beside the evidence (tests/data/known_mozilla_defects/,
sha256 in `sources.json`), named by MOZILLA_DEFECTS_CHECKER, and no test here uses the network.

The recorded case is tests/data/known_mozilla_defects/d45/: the difference of the real A/A (`diff-a-a.json`) and the real log lines of the launch (`ours-burst-8-race.txt`: the lines of
the browser's MOZ_LOG, with the timestamp the capture was made with; the oracle's log has none, so the test takes it off).

The same road is D82 on audio/flac, a row of its own, with the same severity (the value AND the two lines of that type). The recorded case of D82 is
tests/data/known_mozilla_defects/d82/: the difference of a real A/A (`diff-a-a.json`, job 160409278142 of run 51883094420: seed 70073 dpr 3.0, audio/flac) and the whole log of the launch
that read it, as the oracle saved it.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_ab_oracle as ab  # noqa: E402
import ci_crash_evidence as crash  # noqa: E402
import ci_host_gate as gate  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "data" / "known_mozilla_defects"
CASE = DATA / "d45"
LEAF = "surface.media.capabilities.audio.opus"
VISIT = (1.5, 11)
TAG = "firefox-74"
SIGNATURE = ["D/PlatformDecoderModule Sandbox Utility WMF decoder supports requested type audio/opus",
             "D/PlatformDecoderModule Sandbox Utility WMF decoder rejects requested type audio/opus"]
THREAD = "Child 76384: MediaPDecoder #3"
TRUE, FALSE = [True, True, True], [False, False, False]
BUG = "https://bugzilla.mozilla.org/show_bug.cgi?id=2108519"
FLAC_CASE = DATA / "d82"
FLAC_LOG = FLAC_CASE / "stderr-firefox-79-06-70073-3.0-visit.txt"
FLAC_LEAF, MP3_LEAF = "surface.media.capabilities.audio.flac", "surface.media.capabilities.audio.mp3"
FLAC_VISIT = (3.0, 70073)
FLAC_THREAD = "Child 7776: MediaPDecoder #1"


def load_copy(path: Path, tmp_path: Path, name: str):
    copy = tmp_path / name
    copy.write_bytes(path.read_bytes())
    spec = importlib.util.spec_from_file_location("ci_mozilla_defects_of_the_test", str(copy))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.path = copy
    return module


@pytest.fixture()
def matcher(tmp_path, monkeypatch):
    """The core's matcher that knows readings (d684f2de), named to the oracle the way a job names it."""
    module = load_copy(DATA / "ci_mozilla_defects.py.txt", tmp_path, "ci_mozilla_defects.py")
    monkeypatch.setenv(crash.MATCHER_ENV, str(module.path))
    return module


@pytest.fixture(autouse=True)
def small_floor(monkeypatch):
    """The visits here are one leaf: the floor of the host gate's reference does not apply to them."""
    monkeypatch.setattr(ab, "MIN_LEAVES", {1.0: 1, 1.25: 1, 1.5: 1})


def the_real_lines() -> list:
    """The lines of the evidence as the oracle's log holds them: the part of each line from `[<thread>]` on (no timestamp, as the flag is not set)."""
    found = []
    for line in (CASE / "ours-burst-8-race.txt").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\d+:\d{4}-\d\d-\d\d [\d:.]+ UTC - (\[.*)$", line)
        if match:
            found.append(match.group(1))
    return found


def log_of(lines) -> str:
    """The file the probe saves of a launch: its own `#` head, then what the browser wrote."""
    return "# launch 7: seed 11, dpr 1.5, launch visit\n# stdout and stderr of the browser, merged on one pipe by the core, as the core's reader got them\n" + "".join(x + "\n" for x in lines)


def the_signature_lines(thread: str = THREAD) -> list:
    return ["[%s]: %s" % (thread, line) for line in SIGNATURE]


def stage(tmp_path: Path, logs: dict, engine_tag: str = TAG) -> Path:
    """`<out>/crash` of a run: for each side's run (`<tag>` for A, `<tag>-again` for B) its `exits.json` and, for each launch of `logs[run]` = {(seed, dpr, launch): lines}, its log file
    (a `Path` for `lines` is a recorded log, copied byte for byte)."""
    crash_dir = tmp_path / "out" / "crash"
    for run_name, launches in logs.items():
        entries = []
        for number, ((seed, dpr, launch), lines) in enumerate(launches.items(), 1):
            entry = {"n": number, "label": {"seed": seed, "dpr": dpr, "launch": launch}, "pid": 100 + number, "returncode": 0}
            if lines is not None:
                name = "%02d-%s-%s-%s.txt" % (number, seed, dpr, launch)
                (crash_dir / run_name / "stderr").mkdir(parents=True, exist_ok=True)
                if isinstance(lines, Path):
                    (crash_dir / run_name / "stderr" / name).write_bytes(lines.read_bytes())
                else:
                    (crash_dir / run_name / "stderr" / name).write_text(log_of(lines), encoding="utf-8", newline="\n")
                entry["stderr"] = "%s/stderr/%s" % (run_name, name)
            entries.append(entry)
        (crash_dir / run_name).mkdir(parents=True, exist_ok=True)
        (crash_dir / run_name / "exits.json").write_text(json.dumps({"format": crash.FORMAT, "launches": entries}), encoding="utf-8")
    return crash_dir


def visits_of(read_a, read_b, leaf: str = LEAF, visit: tuple = VISIT) -> tuple:
    """The two sides' visit with one leaf (nested the way the page dumps it); the visit of the second launch (`relaunch.` leaves) has its own leaf too, as the floor wants."""
    def nest(value):
        node = value
        for part in reversed(leaf.split(".")):
            node = {part: node}
        if leaf.startswith(ab.RELAUNCH):
            node["pad"] = 1
        return node

    return {visit: nest(read_a)}, {visit: nest(read_b)}


def report_of(a, b, visit: tuple = VISIT) -> dict:
    return ab.compare_visits(a, b, [], {1.0: 1, 1.25: 1, 1.5: 1}, expected=(visit,))


def judged(tmp_path, read_a, read_b, logs, leaf: str = LEAF, binaries=None, visit: tuple = VISIT):
    """The report after the oracle's judgement of readings; the engine of each side is 159.0 unless `binaries` say another."""
    a, b = visits_of(read_a, read_b, leaf, visit)
    report = report_of(a, b, visit)
    assert report["verdict"] == "red" and len(report["differences"]) == 1
    crash_dir = stage(tmp_path, logs)
    ab.excuse_known_readings(report, a, b, crash_dir, (TAG, TAG + "-again"), binaries or (engines(tmp_path, name="a-engine"), engines(tmp_path, name="b-engine")))
    return report


def engines(tmp_path: Path, version: str = "159.0", name: str = "engine") -> str:
    folder = tmp_path / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "application.ini").write_text("[App]\nVersion=%s\n" % version, encoding="utf-8")
    return str(folder / "firefox")


def recorded_case() -> dict:
    return json.loads((CASE / "diff-a-a.json").read_text(encoding="utf-8"))["differences"][0]


# --- the evidence is what its sidecar says --------------------------------------------------------------------------------------------------------------------------------------

def test_the_recorded_case_and_the_old_copy_of_the_matcher_are_the_ones_their_sidecar_names():
    sources = json.loads((CASE / "sources.json").read_text(encoding="utf-8"))
    assert sorted(sources) == sorted(p.name for p in CASE.iterdir() if p.name != "sources.json")
    for name, entry in sources.items():
        assert hashlib.sha256((CASE / name).read_bytes()).hexdigest() == entry["sha256"], name
    old = (CASE / "ci_mozilla_defects_without_readings.py.txt").read_text(encoding="utf-8")
    assert "def verdict(" in old and "match_reading" not in old and "verdict_readings" not in old, "the matcher before the core learned readings"


def test_the_recorded_difference_is_the_one_of_the_a_a_and_its_log_holds_the_lines_of_the_row():
    difference = recorded_case()
    assert (difference["seed"], difference["dpr"], difference["leaf"], difference["a"], difference["b"]) == (11, 1.5, LEAF, TRUE, FALSE)
    lines = the_real_lines()
    assert [x for x in lines if x.startswith("[%s]: " % THREAD)][:2] == the_signature_lines()
    assert all("UTC" not in x and x.startswith("[") for x in lines)


# --- the judgement ---------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_the_recorded_difference_is_d45_and_the_a_a_is_green_when_the_log_of_the_side_that_read_false_holds_the_lines(tmp_path, matcher):
    difference = recorded_case()
    report = judged(tmp_path, difference["a"], difference["b"], {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    assert report["verdict"] == "green" and report["problems"] == [] and report["differences"] == []
    assert report["mozilla_defects"] == [{"id": "D45", "seed": 11, "dpr": 1.5, "leaf": LEAF, "side": "B", "launch": "visit", "read": FALSE, "other": TRUE}]
    assert report["mozilla_defect_lines"] == [
        "MOZILLA DEFECT D45 (%s) seed 11 dpr 1.5 leaf %s side B launch visit: [false, false, false] instead of [true, true, true]" % (BUG, LEAF),
        "COUNT D45: 1 case(s)"]
    assert "mozilla_defects_said" not in report or report["mozilla_defects_said"] == []


def test_the_same_difference_without_the_lines_is_red(tmp_path, matcher):
    only_the_reading = [x for x in the_real_lines() if x.startswith("[Child 76384: Main Thread]")]
    assert len(only_the_reading) == 1
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): only_the_reading}})
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []
    assert report["problems"] == ["seed 11 dpr 1.5 %s: [true, true, true] vs [false, false, false]" % LEAF]


def test_the_lines_in_the_log_of_the_side_that_read_true_do_not_excuse_the_side_that_read_false(tmp_path, matcher):
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): the_signature_lines()}, TAG + "-again": {(11, 1.5, "visit"): ["[Child 1: Main Thread]: D/MediaCapabilities x"]}})
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []


def test_the_side_that_reads_false_may_be_a_and_its_own_log_excuses_it(tmp_path, matcher):
    report = judged(tmp_path, FALSE, TRUE, {TAG: {(11, 1.5, "visit"): the_real_lines()}, TAG + "-again": {(11, 1.5, "visit"): []}})
    assert report["verdict"] == "green" and report["problems"] == []
    assert [(x["side"], x["read"], x["other"]) for x in report["mozilla_defects"]] == [("A", FALSE, TRUE)]
    assert report["mozilla_defect_lines"][0].endswith("side A launch visit: [false, false, false] instead of [true, true, true]")


def test_another_key_with_the_lines_stays_red(tmp_path, matcher):
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}}, leaf="surface.media.capabilities.audio.aac")
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []


def test_the_same_key_with_other_values_stays_red(tmp_path, matcher):
    lines = {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}}
    assert judged(tmp_path, TRUE, [True, False, False], lines)["verdict"] == "red"
    assert judged(tmp_path, [True, True, False], FALSE, lines)["verdict"] == "red"


def test_a_line_of_another_decoder_between_the_two_lines_stays_red(tmp_path, matcher):
    between = ["[%s]: D/PlatformDecoderModule Sandbox Generic decoder rejects requested type audio/opus" % THREAD]
    broken = the_signature_lines()[:1] + between + the_signature_lines()[1:]
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): broken}})
    assert report["verdict"] == "red" and report["mozilla_defects"] == []


def test_the_lines_on_two_threads_do_not_make_the_run_of_one_and_the_lines_of_another_thread_between_them_do_not_break_it(tmp_path, matcher):
    split = [the_signature_lines("Child 1: A")[0], the_signature_lines("Child 1: B")[1]]
    assert judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): split}})["verdict"] == "red"
    interleaved = [the_signature_lines()[0], "[Child 76384: Main Thread]: D/MediaCapabilities x", "[Child 2: Other]: D/y", the_signature_lines()[1]]
    assert judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): interleaved}})["verdict"] == "green"


def test_the_log_must_be_the_one_of_the_launch_that_read_the_leaf(tmp_path, matcher):
    """The second launch on a reused profile reads the `relaunch.` leaves: the lines of the visit's log do not excuse them, the lines of `relaunch-second` do."""
    leaf, first, second = "relaunch." + LEAF, (0, 1.0, "visit"), (0, 1.0, "relaunch-second")
    noise = ["[Child 1: Main Thread]: D/MediaCapabilities x"]
    wrong = judged(tmp_path / "wrong", TRUE, FALSE, {TAG: {second: []}, TAG + "-again": {first: the_signature_lines(), second: noise}}, leaf=leaf, visit=(1.0, 0))
    assert wrong["verdict"] == "red" and wrong["mozilla_defects"] == [] and len(wrong["differences"]) == 1
    right = judged(tmp_path / "right", TRUE, FALSE, {TAG: {second: []}, TAG + "-again": {first: noise, second: the_signature_lines()}}, leaf=leaf, visit=(1.0, 0))
    assert right["verdict"] == "green" and [(x["id"], x["leaf"], x["launch"]) for x in right["mozilla_defects"]] == [("D45", leaf, "relaunch-second")]
    assert ab.launch_of("relaunch.x.y") == ("relaunch-second", "x.y") and ab.launch_of("ab.poison.zone") == ("ab-visit", "ab.poison.zone") and ab.launch_of("surface.x") == ("visit", "surface.x")


def test_a_leaf_of_the_extra_visit_reads_the_log_of_that_visit_and_keeps_its_name(tmp_path):
    a, b = visits_of(TRUE, FALSE, "ab." + LEAF)
    difference = report_of(a, b)["differences"][0]
    crash_dir = stage(tmp_path, {TAG: {(11, 1.5, "ab-visit"): ["[Child 1: A]: from the extra visit"]},
                                 TAG + "-again": {(11, 1.5, "visit"): ["[Child 1: B]: from the visit"], (11, 1.5, "ab-visit"): ["[Child 2: B]: from the extra visit"]}})
    records = dict(ab.reading_records(difference, a, b, crash_dir, (TAG, TAG + "-again")))
    assert records["A"] == {"leaf": "ab." + LEAF, "read": TRUE, "other": FALSE, "threads": {"Child 1: A": ["from the extra visit"]}}
    assert records["B"]["threads"] == {"Child 2: B": ["from the extra visit"]} and records["B"]["read"] == FALSE and records["B"]["other"] == TRUE


def test_a_value_that_one_side_did_not_read_a_missing_visit_and_a_tab_crash_are_never_readings(tmp_path, matcher):
    a, b = visits_of(TRUE, FALSE)
    del b[VISIT]["surface"]["media"]["capabilities"]["audio"]["opus"]
    b[VISIT]["surface"]["media"]["capabilities"]["audio"]["aac"] = TRUE
    crash_dir = stage(tmp_path, {TAG: {(11, 1.5, "visit"): the_real_lines()}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    report = report_of(a, b)
    before = json.loads(json.dumps(report))
    ab.excuse_known_readings(report, a, b, crash_dir, (TAG, TAG + "-again"), (engines(tmp_path, name="a-engine"), engines(tmp_path, name="b-engine")))
    assert report["differences"] == before["differences"] and report["problems"] == before["problems"] and report["verdict"] == "red"
    assert ab.MISSING in json.dumps(report["differences"])
    gone = ab.compare_visits({VISIT: a[VISIT]}, {}, [], {1.5: 1}, expected=(VISIT,))
    ab.excuse_known_readings(gone, {VISIT: a[VISIT]}, {}, crash_dir, (TAG, TAG + "-again"), (engines(tmp_path, name="a-engine"), engines(tmp_path, name="b-engine")))
    assert gone["verdict"] == "red" and gone["problems"] and gone["mozilla_defects"] == []


def test_no_log_file_or_an_unreadable_one_leaves_the_difference_red(tmp_path, matcher):
    for logs in ({}, {TAG + "-again": {(11, 1.5, "visit"): None}}, {TAG + "-again": {(11, 1.5, "visit"): []}}):
        a, b = visits_of(TRUE, FALSE)
        report = report_of(a, b)
        ab.excuse_known_readings(report, a, b, stage(tmp_path / str(len(logs)) / str(id(logs)), logs), (TAG, TAG + "-again"), (engines(tmp_path, name="a-engine"), engines(tmp_path, name="b-engine")))
        assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []
    crash_dir = stage(tmp_path / "broken", {TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    (crash_dir / (TAG + "-again") / "exits.json").write_text("not json", encoding="utf-8")
    assert ab.launch_threads(crash_dir, TAG + "-again", 11, 1.5, "visit") == {}
    outside = tmp_path / "secret.txt"
    outside.write_text(the_signature_lines()[0] + "\n" + the_signature_lines()[1] + "\n", encoding="utf-8")
    (crash_dir / (TAG + "-again") / "exits.json").write_text(json.dumps({"format": crash.FORMAT, "launches": [
        {"n": 1, "label": {"seed": 11, "dpr": 1.5, "launch": "visit"}, "returncode": 0, "stderr": "../../secret.txt"}]}), encoding="utf-8")
    assert ab.launch_threads(crash_dir, TAG + "-again", 11, 1.5, "visit") == {}, "a path that leaves the crash folder is not read"


def test_a_matcher_without_match_reading_excuses_nothing_and_says_so(tmp_path, monkeypatch):
    old = load_copy(CASE / "ci_mozilla_defects_without_readings.py.txt", tmp_path, "ci_mozilla_defects_old.py")
    monkeypatch.setenv(crash.MATCHER_ENV, str(old.path))
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []
    assert len(report["mozilla_defects_said"]) == 1 and "match_reading" in report["mozilla_defects_said"][0] and "stays red" in report["mozilla_defects_said"][0]


def test_no_matcher_at_all_excuses_nothing_and_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv(crash.MATCHER_ENV, str(tmp_path / "nowhere.py"))
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    assert report["verdict"] == "red" and len(report["differences"]) == 1
    assert "not judged, every difference stays red" in report["mozilla_defects_said"][0]


def test_a_list_with_a_problem_makes_the_verdict_red_even_when_the_difference_matches(tmp_path, matcher, monkeypatch):
    rows = json.loads((ROOT / "ci" / "mozilla-defects.json").read_text(encoding="utf-8"))
    rows.append({"id": "D99", "bug": "", "firefox": {"from": "159.0", "to": "159.0"}})  # a row with no form and no `seen`
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(crash, "DEFECTS_LIST", broken)
    report = judged(tmp_path, TRUE, FALSE, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}},
                    binaries=(engines(tmp_path, name="a"), engines(tmp_path, name="b")))
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []
    assert "FAIL" in report["mozilla_defects_said"][0] and "D99" in report["mozilla_defects_said"][0]


def test_the_engine_version_is_the_one_of_the_side_that_read_the_value(tmp_path, matcher):
    """D45 holds for 159.0 only: a candidate of another Firefox that reads false is not excused, and the published engine of 159.0 that reads false is."""
    logs = {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}}
    new = judged(tmp_path / "x", TRUE, FALSE, logs, binaries=(engines(tmp_path, "159.0", "a"), engines(tmp_path, "160.0", "b")))
    assert new["verdict"] == "red" and new["mozilla_defects"] == [] and len(new["differences"]) == 1
    old = judged(tmp_path / "y", TRUE, FALSE, logs, binaries=(engines(tmp_path, "160.0", "c"), engines(tmp_path, "159.0", "d")))
    assert old["verdict"] == "green" and [x["id"] for x in old["mozilla_defects"]] == ["D45"]


def test_another_problem_of_the_run_keeps_the_verdict_red_whatever_the_reading(tmp_path, matcher):
    a, b = visits_of(TRUE, FALSE)
    report = ab.judge(a, b, [], extra_problems=["the dump with firefox-74-again ended with 1"], expected=(VISIT,))
    ab.excuse_known_readings(report, a, b, stage(tmp_path, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}}), (TAG, TAG + "-again"),
                             (engines(tmp_path), engines(tmp_path)))
    assert report["differences"] == [] and report["problems"] == ["the dump with firefox-74-again ended with 1"] and report["verdict"] == "red"


# --- the same road on another type: D82 (audio/flac) ----------------------------------------------------------------------------------------------------------------------------

def the_flac_log_lines() -> list:
    """The lines of the recorded log of the launch that read FLAC as unsupported, without its `#` head."""
    return [x for x in FLAC_LOG.read_text(encoding="utf-8").splitlines() if not x.startswith("# ")]


def the_pair_of_flac_in(lines) -> list:
    return [x for x in lines if x.startswith("[%s]: " % FLAC_THREAD) and "Utility WMF decoder" in x and x.endswith("requested type audio/flac")]


def judged_flac(tmp_path, log, leaf: str = FLAC_LEAF, read_a=FALSE, read_b=TRUE):
    """The difference of the recorded A/A, side A read false, with `log` as the log of the launch of side A."""
    key = (FLAC_VISIT[1], FLAC_VISIT[0], "visit")
    return judged(tmp_path, read_a, read_b, {TAG: {key: log}, TAG + "-again": {key: []}}, leaf=leaf, visit=FLAC_VISIT)


def test_the_recorded_flac_case_is_the_one_its_sidecar_names_and_its_log_holds_the_two_lines_of_the_row():
    sources = json.loads((FLAC_CASE / "sources.json").read_text(encoding="utf-8"))
    assert sorted(sources) == sorted(p.name for p in FLAC_CASE.iterdir() if p.name != "sources.json")
    for name, entry in sources.items():
        assert hashlib.sha256((FLAC_CASE / name).read_bytes()).hexdigest() == entry["sha256"], name
    difference = json.loads((FLAC_CASE / "diff-a-a.json").read_text(encoding="utf-8"))["differences"]
    assert [(x["seed"], x["dpr"], x["leaf"], x["a"], x["b"]) for x in difference] == [(70073, 3.0, FLAC_LEAF, FALSE, TRUE)]
    assert the_pair_of_flac_in(the_flac_log_lines()) == [
        "[%s]: D/PlatformDecoderModule Sandbox Utility WMF decoder %s requested type audio/flac" % (FLAC_THREAD, verb) for verb in ("supports", "rejects")]


def test_the_recorded_log_of_the_launch_that_read_flac_false_is_d82(tmp_path, matcher):
    report = judged_flac(tmp_path, FLAC_LOG)
    assert report["verdict"] == "green" and report["problems"] == [] and report["differences"] == []
    assert report["mozilla_defects"] == [{"id": "D82", "seed": 70073, "dpr": 3.0, "leaf": FLAC_LEAF, "side": "A", "launch": "visit", "read": FALSE, "other": TRUE}]
    assert report["mozilla_defect_lines"] == [
        "MOZILLA DEFECT D82 (%s) seed 70073 dpr 3.0 leaf %s side A launch visit: [false, false, false] instead of [true, true, true]" % (BUG, FLAC_LEAF),
        "COUNT D82: 1 case(s)"]


def test_the_same_recorded_log_without_the_two_lines_stays_red(tmp_path, matcher):
    lines = the_flac_log_lines()
    without = [x for x in lines if x not in the_pair_of_flac_in(lines)]
    assert len(lines) - len(without) == 2
    report = judged_flac(tmp_path, without)
    assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == []
    assert report["problems"] == ["seed 70073 dpr 3.0 %s: [false, false, false] vs [true, true, true]" % FLAC_LEAF]


def test_the_lines_of_another_type_do_not_excuse_flac_and_the_lines_of_flac_excuse_nothing_else(tmp_path, matcher):
    lines = the_flac_log_lines()
    pair = the_pair_of_flac_in(lines)
    rest = [x for x in lines if x not in pair]
    others = [x.replace("audio/flac", "audio/mpeg") for x in pair] + ["[%s]: %s" % (FLAC_THREAD, line) for line in SIGNATURE]
    assert judged_flac(tmp_path / "other", rest + others)["verdict"] == "red"
    for number, leaf in enumerate((MP3_LEAF, LEAF)):
        report = judged_flac(tmp_path / str(number), FLAC_LOG, leaf=leaf)
        assert report["verdict"] == "red" and len(report["differences"]) == 1 and report["mozilla_defects"] == [], leaf


# --- the runs: A/A and A/B, and `compare` -----------------------------------------------------------------------------------------------------------------------------------------

def write_dump(directory: Path, visits: dict) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for (dpr, seed), items in visits.items():
        (directory / ("leg_dpr%s_seed%d.json" % (dpr, seed))).write_text(
            json.dumps({"leg": "leg", "dpr": dpr, "seed": seed, "result": {"format": gate.FORMAT, "items": items}}), encoding="utf-8")


def fake_dumps(monkeypatch, reads: dict, logs: dict):
    """`run_dump` replaced: each call writes the visit that `reads[run]` says and, in the folder the probe would write in, the exits and the log of its launch."""
    def fake(binary, seal, leg, out, visits_asked):
        where = Path(os.environ[crash.CRASH_DIR_ENV])
        run_name = where.name
        write_dump(out, visits_of(reads[run_name], reads[run_name])[0])
        (where / "stderr").mkdir(parents=True, exist_ok=True)
        name = "01-11-1.5-visit.txt"
        (where / "stderr" / name).write_text(log_of(logs.get(run_name, [])), encoding="utf-8")
        (where / "exits.json").write_text(json.dumps({"format": crash.FORMAT, "launches": [
            {"n": 1, "label": {"seed": 11, "dpr": 1.5, "launch": "visit"}, "pid": 1, "returncode": 0, "stderr": "%s/stderr/%s" % (run_name, name)}]}), encoding="utf-8")
        return 0

    monkeypatch.setattr(ab, "run_dump", fake)


def test_the_a_a_of_a_run_is_green_and_names_d45_and_counts_the_case(tmp_path, matcher, monkeypatch, capsys):
    fake_dumps(monkeypatch, {TAG: TRUE, TAG + "-again": FALSE}, {TAG + "-again": the_real_lines()})
    rc = ab.run_ab("win-x86_64", tmp_path / "out", TAG, (engines(tmp_path), None), None, None, [VISIT])
    out = capsys.readouterr().out
    assert rc == 0
    assert "MOZILLA DEFECT D45 (%s) seed 11 dpr 1.5 leaf %s side B launch visit: [false, false, false] instead of [true, true, true]" % (BUG, LEAF) in out.splitlines()
    assert "COUNT D45: 1 case(s)" in out.splitlines() and "AB ORACLE A/A OK: 0 differences, 0 problems" in out
    written = json.loads((tmp_path / "out" / "diff-a-a.json").read_text(encoding="utf-8"))
    assert written["verdict"] == "green" and written["differences"] == [] and written["problems"] == []
    assert [(x["id"], x["side"], x["launch"]) for x in written["mozilla_defects"]] == [("D45", "B", "visit")]


def test_the_a_a_of_a_run_is_red_without_the_lines_and_the_a_b_is_not_run(tmp_path, matcher, monkeypatch, capsys):
    fake_dumps(monkeypatch, {TAG: TRUE, TAG + "-again": FALSE, "candidate": TRUE}, {})
    rc = ab.run_ab("win-x86_64", tmp_path / "out", TAG, (engines(tmp_path), None), "cand", tmp_path / "s.json", [VISIT])
    out = capsys.readouterr().out
    assert rc == 2 and "BROKEN CONTROL" in out and "MOZILLA DEFECT" not in out
    assert "DIFF seed 11 dpr 1.5 leaf %s: %s [true, true, true] | %s-again [false, false, false]" % (LEAF, TAG, TAG) in out


def test_the_a_b_names_d45_too_with_the_log_of_the_candidate_and_the_version_of_its_engine(tmp_path, matcher, monkeypatch, capsys):
    declared = tmp_path / "no-declared.json"  # synthetic leaves: no row of the repo's file is about one of them, so each family would be stale
    declared.write_text(json.dumps({"format": ab.EXPECTED_FORMAT, "differences": [], "families": [], "digests": []}), encoding="utf-8")
    monkeypatch.setattr(ab, "EXPECTED_FILE", declared)
    fake_dumps(monkeypatch, {TAG: TRUE, TAG + "-again": TRUE, "candidate": FALSE}, {"candidate": the_real_lines()})
    candidate = engines(tmp_path, "159.0", "candidate-engine")
    rc = ab.run_ab("win-x86_64", tmp_path / "out", TAG, (engines(tmp_path), None), candidate, tmp_path / "s.json", [VISIT])
    out = capsys.readouterr().out
    assert rc == 0 and "AB ORACLE OK: 0 differences, 0 problems" in out and "COUNT D45: 1 case(s)" in out
    assert [(x["id"], x["side"]) for x in json.loads((tmp_path / "out" / "diff.json").read_text(encoding="utf-8"))["mozilla_defects"]] == [("D45", "B")]
    fake_dumps(monkeypatch, {TAG: TRUE, TAG + "-again": TRUE, "candidate": FALSE}, {"candidate": the_real_lines()})
    rc = ab.run_ab("win-x86_64", tmp_path / "out2", TAG, (engines(tmp_path), None), engines(tmp_path, "160.0", "next-engine"), tmp_path / "s.json", [VISIT])
    assert rc == 1 and "MOZILLA DEFECT" not in capsys.readouterr().out


def test_compare_judges_the_readings_from_the_crash_folder_of_the_run_and_needs_the_binary_for_the_version(tmp_path, matcher):
    a, b = visits_of(TRUE, FALSE)
    out = tmp_path / "out"
    out.mkdir()
    ab.write_json(out / ab.dump_name(TAG), ab.pack(TAG, a))
    ab.write_json(out / ab.again_name(TAG), ab.pack(TAG + "-again", b))
    stage(tmp_path, {TAG: {(11, 1.5, "visit"): []}, TAG + "-again": {(11, 1.5, "visit"): the_real_lines()}})
    assert ab.recompare(out, TAG, [VISIT], a_a=True) == 2, "no binary: the version is not known and nothing is excused"
    assert ab.recompare(out, TAG, [VISIT], a_a=True, published_binary=engines(tmp_path)) == 0
    assert json.loads((out / "diff-a-a.json").read_text(encoding="utf-8"))["mozilla_defects"][0]["id"] == "D45"


# --- the log -------------------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_every_dump_of_the_page_oracle_logs_the_media_module_to_stderr_with_or_without_the_set_s_python(monkeypatch):
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,all:5")
    monkeypatch.setenv("MOZ_LOG_FILE", "somewhere.log")
    for python in (None, "SET-PYTHON"):
        for seal in (None, Path("a-seal.json")):
            env = ab.process_env(seal, python, media_log=True)
            assert env["MOZ_LOG"] == "PlatformDecoderModule:4" and "MOZ_LOG_FILE" not in env, (python, seal)
    assert ab.process_env(Path("c"), "CANDIDATE-PYTHON", pin_allow=True, media_log=True)["MOZ_LOG"] == "PlatformDecoderModule:4" == ab.MEDIA_MOZ_LOG
    seen = []

    class Done:
        returncode = 0

    monkeypatch.setattr(ab.subprocess, "run", lambda cmd, env, timeout: seen.append(env) or Done())
    assert ab.run_dump("ff", Path("s.json"), "linux-x86_64", Path("o")) == 0 and ab.run_dump("ff", None, "linux-x86_64", Path("o"), python="SET-PYTHON") == 0
    assert [(e["MOZ_LOG"], "MOZ_LOG_FILE" in e) for e in seen] == [("PlatformDecoderModule:4", False)] * 2, "the three dumps of the oracle log the same"


def test_the_default_environment_of_a_process_has_no_log_at_all_which_is_the_road_of_the_host_oracle(monkeypatch):
    """scripts/ci_ab_host.py calls process_env without `media_log`: its runs are as they were, whatever the job set."""
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,all:5")
    monkeypatch.setenv("MOZ_LOG_FILE", "somewhere.log")
    for python in (None, "SET-PYTHON"):
        env = ab.process_env(Path("a-seal.json"), python)
        assert "MOZ_LOG" not in env and "MOZ_LOG_FILE" not in env, python
    assert "MOZ_LOG" not in ab.process_env(None, "CANDIDATE-PYTHON", pin_allow=True)


# --- the parser of the log ---------------------------------------------------------------------------------------------------------------------------------------------------------

def test_the_parser_takes_the_thread_between_the_bracket_and_the_first_mark_and_keeps_the_order_of_each_thread():
    text = ("# launch 7: seed 11\r\n"
            "[Child 76384: MediaPDecoder #3]: D/A first\r\n"
            "[Parent 1: Main Thread]: D/B other thread\n"
            "[Child 76384: MediaPDecoder #3]: D/A second ]: with a mark inside\n"
            "[ERROR @ 12] a line of a page with no mark\n"
            "plain line\n"
            "[GPU 5: Compositor]: \n"
            "[Child 76384: MediaPDecoder #3]: D/A third")
    assert ab.log_threads(text) == {
        "Child 76384: MediaPDecoder #3": ["D/A first", "D/A second ]: with a mark inside", "D/A third"],
        "Parent 1: Main Thread": ["D/B other thread"],
        "GPU 5: Compositor": [""]}
    assert ab.log_threads("") == {} and ab.log_threads("# only a head\n[no mark here\n") == {}
    assert ab.log_threads(log_of(the_real_lines())) == {THREAD: [x[len("[%s]: " % THREAD):] for x in the_real_lines() if THREAD in x],
                                                         "Child 76384: Main Thread": [the_real_lines()[-1].split("]: ", 1)[1]]}
