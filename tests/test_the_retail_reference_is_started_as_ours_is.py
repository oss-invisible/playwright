"""The retail of the dual-stack lab is started with nothing that ours is not started with: no switch for a first update of Nimbus (``_dualstack_matrix``).

Ours waits for no first update on a new profile, so a retail that did would be another piece of work: its launch would be a meter of the deadline wider by the seconds of that wait (33.7 s on Linux, run 50727996117), and a launch of ours
that is late would not be seen. The one retail that reads the rollouts before its first page comes back from its model (``Reference.model_reads``, ``remote-cli46``).

Without a browser and without the lab (the catalogue and the cases it builds):

* no reference of the catalogue carries a first update into its case, and the executor of retail accepts every one of them;
* the retail of every pair comes back from a model exactly when ours does, but for the one that reads the rollouts.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import test_dualstack_matrix_e2e as e2e  # noqa: E402
import test_dualstack_matrix_verdict as verdict  # noqa: E402

pytestmark = pytest.mark.unit

#: The one cell whose ``ref_family`` is not read against the run of ours of the cell: its workload (``contexts``) is no workload the control observes, so ours is on a new profile, while its home-line reference is the run of another
#: workload (``dual-only``) that every cell of the family shares and that comes back from a model. The pairing of this cell is no pair of its run, named here and nowhere else: a second such cell is red.
FAMILY_NOT_A_PAIR = {"context-a"}


def all_references() -> List[matrix.Reference]:
    found = {}
    for cell in matrix.cells_catalogue():
        for ref in cell.references:
            found[ref.id] = ref
    return list(found.values())


def case_of(ref: matrix.Reference) -> dict:
    return matrix.build_reference_case(ref, verdict.fake_ports(), "ca.pem")


def pairs_of_ours(cell: matrix.Cell) -> List[matrix.Reference]:
    """The references that stand for the run of ours of ``cell``: the one of the outcome of a cell through a road, the one of each of its contexts, and the home-line reference of a cell with no road whose run is of the same kind
    (executor and workload). The home line of a cell with a road (``ref_family``, ``ref_udp``) is a baseline of another run and no pair."""
    found = [r for r in (cell.ref_outcome, cell.ref_context_outcome) if r is not None]
    family = cell.ref_family
    if family is not None and cell.road is None and (family.executor, family.workload) == (cell.executor, cell.workload):
        found.append(family)
    return found


def test_no_reference_of_the_catalogue_is_started_with_a_first_update() -> None:
    refs = all_references()
    assert len(refs) > 50 and any(r.road is not None for r in refs) and any(r.road is None for r in refs)
    for ref in refs:
        case = case_of(ref)
        assert "first_startup" not in case, ref.id
        cells.parse_case(case, "retail")


def test_the_outcome_reference_of_every_cell_through_a_road_starts_with_no_first_update() -> None:
    through_a_road = [c for c in matrix.cells_catalogue() if c.ref_outcome is not None]
    assert len(through_a_road) > 20
    for cell in through_a_road:
        assert "first_startup" not in case_of(cell.ref_outcome), cell.id
        assert e2e.returns_cell(cell) is False, "%s: a run through a road is no browser that comes back" % cell.id


def test_the_retail_of_every_pair_comes_back_from_a_model_exactly_when_ours_does() -> None:
    covered, not_pairs = 0, set()
    for cell in matrix.cells_catalogue():
        for ref in pairs_of_ours(cell):
            covered += 1
            assert "first_startup" not in case_of(ref), "%s: %s" % (cell.id, ref.id)
            assert e2e.returns_reference(ref) is (e2e.returns_cell(cell) or ref.model_reads), "%s: retail %s and ours %s" % (cell.id, ref.id, "comes back" if e2e.returns_cell(cell) else "is on a new profile")
        family = cell.ref_family
        if family is not None and cell.road is None and cell.side == e2e.RETURNING_CELL_SIDE and family not in pairs_of_ours(cell):
            not_pairs.add(cell.id)
    assert covered > 70, "the pairs of the catalogue are read: %d" % covered
    assert not_pairs == FAMILY_NOT_A_PAIR, "the cells whose home-line reference is read against another kind of run: %s" % sorted(not_pairs)

