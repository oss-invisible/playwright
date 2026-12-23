"""The judge of the "different Windows computers" matrix is red on a difference, on a missing cell and on an empty comparison."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from windows_machines_cell import SYSTEMS, labels, plan  # noqa: E402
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


def test_every_pair_of_values_of_two_factors_meets_in_a_cell():
    cells = [dict(cell, system=system) for system in SYSTEMS for cell in plan(system)]
    factors = [key for key in cells[0] if key != "name"]
    for i, first in enumerate(factors):
        for second in factors[i + 1:]:
            wanted = len({c[first] for c in cells}) * len({c[second] for c in cells})
            assert len({(c[first], c[second]) for c in cells}) == wanted, (first, second)


def test_a_system_whose_readings_are_not_the_planned_cells_is_red(tmp_path):
    for system in SYSTEMS:
        names = labels(system)
        (tmp_path / (system + ".json")).write_text(json.dumps({"labels": names, "runs": [READ] * len(names)}), encoding="utf-8")
    assert judge(str(tmp_path), list(SYSTEMS)) == []
    short = labels(SYSTEMS[0])[:-1]
    (tmp_path / (SYSTEMS[0] + ".json")).write_text(json.dumps({"labels": short, "runs": [READ] * len(short)}), encoding="utf-8")
    assert any("the plan is" in problem for problem in judge(str(tmp_path), list(SYSTEMS)))


def test_what_a_cell_found_wrong_is_red_even_with_equal_readings(tmp_path):
    cell(tmp_path, "a", READ, READ)
    (tmp_path / "b.json").write_text(json.dumps({"runs": [READ, READ], "problems": ["c01: left behind"]}), encoding="utf-8")
    assert judge(str(tmp_path), ["a", "b"]) == ["c01: left behind"]
