"""Every step of a workflow that runs `scripts/run_e2e.py` has its own timeout under the one of its job, and runs it through `scripts/e2e_memory_guard.py`.

Run 48707505879, job 149722355039 (`e2e (windows, part 2)`): the job went past its 40 minutes. The step `Run this part of the e2e` was still `in_progress`
when the job ended, its log never existed, and the steps with `if: always()` (the watchdog file, the junit, the upload of `invpw-evidence`) never started: no
evidence of what the run was doing, or of the memory of the machine.

* A step with a `timeout-minutes` under the one of the job ends first, so the steps with `if: always()` still run and leave the evidence of a part that is stuck.
* A command that runs `scripts/run_e2e.py` goes through `scripts/e2e_memory_guard.py --log PATH -- ...`: a machine that has no memory left is then a red with the
  list of its processes in PATH, and not a part that stops answering.

* The same timeout holds for the steps that run the tests that ask for the resolver trap again as root (`python -m pytest $TRAP_NODES`, the root step of part 1 and the root step of
  the leg 4 of e2e.yml, the resolver trap): they are added to the job of the Linux parts, and a stuck one must end before its job. They do not go through the memory guard (it wraps `scripts/run_e2e.py`
  only). The value of each is written with its reason in the workflow, set from the durations of run 50515832747.

* The limits of the steps of a job add up to no more than the limit of the job: for each value of `matrix.part` that a step of the job is held to (`if: matrix.part == N && ...`, or `matrix.part != N` for a step that runs in every part but that one),
  the steps that have a `timeout-minutes` and run in that part (the steps held to no part run in every part), plus `MARGIN_MINUTES` for the steps that have none, are at most the
  `timeout-minutes` of the job. A step limit that is under its job's but adds to the others' over it is a job that is cancelled with a step still in_progress, which is what the limit of
  a step is for. The values were set from the durations of run 50515832747 (see the comments of e2e.yml).

The workflows are read as text, by indentation (no YAML library is a dependency of the tests). A command is a line of a `run:` with its continuations joined (`\\` at
the end of a line), comments left out. The test does not import the guard: it reads only the workflows, so that it fails by its assertions on a tree that has no guard.
"""
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
RUN_E2E = re.compile(r"(?<![\w./-])scripts/run_e2e\.py(?![\w-])")
#: the guard, then `--log VALUE` before the first ` -- `, then ` -- ` and the run after it
#: Minutes that the steps without a limit of their own (checkout, installs, uploads) are allowed to add to the sum of the limits of the others.
MARGIN_MINUTES = 2
#: the run of the trap tests as root (e2e.yml: the root steps of parts 1 and 3)
TRAP_RUN = re.compile(r"-m\s+pytest\s+\$TRAP_NODES(?![\w-])")
GUARDED = re.compile(r"(?<![\w./-])scripts/e2e_memory_guard\.py\s(?:(?!\s--\s).)*?--log\s+\S+(?:(?!\s--\s).)*\s--\s.*(?<![\w./-])scripts/run_e2e\.py(?![\w-])")
HOW = ("how to fix: give the step `timeout-minutes: N` with N under the `timeout-minutes` of its job (30 in a job of 40), and write the command as "
       '`python scripts/e2e_memory_guard.py --log "$RUNNER_TEMP/invpw-evidence/memory-guard.log" -- <the old command>` (the log in a folder that a step with `if: always()` uploads)')
RULE = ("rule: a step that has no timeout of its own is still in_progress when its job is cancelled and leaves no log and no evidence, and a machine with no memory must end "
        "red with the proof (e2e run 48707505879, job 149722355039)")


