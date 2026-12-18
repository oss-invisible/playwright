"""Prove that the netsh text saved by the lab of ``cli4`` does not replace the one saved by the dual-stack lab.
It lives in a file that imports only the lab, because the regression registry runs it on the code from before its fix, where the other helpers of this folder are newer than that lab.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_lab as lab  # noqa: E402

pytestmark = pytest.mark.unit


def test_the_netsh_text_of_the_lab_of_cli4_does_not_replace_the_one_of_the_dual_stack_lab(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(lab.REPORT_DIR_VARIABLE, str(tmp_path))
    lab.WindowsLab()._save_netsh("before", "dual\n")
    lab.WindowsLab(label="cli4")._save_netsh("before", "cli4\n")
    assert (tmp_path / "netsh-requestq-before.txt").read_text(encoding="utf-8") == "dual\n" and (tmp_path / "netsh-requestq-before-cli4.txt").read_text(encoding="utf-8") == "cli4\n"
