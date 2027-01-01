"""The dual-stack lab asks no browser for a first update of Nimbus: neither the retail it reads ours against, nor the meter of the launch deadline, nor the seconds that weigh the runs.

Ours waits for no first update on a new profile, so a lab that still asked retail for one, waited for one or subtracted one would measure a piece of work ours does not do: the launch of retail would be a meter of the deadline wider by the
seconds of that wait (33.7 s on Linux, run 50727996117) and a launch of ours that is late would not be seen.

The lab is read as text and never imported: the files are the ones on the disk, whatever the lab around them defines. Each test reads the modules of one part of it.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from typing import List

import pytest

pytestmark = pytest.mark.unit

TESTS = Path(__file__).resolve().parent
FIRST_UPDATE = re.compile(r"first[-_]?startup", re.IGNORECASE)

#: The modules that declare, build and run the retail of the cell, by the cell of the two whose double holds or refuses the names of Mozilla.
THE_TWO_CELLS = {
    "gateway-several-addresses": ("_proxy_class_several_addresses.py", "_dualstack_matrix.py"),
    "socks5-reply4-every-name-but-the-document-names-only": ("_dualstack_matrix.py", "_dualstack_cells.py"),
}


def asked_in(*modules: str) -> List[str]:
    """The lines of the modules that name a first update."""
    found = []
    for module in modules:
        for number, line in enumerate((TESTS / module).read_text(encoding="utf-8").splitlines(), 1):
            if FIRST_UPDATE.search(line):
                found.append("%s:%d: %s" % (module, number, line.strip()[:120]))
    return found


def test_the_launch_of_the_cell_of_the_gateway_asks_retail_for_no_first_update() -> None:
    assert not asked_in("_proxy_class_several_addresses.py", "_dualstack_matrix.py", "_dualstack_cells.py")


@pytest.mark.parametrize("cell", sorted(THE_TWO_CELLS))
def test_the_retail_of_a_cell_of_the_measure_is_declared_and_run_with_no_first_update(cell: str) -> None:
    assert not asked_in(*THE_TWO_CELLS[cell])


def test_the_executor_of_the_lab_passes_retail_no_switch_of_a_first_update() -> None:
    assert not asked_in("_dualstack_cells.py")


def test_a_reference_of_the_lab_has_no_field_that_asks_for_a_first_update() -> None:
    tree = ast.parse((TESTS / "_dualstack_matrix.py").read_text(encoding="utf-8"))
    declared = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef) and node.name == "Reference"]
    assert len(declared) == 1, "the matrix declares one class of references"
    fields = [item.target.id for item in declared[0].body if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)]
    assert "workload" in fields, "the fields of a reference are read: %r" % fields
    assert not [name for name in fields if FIRST_UPDATE.search(name)]


def test_no_module_of_the_lab_decides_a_first_update() -> None:
    modules = sorted(path.name for path in TESTS.glob("_*.py"))
    assert "_dualstack_matrix.py" in modules
    assert not asked_in(*modules)


def test_the_runs_the_seconds_of_the_lab_weigh_wait_for_no_first_update() -> None:
    weighed = []
    for name in ("dualstack_run_seconds.json", "dualstack_run_seconds_windows.json"):
        weighed += sorted(json.loads((TESTS / "gates" / name).read_text(encoding="utf-8"))["seconds"])
    assert len(weighed) > 100, "the two files weigh the runs of the lab"
    assert not [run for run in weighed if FIRST_UPDATE.search(run)]
    assert not asked_in("_dualstack_matrix.py")


def test_the_meter_of_the_launch_subtracts_no_wait_of_a_first_update() -> None:
    assert not asked_in("_dualstack_deadlines.py")