def commands(lines):
    """[(index in `lines`, command)]: the lines joined at their trailing backslash, comment lines left out."""
    found, pending, start = [], [], 0
    for number, raw in enumerate(lines):
        if not pending and raw.strip().startswith("#"):
            continue
        if not pending:
            start = number
        if raw.rstrip().endswith("\\"):
            pending.append(raw.rstrip()[:-1])
            continue
        pending.append(raw)
        found.append((start, " ".join(part.strip() for part in pending)))
        pending = []
    if pending:
        found.append((start, " ".join(part.strip() for part in pending)))
    return found


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def steps(text):
    """[{job, job_timeout, start, timeout, run, if}] of every step of every job: `start` is the 1-based line of the step, `timeout` and `job_timeout` are ints or None,
    `run` is the list of lines of its `run:` (an empty list when it has none), `if` its condition ("" when it has none)."""
    lines = text.splitlines()
    found = []
    ranges = []  # (job, job_timeout, first line, last line) of the steps of each job
    starts = [n for n, line in enumerate(lines) if re.match(r"^jobs:\s*$", line)]
    if not starts:
        return found
    headers = [n for n in range(starts[0] + 1, len(lines)) if re.match(r"^  [\w-]+:\s*$", lines[n])]
    for k, head in enumerate(headers):
        end = headers[k + 1] if k + 1 < len(headers) else len(lines)
        body = lines[head + 1:end]
        timeout = None
        for line in body:
            match = re.match(r"^    timeout-minutes:\s*(\d+)\s*(#.*)?$", line)
            if match:
                timeout = int(match.group(1))
        steps_at = next((head + 1 + n for n, line in enumerate(body) if re.match(r"^    steps:\s*$", line)), None)
        if steps_at is None:
            continue
        ranges.append((lines[head].strip().rstrip(":"), timeout, steps_at + 1, end))
    for job, job_timeout, first, last in ranges:
        item_lines = [n for n in range(first, last) if re.match(r"^\s*- ", lines[n])]
        if not item_lines:
            continue
        item_indent = indent_of(lines[item_lines[0]])
        item_lines = [n for n in item_lines if indent_of(lines[n]) == item_indent]
        for k, begin in enumerate(item_lines):
            stop = item_lines[k + 1] if k + 1 < len(item_lines) else last
            block = list(lines[begin:stop])
            block[0] = block[0][:item_indent] + "  " + block[0][item_indent + 2:]  # `- name:` lines up with the other keys of the step
            key_indent = item_indent + 2
            timeout, run, cond = None, [], ""
            for n, line in enumerate(block):
                if indent_of(line) != key_indent:
                    continue
                match = re.match(r"^\s*if:\s*(.*)$", line)
                if match:
                    cond = match.group(1)
                match = re.match(r"^\s*timeout-minutes:\s*(\d+)\s*(#.*)?$", line)
                if match:
                    timeout = int(match.group(1))
                match = re.match(r"^\s*run:\s*(.*)$", line)
                if match:
                    value = match.group(1)
                    if value[:1] in ("|", ">"):
                        for follow in block[n + 1:]:
                            if follow.strip() and indent_of(follow) <= key_indent:
                                break
                            run.append(follow)
                    else:
                        run = [value]
            found.append({"job": job, "job_timeout": job_timeout, "start": begin + 1, "timeout": timeout, "run": run, "if": cond})
    return found


def steps_to_check(text):
    """The steps that have a command with `scripts/run_e2e.py`."""
    return [step for step in steps(text) if any(RUN_E2E.search(command) for _, command in commands(step["run"]))]


def trap_steps_to_check(text):
    """The steps that have a command with `python -m pytest $TRAP_NODES`."""
    return [step for step in steps(text) if any(TRAP_RUN.search(command) for _, command in commands(step["run"]))]


def timeout_problems(step, where):
    if step["timeout"] is None:
        return ["%s: the step has no timeout-minutes of its own" % where]
    if step["job_timeout"] is None:
        return ["%s: the job has no timeout-minutes to compare the step's %d with" % (where, step["timeout"])]
    if step["timeout"] >= step["job_timeout"]:
        return ["%s: the step's timeout-minutes %d is not under the job's %d" % (where, step["timeout"], step["job_timeout"])]
    return []


def part_of(condition):
    """The part of a matrix that a step is held to by its `if:` (`matrix.part == N`), or None."""
    found = re.search(r"\bmatrix\.part == (\d+)\b", condition or "")
    return found.group(1) if found else None


def part_left_out(condition):
    """The part of a matrix that a step does NOT run in by its `if:` (`matrix.part != N`), or None."""
    found = re.search(r"\bmatrix\.part != (\d+)\b", condition or "")
    return found.group(1) if found else None


