"""The round of a line compares its ledger with the index (`scripts/release_line.py covered`, the build job of tests.yml).

publish.yml refuses a PUBLISHED.json that misses a version the index serves, and it asks when the browser of the release is
already public. The same gap is red in the round of the line, where it costs a merge and nothing is public yet.
"""
from __future__ import annotations

import importlib.util
import io
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("release_line", ROOT / "scripts" / "release_line.py")
rl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rl)

SERVED = ["77.66.0", "79.67.0"]


def test_the_round_of_a_line_compares_its_ledger_with_the_index():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    build = re.search(r"^  build:\n(.*?)(?=^  [a-z0-9-]+:\n)", workflow, re.M | re.S).group(1)
    assert "if: startsWith(github.ref, 'refs/heads/engine/')" in build
    assert "run: python scripts/release_line.py covered\n" in build


def _covered(tmp_path, monkeypatch, recorded: list, answer) -> int:
    """`covered` in a tree with these versions in its ledger, against an index that gives `answer` (the releases, or an error)."""
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "invisible-playwright"\n', encoding="utf-8")
    (tmp_path / "PUBLISHED.json").write_text(json.dumps({"released": [{"version": v} for v in recorded]}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rl, "PAUSE", 0)

    def urlopen(url, timeout):
        assert url == "https://pypi.org/pypi/invisible-playwright/json"
        if isinstance(answer, Exception):
            raise answer
        return io.BytesIO(json.dumps({"releases": {v: [] for v in answer}}).encode())

    monkeypatch.setattr(rl.urllib.request, "urlopen", urlopen)
    return rl.main(["covered"])


def test_a_version_the_index_serves_and_the_ledger_lacks_is_red(tmp_path, monkeypatch, capsys):
    assert _covered(tmp_path, monkeypatch, ["77.66.0"], SERVED) == 1
    assert "serves invisible-playwright 79.67.0 and PUBLISHED.json does not record it" in capsys.readouterr().out


def test_a_ledger_with_every_version_of_the_index_is_green(tmp_path, monkeypatch):
    assert _covered(tmp_path, monkeypatch, SERVED, SERVED) == 0


@pytest.mark.parametrize("answer", [OSError("cut"), []], ids=["not answered", "no releases"])
def test_an_index_that_was_not_read_is_red(tmp_path, monkeypatch, capsys, answer):
    assert _covered(tmp_path, monkeypatch, SERVED, answer) == 1
    assert "were not read from the index after 4 tries" in capsys.readouterr().out
