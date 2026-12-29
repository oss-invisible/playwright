"""A job of e2e.yml that runs a test that asks for the retail Firefox 162.0.2 sets INVPW_RETAIL_FIREFOX before the test starts.

THE KNOWN-BAD INPUT. ``tests/test_software_compositing_is_declared_e2e.py`` (a file of the row ``wrapper.e2e.suite.windows.4``) calls
``_retail_reference.retail_executable()`` on Windows, which reads INVPW_RETAIL_FIREFOX and is red (``MissingReference``) when it names no file. The job
``e2e-windows`` fetched no retail build and never set the variable: the test was red on every run, in a job that said nothing about the retail Firefox.

What is held, reading the workflow and the rows as text (no YAML library is a dependency of the tests): for every job of ``.github/workflows/e2e.yml`` that runs
tests, the files it runs are read from the file itself, never from a table here:

  * the rows ``wrapper.e2e.suite.<os>.N`` of ``ci/required-suites.json`` that its ``--suite "...${{ matrix.part }}"`` names (the files of the rows, a node id counts
    as its file), and
  * the ``tests/test_*.py`` that the commands of the job name (comment lines left out).

If one of those files contains ``INVPW_RETAIL_FIREFOX`` or ``retail_executable(``, or uses a helper that reaches the retail build (the detection of
``test_a_row_that_runs_a_test_of_the_retail_declares_it.py``), the job must set the variable: it uses
``./.github/actions/retail-firefox`` or names ``INVPW_RETAIL_FIREFOX`` or ``retail-env`` in a line that is not a comment. A file that asks for the retail only on
Windows (it holds ``OS_NAME == "windows"`` or ``sys.platform == "win32"``) is asked of the jobs that run on Windows only. The failure names the job, the file and
the variable.

A step that sets it under ``if: matrix.part == N`` serves only those parts: every row of the job that declares ``needs_retail`` for the system of the job must be one of them.

THE LOCALIZED BUILDS. A file that calls ``localized_executable(`` compares with Mozilla's installer of one language, which the action fetches only where its ``locales``
input names it: empty means none. Every Windows part whose row holds such a file must be a part for which ``locales`` is not empty. The plan of the parts moves files
between them, so the parts are read from the rows, never written here.

THE ROWS NAME THE LANGUAGES. The engine's gate runs a row with no line of e2e.yml: it sets INVPW_RETAIL_LOCALIZED on the Windows leg only when the row lists
``retail_locales``, and only those languages are what the row says it needs. So a Windows row that holds such a file lists every language of the file's
``LOCALIZED_LANGUAGES`` (the module is imported, so a language added to what parametrizes it counts) and every language a call names as text, and
``localized_executable`` refuses a language its caller's ``LOCALIZED_LANGUAGES`` does not hold. A test file asks for it itself, never a helper of ``tests/``,
whose files no row lists. Known-bad input: the rows of the parts 5 and 11 of commit
437e9242b, with no ``retail_locales``: red in the engine's gate with "MISSING REFERENCE", while e2e.yml was green.

THE KNOWN-BAD INPUT. ``locales: ${{ matrix.part == 8 && ... || '' }}`` with a test of the Japanese build in the row of part 11: red in every run with
"holds no localized retail Firefox", a reference that nothing fetched.
"""
import ast
import importlib
import json
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

import pytest

