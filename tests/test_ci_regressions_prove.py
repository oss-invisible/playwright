"""The rows a change adds are proved on GitHub (scripts/ci_regressions_prove.py and .github/workflows/regressions-prove.yml).

The script is run against a repository built here, with the real checker of the core's main (INVISIBLE_CORE_MAIN_CHECKER): a browser row whose test fails on the
code before its fix is proved, one whose test passes there (or is skipped) is red, a laboratory row is named as not provable, a row of Windows alone is left to
that system, and the engine is asked for only by a system that has a browser row to prove.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
REPO = "owner/repo"


class _Script:
    """scripts/ci_regressions_prove.py, loaded at the first use: the tests that read the workflow run on a tree that has no script."""

    _module = None

    def __getattr__(self, name):
        if _Script._module is None:
            _Script._module = _load_script()
        return getattr(_Script._module, name)


def _load_script():
    spec = importlib.util.spec_from_file_location("ci_regressions_prove", ROOT / "scripts" / "ci_regressions_prove.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prove = _Script()


def _checker() -> Path:
    named = os.environ.get("INVISIBLE_CORE_MAIN_CHECKER", "")
    assert Path(named).is_file(), "INVISIBLE_CORE_MAIN_CHECKER names no file (%r): the checker is the core's main" % named
    return Path(named)


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@users.noreply.github.com", *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def _suite(suite_id: str, oses: list[str], tests: list[str], **more) -> dict:
    return {"id": suite_id, "giro": "G2", "os": oses, "min_tests": 1, "exact": False, "tests": tests, "marker": "e2e", **more}


SUITES = [
    _suite("wrapper.e2e.page", ["linux", "windows"], ["tests/test_page_e2e.py"]),
    _suite("wrapper.e2e.rooted", ["linux", "windows"], ["tests/test_root_e2e.py"], needs_root=["linux"]),
    _suite("wrapper.e2e.sandbox", ["linux"], ["tests/test_box_e2e.py"], needs_userns=True),
    _suite("wrapper.e2e.dualstack.linux.1", ["linux"], ["tests/test_lab_e2e.py"]),
    {**_suite("wrapper.unit.all.linux", ["linux", "windows"], ["tests/test_unit.py"]), "marker": "unit"},
]

FALLS = "from mod import value\n\ndef test_it():\n    assert value() == 2\n"
STAYS = "from mod import value\n\ndef test_it():\n    assert value() > 0\n"
SKIPS = "import pytest\n\ndef test_it():\n    pytest.skip('no engine here')\n"


def _repo(tmp_path: Path, tests: dict[str, str], rows_os: dict[str, list[str]] | None = None) -> tuple[Path, Path]:
    """(the repository after the fix, the registry of the base, which has no row). `tests` maps a test file to its source; each gets one row."""
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "tests").mkdir()
    (repo / "ci" / "required-suites.d").mkdir(parents=True)
    (repo / "ci" / "required-suites.d" / "consumed.json").write_text("[]", encoding="utf-8")
    _git(repo, "init", "-q")
    (repo / "src" / "mod.py").write_text("def value():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "before")
    # main of the repository stays at the commit before the fix, as in the checkout of a pull request: the checker takes what comes after it for the change.
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "src" / "mod.py").write_text("def value():\n    return 2\n", encoding="utf-8")
    for name, source in tests.items():
        (repo / name).write_text(source, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "fix")
    sha = _git(repo, "rev-parse", "HEAD")
    rows = [{"test": "%s::test_it" % name, "os": (rows_os or {}).get(name, ["linux", "windows"]), "defect": "the value was 1",
             "fix": "%s@%s" % (REPO, sha), "pr": "%s#1" % REPO, "added": "2026-12-22"} for name in tests]
    (repo / "ci" / "regressions.json").write_text(json.dumps(rows), encoding="utf-8")
    (repo / "ci" / "required-suites.json").write_text(json.dumps(SUITES), encoding="utf-8")
    base = tmp_path / "base.json"
    base.write_text("[]", encoding="utf-8")
    return repo, base


def _argv(mode: str, repo: Path, base: Path, *more: str) -> list[str]:
    return [mode, "--checker", str(_checker()), "--registry", str(repo / "ci" / "regressions.json"), "--main-registry", str(base),
            "--suites", str(repo / "ci" / "required-suites.json"), "--repo", REPO, *more]


def _run(repo: Path, base: Path, os_name: str, capfd) -> tuple[int, str]:
    code = prove.main(_argv("run", repo, base, "--os", os_name, "--root", str(repo)))
    out = capfd.readouterr().out.strip()
    return code, out


def test_a_browser_row_that_fails_on_the_old_code_is_proved(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": FALLS})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 0, out
    assert out.splitlines()[-1] == "proved 1, not provable here 0"


@pytest.mark.parametrize("source", [STAYS, SKIPS], ids=["passes_on_the_old_code", "is_skipped"])
def test_a_browser_row_that_does_not_fail_on_the_old_code_is_red(tmp_path, capfd, source):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": source})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 1, out
    assert "tests/test_page_e2e.py::test_it" in out
    assert out.splitlines()[-1] == "proved 0, not provable here 0"


def test_a_browser_row_that_lacks_something_of_the_job_is_red_though_it_also_fails_on_the_old_code(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": "def test_it():\n    raise RuntimeError('no stock browser on this machine')\n"})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 1, out
    assert "FAIL tests/test_page_e2e.py::test_it: the test does not pass even on the code of the change in this job: a preparation is missing" in out
    assert out.splitlines()[-1] == "proved 0, not provable here 0"


def test_a_unit_row_runs_on_the_code_of_the_change_first_and_is_red_when_it_does_not_pass_there(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_unit.py": "def test_it():\n    raise RuntimeError('the hooks of the clone are not armed')\n"})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 1, out
    assert "FAIL tests/test_unit.py::test_it: the test does not pass even on the code of the change in this job: a preparation is missing" in out
    assert "Fix: compare the job with the suite's job" in out
    assert out.splitlines()[-1] == "proved 0, not provable here 0"


def test_a_unit_row_that_passes_on_the_change_and_fails_on_the_old_code_is_proved(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_unit.py": FALLS})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 0, out
    assert out.splitlines()[-1] == "proved 1, not provable here 0"


@pytest.mark.parametrize("more, os_name, named", [
    ({"runner_image": {"windows": "windows-2022"}}, "windows", "runner_image"),
    ({"location_service": ["windows"]}, "windows", "location_service"),
    ({"extra_steps": ["keep_oracle_files"]}, "linux", "extra_steps"),
])
def test_the_red_names_what_the_suite_declares_and_the_job_does_not_set_up(more, os_name, named):
    suites = [_suite("wrapper.e2e.floor", ["linux", "windows"], ["tests/test_floor_e2e.py"], **more)]
    said = prove.not_set_up("tests/test_floor_e2e.py::test_it", suites, os_name)
    assert "suite wrapper.e2e.floor declares %s" % named in said
    assert "regressions-prove.yml" in said and "missing_here()" in said


@pytest.mark.parametrize("name, why", [
    ("tests/test_lab_e2e.py", "the dual-stack lab (suite wrapper.e2e.dualstack.linux.1)"),
    ("tests/test_box_e2e.py", "the browser sandbox of a normal user (suite wrapper.e2e.sandbox)"),
    ("tests/test_root_e2e.py", "root (suite wrapper.e2e.rooted)"),
])
def test_a_laboratory_row_is_named_and_not_run_and_the_job_stays_green(tmp_path, capfd, name, why):
    repo, base = _repo(tmp_path, {name: STAYS}, {name: ["linux"]})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 0, out
    assert "NOT PROVABLE HERE %s::test_it: needs %s" % (name, why) in out
    assert out.splitlines()[-1] == "proved 0, not provable here 1"


def test_a_row_of_windows_alone_is_left_to_windows(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": FALLS}, {"tests/test_page_e2e.py": ["windows"]})
    code, out = _run(repo, base, "linux", capfd)
    assert code == 0 and "no new row to prove here" in out, out
    code, out = _run(repo, base, "windows", capfd)
    assert code == 0 and out.splitlines()[-1] == "proved 1, not provable here 0", out


def test_root_is_needed_only_on_the_system_the_suite_names(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_root_e2e.py": FALLS})
    code, out = _run(repo, base, "windows", capfd)
    assert code == 0 and out.splitlines()[-1] == "proved 1, not provable here 0", out


@pytest.mark.parametrize("tests, rows_os, linux, windows", [
    ({"tests/test_unit.py": FALLS}, {}, "false", "false"),
    ({"tests/test_page_e2e.py": FALLS}, {}, "true", "true"),
    ({"tests/test_page_e2e.py": FALLS}, {"tests/test_page_e2e.py": ["windows"]}, "false", "true"),
    ({"tests/test_lab_e2e.py": FALLS}, {"tests/test_lab_e2e.py": ["linux"]}, "false", "false"),
    ({"tests/test_root_e2e.py": FALLS}, {}, "false", "true"),
], ids=["unit_only", "page", "windows_only", "lab", "root_on_linux"])
def test_the_engine_is_asked_for_only_by_a_browser_row_provable_on_that_system(tmp_path, capfd, tests, rows_os, linux, windows):
    repo, base = _repo(tmp_path, tests, rows_os)
    out_file = tmp_path / "out"
    assert prove.main(_argv("plan", repo, base, "--output", str(out_file))) == 0
    lines = out_file.read_text(encoding="utf-8").split()
    assert [line for line in lines if line.startswith("engine_")] == ["engine_linux=" + linux, "engine_windows=" + windows]
    assert [line for line in lines if line.startswith("stock_")] == ["stock_linux=false", "stock_windows=false"]


def test_playwrights_firefox_is_asked_for_by_a_row_of_a_suite_that_puts_it_next_to_ours(tmp_path):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": FALLS})
    suites = [{**SUITES[0], "stock_firefox": ["windows"]}]
    (repo / "ci" / "required-suites.json").write_text(json.dumps(suites), encoding="utf-8")
    out_file = tmp_path / "out"
    assert prove.main(_argv("plan", repo, base, "--output", str(out_file))) == 0
    lines = out_file.read_text(encoding="utf-8").split()
    assert "stock_linux=false" in lines and "stock_windows=true" in lines


def test_the_retail_firefox_is_installed_for_a_row_of_a_suite_that_declares_it(tmp_path):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": FALLS})
    suites = [{**SUITES[0], "needs_retail": ["windows"]}]
    (repo / "ci" / "required-suites.json").write_text(json.dumps(suites), encoding="utf-8")
    out_file = tmp_path / "out"
    assert prove.main(_argv("plan", repo, base, "--output", str(out_file))) == 0
    lines = out_file.read_text(encoding="utf-8").split()
    assert "retail_linux=false" in lines and "retail_windows=true" in lines
    job = _job("regressions-prove")
    step = job.split("- name: The retail Firefox 162.0.2")[1].split("- name:")[0]
    assert "if: env.NEEDS_RETAIL == 'true'" in step and "uses: ./.github/actions/retail-firefox" in step
    assert "needs.prove-plan.outputs.retail_windows" in job and "needs.prove-plan.outputs.retail_linux" in job
    assert job.index("- name: The retail Firefox 162.0.2") < job.index("scripts/ci_regressions_prove.py run")


# The short check proves the rows that open no browser (--rows browserless), the full round the ones that do (--rows browser): every new row is proved in one
# of the two rounds, never in none.
def _round(repo: Path, base: Path, rows: str, capfd, os_name: str = "linux") -> tuple[int, str]:
    code = prove.main(_argv("run", repo, base, "--os", os_name, "--root", str(repo), "--rows", rows))
    return code, capfd.readouterr().out.strip()


def test_every_new_row_is_proved_in_exactly_one_of_the_two_rounds(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_unit.py": FALLS, "tests/test_page_e2e.py": FALLS, "tests/test_box_e2e.py": FALLS})
    code, short = _round(repo, base, "browserless", capfd)
    assert code == 0, short
    assert short.splitlines()[-1] == "proved 1, not provable here 0"
    assert "test_page_e2e" not in short and "test_box_e2e" not in short, "a row of a browser was judged without one"
    code, full = _round(repo, base, "browser", capfd)
    assert code == 0, full
    assert full.splitlines()[-1] == "proved 1, not provable here 1"
    assert "NOT PROVABLE HERE tests/test_box_e2e.py::test_it" in full and "test_unit" not in full


@pytest.mark.parametrize("file, red, green", [("tests/test_unit.py", "browserless", "browser"), ("tests/test_page_e2e.py", "browser", "browserless")])
def test_a_row_that_is_no_proof_is_red_in_the_round_that_proves_it(tmp_path, capfd, file, red, green):
    repo, base = _repo(tmp_path, {file: STAYS})
    code, out = _round(repo, base, green, capfd)
    assert code == 0, out
    code, out = _round(repo, base, red, capfd)
    assert code == 1 and file in out, out


@pytest.mark.parametrize("rows, engine", [("browserless", "false"), ("browser", "true")])
def test_the_round_without_a_browser_asks_for_no_engine(tmp_path, rows, engine):
    repo, base = _repo(tmp_path, {"tests/test_unit.py": FALLS, "tests/test_page_e2e.py": FALLS})
    output = tmp_path / "out.txt"
    assert prove.main(_argv("plan", repo, base, "--output", str(output), "--rows", rows)) == 0
    assert "engine_linux=%s" % engine in output.read_text(encoding="utf-8").splitlines()


def test_a_row_of_the_base_is_not_proved_again_and_needs_no_engine(tmp_path, capfd):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": STAYS})
    base.write_text((repo / "ci" / "regressions.json").read_text(encoding="utf-8"), encoding="utf-8")
    code, out = _run(repo, base, "linux", capfd)
    assert code == 0 and "no new row" in out, out


GONE = "tests/test_gone.py::test_it"
OVERTURNED = {"overturned": "the old rule asked for the wrong value"}


def _heir(tmp_path: Path, file: str, oses: list[str], **more) -> tuple[Path, Path]:
    """(the repository, the registry of the base). The base holds one row, `GONE`; the branch holds in its place a row on `file` that stands for it
    (`replaced.old`) and names another fix, as an heir that overturns the rule does; `more` goes into `replaced`."""
    repo, base = _repo(tmp_path, {file: FALLS}, {file: oses})
    [row] = json.loads((repo / "ci" / "regressions.json").read_text(encoding="utf-8"))
    base.write_text(json.dumps([{**row, "test": GONE, "defect": "the old rule", "fix": "%s@%s" % (REPO, "a" * 40)}]), encoding="utf-8")
    row["replaced"] = {"old": GONE, "why": "the rule changed", "pr": "%s#2" % REPO, **more}
    (repo / "ci" / "regressions.json").write_text(json.dumps([row]), encoding="utf-8")
    return repo, base


@pytest.mark.parametrize("file, more", [("tests/test_root_e2e.py", OVERTURNED), ("tests/test_box_e2e.py", OVERTURNED),
                                        ("tests/test_lab_e2e.py", OVERTURNED), ("tests/test_lab_e2e.py", {})],
                         ids=["root_overturned", "sandbox_overturned", "lab_overturned", "lab_other_fix"])
@pytest.mark.parametrize("rows", ["browserless", "browser"])
def test_an_heir_that_no_system_can_run_is_red(tmp_path, capfd, file, more, rows):
    repo, base = _heir(tmp_path, file, ["linux"], **more)
    code, out = _round(repo, base, rows, capfd)
    assert code == 1, out
    assert "FAIL %s::test_it: it stands for %s, a row of main, and nothing proves it" % (file, GONE) in out


@pytest.mark.parametrize("rows", ["browserless", "browser"])
def test_an_heir_that_the_other_system_runs_says_in_which_run_it_is_proved(tmp_path, capfd, monkeypatch, rows):
    for name, value in (("GITHUB_SERVER_URL", "https://github.com"), ("GITHUB_REPOSITORY", REPO), ("GITHUB_RUN_ID", "7")):
        monkeypatch.setenv(name, value)
    repo, base = _heir(tmp_path, "tests/test_root_e2e.py", ["linux", "windows"], **OVERTURNED)
    code, out = _round(repo, base, rows, capfd)
    assert code == 0, out
    assert ("JUDGE tests/test_root_e2e.py::test_it: it stands for %s (a row of main) and is not run on linux (needs root (suite wrapper.e2e.rooted)); "
            "it is proved on windows (the browser rows) of https://github.com/%s/actions/runs/7; overturned: %s"
            % (GONE, REPO, OVERTURNED["overturned"])) in out


@pytest.mark.parametrize("body, more, red", [("assert 1 == 1", {}, False), ("assert 2 == 2", {}, True), ("assert 1 == 1", OVERTURNED, True)],
                         ids=["renamed", "rewritten", "overturned"])
def test_an_heir_whose_fix_is_in_another_repository_is_only_a_new_name(tmp_path, capfd, body, more, red):
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "ci" / "required-suites.d").mkdir(parents=True)
    (repo / "ci" / "required-suites.d" / "consumed.json").write_text("[]", encoding="utf-8")
    (repo / "tests" / "test_old.py").write_text("def test_it():\n    assert 1 == 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "before")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "tests" / "test_old.py").unlink()
    (repo / "tests" / "test_new.py").write_text("def test_it():\n    %s\n" % body, encoding="utf-8")
    old = {"test": "tests/test_old.py::test_it", "os": ["linux", "windows"], "defect": "the value was 1", "fix": "owner/engine@" + "b" * 40,
           "pr": "owner/engine#1", "added": "2026-12-22"}
    heir = {**old, "test": "tests/test_new.py::test_it", "replaced": {"old": old["test"], "why": "a new name", "pr": "%s#2" % REPO, **more}}
    (repo / "ci" / "regressions.json").write_text(json.dumps([heir]), encoding="utf-8")
    (repo / "ci" / "required-suites.json").write_text(json.dumps(SUITES), encoding="utf-8")
    base = tmp_path / "base.json"
    base.write_text(json.dumps([old]), encoding="utf-8")
    code, out = _run(repo, base, "linux", capfd)
    assert code == (1 if red else 0), out
    named = "FAIL %s: it stands for %s, a row of main, and nothing proves it: its fix is not a commit of %s" % (heir["test"], old["test"], REPO)
    assert (named in out) is red, out


def test_without_the_registry_of_the_base_the_job_is_red_and_says_why(tmp_path):
    repo, base = _repo(tmp_path, {"tests/test_page_e2e.py": FALLS})
    base.unlink()
    with pytest.raises(SystemExit) as stop:
        prove.main(_argv("run", repo, base, "--os", "linux", "--root", str(repo)))
    assert "no registry of the base" in str(stop.value)


@pytest.mark.parametrize("entry, test, held", [
    ("tests/a.py", "tests/a.py::test_x[1]", True),
    ("tests/a.py::test_x", "tests/a.py::test_x[1]", True),
    ("tests/a.py::test_x[1]", "tests/a.py::test_x", True),
    ("tests/a.py::test_y", "tests/a.py::test_x", False),
    ("tests", "tests/a.py::test_x", True),
    ("tests/b.py", "tests/a.py::test_x", False),
])
def test_what_an_entry_of_a_suite_holds(entry, test, held):
    assert prove.holds(entry, test) is held


def _job(name: str, workflow: str = "regressions-prove.yml") -> str:
    text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    body = re.split(r"(?m)^  %s:\n" % re.escape(name), text)[1]
    return re.split(r"(?m)^  [A-Za-z0-9_-]+:\n", body)[0]


def test_the_gate_requires_the_proof_on_a_pull_request_and_on_a_branch():
    gate = _job("gate", "tests.yml")
    assert re.search(r"needs: \[[^\]]*\bregressions-prove\b", gate)
    assert 'needs.regressions-prove.result }}" != "success"' in gate
    call = _job("regressions-prove", "tests.yml")
    assert "uses: ./.github/workflows/regressions-prove.yml" in call
    assert "github.event_name == 'pull_request' || github.ref != 'refs/heads/main'" in call


def test_the_rows_without_a_browser_are_proved_in_the_short_check():
    call = _job("regressions-first", "tests.yml")
    assert "uses: ./.github/workflows/regressions-prove.yml" in call and "rows: browserless" in call
    assert "needs: [core-on-index, route]" in call, "behind the short check it is not part of it"
    assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in call
    assert re.search(r"needs: \[[^\]]*\bregressions-first\b", _job("short", "tests.yml"))
    gate = _job("gate", "tests.yml")
    assert re.search(r"needs: \[[^\]]*\bregressions-first\b", gate)
    assert 'needs.regressions-first.result }}" != "success"' in gate
    assert "rows: browser\n" in _job("regressions-prove", "tests.yml"), "the full round proves the rest"


def test_both_steps_of_the_proof_take_the_rows_of_their_round():
    for job in ("prove-plan", "regressions-prove"):
        body = _job(job)
        assert "ROWS: ${{ inputs.rows }}" in body and '--rows "$ROWS"' in body, job


def test_the_proof_runs_on_both_systems_and_installs_the_engine_only_when_the_plan_asks():
    job = _job("regressions-prove")
    assert "os: [ubuntu-24.04, windows-latest]" in job
    assert "fetch-depth: 0" in job
    engine = job.split("- name: The engine of the round")[1].split("- name:")[0]
    assert "if: env.NEEDS_ENGINE == 'true'" in engine
    assert "needs.prove-plan.outputs.engine_windows" in job and "needs.prove-plan.outputs.engine_linux" in job
    assert "scripts/ci_regressions_prove.py run" in job
    assert job.index("python -m invisible_core.hooks install") < job.index("scripts/ci_regressions_prove.py run")


def test_the_proof_gets_the_wheel_of_the_core_branch_before_it_installs_the_package():
    job = _job("regressions-prove")
    wheel = job.index("uses: ./.github/actions/core-from-branch")
    assert "artifact: ${{ inputs.artifact }}" in job[wheel:] and wheel < job.index("pip install -e")
    assert "artifact: ${{ needs.core-on-index.outputs.artifact }}" in _job("regressions-prove", "tests.yml")
