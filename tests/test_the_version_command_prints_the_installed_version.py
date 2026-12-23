"""`python -m invisible_playwright version` prints the version of the package that runs.

The first releases printed 0.1.0 whatever was installed (oss-invisible/playwright#24). The expected number is the one
the tree declares in pyproject.toml, which is what a user who installs it gets.
"""
from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.unit
def test_the_version_command_prints_the_version_of_the_package():
    declared = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    out = subprocess.run([sys.executable, "-m", "invisible_playwright", "version"],
                         capture_output=True, text=True, check=True).stdout
    assert ["invisible_playwright", declared] in [line.split() for line in out.splitlines()], out