import _retail_reference
from test_a_row_that_runs_a_test_of_the_retail_declares_it import entry_points, systems_asked

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
REQUIRED = ROOT / "ci" / "required-suites.json"
VARIABLE = "INVPW_RETAIL_FIREFOX"
#: what in a test file asks for the retail build
ASKS = (VARIABLE, "retail_executable(")
#: what in a test file says it asks for the retail on Windows only
WINDOWS_ONLY = ('OS_NAME == "windows"', 'sys.platform == "win32"')
#: what in a job sets the variable
SETS = ("uses: ./.github/actions/retail-firefox", VARIABLE, "retail-env")
SUITE = re.compile(r'--suite\s+"([\w.]+)\$\{\{\s*matrix\.part\s*\}\}"')
TEST_FILE = re.compile(r"tests/test_\w+\.py")
JOB = re.compile(r"^  ([\w-]+):\s*$")
PART_STEP = re.compile(r"if:[^\n]*matrix\.part == (\d+)\s*\n(?:\s+timeout-minutes:[^\n]*\n)?\s+uses: \./\.github/actions/retail-firefox")
#: what in a test file asks for a localized build, and the line of the action that fetches them
LOCALIZED_ASKS = "localized_executable("
LOCALES = re.compile(r"(?m)^\s+locales:\s*(.+?)\s*$")
#: the name a test file takes a localized build by, under any alias
LOCALIZED_NAME = "localized_executable"
#: the helpers' functions that reach the retail build
ENTRY_POINTS = entry_points({p.stem: p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("_*.py")})


def jobs_of(workflow_text: str) -> Dict[str, str]:
    """{job name: its lines without the comment lines}, for the jobs under ``jobs:``."""
    lines = workflow_text.splitlines()
    start = next((n for n, line in enumerate(lines) if re.match(r"^jobs:\s*$", line)), None)
    if start is None:
        return {}
    heads = [n for n in range(start + 1, len(lines)) if JOB.match(lines[n])]
    found = {}
    for k, head in enumerate(heads):
        end = heads[k + 1] if k + 1 < len(heads) else len(lines)
        found[JOB.match(lines[head]).group(1)] = "\n".join(line for line in lines[head:end] if not line.lstrip().startswith("#"))
    return found


def files_run_by(body: str, rows: List[dict]) -> Set[str]:
    """The test files a job runs: the files of the rows its ``--suite`` names and the test files its commands name."""
    files = set(TEST_FILE.findall(body))
    for prefix in SUITE.findall(body):
        for row in rows:
            if row["id"].startswith(prefix):
                files.update(entry.split("::")[0] for entry in row["tests"])
    return files


def runs_on_windows(body: str) -> bool:
    return any("windows" in line for line in body.splitlines() if line.strip().startswith("runs-on:"))


def asks_for_the_retail(files: Set[str], read: Callable[[str], Optional[str]], windows: bool) -> List[Tuple[str, bool]]:
    """[(file, asks on Windows only)] of the files that hold a mark of the retail and that a job of this system is asked of."""
    asking = []
    for name in sorted(files):
        text = read(name)
        if text is None:
            continue
        if any(mark in text for mark in ASKS):
            only_windows = any(mark in text for mark in WINDOWS_ONLY)
        else:
            systems = systems_asked(text, ENTRY_POINTS)
            if not systems:
                continue
            only_windows = systems == {"windows"}
        if only_windows and not windows:
            continue
        asking.append((name, only_windows))
    return asking


def problems(workflow_text: str, rows: List[dict], read: Callable[[str], Optional[str]]) -> List[str]:
    """One line per job that runs a test that asks for the retail Firefox and does not set the variable."""
    bad = []
    for job, body in jobs_of(workflow_text).items():
        asking = asks_for_the_retail(files_run_by(body, rows), read, runs_on_windows(body))
        if asking and not any(mark in body for mark in SETS):
            for name, _ in asking:
                bad.append("job %s runs %s, which asks for the retail Firefox 162.0.2, and never sets %s: add `uses: ./.github/actions/retail-firefox` (with its own timeout-minutes) "
                           "to the job, before the step that runs the tests" % (job, name, VARIABLE))
        served = set(PART_STEP.findall(body))
        if served:
            system = "windows" if runs_on_windows(body) else "linux"
            for prefix in SUITE.findall(body):
                for row in rows:
                    if row["id"].startswith(prefix) and system in (row.get("needs_retail") or []) and row["id"][len(prefix):] not in served:
                        bad.append("job %s fetches the retail Firefox 162.0.2 on the parts %s only, and the row %s declares needs_retail" % (job, sorted(served), row["id"]))
    return bad