def runs_in(condition, part):
    """Does a step with this `if:` run in `part`? A step held to a part (`== N`) runs there only; a step with `!= N` runs in every part but that one."""
    return part_of(condition) in (None, part) and part_left_out(condition) != part


def part_totals(text):
    """{(job, part): (the limits of the steps that run in that part, the limit of the job)}; part is None for a job whose steps are held to no part."""
    jobs = {}
    for step in steps(text):
        jobs.setdefault(step["job"], []).append(step)
    out = {}
    for job, items in jobs.items():
        limit = items[0]["job_timeout"]
        if limit is None or not any(s["timeout"] for s in items):
            continue
        for part in sorted({p for s in items for p in (part_of(s["if"]), part_left_out(s["if"]))} - {None}) or [None]:
            out[(job, part)] = (sum(s["timeout"] for s in items if s["timeout"] and runs_in(s["if"], part)), limit)
    return out


def sum_problems(text, name="workflow.yml"):
    """For each job and each part of its matrix: the limits of the steps that run there, plus the margin for the steps with none, may not exceed the limit of the job."""
    bad = []
    for (job, part), (total, limit) in part_totals(text).items():
        if total + MARGIN_MINUTES > limit:
            bad.append("%s: job %s%s: the limits of its steps add up to %d minutes, and with %d for the steps that have none that is over the job's %d"
                       % (name, job, "" if part is None else " (part %s)" % part, total, MARGIN_MINUTES, limit))
    return bad


def violations(text, name="workflow.yml"):
    """What is wrong in the steps that run `scripts/run_e2e.py`: a line per fault, with the file and the line of the step."""
    bad = sum_problems(text, name)
    for step in trap_steps_to_check(text):
        bad += timeout_problems(step, "%s:%d (job %s)" % (name, step["start"], step["job"]))
    for step in steps_to_check(text):
        where = "%s:%d (job %s)" % (name, step["start"], step["job"])
        bad += timeout_problems(step, where)
        for _, command in commands(step["run"]):
            if RUN_E2E.search(command) and not GUARDED.search(command):
                bad.append("%s: `%s` does not go through scripts/e2e_memory_guard.py with --log and `--`" % (where, command.strip()))
    return bad


def test_every_step_that_runs_the_e2e_has_a_timeout_under_its_job_and_the_memory_guard():
    bad = []
    for path in sorted(WORKFLOWS.glob("*.yml")):
        bad += violations(path.read_text(encoding="utf-8"), path.name)
    assert not bad, "%d fault(s) in the steps that run scripts/run_e2e.py:\n  %s\n%s\n%s" % (len(bad), "\n  ".join(bad), HOW, RULE)


def test_the_steps_that_run_the_trap_nodes_as_root_are_seen_and_have_a_timeout_under_their_job():
    """The detection must find the two steps of e2e.yml (a parser that sees none says fine to everything), and each has a limit of its own under its job's 40 minutes."""
    found = trap_steps_to_check((WORKFLOWS / "e2e.yml").read_text(encoding="utf-8"))
    assert len(found) == 2, "e2e.yml has %d steps that run $TRAP_NODES, expected the root step of part 1 and the root step of the leg 4 (the resolver trap)" % len(found)
    for step in found:
        assert timeout_problems(step, "e2e.yml:%d" % step["start"]) == [], step


TRAP_STEP = '''
jobs:
  one:
    timeout-minutes: 40
    steps:
      - name: Again as root
        timeout-minutes: 20
        run: |
          sudo -H -E env INVPW_REQUIRE_TRAP=1 python -m pytest $TRAP_NODES -m e2e
'''


def test_a_step_that_runs_the_trap_nodes_without_a_timeout_under_its_job_is_refused():
    assert violations(TRAP_STEP) == []
    for text, fault in ((TRAP_STEP.replace("        timeout-minutes: 20\n", ""), "no timeout-minutes of its own"),
                        (TRAP_STEP.replace("timeout-minutes: 20", "timeout-minutes: 40"), "not under the job's 40"),
                        (TRAP_STEP.replace("    timeout-minutes: 40\n", ""), "the job has no timeout-minutes")):
        assert any(fault in line for line in violations(text)), (fault, violations(text))


