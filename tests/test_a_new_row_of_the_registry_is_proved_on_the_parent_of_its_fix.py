"""A new row of ci/regressions.json is proved red on the parent of its fix by a job of tests.yml, with the checker of the core's main (rule ci-14).

THE KNOWN-BAD INPUT. This repository's registry says a row's test fails on the code before its fix, and nothing in this repository's rounds ever ran that test on
that code: `check` (the step of the `unit` job) only verifies that the test is collected, that a suite covers it and that the list only grows. The core runs the
proof for its own rows (the job `regressions-prove` of its ci.yml: `ci_regressions.py prove`, a worktree at the parent of the fix, the test file of the head over
it, the test must FAIL in the call phase). tests.yml of 60f654ce had no such job, so a row of this repository whose test passes on the old code (it proves nothing) was
green here. Nothing of the proof is written in this repository: the job runs the script of the core, read from the core's main.

What is held, reading tests.yml as text (no YAML library is a dependency of the tests):

  * the job `regressions-prove` exists, runs on ubuntu-latest and windows-latest, runs the newest Python of the unit matrix (a test may fail on the parent only from a
    newer Python on), has no `continue-on-error` (on the job or on a step), and checks out the whole history (`fetch-depth: 0`: the fix and its parent must be reachable);
  * the checker is the core's main: a checkout of oss-invisible/core at `ref: main` makes the path in INVISIBLE_CORE_MAIN_CHECKER, and the proving step runs
    `python "$INVISIBLE_CORE_MAIN_CHECKER" prove` with the registry of the branch, the registry of main read with `git show origin/main:ci/regressions.json`
    (`--main-registry`) and `--repo "$GITHUB_REPOSITORY"`; no other ci_regressions.py is run; a core main whose checker has no `prove` mode makes the step red with the line that says so,
    and the step has no other way out with `exit 0` (no green fallback);
  * the verdict `gate` waits for the job and, while the core is available (the condition of the job's own `if:`), wants `success` of it: a skipped job proved
    nothing;
  * the script of the core is not copied into this repository.

Each part is held by a check that is run on the real file (green) and on versions of it that lack the part (each red), and on a workflow with no such job (red).
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
JOB = "regressions-prove"
JOB_HEADER = "\n  %s:\n" % JOB
GATE_HEADER = "\n  gate:\n"
CHECKER_FILES = ("ci_regressions.py", "ci_skips.py")

# tests.yml of 60f654ce reduced to what these checks read: no job that proves a row, and a gate that does not wait for one.
OLD_WORKFLOW = """name: tests
jobs:
  core-on-index:
    uses: ./.github/workflows/core-on-index.yml
  unit:
    needs: core-on-index
    if: needs.core-on-index.outputs.available == 'true'
    runs-on: ${{ matrix.os }}
    strategy:
      matrix:
        os: [ubuntu-latest, windows-latest]
    steps:
      - run: python -m pytest -q
  gate:
    needs: [core-on-index, unit, docs-api, english, claims, version, way-in, install-job, noreply-identity]
    if: always()
    runs-on: ubuntu-latest
    steps:
      - run: |
          case "${{ needs.unit.result }}" in
            failure|cancelled) echo "the suite did not pass"; exit 1 ;;
          esac
          echo "ok"