def localized_problems(workflow_text: str, rows: List[dict], read: Callable[[str], Optional[str]]) -> List[str]:
    """One line per Windows part whose row holds a file that asks for a localized build and for which the job fetches none."""
    bad = []
    for job, body in jobs_of(workflow_text).items():
        if not runs_on_windows(body):
            continue
        given = LOCALES.findall(body)
        # an expression serves the parts it names, a plain non-empty text serves every part, and no input serves none
        everywhere = any("${{" not in value and value.strip("'\"") for value in given)
        served = {part for value in given if "${{" in value for part in re.findall(r"matrix\.part == (\d+)", value)}
        for prefix in SUITE.findall(body):
            for row in rows:
                part = row["id"][len(prefix):]
                if not row["id"].startswith(prefix) or everywhere or part in served:
                    continue
                for name in sorted({entry.split("::")[0] for entry in row["tests"]}):
                    if LOCALIZED_ASKS in (read(name) or ""):
                        bad.append("job %s runs %s in the row %s and fetches no localized retail Firefox for part %s: name that part in the `locales` expression of "
                                   "./.github/actions/retail-firefox" % (job, name, row["id"], part))
    return bad


def declared_languages(name: str) -> Tuple[str, ...]:
    """The ``LOCALIZED_LANGUAGES`` of a test file, read from the imported module; empty when it names none."""
    return tuple(getattr(importlib.import_module(Path(name).stem), "LOCALIZED_LANGUAGES", ()))


def localized_asks(text: str) -> Optional[Set[str]]:
    """The languages a source names as text in its calls, or None when it never names the function (a name in a string or a comment asks for nothing)."""
    if LOCALIZED_NAME not in text:
        return None
    nodes = list(ast.walk(ast.parse(text)))
    if not any((isinstance(n, ast.Name) and n.id == LOCALIZED_NAME) or (isinstance(n, ast.Attribute) and n.attr == LOCALIZED_NAME) or (isinstance(n, ast.alias) and n.name == LOCALIZED_NAME)
               for n in nodes):
        return None
    return {n.args[0].value for n in nodes if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == LOCALIZED_NAME
            and n.args and isinstance(n.args[0], ast.Constant)}


def row_locale_problems(rows: List[dict], read: Callable[[str], Optional[str]], declared: Callable[[str], Tuple[str, ...]]) -> List[str]:
    """One line per Windows row and file that asks for a localized build the row does not list in ``retail_locales``."""
    bad = []
    for row in rows:
        if "windows" not in row.get("os", []):  # the localized builds are firefox.exe: a Linux row asks for none
            continue
        for name in sorted({entry.split("::")[0] for entry in row["tests"]}):
            literals = localized_asks(read(name) or "")
            if literals is None or name == "tests/" + Path(__file__).name:  # this file calls it only to see it refused
                continue
            languages = declared(name)
            if not languages:
                bad.append("%s asks for a localized build and names no LOCALIZED_LANGUAGES: write the tuple of every language it asks for" % name)
            missing = sorted((set(languages) | literals) - set(row.get("retail_locales") or []))
            if missing:
                bad.append("the row %s runs %s, which asks for INVPW_RETAIL_LOCALIZED/<%s>, and does not list them in retail_locales" % (row["id"], name, ", ".join(missing)))
            if row.get("retail_locales") and "windows" not in (row.get("needs_retail") or []):
                bad.append("the row %s lists retail_locales and does not declare needs_retail windows: the engine's gate refuses it" % row["id"])
    return bad


def read_test(name: str) -> Optional[str]:
    path = ROOT / name
    return path.read_text(encoding="utf-8") if path.is_file() else None


def real_rows() -> List[dict]:
    return json.loads(REQUIRED.read_text(encoding="utf-8"))


def test_every_job_of_e2e_that_runs_a_test_of_the_retail_sets_the_variable():
    bad = problems(WORKFLOW.read_text(encoding="utf-8"), real_rows(), read_test)
    assert not bad, "%d fault(s) in .github/workflows/e2e.yml:\n  %s" % (len(bad), "\n  ".join(bad))