SUM_JOB = '''
jobs:
  one:
    timeout-minutes: 40
    strategy:
      matrix:
        part: [1, 2]
    steps:
      - name: other
        run: echo hi
      - name: The run of the part
        timeout-minutes: 25
        run: echo run
      - name: Only in part 1
        if: matrix.part == 1 && (success() || failure())
        timeout-minutes: 8
        run: echo one
      - name: Only in part 2
        if: matrix.part == 2 && (success() || failure())
        timeout-minutes: 12
        run: echo two
'''


def test_the_limits_of_the_steps_of_a_part_add_up_to_no_more_than_the_limit_of_the_job():
    """The structure: a step with no part counts in every part, a step held to a part counts in that part only, and the steps without a limit weigh MARGIN_MINUTES in all.
    The values of the real jobs (part 1: 2 + 25 + 8 + 3, part 3: 2 + 25, the leg 4 of the resolver trap: 2 + 12, in a job of 40) are the green case; the values before the measure of run 50515832747 (30 + 25 in 40) are the red one."""
    assert sum_problems((WORKFLOWS / "e2e.yml").read_text(encoding="utf-8"), "e2e.yml") == []
    # the leg 4 of the resolver trap (e2e-linux) runs its step of 12 and none of the run of 25 (`matrix.part != 4`); part 1 runs the 25 and its two steps; the parts held by no step
    # (2 and 3) run the steps of no part, the 25, which is under part 1's total
    totals = part_totals((WORKFLOWS / "e2e.yml").read_text(encoding="utf-8"))
    assert [totals[("e2e-linux", p)][0] for p in ("1", "4")] == [25 + 8 + 3, 12], {k: v for k, v in totals.items() if k[0] == "e2e-linux"}
    assert sum_problems(SUM_JOB) == []                                                      # 2 + 25 + 8 = 35 and 2 + 25 + 12 = 39, in 40
    assert sum_problems(SUM_JOB.replace("timeout-minutes: 40", "timeout-minutes: 38")) == [    # part 2: 39 > 38
        "workflow.yml: job one (part 2): the limits of its steps add up to 37 minutes, and with 2 for the steps that have none that is over the job's 38"]
    old = SUM_JOB.replace("timeout-minutes: 25", "timeout-minutes: 30").replace("timeout-minutes: 8", "timeout-minutes: 25")      # the root step of part 1 before the measure: 30 + 25 in 40
    assert any("job one (part 1)" in line and "add up to 55" in line for line in sum_problems(old)), sum_problems(old)
    assert sum_problems(SUM_JOB.replace("timeout-minutes: 12", "timeout-minutes: 14")) == [   # 2 + 25 + 14 = 41 > 40
        "workflow.yml: job one (part 2): the limits of its steps add up to 39 minutes, and with 2 for the steps that have none that is over the job's 40"]
    assert sum_problems(SUM_JOB.replace("    timeout-minutes: 40\n", "")) == []     # a job with no limit is the other rule's


def test_the_workflows_have_steps_that_run_the_e2e_to_check():
    total = sum(len(steps_to_check(p.read_text(encoding="utf-8"))) for p in WORKFLOWS.glob("*.yml"))
    assert total >= 3, "only %d steps that run scripts/run_e2e.py found in .github/workflows: the detection is broken (the Linux and the Windows parts of e2e.yml and the loop of e2e-hunt.yml)" % total


GOOD_STEP = '''
jobs:
  one:
    timeout-minutes: 40
    steps:
      - name: other
        run: echo hi
      - name: Run it
        timeout-minutes: 30
        run: |
          mapfile -t ARGS < <(cat args.txt)
          python scripts/e2e_memory_guard.py --log "$RUNNER_TEMP/invpw-evidence/memory-guard.log" -- python -u scripts/run_e2e.py "$FF" "${ARGS[@]}"
'''