"""


def _job(text, name):
    """The block of the job `name` of a workflow text (two spaces of indent) up to the next job, or None."""
    start = re.search(r"^  %s:[ ]*\n" % re.escape(name), text, re.M)
    if start is None:
        return None
    following = re.search(r"^  [A-Za-z0-9_-]+:[ ]*\n", text[start.end():], re.M)
    return text[start.start():start.end() + following.start()] if following else text[start.start():]


def _code(block):
    """The lines of a block that are not comments."""
    return "\n".join(line for line in block.splitlines() if not line.lstrip().startswith("#"))


def job_problems(text):
    job = _job(text, JOB)
    if job is None:
        return ["tests.yml has no job `%s`: nothing runs, on the parent of its fix, the test of a row that this change adds to ci/regressions.json" % JOB]
    out = []
    if not re.search(r"^        os: \[ubuntu-latest, windows-latest\]$", job, re.M):
        out.append("the job does not run on both systems (a matrix `os: [ubuntu-latest, windows-latest]`)")
    unit = _job(text, "unit") or ""
    versions = re.search(r"^        python: \[(.*)\]$", unit, re.M)
    newest = max((v.strip().strip('"') for v in versions.group(1).split(",")), key=lambda v: tuple(int(n) for n in v.split("."))) if versions else None
    wanted = re.findall(r'^          python-version: "([\d.]+)"$', job, re.M)
    if newest is None or wanted != [newest]:
        out.append("the job does not run the newest Python of the unit matrix (%s): python-version %r" % (newest, wanted))
    if re.search(r"continue-on-error", _code(job)):
        out.append("the job or a step of it has `continue-on-error`: a red proof would not be red")
    steps = re.split(r"(?m)^      - ", job)[1:]
    own = [s for s in steps if "uses: actions/checkout@" in s and "repository:" not in s]
    if not own or "fetch-depth: 0" not in own[0]:
        out.append("the checkout of this repository has no `fetch-depth: 0`: the fix of a row and its parent are not reachable")
    core = [s for s in steps if "repository: oss-invisible/core" in s]
    if len(core) != 1 or not re.search(r"^          ref: main$", core[0], re.M):
        out.append("the checker is not read from the core's main: one step must check out oss-invisible/core with `ref: main`")
    code = _code(job)
    if 'echo "INVISIBLE_CORE_MAIN_CHECKER=' not in code or '>> "$GITHUB_ENV"' not in code:
        out.append("no step writes INVISIBLE_CORE_MAIN_CHECKER to $GITHUB_ENV: the path of the core's checker does not reach the proving step")
    calls = [line for line in code.splitlines() if re.search(r'python "\$INVISIBLE_CORE_MAIN_CHECKER" prove\b', line)]
    if len(calls) != 1:
        out.append('the job has %d line(s) that run `python "$INVISIBLE_CORE_MAIN_CHECKER" prove`, one is expected' % len(calls))
    else:
        for part, why in (("--registry ci/regressions.json", "the registry of this branch"),
                          ('--main-registry "$d/main-regressions.json"', "the registry of main (--main-registry): without it every row is new"),
                          ('--repo "$GITHUB_REPOSITORY"', "the repository (--repo): a row whose fix is in this repository is the one proved here")):
            if part not in calls[0]:
                out.append("the line that proves lacks `%s`: %s" % (part, why))
    if not re.search(r'if ! grep -q "def prove\(" "\$INVISIBLE_CORE_MAIN_CHECKER"; then\n\s*echo "FAIL the core\'s main has no prove mode in scripts/ci_regressions\.py[^\n]*\n\s*exit 1\n\s*fi', code):
        out.append("the step does not fail, with a line that says the core's main has no prove mode, when the checker has none")
    if re.search(r"\bexit 0\b", code):
        out.append("the job has an `exit 0`: a way out that is green (a fallback for a core main with no prove mode) is not allowed")
    if "git show origin/main:ci/regressions.json" not in code:
        out.append("the registry of main is not read with `git show origin/main:ci/regressions.json`: a registry of the branch would judge itself")
    if re.search(r'python\S*\s+(?!"\$INVISIBLE_CORE_MAIN_CHECKER")\S*ci_regressions\.py', code):
        out.append("the job runs a ci_regressions.py that is not the one of the core's main")
    return out


def gate_problems(text):
    m = re.search(r"\n  gate:\n    needs: \[([^\]]*)\]", text)
    if not m:
        return ["tests.yml: the job `gate` has no `needs: [...]` list"]
    out = []
    needs = [n.strip() for n in m.group(1).split(",")]
    if JOB not in needs:
        out.append("the job `gate` does not wait for `%s` (needs: %s): a red proof would not turn the verdict red" % (JOB, ", ".join(needs)))
    gate = _job(text, "gate") or ""
    if "    if: always()\n" not in gate:
        out.append("the job `gate` has no `if: always()`: a red job it waits for would skip it instead of failing it")
    wants = (r'if \[ "\$\{\{ needs\.core-on-index\.outputs\.available \}\}" = "true" \] && '
             r'\[ "\$\{\{ needs\.%s\.result \}\}" != "success" \]; then\n[^\n]*exit 1' % re.escape(JOB))
    if not re.search(wants, _code(gate)):
        out.append("the job `gate` does not refuse, while the core is available (needs.core-on-index.outputs.available == 'true'), unless `%s` is `success`: "
                    "a skipped job proved nothing" % JOB)
    return out


def _mutate(text, after, old, new):
    """`text` with the first `old` found after the line `after` replaced by `new`."""
    start = text.index(after)
    at = text.index(old, start)
    return text[:at] + new + text[at + len(old):]


def test_the_workflow_has_the_job_that_proves_a_new_row_with_the_checker_of_the_core_main():
    problems = job_problems(WORKFLOW.read_text(encoding="utf-8"))
    assert not problems, "tests.yml: " + "; ".join(problems)


def test_the_verdict_waits_for_the_job_and_wants_success_of_it_while_the_core_is_available():
    problems = gate_problems(WORKFLOW.read_text(encoding="utf-8"))
    assert not problems, "tests.yml: " + "; ".join(problems)


def test_a_workflow_with_no_job_that_proves_a_row_is_red():
    assert any("has no job" in p for p in job_problems(OLD_WORKFLOW)), job_problems(OLD_WORKFLOW)
    assert any("does not wait" in p for p in gate_problems(OLD_WORKFLOW)), gate_problems(OLD_WORKFLOW)


def test_each_part_of_the_proof_is_red_when_the_workflow_lacks_it():
    text = WORKFLOW.read_text(encoding="utf-8")
    cases = [
        (JOB_HEADER, "os: [ubuntu-latest, windows-latest]", "os: [ubuntu-latest]", "both systems"),
        (JOB_HEADER, "fetch-depth: 0", "fetch-depth: 1", "fetch-depth"),
        (JOB_HEADER, "          ref: main\n", "          ref: ${{ github.sha }}\n", "core's main"),
        (JOB_HEADER, '--main-registry "$d/main-regressions.json" ', "", "--main-registry"),
        (JOB_HEADER, '--repo "$GITHUB_REPOSITORY" ', "", "--repo"),
        (JOB_HEADER, 'python "$INVISIBLE_CORE_MAIN_CHECKER" prove', "python scripts/ci_regressions.py prove", "not the one of the core"),
        (JOB_HEADER, "git show origin/main:ci/regressions.json", "git show HEAD:ci/regressions.json", "origin/main"),
        (JOB_HEADER, 'python-version: "3.14"', 'python-version: "3.11"', "newest Python"),
        (JOB_HEADER, "    timeout-minutes: 20\n", "    timeout-minutes: 20\n    continue-on-error: true\n", "continue-on-error"),
        (JOB_HEADER, "      - name: Prove the rows this change adds, on the parent of their fix\n",
         "      - name: Prove the rows this change adds, on the parent of their fix\n        continue-on-error: true\n", "continue-on-error"),
        (JOB_HEADER, '            echo "FAIL the core\'s main has no prove mode in scripts/ci_regressions.py', '            echo "the core\'s main has no prove mode in scripts/ci_regressions.py', "no prove mode"),
        (JOB_HEADER, "            exit 1\n          fi\n          python \"$INVISIBLE_CORE_MAIN_CHECKER\" prove", "            exit 0\n          fi\n          python \"$INVISIBLE_CORE_MAIN_CHECKER\" prove", "exit 0"),
        (GATE_HEADER, ", %s]" % JOB, "]", "does not wait"),
        (GATE_HEADER, '"${{ needs.%s.result }}" != "success"' % JOB, '"${{ needs.%s.result }}" = "failure"' % JOB, "does not refuse"),
        (GATE_HEADER, '[ "${{ needs.core-on-index.outputs.available }}" = "true" ] && ', "", "does not refuse"),
    ]
    for after, old, new, expected in cases:
        mutated = _mutate(text, after, old, new)
        found = job_problems(mutated) + gate_problems(mutated)
        assert any(expected in p for p in found), "the workflow without %r is not red on %r: %r" % (old, expected, found)


def test_the_script_of_the_core_is_not_copied_into_this_repository():
    copies = [str((ROOT / folder / name).relative_to(ROOT)) for folder in ("scripts", "ci", "tests", "src") for name in CHECKER_FILES
              if (ROOT / folder / name).exists()]
    assert not copies, ("the checker is the core's, read from the core's main by the job `%s`; a copy here would be a second judge that can drift from it: %s"
                        % (JOB, ", ".join(copies)))