def test_the_jobs_that_run_a_test_of_the_retail_are_found_in_the_workflow_and_the_rows():
    """The detection is not broken: the Windows parts hold the compositing test, which asks on Windows only, and the network jobs name a file that asks everywhere."""
    jobs = jobs_of(WORKFLOW.read_text(encoding="utf-8"))
    rows = real_rows()
    found = {job: asks_for_the_retail(files_run_by(body, rows), read_test, runs_on_windows(body)) for job, body in jobs.items()}
    asking = {job: [name for name, _ in files] for job, files in found.items() if files}
    assert "tests/test_software_compositing_is_declared_e2e.py" in asking.get("e2e-windows", []), "the Windows parts no longer run the compositing test, or its mark of the retail moved: %s" % asking
    assert "tests/test_software_compositing_is_declared_e2e.py" not in asking.get("e2e-linux", []), "a file that asks for the retail on Windows only is asked of a Linux job"
    assert asking.get("e2e-network"), "the network job no longer runs a test of the retail: %s" % asking
    # the two tests of the network cells take the retail build through ``_proxy_lab._retail_driver``, not by a mark of their own, so the detection above does not name them: their jobs set the variable all the same
    for cells in ("e2e-network-cells", "e2e-network-cells-windows"):
        assert any(mark in jobs[cells] for mark in SETS), "the job %s runs the two tests that compare with the retail and does not set %s" % (cells, VARIABLE)


WINDOWS_JOB = """\
name: e2e
jobs:
  e2e-windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@abc # v4
%s      - name: The files of this part
        run: python scripts/ci_verdict.py args --required ci/required-suites.json --suite "wrapper.e2e.suite.windows.${{ matrix.part }}" --os windows > args.txt
"""
LINUX_JOB = """\
name: e2e
jobs:
  e2e-network:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@abc # v4
%s      - name: Run the test
        run: python -m pytest tests/test_ask.py -m e2e
"""
ROWS = [{"id": "wrapper.e2e.suite.windows.4", "tests": ["tests/test_ask_on_windows.py::test_one", "tests/test_other.py"]}, {"id": "wrapper.e2e.suite.windows.5", "tests": ["tests/test_nothing.py"]}]
FILES = {
    "tests/test_ask_on_windows.py": 'OS_NAME = "windows" if sys.platform == "win32" else "linux"\nif OS_NAME == "windows":\n    retail = _retail_reference.retail_executable()\n',
    "tests/test_ask.py": "retail = _retail_reference.retail_executable()\n",
    "tests/test_other.py": "from _retail_reference import helper\n",
    "tests/test_nothing.py": "",
}
STEP = "      - name: The retail Firefox 162.0.2\n        uses: ./.github/actions/retail-firefox\n"


def test_a_windows_job_that_runs_a_row_with_a_test_that_asks_for_the_retail_and_sets_nothing_is_red_and_the_message_names_the_job_the_file_and_the_variable():
    bad = problems(WINDOWS_JOB % "", ROWS, FILES.get)
    assert len(bad) == 1 and "job e2e-windows" in bad[0] and "tests/test_ask_on_windows.py" in bad[0] and VARIABLE in bad[0], bad
    assert problems(WINDOWS_JOB % STEP, ROWS, FILES.get) == [], "the action sets the variable"
    assert problems(WINDOWS_JOB % '      - run: echo "%s=x" >> "$GITHUB_ENV"\n' % VARIABLE, ROWS, FILES.get) == [], "naming the variable sets it"
    assert problems(WINDOWS_JOB % '      - run: python scripts/dualstack_probe.py retail-env --work w >> "$GITHUB_ENV"\n', ROWS, FILES.get) == [], "retail-env sets it"


