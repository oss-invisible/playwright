"""The engine under test starts on the Linux distributions whose system libraries are the oldest we meet.

Debian 11 has the oldest libstdc++ of the images of ci/linux-images (the engine once asked it for a newer one), and RHEL 9 the Pango that
crashes GTK on a fontconfig configuration with no font. Each case builds the image of one distribution, installs the package of this checkout
with the core and the engine under test, and runs it next to the official Firefox for Linux: two launches, a page, a canvas, a screenshot, a
download, and nothing left behind.
"""
import importlib.util
import json
import os
from pathlib import Path

import invisible_core
import pytest

pytestmark = pytest.mark.e2e

_SPEC = importlib.util.spec_from_file_location("linux_images_lab", Path(__file__).parents[1] / "ci" / "linux-images" / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)


@pytest.mark.parametrize("cell_id", ["python-3.11-bullseye.deps", "almalinux-9.deps"], ids=["debian-11", "rhel-9"])
def test_the_engine_starts_on_the_distribution(cell_id, tmp_path):
    binary = os.environ.get("INVPW_BINARY_PATH")
    assert binary and os.path.isfile(binary), "INVPW_BINARY_PATH names the engine under test"
    out = tmp_path / "result.json"
    lab.cell(cell_id, str(out), engine=os.path.dirname(os.path.abspath(binary)), seal=os.environ.get("INVISIBLE_SEAL_FILE"),
             core=os.path.dirname(invisible_core.__file__))
    result = json.loads(out.read_text(encoding="utf-8"))
    errors = [f.get("error") for f in result["facts"] if f.get("browser") == "ours" and "launch" in f]
    assert lab.launches(result["facts"], "ours"), errors or result["tail"]
    assert lab.judge(result) == []