@pytest.mark.parametrize("text", [
    GOOD_STEP,
    GOOD_STEP.replace("-- python -u", "-- xvfb-run -a -s \"-screen 0 1280x1024x24 -noreset\" python -u"),
    GOOD_STEP.replace("--log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\" --", "\\\n            --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\" \\\n            --"),
    GOOD_STEP.replace("--log", "--every 5 --floor-mb 2048 --log"),
    GOOD_STEP.replace("        timeout-minutes: 30\n", "        timeout-minutes: 30 # under the job\n"),
    # a loop with the guard inside, and the run redirected
    '''
jobs:
  hunt:
    timeout-minutes: 300
    steps:
      - name: Loop
        timeout-minutes: 290
        run: |
          for n in 1 2; do
            python scripts/e2e_memory_guard.py --log "evidence/runs/memory-guard_$n.log" -- "${PRE[@]}" python -u scripts/run_e2e.py "$FF" > "$log" 2>&1
          done
''',
    # a comment and a step that does not run the e2e are not checked
    '''
jobs:
  one:
    timeout-minutes: 40
    steps:
      - name: other
        run: |
          # python scripts/run_e2e.py "$FF"
          echo scripts/run_e2e_helper.py
      - name: the item is a run
        run: python scripts/ci_verdict.py args
''',
])
def test_a_step_with_a_timeout_under_its_job_and_the_guard_is_accepted(text):
    assert not violations(text), "the check refused a good form: %r -> %s" % (text, violations(text))


@pytest.mark.parametrize("text, fault", [
    (GOOD_STEP.replace("        timeout-minutes: 30\n", ""), "no timeout-minutes of its own"),
    (GOOD_STEP.replace("timeout-minutes: 30", "timeout-minutes: 40"), "not under the job's 40"),
    (GOOD_STEP.replace("timeout-minutes: 30", "timeout-minutes: 45"), "not under the job's 40"),
    (GOOD_STEP.replace("python scripts/e2e_memory_guard.py --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\" -- ", ""), "does not go through"),
    (GOOD_STEP.replace(" --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\"", ""), "does not go through"),
    (GOOD_STEP.replace(" --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\" --", " --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\""), "does not go through"),
    (GOOD_STEP.replace("python scripts/e2e_memory_guard.py --log \"$RUNNER_TEMP/invpw-evidence/memory-guard.log\" -- python -u scripts/run_e2e.py \"$FF\"",
                       "python -u scripts/run_e2e.py \"$FF\" # scripts/e2e_memory_guard.py --log x -- "), "does not go through"),
    (GOOD_STEP.replace("    timeout-minutes: 40\n", ""), "the job has no timeout-minutes"),
    # the step is in a second job, whose timeout is the one that counts
    (GOOD_STEP + "  two:\n    timeout-minutes: 20\n    steps:\n      - name: Run it\n        timeout-minutes: 30\n        run: python scripts/e2e_memory_guard.py --log a -- python scripts/run_e2e.py x\n",
     "not under the job's 20"),
    # an inline run
    ("jobs:\n  one:\n    timeout-minutes: 40\n    steps:\n      - run: python scripts/run_e2e.py x\n", "no timeout-minutes of its own"),
])
def test_a_step_without_a_timeout_under_its_job_or_without_the_guard_is_refused(text, fault):
    found = violations(text)
    assert any(fault in line for line in found), "the check did not refuse (%r): %r -> %s" % (fault, text, found)


def test_a_step_that_runs_in_every_part_but_one_does_not_count_in_that_part():
    """`matrix.part != N` is a step of every part except N: the run of 25 minutes is not a limit of the leg 4, and a limit that goes over the job's in the leg alone is refused."""
    text = SUM_JOB.replace("part: [1, 2]", "part: [1, 2, 3]").replace("      - name: The run of the part\n", "      - name: The run of the part\n        if: matrix.part != 3\n").replace(
        "      - name: Only in part 2\n", "      - name: Only in part 3\n        if: matrix.part == 3\n        timeout-minutes: 30\n        run: echo three\n      - name: Only in part 2\n")
    totals = part_totals(text)
    assert [totals[("one", p)][0] for p in ("1", "2", "3")] == [25 + 8, 25 + 12, 30]
    assert sum_problems(text) == []
    assert sum_problems(text.replace("timeout-minutes: 30", "timeout-minutes: 39")) == [
        "workflow.yml: job one (part 3): the limits of its steps add up to 39 minutes, and with 2 for the steps that have none that is over the job's 40"]
    assert sum_problems(text.replace("        if: matrix.part != 3\n", "")) != []     # the run in the leg too: 25 + 30 + 2 > 40