def test_a_linux_job_is_not_asked_for_a_test_that_asks_for_the_retail_on_windows_only():
    linux = LINUX_JOB.replace("tests/test_ask.py", "tests/test_ask_on_windows.py")
    assert problems(linux % "", ROWS, FILES.get) == [], "the file asks on Windows only"


def test_a_job_that_names_a_test_that_asks_for_the_retail_in_its_command_is_red_without_the_variable_and_green_with_it():
    bad = problems(LINUX_JOB % "", ROWS, FILES.get)
    assert len(bad) == 1 and "job e2e-network" in bad[0] and "tests/test_ask.py" in bad[0] and VARIABLE in bad[0], bad
    assert problems(LINUX_JOB % STEP, ROWS, FILES.get) == []


def test_a_step_that_serves_one_part_is_red_when_another_row_of_the_job_needs_the_retail():
    rows = [dict(ROWS[0], needs_retail=["windows"]), dict(ROWS[1], needs_retail=["windows"])]
    step = "      - name: The retail Firefox 162.0.2\n        if: matrix.part == 4\n        uses: ./.github/actions/retail-firefox\n"
    bad = problems(WINDOWS_JOB % step, rows, FILES.get)
    assert len(bad) == 1 and "wrapper.e2e.suite.windows.5" in bad[0], bad
    assert problems(WINDOWS_JOB % step, [rows[0], ROWS[1]], FILES.get) == []


def test_a_comment_that_names_the_action_sets_nothing():
    commented = "      # uses: ./.github/actions/retail-firefox, retail-env, %s\n" % VARIABLE
    assert len(problems(WINDOWS_JOB % commented, ROWS, FILES.get)) == 1


def test_every_part_that_runs_a_test_of_a_localized_build_fetches_the_localized_builds():
    rows = real_rows()
    assert any(LOCALIZED_ASKS in (read_test(entry.split("::")[0]) or "") for row in rows for entry in row["tests"]), "no row holds a test of a localized build: the detection is broken"
    bad = localized_problems(WORKFLOW.read_text(encoding="utf-8"), rows, read_test)
    assert not bad, "%d fault(s) in .github/workflows/e2e.yml:\n  %s" % (len(bad), "\n  ".join(bad))


@pytest.mark.parametrize("locales, red", [
    ("", True),
    ("${{ matrix.part == 8 && 'ja' || '' }}", True),
    ("${{ (matrix.part == 4 || matrix.part == 8) && 'ja' || '' }}", False),
    ("de ja", False),
])
def test_a_part_that_asks_for_a_localized_build_is_red_unless_the_locales_input_serves_it(locales, red):
    step = STEP + ("        with:\n          locales: %s\n" % locales if locales else "")
    read = {"tests/test_ask_on_windows.py": 'executable = localized_executable("ja")\n'}.get
    bad = localized_problems(WINDOWS_JOB % step, ROWS, read)
    assert bool(bad) is red, bad
    assert not red or ("part 4" in bad[0] and "tests/test_ask_on_windows.py" in bad[0]), bad


def test_every_windows_row_lists_the_languages_its_files_ask_for():
    bad = row_locale_problems(real_rows(), read_test, declared_languages)
    assert not bad, "%d fault(s) in ci/required-suites.json:\n  %s" % (len(bad), "\n  ".join(bad))


_ASKS_JA = {"tests/test_ask_on_windows.py": 'executable = localized_executable(build)\n'}
_LOCALE_ROW = {"id": "wrapper.e2e.suite.windows.4", "os": ["windows"], "needs_retail": ["windows"], "tests": ["tests/test_ask_on_windows.py::test_one"]}


