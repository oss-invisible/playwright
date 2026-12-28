"""What builds the files that are published takes its tools from a hashed lock of the tree, and so does the follow of the core.

A job that runs `python -m build` makes the files a release uploads. A tool it takes from the index without a hash runs in that job, and can put anything
in them. An isolated build is such a way too: it fetches the build backend by itself. So the job installs ci/py-lock/release.txt and builds without
isolation. core-follow.yml holds a token that writes to the repository, so what it installs comes from a lock as well.
"""
from __future__ import annotations

import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_py_lock  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
BUILDS = re.compile(r"(?<![\w-])python3? -m build(?![\w-])")
FROM_A_LOCK = re.compile(r"pip install --require-hashes -r ci/py-lock/[\w.-]+\.txt$")
TOOLS = "python scripts/release_lock.py install"
THE_BUILDERS = [("release-pr.yml", "build"), ("tests.yml", "build")]


def commands(text: str) -> list[str]:
    """The lines of `text` that are not comments."""
    return [line.strip() for line in text.splitlines() if not line.strip().startswith("#")]


def jobs(name: str) -> dict[str, str]:
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    body = text.split("\njobs:\n", 1)[1]
    return {match.group(1): match.group(0) for match in re.finditer(r"(?ms)^  ([A-Za-z0-9_-]+):[ ]*\n.*?(?=^  [A-Za-z0-9_-]+:[ ]*\n|\Z)", body)}


def builders() -> dict[tuple[str, str], str]:
    return {(path.name, job): body for path in sorted(WORKFLOWS.glob("*.yml")) for job, body in jobs(path.name).items()
            if any(BUILDS.search(line) for line in commands(body))}


def faults(body: str) -> list[str]:
    lines, out, installed = commands(body), [], False
    for line in lines:
        installed = installed or line.endswith(TOOLS)
        if "pip install" in line and not FROM_A_LOCK.search(line):
            out.append("installs outside a lock: " + line)
        if BUILDS.search(line):
            if "--no-isolation" not in line:
                out.append("builds isolated, so the backend comes from the index: " + line)
            if not installed:
                out.append("builds before the lock of the tools is installed: " + line)
    return out


def test_the_jobs_that_build_the_package_are_the_ones_judged_here():
    assert sorted(builders()) == THE_BUILDERS


@pytest.mark.parametrize("where", THE_BUILDERS, ids=["release-pr", "tests"])
def test_a_job_that_builds_the_package_takes_its_tools_from_the_lock(where):
    assert faults(builders()[where]) == []


@pytest.mark.parametrize("steps, said", [
    ("- run: python scripts/release_lock.py install\n- run: python -m pip install --upgrade pip build twine\n- run: python -m build --no-isolation", "outside a lock"),
    ("- run: python scripts/release_lock.py install\n- run: python -m build", "builds isolated"),
    ("- run: python -m build --no-isolation\n- run: python scripts/release_lock.py install", "before the lock"),
    ("- run: python -m build --no-isolation", "before the lock"),
], ids=["tools-from-the-index", "an-isolated-build", "the-lock-after-the-build", "no-lock"])
def test_a_build_that_takes_a_tool_from_the_index_is_caught(steps, said):
    found = faults(steps)
    assert len(found) == 1 and said in found[0], found


def test_the_release_lock_holds_every_tool_of_a_build():
    locked = {ci_py_lock.norm(name) for name, _, _, _ in ci_py_lock.parse_lock((ROOT / "ci" / "py-lock" / "release.txt").read_text(encoding="utf-8"))}
    backend = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["build-system"]["requires"]
    assert {ci_py_lock.base_name(requirement) for requirement in backend} | {"build", "twine"} <= locked


def test_the_follow_of_the_core_takes_its_tools_from_a_lock():
    asked = [line for line in commands((WORKFLOWS / "core-follow.yml").read_text(encoding="utf-8")) if "pip install" in line]
    assert len(asked) == 2 and all(FROM_A_LOCK.search(line) for line in asked), asked
    locked = {ci_py_lock.norm(name) for name, _, _, _ in
              ci_py_lock.parse_lock((ROOT / "ci" / "py-lock" / "gate.txt").read_text(encoding="utf-8"))}
    assert {"uv", "packaging"} <= locked
