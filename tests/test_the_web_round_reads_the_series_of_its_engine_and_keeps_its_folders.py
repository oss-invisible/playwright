"""The web round reads the series its engine is built from, and no folder of the suite leaves it.

A line round read SERIES from main of the series, which during the line was still the release before: a row of folders.json for a folder the line no longer
had stayed green on the line and was red on the first pull request against main after it (run 51864072230)."""
import importlib.util
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def _folders():
    spec = importlib.util.spec_from_file_location("wpt_bank_folders_under_test", ROOT / "wpt_bank" / "folders.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_line_round_reads_the_series_at_the_commit_the_pointer_names(tmp_path):
    folders = _folders()
    pointer = tmp_path / "engine-candidate.json"
    assert folders.series_ref(pointer) == "main", "with no pointer the engine is the published one, of main"
    pointer.write_text(json.dumps({"series_sha": "a" * 40}), encoding="utf-8")
    assert folders.series_ref(pointer) == "a" * 40
    pointer.write_text(json.dumps({"series_sha": "main"}), encoding="utf-8")
    with pytest.raises(ValueError):
        folders.series_ref(pointer)


def test_the_verdict_of_the_web_round_asks_for_the_series_of_its_engine():
    text = (WORKFLOWS / "web-tests.yml").read_text(encoding="utf-8")
    assert "REF=$(python wpt_bank/folders.py ref)" in text
    assert re.search(r"repos/oss-invisible/engine/contents/SERIES\?ref=\$\{REF[^}]*\}", text), "SERIES is read at the ref of the round"
    assert "/main/SERIES" not in text and "SERIES?ref=main" not in text and "githubusercontent.com/oss-invisible/firefox_antidetect_patch" not in text


def test_a_row_taken_out_of_the_table_takes_no_folder_out_of_the_round_unseen():
    folders = _folders()
    before = {"a/one": ["shadow-dom"], "a/two": ["fetch", "dom/events"]}
    assert folders.dropped(before, {"a/two": ["fetch", "dom/events"]}) == ["shadow-dom"], "the only row that names a folder goes: the folder is named"
    assert folders.dropped(before, {"a/two": ["fetch", "dom/events", "shadow-dom"]}) == [], "the folder moves to another row"
    assert folders.dropped(before, {"a/two": ["fetch", "dom", "shadow-dom"]}) == [], "a folder that holds it is run"


def test_the_round_compares_its_folders_with_those_of_main():
    text = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")
    job = text[text.index("\n  list-against-main:\n"):text.index("\n  version:\n")]
    assert 'python "$JUDGE" kept "$RUNNER_TEMP/main/folders.json" wpt_bank/folders.json' in job
    assert "git show origin/main:wpt_bank/folders.json" in job