@pytest.mark.parametrize("row, source, languages, said", [
    (dict(_LOCALE_ROW), _ASKS_JA, ("ja",), "<ja>"),
    (dict(_LOCALE_ROW, retail_locales=["de"]), _ASKS_JA, ("de", "ja"), "<ja>"),
    (dict(_LOCALE_ROW, retail_locales=["ja"]), _ASKS_JA, (), "names no LOCALIZED_LANGUAGES"),
    (dict(_LOCALE_ROW, retail_locales=["ja"]), {"tests/test_ask_on_windows.py": 'localized_executable("de")\n'}, ("ja",), "<de>"),
    (dict(_LOCALE_ROW, retail_locales=["ja"], needs_retail=[]), _ASKS_JA, ("ja",), "needs_retail"),
    (dict(_LOCALE_ROW, retail_locales=["ja"]), _ASKS_JA, ("ja",), None),
    (dict(_LOCALE_ROW, os=["linux"]), _ASKS_JA, ("ja",), None),
])
def test_a_row_that_does_not_list_a_language_its_file_asks_for_is_red(row, source, languages, said):
    bad = row_locale_problems([row], source.get, lambda name: languages)
    assert (bad == []) if said is None else (len(bad) == 1 and said in bad[0]), bad


def test_an_alias_is_seen_and_a_name_in_a_string_asks_for_nothing():
    assert localized_asks("from _retail_reference import localized_executable as build\nbuild('ja')\n") == set()
    assert localized_asks("import _retail_reference as r\nr.localized_executable('ja')\n") == {"ja"}
    assert localized_asks("SAID = 'localized_executable(\"ja\")'  # localized_executable('de')\n") is None


def test_no_helper_of_the_tests_asks_for_a_localized_build():
    asking = [p.name for p in (ROOT / "tests").glob("_*.py") if p.name != "_retail_reference.py" and localized_asks(p.read_text(encoding="utf-8")) is not None]
    assert not asking, "%s ask for a localized build: no row lists a helper, so ask for it in the test file and name its LOCALIZED_LANGUAGES there" % asking


def test_a_language_the_module_does_not_name_is_refused_when_it_is_asked_for():
    with pytest.raises(ValueError, match="LOCALIZED_LANGUAGES"):
        _retail_reference.localized_executable("ko")


# ---------------------------------------------------------------- what else a row asks of the job that runs it: Playwright's own Firefox, the telemetry host at the loopback
#: a row with this flag launches Playwright's own Firefox beside ours, so the job that runs it installs it
STOCK_FLAG = "stock_firefox"
STOCK_STEP = "playwright install firefox"
#: a test file that declares this constant listens where the hosts file of the runner points the telemetry host
HOSTS_ASKS = 'PING_HOST = "incoming.telemetry.mozilla.org"'
HOSTS_STEP = re.compile(r"incoming\.telemetry\.mozilla\.org.*(?:tee -a /etc/hosts|>> /c/Windows/System32/drivers/etc/hosts)")
MATRIX_SUITE = re.compile(r"\{\s*suite:\s*([\w.]+)\s*,")


def steps_of(body: str) -> List[str]:
    return re.split(r"(?m)^(?=      - )", body)[1:]


def admits(step: str, part: Optional[str], suite: Optional[str]) -> bool:
    """Does the step run in the leg of this part (a job of parts) or of this suite (a job of rows)? A step with a condition of another kind does not count."""
    found = re.search(r"(?m)^\s+(?:- )?if:\s*(.+?)\s*$", step)
    if not found:
        return True
    return found.group(1) in ("matrix.part == %s" % part, "matrix.suite == '%s'" % suite)


def legs_of(body: str, rows: List[dict]) -> List[Tuple[Optional[str], Optional[str], dict]]:
    """[(part, suite, row)] of the rows a job runs."""
    by_id = {row["id"]: row for row in rows}
    legs: List[Tuple[Optional[str], Optional[str], dict]] = []
    for prefix in SUITE.findall(body):
        legs.extend((row["id"][len(prefix):], None, row) for row in rows if row["id"].startswith(prefix))
    if '--suite "${{ matrix.suite }}"' in body:
        legs.extend((None, suite, by_id[suite]) for suite in sorted(set(MATRIX_SUITE.findall(body))) if suite in by_id)
    return legs


