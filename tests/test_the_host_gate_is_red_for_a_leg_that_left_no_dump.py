"""`ci_host_gate.py compare` judges every leg that owes a dump: a leg that left
no artifact is compared with no one, and passed in silence."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import ci_host_gate as gate  # noqa: E402

LEGS = ["linux-x86_64", "win-x86_64"]


def folders(tmp_path, legs):
    dumps, ref = tmp_path / "dumps", tmp_path / "ref"
    dumps.mkdir()
    ref.mkdir()
    for dpr in gate.DPRS:
        (ref / ("dpr%s.json" % dpr)).write_text(json.dumps({"items": {}}), encoding="utf-8")
        for leg in legs:
            for seed in gate.SEEDS:
                (dumps / ("%s_dpr%s_seed%d.json" % (leg, dpr, seed))).write_text(json.dumps(
                    {"leg": leg, "dpr": dpr, "seed": seed, "result": {"format": gate.FORMAT, "items": {}, "noise": {}}}),
                    encoding="utf-8")
    return str(dumps), str(ref)


def run(tmp_path, legs, argv, capsys):
    dumps, ref = folders(tmp_path, legs)
    with mock.patch.object(gate, "load_exceptions", lambda: {}), mock.patch.object(gate, "INVARIANTS", ()):
        rc = gate.main(["compare", dumps, "--reference", ref, *argv])
    return rc, [line for line in capsys.readouterr().out.splitlines() if line.startswith("FAIL legs")]


@pytest.mark.parametrize("found, expected_lines", [
    (LEGS, []),
    (["win-x86_64"], ["FAIL legs: no dump of the expected leg linux-x86_64"]),
    (LEGS + ["mac-arm64"], ["FAIL legs: a dump of the leg mac-arm64, which is not expected"]),
])
def test_the_legs_with_a_dump_are_the_expected_ones(tmp_path, capsys, monkeypatch, found, expected_lines):
    monkeypatch.delenv("HOST_GATE_LEGS", raising=False)
    rc, lines = run(tmp_path, found, ["--legs", *LEGS], capsys)
    assert lines == expected_lines
    assert rc == (1 if expected_lines else 0)


def test_the_expected_legs_come_from_the_environment_too(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("HOST_GATE_LEGS", " ".join(LEGS))
    rc, lines = run(tmp_path, ["win-x86_64"], [], capsys)
    assert rc == 1 and lines == ["FAIL legs: no dump of the expected leg linux-x86_64"]


def test_compare_without_the_expected_legs_is_refused(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("HOST_GATE_LEGS", raising=False)
    with pytest.raises(SystemExit) as refused:
        run(tmp_path, LEGS, [], capsys)
    assert refused.value.code == 2
    assert "--legs or HOST_GATE_LEGS" in capsys.readouterr().err
