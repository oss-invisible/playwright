"""The judge of the "different Windows computers" matrix is red on a difference, on a missing cell and on an empty comparison."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from windows_machines_compare import judge  # noqa: E402


def cell(directory, name, *runs):
    (directory / (name + ".json")).write_text(json.dumps({"cell": name, "runs": list(runs)}), encoding="utf-8")


READ = {"screen": {"width": 1920}, "canvas": "ab"}


def test_the_same_readings_are_green(tmp_path):
    cell(tmp_path, "a", READ, READ)
    cell(tmp_path, "b", READ, READ)
    assert judge(str(tmp_path), ["a", "b"]) == []


def test_a_reading_that_changes_between_computers_is_red_and_named(tmp_path):
    cell(tmp_path, "a", READ, READ)
    cell(tmp_path, "b", READ, {"screen": {"width": 1024}, "canvas": "ab"})
    problems = judge(str(tmp_path), ["a", "b"])
    assert len(problems) == 1 and problems[0].startswith("screen.width: a launch 1 reads 1920, b launch 2 reads 1024")


def test_a_reading_that_one_computer_does_not_have_is_red(tmp_path):
    cell(tmp_path, "a", READ, READ)
    cell(tmp_path, "b", {"canvas": "ab"}, {"canvas": "ab"})
    assert any(problem.startswith("screen:") for problem in judge(str(tmp_path), ["a", "b"]))


def test_a_missing_cell_a_single_launch_and_a_single_cell_are_red(tmp_path):
    cell(tmp_path, "a", READ, READ)
    cell(tmp_path, "c", READ)
    assert any("missing" in problem for problem in judge(str(tmp_path), ["a", "b"]))
    assert any("2 are expected" in problem for problem in judge(str(tmp_path), ["a", "c"]))
    assert judge(str(tmp_path), ["a"])
