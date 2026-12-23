"""The engine under test starts in every cell of the Linux images suite (ci/linux-images): the distributions and the conditions of a container.

Each case builds the image of one cell, installs the package of this checkout with the core and the engine under test, and runs it next to the
official Firefox for Linux: two launches, a page, a canvas, a screenshot, a download, and nothing left behind. The expected outcome of a cell is
what the official Firefox does in it (lab.judge). An image that cannot be fetched or built fails its cell; no cell is skipped.

``LINUX_IMAGES_PART`` (``i/n``) runs part ``i`` of ``n`` (the rows wrapper.e2e.distributions.linux.*). ``INVPW_CORE_WHEEL`` names the wheel of the
core under test; without it the package installs the core it pins.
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

CELLS = lab.part(os.environ.get("LINUX_IMAGES_PART", "1/1"))


@pytest.mark.parametrize("cell_id", CELLS, ids=[lab.NAMES.get(c, c) for c in CELLS])
def test_the_engine_starts_on_the_distribution(cell_id, tmp_path):
    binary = os.environ.get("INVPW_BINARY_PATH")
    assert binary and os.path.isfile(binary), "INVPW_BINARY_PATH names the engine under test"
    out = tmp_path / "result.json"
    lab.cell(cell_id, str(out), engine=os.path.dirname(os.path.abspath(binary)), seal=os.environ.get("INVISIBLE_SEAL_FILE"),
             core=os.environ.get("INVPW_CORE_WHEEL"))
    result = json.loads(out.read_text(encoding="utf-8"))
    errors = [f.get("error") for f in result["facts"] if f.get("browser") == "ours" and "launch" in f and not f["ok"]]
    assert lab.judge(result) == [], errors or result["tail"]
