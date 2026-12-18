"""The comparison of two reports of the dual-stack matrix (scripts/compare_dualstack_reports.py) prints every reading that differs, and nothing for a report compared with itself."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import compare_dualstack_reports as compare  # noqa: E402

pytestmark = pytest.mark.unit


def report():
    return {
        "red": [],
        "cells": {
            "direct-cli46": {
                "readings_ours": {"tcp.dual": "ok/6/h2", "tcp.h3hint": "ok/6/h3", "dns.v6": "ok"},
                "readings_retail": {"tcp.dual": "ok/6/h2", "tcp.h3hint": "ok/6/h3", "dns.v6": "ok"},
                "references": ["retail"],
                "rows": [{"column": "tcp.dual", "signature": "ok/6/h2", "status": "same"}],
            },
            "direct-cli4": {
                "readings_ours": {"tcp.dual": "ok/4/h2"},
                "readings_retail": {"tcp.dual": "ok/4/h2"},
                "references": ["retail"],
                "rows": [],
            },
        },
    }


def write(folder: Path, name: str, data) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_a_report_compared_with_itself_prints_nothing_and_exits_zero(tmp_path, capsys):
    path = write(tmp_path, "dualstack-matrix-linux-1of8.json", report())
    assert compare.main([str(path), str(path)]) == 0
    assert capsys.readouterr().out == ""


def test_a_reading_that_changed_is_printed_with_its_cell_side_and_both_values(tmp_path, capsys):
    changed = report()
    changed["cells"]["direct-cli46"]["readings_ours"]["tcp.h3hint"] = "ok/4/h3"
    a = write(tmp_path / "main", "dualstack-matrix-linux-1of8.json", report())
    b = write(tmp_path / "branch", "dualstack-matrix-linux-1of8.json", changed)
    assert compare.main([str(a), str(b)]) == 1
    assert "direct-cli46 ours tcp.h3hint: ok/6/h3 -> ok/4/h3" in capsys.readouterr().out


def test_a_difference_in_an_allowed_column_is_listed_apart_and_does_not_fail(tmp_path, capsys):
    changed = report()
    changed["cells"]["direct-cli46"]["readings_ours"]["tcp.dual"] = "ok/4/h2"
    changed["cells"]["direct-cli46"]["readings_ours"]["he.control"] = "ok"
    a = write(tmp_path / "main", "dualstack-matrix-linux-1of8.json", report())
    b = write(tmp_path / "branch", "dualstack-matrix-linux-1of8.json", changed)
    assert compare.main([str(a), str(b), "--allowed", "tcp.dual", "he.control"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("allowed (tcp.dual, he.control):")
    assert "direct-cli46 ours tcp.dual: ok/6/h2 -> ok/4/h2" in out
    assert "direct-cli46 ours he.control: only in the branch (ok)" in out


def test_a_difference_outside_the_allowed_columns_fails_though_another_is_allowed(tmp_path, capsys):
    changed = report()
    changed["cells"]["direct-cli46"]["readings_retail"]["dns.v6"] = "red"
    changed["cells"]["direct-cli46"]["readings_ours"]["tcp.dual"] = "ok/4/h2"
    a = write(tmp_path / "main", "dualstack-matrix-linux-1of8.json", report())
    b = write(tmp_path / "branch", "dualstack-matrix-linux-1of8.json", changed)
    assert compare.main([str(a), str(b), "--allowed", "tcp.dual"]) == 1
    out = capsys.readouterr().out
    assert "direct-cli46 retail dns.v6: ok -> red" in out.split("allowed (")[0]


def test_a_verdict_row_a_red_entry_and_a_missing_cell_are_differences(tmp_path, capsys):
    changed = copy.deepcopy(report())
    changed["red"] = ["direct-cli4: something broke"]
    changed["cells"]["direct-cli46"]["rows"] = []
    del changed["cells"]["direct-cli4"]
    a = write(tmp_path / "main", "dualstack-matrix-linux-1of8.json", report())
    b = write(tmp_path / "branch", "dualstack-matrix-linux-1of8.json", changed)
    assert compare.main([str(a), str(b)]) == 1
    out = capsys.readouterr().out
    assert "direct-cli46 verdict row tcp.dual | ok/6/h2 | same: only in main" in out
    assert "red: direct-cli4: something broke only in the branch" in out
    assert "cell direct-cli4: only in main" in out


def test_two_folders_are_paired_by_the_name_of_their_reports_at_any_depth_and_an_unpaired_file_is_a_difference(tmp_path, capsys):
    write(tmp_path / "main" / "part-1", "dualstack-matrix-linux-1of8.json", report())
    write(tmp_path / "main" / "part-2", "dualstack-matrix-linux-2of8.json", report())
    write(tmp_path / "branch", "dualstack-matrix-linux-1of8.json", report())
    assert compare.main([str(tmp_path / "main"), str(tmp_path / "branch")]) == 1
    assert "report dualstack-matrix-linux-2of8.json: only in main" in capsys.readouterr().out


def test_a_file_that_is_not_a_report_is_a_usage_error(tmp_path, capsys):
    bad = write(tmp_path, "dualstack-matrix-linux-1of8.json", {"nothing": 1})
    assert compare.main([str(bad), str(bad)]) == 2
    assert "no \"cells\" object" in capsys.readouterr().err
