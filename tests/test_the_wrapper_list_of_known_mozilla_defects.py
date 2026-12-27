"""The wrapper's own list of known Mozilla defects (ci/mozilla-defects.json) is a list the core's matcher accepts, and it names the crash the A/A control of the A/B oracle met.

The matcher is the copy of the core's main beside the evidence (tests/data/known_mozilla_defects/, with its sha256 in `sources.json`); the tests do not use the network. The record
of the crash is built from the real gdb text of the core that run 46539190316 left: the `FSBroker` thread of a `-backgroundtask` process at its exit.
"""
from __future__ import annotations

import importlib.util
import json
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


def test_the_list_is_a_list_the_matchers_check_accepts_for_the_engine_it_was_seen_on(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert matcher.problems(rows, "159.0") == [] and matcher.problems(rows, "159.0.1") == []
    assert matcher.problems(rows, "160.0"), "the port that moves the engine re-justifies the row or drops it"


def test_the_list_holds_d31_and_names_no_frame_because_the_top_frames_depend_on_the_runner(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert [row["id"] for row in rows] == ["D31", "D45", "D77", "D82", "D83", "D84"]
    signature = rows[0]["signature"]
    assert signature == {"process": "backgroundtask", "phase": ["run", "exit"], "thread": "FSBroker",
                         "reason": "MOZ_CRASH(mozilla::detail::MutexImpl::mutexLock: pthread_mutex_lock failed)"}
    assert rows[0]["firefox"] == {"from": "159.0", "to": "159.*"} and rows[0]["seen"].endswith("/actions/runs/46539190316/job/142310624770")


def test_the_list_holds_d45_as_a_reading_with_the_two_log_lines_of_the_utility_decoder(matcher):
    """D45 is a reading, not a crash: the audio/opus capability of Firefox 159 reads [false, false, false] instead of [true, true, true] on a launch whose log holds the two lines
    (run 49951965644). The matcher's `check` is green for 159.0 and red for 160.0, where the row has to be justified again or dropped."""
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert rows[1] == {
        "id": "D45", "bug": "https://bugzilla.mozilla.org/show_bug.cgi?id=2108519", "firefox": {"from": "159.0", "to": "159.0"},
        "reading": {"leaf": "surface.media.capabilities.audio.opus", "read": [False, False, False], "instead_of": [True, True, True],
                    "thread_lines": ["D/PlatformDecoderModule Sandbox Utility WMF decoder supports requested type audio/opus",
                                     "D/PlatformDecoderModule Sandbox Utility WMF decoder rejects requested type audio/opus"]},
        "seen": "oss-invisible/firefox_antidetect_patch/actions/runs/49951965644/job/153991615660",
        "why": rows[1]["why"]}
    assert "PDMFactory::Supports (dom/media/platforms/PDMFactory.cpp)" in rows[1]["why"] and "\n" not in rows[1]["why"]
    assert matcher.problems(rows, "159.0") == [] and matcher.problems(rows, "159.0.1") == []
    assert matcher.problems(rows, "160.0"), "the port that moves the engine justifies D45 again or drops it"


def test_d82_is_the_road_of_d45_on_flac_a_row_of_its_own(matcher):
    """The matcher takes one leaf and one pair of lines per row, and one row per id: the same Mozilla bug on another type is a row of its own. A type gets a row when the oracle's page reads
    it as a leaf AND a browser log has shown the two lines of that type: opus (D45) and flac (D82). The page's mp3 leaf asks `audio/mpeg` with no codecs, so it reads TypeError on every
    launch; vorbis and wav have no leaf."""
    rows = {row["id"]: row for row in matcher.load(ROOT / "ci" / "mozilla-defects.json")}
    row = rows["D82"]
    assert (row["bug"], row["firefox"]) == (rows["D45"]["bug"], rows["D45"]["firefox"])
    assert row["reading"] == {"leaf": "surface.media.capabilities.audio.flac", "read": [False, False, False], "instead_of": [True, True, True],
                              "thread_lines": ["D/PlatformDecoderModule Sandbox Utility WMF decoder %s requested type audio/flac" % verb for verb in ("supports", "rejects")]}
    assert row["why"].startswith("D45 on FLAC") and "\n" not in row["why"]
    assert matcher.problems(list(rows.values()), "159.0") == []


def test_the_crash_of_the_real_core_matches_d31_and_no_other_core_does(matcher):
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert matcher.match(rows, "159.0", the_crash())["id"] == "D31"
    for change in ({"thread": "Socket Thread"}, {"phase": "startup"}, {"process": "gpu"}, {"reason": "MOZ_CRASH(x)"}):
        assert matcher.match(rows, "159.0", dict(the_crash(), **change)) is None


def test_the_a_a_judges_the_core_of_d31_with_the_list_of_the_wrapper_and_is_not_red(matcher, tmp_path, monkeypatch):
    engine = tmp_path / "engine"
    engine.mkdir()
    (engine / "application.ini").write_text("[App]\nVersion=159.0\n", encoding="utf-8")
    monkeypatch.setenv(crash.MATCHER_ENV, str(matcher.path))
    launch = {"n": 9, "label": {"seed": 63, "dpr": 1.5, "launch": "ab-visit"}, "returncode": 0, "cores": [CORE, CORE], "dmp": [],
              "crash_records": [{"core": CORE, "record": the_crash()}]}
    notes: list = []
    assert crash.exit_problems([launch], "firefox-70-again", False, notes=notes, measurements_complete=True, binary=str(engine / "firefox")) == []
    assert len(notes) == 1 and notes[0].startswith("known Mozilla defect D31 (not filed): ")
    assert crash.DEFECTS_LIST == ROOT / "ci" / "mozilla-defects.json"
    lines = crash.exit_problems([launch], "firefox-70-again", False, notes=[], measurements_complete=False, missing=["no dump of dpr1.0_seed64"], binary=str(engine / "firefox"))
    assert lines and "the crash matched D31" in "\n".join(lines) and "no dump of dpr1.0_seed64" in "\n".join(lines)
    assert json.loads((ROOT / "ci" / "mozilla-defects.json").read_text(encoding="utf-8"))[0]["id"] == "D31"


def test_the_crash_the_oracle_dated_in_run_is_d31_too(matcher):
    """The background task ends by itself while the browser runs: the A/A of run 47700941455 (playwright PR 601) recorded the same FSBroker crash with phase
    `run`, the core's own exit dated against the browser's close. D31 names both phases; a crash at startup is still no D31."""
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    assert matcher.match(rows, "159.0", dict(the_crash(), phase="run"))["id"] == "D31"
    assert matcher.match(rows, "159.0", dict(the_crash(), phase="startup")) is None


def test_d77_is_the_getenv_of_the_d_bus_thread_at_startup_and_no_other_crash(matcher):
    """D77: the frames below are those of the core of run 51590786889 (playwright PR 821), top first, as `crash_record` reads them; the frames under
    `g_dbus_address_get_stream_sync` are GLib's thread and are not part of the signature."""
    rows = matcher.load(ROOT / "ci" / "mozilla-defects.json")
    top = ["pthread_kill", "raise", "??", "<signal handler called>", "getenv", "??", "??", "??", "??", "__gconv_open", "iconv_open", "g_iconv_open", "g_convert", "??",
           "g_locale_to_utf8", "g_strerror", "g_socket_set_option", "??", "g_object_new_valist", "g_initable_new_valist", "g_initable_new", "g_socket_new", "??",
           "g_socket_client_connect", "??", "g_dbus_address_get_stream_sync"]
    seen = {"process": "parent", "phase": "run", "thread": "pool", "frames": top + ["??", "??"]}
    assert matcher.match(rows, "159.0", seen)["id"] == "D77"
    another_path = top[:4] + ["getenv", "g_dbus_address_get_stream_sync"]
    for change in ({"frames": another_path}, {"frames": top[:-1]}, {"thread": "Socket Thread"}, {"process": "tab"}, {"phase": "exit"}):
        assert matcher.match(rows, "159.0", dict(seen, **change)) is None, change
    assert matcher.match(rows, "160.0", seen) is None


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
