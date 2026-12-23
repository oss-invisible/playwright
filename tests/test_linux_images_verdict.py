"""The verdict of the Linux images suite (ci/linux-images): the outcome of a cell is what the official Firefox does in the same container."""
import importlib.util
import json
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location("linux_images_lab", Path(__file__).parents[1] / "ci" / "linux-images" / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)

ADVICE = "RuntimeError: missing libraries: libgtk-3.so.0\n  Install what the browser needs: sudo apt-get install -y libgtk-3-0"


def cell(ours=True, ref=True, error="", processes=(), files=(), done=True, pip=0, name="debian-12.deps", avc1=False, libavcodec=False, major=78, plays=True):
    facts = [{"env": True, "pip": {"rc": pip}, "fetch": {"rc": 0}}]
    for browser, ok in (("ref-headless", ref), ("ours", ours)):
        facts += [{"browser": browser, "launch": n, "ok": ok, "error": "" if ok else error} for n in (1, 2)]
    if ours and avc1 is not None:
        facts.append({"browser": "ours", "avc1_encoder": avc1, "libavcodec": libavcodec})
    if ours and plays is not None:
        facts.append({"browser": "ours", "engine_major": major, "h264_aac_plays": plays})
    facts.append({"browser": "ours", "leftovers": True, "processes": list(processes), "files": list(files)})
    return {"cell": name, "exit": 0, "facts": facts + ([{"done": True}] if done else [])}


BARE = "debian-12.bare"  # no libraries: the official Firefox does not open
CLOSED = "cond.pair-02"  # a condition the official Firefox does not open in


@pytest.mark.parametrize("result", [
    cell(),
    cell(avc1=True, libavcodec=True),
    cell(ref=False, name=BARE),
    cell(major=77, plays=False),                               # an engine without its own decoders
    cell(ours=False, ref=False, error=ADVICE, name=BARE),
    cell(ours=False, ref=False, error=ADVICE, name=CLOSED),
    cell(ours=False, ref=False, error="Install what the browser needs: apt-get install xvfb (Xvfb was not found)", name=BARE),
    cell(ours=False, ref=False, error="the browser cannot run on this system: it uses musl", name=BARE),
])
def test_a_green_cell(result):
    assert lab.judge(result) == []


@pytest.mark.parametrize("result", [
    cell(ours=False, error=ADVICE),                            # the official one works: an advice is not enough
    cell(ours=False, ref=False, error="TargetClosedError", name=BARE),    # neither works and ours does not say why
    cell(ours=False, ref=False, error="Install what the browser needs: ", name=BARE),  # nothing named
    cell(ref=False),                                           # the official one stops opening where it is expected to
    cell(name=BARE),                                           # and starts to where it is declared not to
    cell(name=CLOSED),
    cell(processes=["firefox"]),
    cell(files=["/tmp/x"]),
    cell(done=False),
    cell(pip=1),
    cell(avc1=True),                                           # the declared H.264 difference is gone where it is declared
    cell(libavcodec=True),                                     # and shows where it is not
    cell(avc1=None),                                           # no reading at all
    cell(plays=False),                                         # H.264 does not play on an engine that brings its decoders
    cell(plays=None),                                          # no reading at all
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
        with pytest.raises(ValueError, match="part"):
            lab.part(spec)


def test_each_row_of_the_candidate_names_the_cells_of_its_part():
    rows = {r["id"]: r for r in json.loads((Path(__file__).parents[1] / "ci" / "required-suites.json").read_text(encoding="utf-8"))}
    test = "tests/test_the_engine_starts_on_linux_distributions_e2e.py::test_the_engine_starts_in_part_%d"
    for i in range(1, 7):
        assert rows["wrapper.e2e.distributions.linux.%d" % i]["tests"] == [test % i]


def test_every_declared_cell_exists():
    assert lab.REF_DOES_NOT_OPEN <= set(lab.chosen("all"))


def test_a_diagnosis_leaves_no_file_of_its_own(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("linux_images_probe", Path(__file__).parents[1] / "ci" / "linux-images" / "probe.py")
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    monkeypatch.setattr(probe, "files", lambda: {str(p) for p in tmp_path.rglob("*")})
    (tmp_path / "of_the_product").mkdir()

    def diagnose():
        (tmp_path / "profile").mkdir()
        (tmp_path / "profile" / "prefs.js").write_text("x")
        return "told"

    assert probe.without_traces(diagnose) == "told"
    assert [p.name for p in tmp_path.iterdir()] == ["of_the_product"]