def preparation_problems(workflow_text: str, rows: List[dict], read: Callable[[str], Optional[str]]) -> List[str]:
    bad = []
    for job, body in jobs_of(workflow_text).items():
        steps = steps_of(body)
        for part, suite, row in legs_of(body, rows):
            leg = "job %s, %s" % (job, "part %s" % part if suite is None else "suite %s" % suite)
            if row.get(STOCK_FLAG) and not any(STOCK_STEP in step and admits(step, part, suite) for step in steps):
                bad.append("%s runs the row %s, which declares %s, and never runs `%s` in that leg" % (leg, row["id"], STOCK_FLAG, STOCK_STEP))
            files = sorted({entry.split("::")[0] for entry in row["tests"]})
            if any(HOSTS_ASKS in (read(name) or "") for name in files) and not any(HOSTS_STEP.search(step) and admits(step, part, suite) for step in steps):
                bad.append("%s runs the row %s, which holds the test of the telemetry host, and never writes that host in the hosts file in that leg" % (leg, row["id"]))
    return bad


def test_every_job_of_e2e_prepares_what_the_rows_it_runs_need():
    bad = preparation_problems(WORKFLOW.read_text(encoding="utf-8"), real_rows(), read_test)
    assert not bad, "%d fault(s) in .github/workflows/e2e.yml:\n  %s" % (len(bad), "\n  ".join(bad))


def test_the_legs_that_need_the_stock_firefox_and_the_telemetry_host_are_found():
    jobs = jobs_of(WORKFLOW.read_text(encoding="utf-8"))
    rows = real_rows()
    stock = {(job, part or suite) for job, body in jobs.items() for part, suite, row in legs_of(body, rows) if row.get(STOCK_FLAG)}
    assert {("e2e-linux", n) for n in ("1", "2", "6", "8", "9", "10")} <= stock, stock
    assert {("e2e-windows", n) for n in ("2", "3", "6", "7")} <= stock, stock
    hosts = {job for job, body in jobs.items() for _, _, row in legs_of(body, rows)
             if any(HOSTS_ASKS in (read_test(entry.split("::")[0]) or "") for entry in row["tests"])}
    assert {"e2e-rows", "e2e-rows-windows"} <= hosts, hosts


_PREPARED = """\
name: e2e
jobs:
  e2e-linux:
    runs-on: ubuntu-24.04
    steps:
      - name: control
        if: matrix.part == 1
        run: python -m playwright install firefox
      - name: run
        run: python scripts/ci_verdict.py args --suite "wrapper.e2e.suite.linux.${{ matrix.part }}"
  e2e-rows:
    strategy:
      matrix:
        include:
          - { suite: wrapper.e2e.doh, part: 1, of: 1 }
    steps:
      - name: hosts
        if: matrix.suite == 'wrapper.e2e.doh'
        run: printf '127.0.0.1 incoming.telemetry.mozilla.org' | sudo tee -a /etc/hosts
      - name: run
        run: python scripts/ci_row_part.py args --suite "${{ matrix.suite }}"
"""
_PREPARED_ROWS = [{"id": "wrapper.e2e.suite.linux.1", "stock_firefox": True, "tests": ["tests/test_twin.py"]},
                  {"id": "wrapper.e2e.doh", "tests": ["tests/test_sink.py"]}]


def _prepared_read(name: str) -> Optional[str]:
    return HOSTS_ASKS if name == "tests/test_sink.py" else ""


def test_a_job_that_prepares_both_is_green():
    assert preparation_problems(_PREPARED, _PREPARED_ROWS, _prepared_read) == []


@pytest.mark.parametrize("old, new, said", [
    ("if: matrix.part == 1", "if: matrix.part == 2", "never runs `playwright install firefox`"),
    ("if: matrix.suite == 'wrapper.e2e.doh'", "if: matrix.suite == 'wrapper.e2e.web'", "never writes that host"),
])
def test_a_job_that_prepares_another_leg_is_red(old, new, said):
    found = preparation_problems(_PREPARED.replace(old, new), _PREPARED_ROWS, _prepared_read)
    assert len(found) == 1 and said in found[0], found

