"""Every file of every row of ``ci/required-suites.json`` is run, on every OS of the row, by the branch round (``e2e.yml`` and ``tests.yml``): no list of exceptions.

The hole (run 50685517722, branch lab77/connect80-https-rr at 5e9ffc6e). The test of an http page in a CONNECT to its origin was added to the row ``wrapper.e2e.doh``, and every check of the repository was green:
``test_the_e2e_suite_is_accounted_for.py`` takes the files of the rows against the e2e tests the collection finds, ``test_every_exact_row_collects_its_minimum.py`` the minimum of a row against what a ``--collect-only``
finds. Neither reads a workflow. The candidate runs a row whole, but the branch round ran some rows by the NAMES of their files and others not at all: the file nobody named was counted and never run (in run
51421661007 two new e2e did not start, with no red), and the first round of the row whole was the candidate's.

What is checked. A file of a row is run on an OS by a job of ``e2e.yml`` or ``tests.yml`` on that OS when the job names the file in a line that is not a comment (``--ignore`` and ``--deselect`` name a file they do
not run), or takes the files of the row from the row (``--suite <row>``; ``--suite`` with ``${{ matrix.suite }}`` takes the rows of the matrix of the job, a row split in ``of`` parts only when every part is in the
matrix). A new file of a row that a job takes from the row runs without a change to a workflow. The name of the test function still says "declared debt": the registry knows it by that name; the debt is gone.

Known-bad inputs, on workflows and rows written in this file: a second file no step names; the same file only in a comment or only in ``--ignore``; a file run on the other OS only; a row split in parts with one
part missing from the matrix (all red); a row taken whole by a step or by the parts of a matrix (green). And the real rows against the real workflow without the jobs that take the rows: the files they alone run
are red by name.

Also held here: ``scripts/ci_row_part.py``, which splits a row in parts for the matrix (each file in one part, no empty part) and judges the row over the junits of its
parts (a failed or skipped test, too few tests, no junit at all: red).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
REQUIRED = ROOT / "ci" / "required-suites.json"
WORKFLOWS = (ROOT / ".github" / "workflows" / "e2e.yml", ROOT / ".github" / "workflows" / "tests.yml")
CONNECT_FILE = "tests/test_an_http_page_in_a_connect_to_the_origin_reads_as_retail_in_the_absolute_form_when_the_origin_has_an_https_record_e2e.py"

HOW = ("how to fix: add the row (or its parts) to the matrix of the job e2e-rows / e2e-rows-windows of .github/workflows/e2e.yml, which takes the files from the row "
       "(scripts/ci_row_part.py), or name the file in a step of a job on that OS")
RULE = ("rule: a file counted in a row (ci/required-suites.json, its fragment) that no job of the branch round runs on an OS of the row is a test nobody ran before the candidate "
        "(runs 50685517722 and 51421661007)")

_ENTRY = re.compile(r"tests/[A-Za-z0-9_/]+\.py")
_SUITE = re.compile(r'--suite[ =]+("[^"\n]*"|\S+)')
_JOB = re.compile(r"^  ([\w-]+):\s*$")
_INCLUDE = re.compile(r"^\s*- \{(.*)\}\s*$", re.M)


def jobs_of(workflow_text: str) -> list:
    """The body of each job under ``jobs:``, without the comment lines: a comment that names a file runs nothing."""
    lines = workflow_text.splitlines()
    start = next((n for n, line in enumerate(lines) if re.match(r"^jobs:\s*$", line)), len(lines))
    heads = [n for n in range(start + 1, len(lines)) if _JOB.match(lines[n])]
    ends = heads[1:] + [len(lines)]
    return ["\n".join(line for line in lines[a:b] if not line.lstrip().startswith("#")) for a, b in zip(heads, ends)]


def oses_of(body: str) -> set:
    on = re.search(r"^    runs-on:(.*)$", body, re.M)
    text = on.group(1) if on else ""
    if "matrix" in text:
        text = body
    return {name for name, word in (("linux", "ubuntu-"), ("windows", "windows-")) if word in text}


def matrix_rows(body: str) -> dict:
    """{row: the parts the matrix of the job has of it}, for the ``- { suite: ..., part: i, of: n }`` lines; a line with no part is the row whole."""
    found: dict = {}
    for inside in _INCLUDE.findall(body):
        fields = dict(re.findall(r"(\w+): *([^,]+?) *(?:,|$)", inside))
        if "suite" in fields:
            found.setdefault(fields["suite"], []).append((int(fields.get("part", 1)), int(fields.get("of", 1))))
    return found


def rows_taken_whole(body: str, os_name: str) -> set:
    taken = set()
    for value in _SUITE.findall(body):
        value = value.strip('"').replace("$SUITE_OS", os_name)
        if value == "$" + "{{" or value.startswith("$" + "{{ matrix.suite"):
            for suite, parts in matrix_rows(body).items():
                of = {n for _i, n in parts}
                if len(of) == 1 and sorted(i for i, _n in parts) == list(range(1, of.pop() + 1)):
                    taken.add(suite)
            continue
        if "matrix.part" in value:
            listed = re.search(r"^ +part: *\[([0-9, ]+)\]", body, re.M)
            taken.update(re.sub(r"\$\{\{ *matrix\.part *\}\}", n.strip(), value) for n in (listed.group(1).split(",") if listed else []))
            continue
        taken.add(value)
    return taken


def files_of(row: dict) -> list:
    return sorted({entry.split("::")[0] for entry in row.get("tests", [])})


def problems(rows: list, workflow_texts: list) -> list:
    by_id = {row["id"]: row for row in rows}
    run = {"linux": set(), "windows": set()}
    for text in workflow_texts:
        for body in jobs_of(text):
            for os_name in oses_of(body):
                run[os_name].update(_ENTRY.findall(re.sub(r"--(?:ignore|deselect)[= ]\S+", "", body)))
                for suite in rows_taken_whole(body, os_name):
                    if suite in by_id:
                        run[os_name].update(files_of(by_id[suite]))
    return ["%s on %s: the file %s is counted in the row and no job of e2e.yml or tests.yml runs it\n    %s\n    %s" % (row["id"], os_name, file, HOW, RULE)
            for row in rows for os_name in row["os"] for file in files_of(row) if file not in run[os_name]]


def _rows() -> list:
    return json.loads(REQUIRED.read_text(encoding="utf-8"))


def _workflows() -> list:
    return [path.read_text(encoding="utf-8") for path in WORKFLOWS]


def test_every_file_of_a_row_that_e2e_yml_runs_by_name_is_named_in_a_step_or_is_a_declared_debt():
    found = problems(_rows(), _workflows())
    assert not found, "%d file(s) counted and not run by the branch round:\n  %s" % (len(found), "\n  ".join(found))


def test_the_rows_the_branch_round_took_only_in_part_or_not_at_all_are_run_whole():
    """wrapper.e2e.doh, doh_native, stock_twin.* and host_floor: the rows that had files only the candidate ran."""
    late = ("wrapper.e2e.doh", "wrapper.e2e.doh_native", "wrapper.e2e.stock_twin.", "wrapper.e2e.host_floor")
    rows = [row for row in _rows() if row["id"].startswith(late)]
    assert {row["id"] for row in rows} >= {"wrapper.e2e.doh", "wrapper.e2e.doh_native", "wrapper.e2e.host_floor"}, rows
    assert not problems(rows, _workflows()), problems(rows, _workflows())


ROW = {"id": "wrapper.e2e.doh", "os": ["linux"], "tests": ["tests/a_e2e.py", "tests/b_e2e.py::test_one"]}
HEAD = "jobs:\n  j:\n    runs-on: ubuntu-24.04\n    steps:\n"
RUN_A = HEAD + "      - run: python -m pytest tests/a_e2e.py -m e2e\n"
TAKE = "      - run: python scripts/ci_row_part.py args --suite \"${{ matrix.suite }}\" --part ${{ matrix.part }}\n"


def _matrix(parts: list, of: int) -> str:
    lines = "".join("          - { suite: wrapper.e2e.doh, part: %d, of: %d }\n" % (i, of) for i in parts)
    return "jobs:\n  j:\n    runs-on: ubuntu-24.04\n    strategy:\n      matrix:\n        include:\n" + lines + "    steps:\n" + TAKE


@pytest.mark.parametrize(
    "rows, workflow, expected",
    [
        pytest.param([ROW], RUN_A, ["tests/b_e2e.py"], id="a-second-file-no-step-names-is-red"),
        pytest.param([ROW], RUN_A + "      # tests/b_e2e.py runs somewhere else\n", ["tests/b_e2e.py"], id="a-file-named-only-in-a-comment-is-red"),
        pytest.param([ROW], RUN_A + "      - run: pytest --ignore=tests/b_e2e.py\n", ["tests/b_e2e.py"], id="a-file-only-ignored-is-red"),
        pytest.param([dict(ROW, os=["linux", "windows"])], RUN_A + "      - run: pytest tests/b_e2e.py\n", ["tests/a_e2e.py", "tests/b_e2e.py"], id="a-file-run-on-the-other-os-only-is-red"),
        pytest.param([ROW], HEAD + "      - run: echo\n", ["tests/a_e2e.py", "tests/b_e2e.py"], id="a-row-no-step-runs-is-red"),
        pytest.param([ROW], _matrix([1], 2), ["tests/a_e2e.py", "tests/b_e2e.py"], id="a-matrix-with-a-part-missing-is-red"),
        pytest.param([ROW], _matrix([1, 2], 2), [], id="a-matrix-with-every-part-takes-the-row"),
        pytest.param([ROW], RUN_A + "      - run: pytest tests/b_e2e.py::test_one\n", [], id="a-file-named-by-a-step-is-green"),
        pytest.param([ROW], RUN_A + "      - run: python scripts/ci_verdict.py args --suite wrapper.e2e.doh --os linux\n", [], id="a-row-taken-from-the-row-is-green"),
    ],
)
def test_known_bad_and_green_inputs(rows, workflow, expected):
    found = problems(rows, [workflow])
    assert len(found) == len(expected) and all(any(("file %s is" % f) in line for line in found) for f in expected), found


def test_the_real_rows_against_the_workflow_without_the_jobs_that_take_the_rows_name_the_files_nobody_names():
    """The state of the branch before the jobs e2e-rows: the files of wrapper.e2e.doh, doh_native, stock_twin.* and host_floor that no step named."""
    e2e, tests = _workflows()
    start = e2e.index("\n  e2e-rows:\n")
    end = e2e.index("\n  e2e-fakeweb:\n")
    found = problems(_rows(), [e2e[:start] + e2e[end:], tests])
    named = {line.split(" the file ")[1].split()[0] for line in found}
    assert "tests/test_a_windows_host_below_the_declared_builds_opens_a_page_e2e.py" in named and "tests/test_the_zone_follows_the_exit_against_retail_e2e.py" in named, found
    assert CONNECT_FILE in e2e, "the step that runs the file of the CONNECT is gone from e2e.yml"


def test_the_parts_of_a_row_hold_each_file_once_with_the_heavy_ones_apart():
    import ci_row_part
    entries = ["tests/a.py", "tests/b.py::one", "tests/b.py::two", "tests/c.py", "tests/d.py"]
    parts = ci_row_part.split(entries, 2, {"tests/a.py": 100, "tests/b.py": 90, "tests/c.py": 5, "tests/d.py": 5})
    assert sorted(entry for part in parts for entry in part) == sorted(entries), parts
    assert [sum("tests/b.py" in e for e in part) for part in parts].count(2) == 1, "the two tests of one file are in one part: %r" % parts
    assert not any("tests/a.py" in part and "tests/b.py::one" in part for part in parts), parts
    with pytest.raises(ci_row_part.ci_verdict.Usage):
        ci_row_part.split(entries, 5, {})


def _row_list(tmp_path: Path) -> str:
    (tmp_path / "required-suites.d").mkdir()
    (tmp_path / "required-suites.d" / "consumed.json").write_text("[]", encoding="utf-8")
    path = tmp_path / "required-suites.json"
    path.write_text(json.dumps([{"id": "wrapper.e2e.doh", "os": ["linux"], "min_tests": 2, "exact": True, "marker": "e2e", "tests": ["tests/a_e2e.py", "tests/b_e2e.py"]}]), encoding="utf-8")
    return str(path)


def _junit(path: Path, cases: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<testsuites><testsuite>%s</testsuite></testsuites>" % cases, encoding="utf-8")
    return str(path)


def test_the_parts_take_their_files_and_their_marker_from_the_row(tmp_path):
    import ci_row_part
    listed = _row_list(tmp_path)
    got = [ci_row_part.args(listed, "wrapper.e2e.doh", "linux", i, 2, seconds={}) for i in (1, 2)]
    assert got == [["-m", "e2e", "tests/a_e2e.py"], ["-m", "e2e", "tests/b_e2e.py"]], got


@pytest.mark.parametrize(
    "second, word",
    [
        pytest.param('<testcase name="b"/>', None, id="all-passed-is-green"),
        pytest.param('<testcase name="b"><failure/></testcase>', "failed", id="a-failed-test-is-red"),
        pytest.param('<testcase name="b"><skipped/></testcase>', "skipped", id="a-skipped-test-is-red"),
        pytest.param("", "fewer than the minimum", id="a-part-with-no-test-is-red"),
        pytest.param('<testcase name="b"/><testcase name="c"/>', "the row is exact", id="more-tests-than-an-exact-row-is-red"),
    ],
)
def test_the_row_is_judged_over_the_junits_of_all_its_parts(tmp_path, second, word):
    import ci_row_part
    listed = _row_list(tmp_path)
    junits = [_junit(tmp_path / "j" / "one.xml", '<testcase name="a"/>'), _junit(tmp_path / "j" / "two.xml", second)]
    found = ci_row_part.judge(listed, "wrapper.e2e.doh", "linux", junits)
    assert (not found) if word is None else any(word in line for line in found), found


def test_a_folder_with_no_junit_of_a_part_is_red_and_one_with_every_part_is_green(tmp_path):
    import ci_row_part
    listed = _row_list(tmp_path)
    folder = tmp_path / "junits"
    folder.mkdir()
    assert ci_row_part.judge_folder(listed, str(folder)) == 1
    for i, name in ((1, "a"), (2, "b")):
        _junit(folder / ("e2e-row-junit__wrapper.e2e.doh__linux__%d" % i) / "junit.xml", '<testcase name="%s"/>' % name)
    assert ci_row_part.judge_folder(listed, str(folder)) == 0
