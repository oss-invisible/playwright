"""A branch of probe/**, proof/**, study/**, caccia/**, tmp/**, retail/** or e<N>/** (the work of an engine that is not out yet) starts no round on
its pushes, and no pull request from one goes without a round."""
from __future__ import annotations

import fnmatch
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
#: The names with no round, by their first folder. The number of an engine is never written: e78/** was, and the branches of the 80 ran two whole rounds
#: against the published engine, red by construction.
SCRATCH = ("probe", "proof", "study", "caccia", "tmp", "retail", "e[0-9]+")
NO_ROUND = ("probe/x", "proof/x", "study/x/y", "caccia/x", "tmp/x", "retail/x", "e78/x", "e80/wrapper-162", "e100/x")
A_ROUND = ("r80/x", "fix/x", "feat/e80", "e80x/y", "ex/80", "e80")
#: What a pull request into a release line is refused for, as the shell reads it: nothing more and nothing less.
REFUSED = ["probe/*", "proof/*", "study/*", "caccia/*", "tmp/*", "retail/*", "e[0-9]/*", "e[0-9][0-9]/*", "e[0-9][0-9][0-9]/*"]


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def ignored_branches(text: str) -> list[str]:
    found = re.search(r"^  push:\n(?:    #.*\n)*    branches-ignore: \[(.*)\]$", text, re.MULTILINE)
    return [x.strip().strip("'\"") for x in found.group(1).split(",")] if found else []


def filtered(pattern: str, branch: str) -> bool:
    """Does a branch filter of GitHub take this name? ``**`` is anything, ``*`` anything but a slash, ``[0-9]+`` what it is in a regular expression."""
    parts = re.split(r"(\*\*|\*|\[0-9\]\+)", pattern)
    return re.fullmatch("".join({"**": ".*", "*": "[^/]*", "[0-9]+": "[0-9]+"}.get(part, re.escape(part)) for part in parts), branch) is not None


def test_branch_round_ignores_the_scratch_branches_and_no_real_branch():
    ignored = ignored_branches(_text("branch.yml"))
    assert ignored == ["main", "gh-readonly-queue/**", "release/**", *[f"{p}/**" for p in SCRATCH], "engine/**"]
    assert [name for name in NO_ROUND if not any(filtered(pattern, name) for pattern in ignored)] == []
    assert [name for name in A_ROUND if any(filtered(pattern, name) for pattern in ignored)] == []


def test_a_pull_request_into_main_has_its_own_round():
    assert re.search(r"^  pull_request:\n    branches: \[main, 'release/\*\*'\]$", _text("tests.yml"), re.MULTILINE)
    # the e2e of a pull request is the one tests.yml calls
    assert re.search(r"^    uses: \./\.github/workflows/e2e\.yml$", _text("tests.yml"), re.MULTILINE)


def refuses_the_scratch_branches(text: str) -> bool:
    on = re.search(r"^  pull_request:\n    branches: \['release/\*\*'\]$", text, re.MULTILINE)
    case = re.search(r"^ +(\S+)\)\n +echo .*\n +exit 1$", text, re.MULTILINE)
    globs = case.group(1).split("|") if case else []
    # the `*` of a shell pattern takes a slash too, as the one of fnmatch
    return bool(on and case) and globs == REFUSED and all(any(fnmatch.fnmatchcase(name, glob) for glob in globs) for name in NO_ROUND) \
        and not any(fnmatch.fnmatchcase(name, glob) for name in A_ROUND for glob in globs)


def test_a_pull_request_into_a_release_line_from_a_scratch_branch_is_refused():
    text = _text("scratch-branches.yml")
    assert refuses_the_scratch_branches(text)
    assert "HEAD: ${{ github.head_ref }}" in text
    for broken in (text.replace("|study/*", ""), text.replace("|caccia/*", ""), text.replace("|e[0-9][0-9]/*", ""), text.replace("exit 1", "exit 0"),
                   text.replace("['release/**']", "[main]")):
        assert not refuses_the_scratch_branches(broken)
