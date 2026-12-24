"""``ci/retail-restored-window.json`` is what ``scripts/extract_retail_restored_window.py`` reads from a capture: nothing in it is typed by hand."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import extract_retail_restored_window as extract

pytestmark = pytest.mark.unit


def _step(state, iw, types=("resize", "visualViewport.resize")):
    page = dict(zip(extract.FIELDS, (iw, 500, iw + 16, 593, 4, 4, 12, 89)))
    return {"chrome": {"sizemode": state}, "page": page, "events": [{"type": t} for t in types]}


def _capture(first_state="maximized"):
    steps = {step: _step("normal", 1000 + i) for i, step in enumerate(extract.STEPS)}
    steps["first"] = _step(first_state, 900, types=())
    return {"steps": steps}


def test_only_the_steps_of_a_restored_window_are_extracted():
    rows = extract.rows_of(_capture(), "x")
    assert list(rows) == ["restore", "smaller", "bigger", "resize_to_small"]
    assert rows["restore"]["iw"] == 1001 and rows["restore"]["ow"] == 1017
    assert rows["restore"]["events"] == ["resize", "visualViewport.resize"]
    assert list(extract.rows_of(_capture("normal"), "x"))[0] == "first"


def test_a_step_the_capture_does_not_have_is_an_error():
    capture = _capture()
    del capture["steps"]["bigger"]
    with pytest.raises(extract.ExtractError):
        extract.rows_of(capture, "x")


def test_a_reading_the_capture_does_not_have_is_an_error():
    capture = _capture()
    del capture["steps"]["smaller"]["page"]["sy"]
    with pytest.raises(extract.ExtractError):
        extract.rows_of(capture, "x")


def test_the_committed_file_names_its_capture_and_holds_every_scale():
    data = json.loads(extract.DATA_PATH.read_text(encoding="utf-8"))
    assert sorted(data["scales"]) == sorted(str(float(s)) for s in extract.SCALES)
    assert len(data["files"]) == len(extract.SCALES) and data["capture"]["browser"]["installer_sha256"]
