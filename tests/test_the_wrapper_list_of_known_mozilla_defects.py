"""The wrapper's own list of known Mozilla defects (ci/mozilla-defects.json) is a list the core's matcher accepts, and it excuses no crash of the file broker of a background task.

The matcher is the copy of the core's main beside the evidence (tests/data/known_mozilla_defects/, with its sha256 in `sources.json`); the tests do not use the network. The record
of the crash is built from the real gdb text of the core that run 46539190316 left: the `FSBroker` thread of a `-backgroundtask` process at its exit. The list excused it as D31;
the cause was ours (our shutdown ping started a socket process with its broker; background tasks of the engine start without one now, and Firefox 162 has no socket process at all),
so the row is gone and that core is red again.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_crash_evidence as crash  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).resolve().parent / "data" / "known_mozilla_defects"
CORE = "core.FSBroker14298.14187.1796087906"


@pytest.fixture()
def matcher(tmp_path):
    path = tmp_path / "ci_mozilla_defects.py"
    path.write_bytes((DATA / "ci_mozilla_defects.py.txt").read_bytes())
    spec = importlib.util.spec_from_file_location("ci_mozilla_defects_copy", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.path = path
    return module


def the_crash() -> dict:
    return crash.crash_record((DATA / "gdb-core.FSBroker14298.14187.1796087906.txt").read_text(encoding="utf-8"), CORE, None, 1796087900.0)


def rows_by_id(matcher) -> dict:
    return {row["id"]: row for row in matcher.load(ROOT / "ci" / "mozilla-defects.json")}


def test_the_list_is_a_list_the_matchers_check_accepts_for_the_engines_it_holds_for(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert matcher.problems(rows, "159.0") == [] and matcher.problems(rows, "159.0.1") == [] and matcher.problems(rows, "162.0.2") == []
    assert matcher.problems(rows, "163.0"), "the port that moves the engine re-justifies the row or drops it"


def test_the_list_holds_five_rows_and_none_of_the_file_broker_of_a_background_task(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert [row["id"] for row in rows] == ["D45", "D77", "D82", "D83", "D84"]
    assert not [row for row in rows if (row.get("signature") or {}).get("thread") == "FSBroker"]


def test_the_list_holds_d45_as_a_reading_with_the_two_log_lines_of_the_utility_decoder(matcher):
    """D45 is a reading, not a crash: the audio/opus capability of Firefox reads [false, false, false] instead of [true, true, true] on a launch whose log holds the two lines
    (run 49951965644 on 159, run 51981675463 on stock 162.0.2). The matcher's `check` is green up to 162.0 and red for 163.0, where the row has to be justified again or dropped."""
    row = rows_by_id(matcher)["D45"]
    assert row == {
        "id": "D45", "bug": "https://bugzilla.mozilla.org/show_bug.cgi?id=2108519", "firefox": {"from": "159.0", "to": "162.0"},
        "reading": {"leaf": "surface.media.capabilities.audio.opus", "read": [False, False, False], "instead_of": [True, True, True],
                    "thread_lines": ["D/PlatformDecoderModule Sandbox Utility WMF decoder supports requested type audio/opus",
                                     "D/PlatformDecoderModule Sandbox Utility WMF decoder rejects requested type audio/opus"]},
        "seen": "oss-invisible/playwright/actions/runs/51981675463/job/160719357003",
        "why": row["why"]}
    assert "PDMFactory::Supports (dom/media/platforms/PDMFactory.cpp)" in row["why"] and "\n" not in row["why"]
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert matcher.problems(rows, "159.0") == [] and matcher.problems(rows, "162.0.2") == []
    assert matcher.problems(rows, "163.0"), "the port that moves the engine justifies D45 again or drops it"


def test_d82_is_the_road_of_d45_on_flac_a_row_of_its_own(matcher):
    """The matcher takes one leaf and one pair of lines per row, and one row per id: the same Mozilla bug on another type is a row of its own. A type gets a row when the oracle's page reads
    it as a leaf AND a browser log has shown the two lines of that type: opus (D45) and flac (D82). The page's mp3 leaf has no row: no browser log has shown its two lines;
    vorbis and wav have no leaf."""
    rows = {row["id"]: row for row in matcher.load(ROOT / "ci" / "mozilla-defects.json")}
    row = rows["D82"]
    assert (row["bug"], row["firefox"]) == (rows["D45"]["bug"], rows["D45"]["firefox"])
    assert row["reading"] == {"leaf": "surface.media.capabilities.audio.flac", "read": [False, False, False], "instead_of": [True, True, True],
                              "thread_lines": ["D/PlatformDecoderModule Sandbox Utility WMF decoder %s requested type audio/flac" % verb for verb in ("supports", "rejects")]}
    assert row["why"].startswith("D45 on FLAC") and "\n" not in row["why"]
    assert matcher.problems(list(rows.values()), "159.0") == [] and matcher.problems(list(rows.values()), "162.0.2") == []


