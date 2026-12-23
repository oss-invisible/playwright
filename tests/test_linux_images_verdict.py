"""The verdict of the Linux images suite (ci/linux-images): the outcome of a cell is what the official Firefox does in the same container."""
import importlib.util
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("linux_images_lab", Path(__file__).parents[1] / "ci" / "linux-images" / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)

ADVICE = "RuntimeError: missing libraries: libgtk-3.so.0\n  Install what the browser needs: sudo apt-get install -y libgtk-3-0"


def cell(ours=True, ref=True, error="", processes=(), files=(), done=True, pip=0):
    facts = [{"env": True, "pip": {"rc": pip}, "fetch": {"rc": 0}}]
    for browser, ok in (("ref-headless", ref), ("ours", ours)):
        facts += [{"browser": browser, "launch": n, "ok": ok, "error": "" if ok else error} for n in (1, 2)]
    facts.append({"browser": "ours", "leftovers": True, "processes": list(processes), "files": list(files)})
    return {"cell": "c", "exit": 0, "facts": facts + ([{"done": True}] if done else [])}


@pytest.mark.parametrize("result", [cell(), cell(ref=False), cell(ours=False, ref=False, error=ADVICE)])
def test_a_green_cell(result):
    assert lab.judge(result) == []


@pytest.mark.parametrize("result", [
    cell(ours=False, error=ADVICE),                            # the official one works: an advice is not enough
    cell(ours=False, ref=False, error="TargetClosedError"),    # neither works and ours does not say why
    cell(processes=["firefox"]),
    cell(files=["/tmp/x"]),
    cell(done=False),
    cell(pip=1),
])
def test_a_red_cell(result):
    assert lab.judge(result)


@pytest.mark.parametrize("name", ["pr", "all"])
def test_the_list_of_cells_is_at_its_floor(name):
    assert len(lab.chosen(name)) >= lab.FLOORS[name]


def test_a_cell_without_a_result_is_red(tmp_path, capsys):
    assert lab.verdict("pr", str(tmp_path)) == 1
    assert "RED cond.pair-01: no result" in capsys.readouterr().out


def test_the_parts_are_disjoint_and_hold_every_cell():
    parts = [lab.part("%d/6" % i) for i in range(1, 7)]
    assert sorted(sum(parts, [])) == lab.chosen("all")
    assert [len(p) for p in parts] == [10, 9, 9, 9, 9, 9]


def test_a_part_outside_the_count_is_refused():
    for spec in ("0/6", "7/6", "1", "a/6"):
        with pytest.raises(ValueError, match="LINUX_IMAGES_PART"):
            lab.part(spec)
