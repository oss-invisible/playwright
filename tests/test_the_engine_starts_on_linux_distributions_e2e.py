"""The engine under test starts in every cell of the Linux images suite (ci/linux-images): the distributions and the conditions of a container.

Each case builds the image of one cell, installs the package of this checkout with the core and the engine under test, and runs it next to the
official Firefox for Linux: two launches, a page, a canvas, a screenshot, a download, and nothing left behind. The expected outcome of a cell is
what the official Firefox does in it (lab.judge). An image that cannot be fetched or built fails its cell; no cell is skipped.

The cells are split in PARTS disjoint parts, one test function each, so the candidate runs each part as a row of its own
(wrapper.e2e.distributions.linux.*). ``INVPW_CORE_WHEEL`` names the wheel of the core under test; without it the package installs the core it pins.
"""
import importlib.util
import json
import os
from pathlib import Path

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.timeout(1800)]

_SPEC = importlib.util.spec_from_file_location("linux_images_lab", Path(__file__).parents[1] / "ci" / "linux-images" / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)

PARTS = 6


def _starts(cell_id, tmp_path):
    binary = os.environ.get("INVPW_BINARY_PATH")
    assert binary and os.path.isfile(binary), "INVPW_BINARY_PATH names the engine under test"
    out = tmp_path / "result.json"
    lab.cell(cell_id, str(out), engine=os.path.dirname(os.path.abspath(binary)), seal=os.environ.get("INVISIBLE_SEAL_FILE"),
             core=os.environ.get("INVPW_CORE_WHEEL"))
    result = json.loads(out.read_text(encoding="utf-8"))
    errors = [f.get("error") for f in result["facts"] if f.get("browser") == "ours" and "launch" in f and not f["ok"]]
    assert lab.judge(result) == [], errors or result["tail"]


def _cells(number):
    """The parametrize mark of the cells of part `number` of PARTS."""
    cells = lab.part("%d/%d" % (number, PARTS))
    return pytest.mark.parametrize("cell_id", cells, ids=[lab.NAMES.get(c, c) for c in cells])


@_cells(1)
def test_the_engine_starts_in_part_1(cell_id, tmp_path):
    _starts(cell_id, tmp_path)


@_cells(2)
def test_the_engine_starts_in_part_2(cell_id, tmp_path):
    _starts(cell_id, tmp_path)


@_cells(3)
def test_the_engine_starts_in_part_3(cell_id, tmp_path):
    _starts(cell_id, tmp_path)


@_cells(4)
def test_the_engine_starts_in_part_4(cell_id, tmp_path):
    _starts(cell_id, tmp_path)


@_cells(5)
def test_the_engine_starts_in_part_5(cell_id, tmp_path):
    _starts(cell_id, tmp_path)


@_cells(6)
def test_the_engine_starts_in_part_6(cell_id, tmp_path):
    _starts(cell_id, tmp_path)