def test_the_crash_of_the_real_core_of_the_file_broker_matches_no_row(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    for version in ("159.0", "162.0.2"):
        assert matcher.match(rows, version, the_crash()) is None, version


def test_the_a_a_keeps_the_core_of_the_file_broker_red_with_the_list_of_the_wrapper(matcher, tmp_path, monkeypatch):
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / "application.ini").write_text("[App]\nVersion=159.0\n", encoding="utf-8")
    monkeypatch.setenv(crash.MATCHER_ENV, str(matcher.path))
    launch = {"n": 9, "label": {"seed": 63, "dpr": 1.5, "launch": "ab-visit"}, "returncode": 0, "cores": [CORE, CORE], "dmp": [],
              "crash_records": [{"core": CORE, "record": the_crash()}]}
    notes: list = []
    lines = crash.exit_problems([launch], "firefox-70-again", False, notes=notes, measurements_complete=True, binary=str(engine / "firefox"))
    assert lines and notes == []
    assert crash.DEFECTS_LIST == ROOT / "ci" / "mozilla-defects.json"


def test_the_crash_of_the_file_broker_dated_in_run_matches_no_row_either(matcher):
    """The background task ends by itself while the browser runs: the A/A of run 47700941455 (playwright PR 601) recorded the same FSBroker crash with phase
    `run`, the core's own exit dated against the browser's close. The row that excused it named both phases; neither is excused."""
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    for phase in ("run", "exit", "startup"):
        assert matcher.match(rows, "159.0", dict(the_crash(), phase=phase)) is None, phase


def test_d77_is_the_getenv_of_the_d_bus_thread_at_startup_and_no_other_crash(matcher):
    """D77: the frames below are those of the core of run 51590786889 (playwright PR 821), top first, as `crash_record` reads them; the frames under
    `g_dbus_address_get_stream_sync` are GLib's thread and are not part of the signature."""
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    top = ["pthread_kill", "raise", "??", "<signal handler called>", "getenv", "??", "??", "??", "??", "__gconv_open", "iconv_open", "g_iconv_open", "g_convert", "??",
           "g_locale_to_utf8", "g_strerror", "g_socket_set_option", "??", "g_object_new_valist", "g_initable_new_valist", "g_initable_new", "g_socket_new", "??",
           "g_socket_client_connect", "??", "g_dbus_address_get_stream_sync"]
    seen = {"process": "parent", "phase": "run", "thread": "pool", "frames": top + ["??", "??"]}
    assert matcher.match(rows, "159.0", seen)["id"] == "D77" and matcher.match(rows, "162.0.2", seen)["id"] == "D77"
    another_path = top[:4] + ["getenv", "g_dbus_address_get_stream_sync"]
    for change in ({"frames": another_path}, {"frames": top[:-1]}, {"thread": "Socket Thread"}, {"process": "tab"}, {"phase": "exit"}):
        assert matcher.match(rows, "159.0", dict(seen, **change)) is None, change
    assert matcher.match(rows, "163.0", seen) is None


def test_d84_is_the_count_of_the_retail_browser_and_excuses_nothing(matcher):
    """D84: retail Firefox itself lists one script twice in the resource timing entries of some loads, 11 of 50000 on 159.0 (run 52000800915) and 7 of 720 on 162.0.2
    (run 52000292256). The series withdraws its row of the difference on these counts; no test of ours is excused by them."""
    rows = {row["id"]: row for row in matcher.load(ROOT / "ci" / "mozilla-defects.json")}
    row = rows["D84"]
    assert (row["bug"], row["firefox"]) == ("", {"from": "159.0", "to": "162.*"})
    assert [(count["times"], count["of"], count["run"].rsplit("/", 1)[1]) for count in row["counted"]["retail"]] == [(11, 50000, "52000800915"), (7, 720, "52000292256")]
    assert "signature" not in row and "reading" not in row
    assert matcher.match([row], "159.0", the_crash()) is None
    assert matcher.problems([row], "159.0") == [] and matcher.problems([row], "162.0.2") == [] and matcher.problems([row], "163.0")
