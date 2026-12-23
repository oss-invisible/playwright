"""A list of test files that grows with the tests never goes on the command line of a program.

Windows takes at most 32767 characters of command line. The unit leg of tests.yml gave pytest one ``--ignore=`` for every file of its row: 508 files, 32699 characters before the program and its options,
and the leg ended with "Argument list too long" (exit 126) after its tests had all passed (run 51338208559, job 158607560289). The list goes in a file and the program
reads it (pytest: ``@file``, one argument to a line). This reads every workflow: a list printed by ``scripts/ci_verdict.py args`` may be expanded on a command line only
while every row it can be is short, and the list of the changed test files (scripts/ci_changed_tests.py), which has no bound, never.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_verdict  # noqa: E402

pytestmark = pytest.mark.unit

#: Below the 32767 of Windows by the room the fixed options and the paths of a run take, and by room to grow.
LIMIT = 20000
UNBOUNDED = None


def _length(suite_pattern: str) -> int:
    """The characters the longest row matching `suite_pattern` puts on a command line."""
    longest = 0
    required = ROOT / "ci" / "required-suites.json"
    rows = ci_verdict.load_required(required)
    found = [row for row in rows if re.fullmatch(suite_pattern, row["id"])]
    assert found, "no row of ci/required-suites.json matches %s" % suite_pattern
    for row in found:
        longest = max(longest, sum(len(name) + 3 for name in row.get("tests", [])))
    return longest


def offenders(text: str) -> list:
    """The command lines of one workflow that expand a list which can be too long."""
    code = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    files = {}  # file name -> [suite pattern, or UNBOUNDED]
    for line in code:
        made = re.search(r'ci_verdict\.py args .*--suite ("[^"]+"|\S+).*?> "\$RUNNER_TEMP/([^"]+)"', line)
        if made:
            suite = re.sub(r"\$SUITE_OS|\$\{\{[^}]*\}\}", "@", made.group(1).strip('"'))
            pattern = r"\w+".join(re.escape(part) for part in suite.split("@"))
            files.setdefault(made.group(2), []).append(pattern)
        if "ci_changed_tests.py" in line and "$RUNNER_TEMP/" in line:
            files.setdefault(re.search(r'\$RUNNER_TEMP/([^"]+)"', line).group(1), []).append(UNBOUNDED)
    arrays = {}  # array name -> the patterns of the lists it can hold
    for line in code:
        read = re.search(r'mapfile -t (\w+) <.*\$RUNNER_TEMP/([\w.]+)"', line)
        if read and read.group(2) in files:
            arrays.setdefault(read.group(1), []).extend(files[read.group(2)])
    looped = None
    for line in code:  # an array filled in a loop over one of these holds (part of) the same list
        loop = re.search(r'for \w+ in "\$\{(\w+)\[@\]\}"', line)
        if loop:
            looped = loop.group(1)
        grown = re.search(r"(\w+)\+=\(", line)
        if grown and looped in arrays:
            arrays.setdefault(grown.group(1), []).extend(arrays[looped])
    bad = []
    for line in code:
        for name, patterns in arrays.items():
            if '"${%s[@]}"' % name not in line or re.match(r"\s*(for|printf)\s", line):
                continue
            if any(p is UNBOUNDED or _length(p) >= LIMIT for p in patterns):
                bad.append(line.strip())
    return bad


def test_no_workflow_expands_a_list_that_can_be_too_long_for_a_command_line():
    found = {p.name: offenders(p.read_text(encoding="utf-8")) for p in sorted((ROOT / ".github" / "workflows").glob("*.yml"))}
    assert {name: lines for name, lines in found.items() if lines} == {}


@pytest.mark.parametrize("source, suite_os", [
    ('python scripts/ci_verdict.py args --suite "wrapper.unit.all.$SUITE_OS" --os "$SUITE_OS" > "$RUNNER_TEMP/a.txt"', "row of the unit suite"),
    ('python scripts/ci_changed_tests.py --base x | tr -d "\\r" > "$RUNNER_TEMP/a.txt"', "changed files"),
])
def test_the_list_of_every_file_on_a_command_line_is_refused(source, suite_os):
    lines = [source, 'mapfile -t ARGS < "$RUNNER_TEMP/a.txt"', 'for a in "${ARGS[@]}"; do IGNORE+=("--ignore=$a"); done',
             'python -m pytest "${ARGS[@]}" -q', 'python -m pytest tests/ "${IGNORE[@]}"']
    assert offenders("\n".join(lines)) == lines[-2:], suite_os


def test_a_short_row_may_stay_on_the_command_line():
    lines = ['python scripts/ci_verdict.py args --suite wrapper.e2e.fakeweb --os linux > "$RUNNER_TEMP/a.txt"',
             'mapfile -t ARGS < <(tr -d \'\\r\' < "$RUNNER_TEMP/a.txt")', 'python -m pytest "${ARGS[@]}"']
    assert offenders("\n".join(lines)) == []
