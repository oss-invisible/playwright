"""The parts of the dual-stack matrix on Linux are weighed by the seconds a run takes, not by the visits it makes (``_dualstack_matrix.plan_parts``).

A run of a browser that goes through a proxy whose exit has only IPv6 takes minutes while one with the same number of visits elsewhere takes seconds, so a division that counts visits gave one part more than twice the
time of another. The seconds of every run of the Linux legs of one run of the matrix are in ``tests/gates/dualstack_run_seconds.json`` (the source and the way they were read are written in it).

* no part takes more, by those seconds, than the mean of the parts plus the longest single run (a division by whole runs cannot be sure of less), and the division by visits does take more;
* the division keeps every cell once and the diagnoses in one part, the same set of cells as the division by visits; Windows is still divided by visits;
* a measured run takes its measure, and a run with no measure takes the seconds of the longest measured run.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

import pytest

import _dualstack_matrix as m

pytestmark = pytest.mark.unit

SECONDS = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds.json").read_text(encoding="utf-8"))["seconds"]
PARTS = 8          # the parts of the Linux rows of ci/required-suites.json


def name(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-." else "_" for c in text)


def run_names(part: m.PartPlan) -> List[str]:
    """The names, in the files of the report, of the browser runs of a part."""
    names = [name("ours-" + c.id) for c in part.cells] + [name("retail-" + r.id) for r in part.references]
    if part.diagnostics:
        names += [name("retail-" + r.id) for r in m.DIAGNOSTICS] + [name(side + d.id) for d in m.PROXY_DIAGNOSES for side in ("ours-", "retail-")]
    return names


LONGEST = max(SECONDS.values())


def measured_seconds(part: m.PartPlan) -> float:
    """What the file says the runs of the part took; a run it does not list (a cell or a reference added after the run the file comes from) takes the seconds of the longest measured run, as ``PartPlan.seconds`` counts it
    (the third bullet of this module): counted as 0 it would hide from the quota the runs the division did weigh, and a part that holds none of them would look heavier than it is."""
    return sum(SECONDS.get(n, LONGEST) for n in run_names(part))


def quota(everything) -> float:
    """The most a part may take: the mean of the parts (everything once, over the number of parts) plus the longest single run."""
    (single,) = m.plan_parts(everything, 1, "linux")
    return measured_seconds(single) / PARTS + max(SECONDS.get(n, LONGEST) for n in run_names(single))


def test_no_part_of_the_linux_division_takes_more_than_the_mean_plus_the_longest_run():
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS, "linux")
    longest = max(parts, key=measured_seconds)
    assert measured_seconds(longest) <= quota(everything), "part %d of %d takes %.0f s by the seconds of the file, more than %.0f s (the mean of the parts plus the longest run)" % (
        longest.index, PARTS, measured_seconds(longest), quota(everything))


def test_the_division_by_visits_is_over_that_quota_so_the_quota_can_be_red():
    everything = m.cells_catalogue()
    parts = m.plan_parts(everything, PARTS, "linux", weigh=m.weigh_visits)
    assert max(measured_seconds(p) for p in parts) > quota(everything), "the quota does not tell the division by visits from the division by seconds"


@pytest.mark.parametrize("total", range(1, 13))
def test_the_division_by_seconds_keeps_the_cells_and_the_diagnoses_of_the_division_by_visits(total):
    everything = m.cells_catalogue()
    by_seconds = m.plan_parts(everything, total, "linux")
    by_visits = m.plan_parts(everything, total, "linux", weigh=m.weigh_visits)
    found = [c.id for p in by_seconds for c in p.cells]
    assert len(found) == len(set(found)) and sorted(found) == sorted(c.id for p in by_visits for c in p.cells) == sorted(c.id for c in everything)
    assert [p.diagnostics for p in by_seconds].count(True) == 1 and [p.diagnostics for p in by_visits].count(True) == 1
    for p in by_seconds:
        assert list(p.references) == list(dict.fromkeys(r for c in p.cells for r in m.needed_references(c, m.perimeter(c, "linux")))), "a part runs the references of its own cells and no other"


@pytest.mark.parametrize("total", range(1, 13))
def test_windows_is_divided_by_visits_and_linux_by_seconds(total):
    everything = m.cells_catalogue()
    assert m.plan_parts(everything, total, "windows") == m.plan_parts(everything, total, "windows", weigh=m.weigh_visits)
    assert m.plan_parts(everything, total, "linux") == m.plan_parts(everything, total, "linux", weigh=m.weigh_seconds)


def synthetic(cell_id: str) -> m.Cell:
    return m.Cell(cell_id, "synthetic", "cli46", workload="dual-only", ref_family=m.Reference("cli46", "dual-only"))


def test_a_measured_run_takes_its_measure_and_one_that_is_not_takes_the_longest_measured_run():
    everything = m.cells_catalogue()
    cell = next(c for c in everything if name("ours-" + c.id) in SECONDS)
    assert m.PartPlan(1, (cell,), ()).seconds == SECONDS[name("ours-" + cell.id)]
    longest = max(SECONDS.values())
    assert m.longest_measured_run() == longest > 0
    unknown = synthetic("a-cell-nobody-measured")
    part = m.PartPlan(1, (unknown,), ())
    assert part.seconds == longest, "a cell with no measure costs the most any measured run took: never zero, never its count of visits"
    assert part.seconds != part.cost and part.seconds > 0
    assert m.PartPlan(1, (unknown, cell), ()).seconds == longest + SECONDS[name("ours-" + cell.id)]


def test_the_file_of_seconds_says_where_the_seconds_come_from():
    data = json.loads((Path(__file__).resolve().parent / "gates" / "dualstack_run_seconds.json").read_text(encoding="utf-8"))
    assert {"source", "run", "platform", "step_seconds", "seconds"} <= set(data) and data["platform"] == "linux" and data["step_seconds"] == 2
    assert data["run"] == "49763501227" and data["run"] in data["source"], "the file carries the run its seconds come from"
    assert all(isinstance(v, (int, float)) and v >= 0 and v % data["step_seconds"] == 0 for v in data["seconds"].values()), "a time read from a zip is a multiple of the step of the zip"


@pytest.mark.parametrize("platform", ["linux", "windows"])
@pytest.mark.parametrize("total", range(1, 13))
def test_the_parts_together_are_the_whole_list_of_the_cells_that_run_there_each_cell_once(platform, total):
    everything = m.cells_catalogue()
    found = [c.id for p in m.plan_parts(everything, total, platform) for c in p.cells]
    assert len(found) == len(set(found)), "a cell is in two parts"
    assert sorted(found) == sorted(c.id for c in everything if m.perimeter(c, platform).runs), "a cell is lost, or one that does not run there is in a part"


def test_the_limits_of_time_are_the_ones_there_were():
    """The weight of a part changes the division only: the deadline of a run of a browser is still the one it was."""
    import ast

    source = (Path(__file__).resolve().parent / "test_dualstack_matrix_e2e.py").read_text(encoding="utf-8")
    deadlines = [node.value.value for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "CASE_DEADLINE_S" for t in node.targets)]
    assert deadlines == [600.0]
