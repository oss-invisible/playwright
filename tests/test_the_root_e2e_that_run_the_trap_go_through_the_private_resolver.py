"""The root e2e that run the resolver trap go through scripts/ci_run_in_private_resolver.sh, and nothing else of the workflows runs the trap as root (no browser here).

The resolver trap (tests/_leaks.py `ResolverTrap`) points /etc/resolv.conf at a counting resolver on 127.0.0.1:53 and puts the file back only when its `__exit__` runs. A pytest that
is stuck and killed by the timeout of its step never runs it: the machine's file stays on the trap, the agent of the runner can no longer resolve GitHub (`getaddrinfo EAI_AGAIN
results-receiver.actions.githubusercontent.com`, jobs 156356711370, 156361100973, 156361259018), and the job that had finished its steps stays open until the platform cancels it at
45 minutes. The script gives the pytest a mount namespace of its own with a COPY of the file mounted over /etc/resolv.conf: the trap rewrites the copy, the machine's file and the agent
never see it, and a kill leaves nothing to put back. This test holds, reading the workflows and the script as text:

  * every line of a workflow that runs `python -m pytest` under `sudo` with `INVPW_REQUIRE_TRAP=1` (a comment is not a line that runs) contains
    `bash scripts/ci_run_in_private_resolver.sh python -m pytest`, and the steps that have such lines are exactly three, by name: the root step of part 1 (two lines: the root suite and
    the trap nodes) and the trap step of part 3 (one line); a fourth line, in e2e.yml or in any other workflow, is red until it is named here;
  * the script has `set -eu`, runs `unshare --mount --propagation private` (without `private` what is mounted in the namespace would reach the machine's), `mount --bind` of the copy
    over /etc/resolv.conf, and `exec "$@"` (the command is the process the step waits for, so a kill reaches it);
  * the two steps have `INVPW_TEST_WATCHDOG_FILE: ${{ runner.temp }}/e2e-watchdog.log` in their env: a test blocked in them leaves the stack of its threads in the file the job uploads
    (job 156361259018: "the tool was NOT armed").

Known-bad inputs, in this file as synthetic text: a line with `sudo` and the trap that does not go through the script (the workflow as it was), a fourth such line, a step with its
line gone, a script without `--propagation private`, without `mount --bind`, without `exec "$@"` or without `set -eu`, a step without the watchdog. The green case is the state of the repository.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from test_the_root_e2e_run_in_the_root_step_and_nowhere_else import _steps

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPT = ROOT / "scripts" / "ci_run_in_private_resolver.sh"
WRAPPED = "bash scripts/ci_run_in_private_resolver.sh python -m pytest"
WATCHDOG = "INVPW_TEST_WATCHDOG_FILE: ${{ runner.temp }}/e2e-watchdog.log"
E2E = "e2e.yml"
#: The steps that run the trap as root, by name, and how many lines of each run it: nothing else of any workflow does.
STEPS = {
    "The root e2e (wrapper.e2e.udp.exit), as root, as the gate runs them": 2,
    "The e2e of the context rows that ask for the resolver trap, as root, with the trap required": 1,
}
#: What the script must say, each with why (the reason is the message of a red).
SCRIPT_NEEDS = (
    ("set -eu", "a failed `cat` or `mount` would go on to run the command on the machine's file"),
    ("unshare --mount --propagation private", "without `--propagation private` the mount of the copy would reach the namespace of the machine"),
    ("mount --bind", "the copy is mounted over /etc/resolv.conf: the trap rewrites the copy"),
    ('exec "$@"', "the command takes the place of the script, so the step's kill reaches it"),
    ("--in-the-namespace", "the marker of the inner run is an ARGUMENT: an environment variable is inherited by a run of the script inside a run of the script, which would then mount its copy in the namespace of its caller"),
    ('chmod 644 "$copy"', "mktemp makes the copy 0600, and a process of the browser that is not root must read it as it reads the machine's 0644 file"),
)


def _is_trap_line(line: str) -> bool:
    """Does the line run pytest as root with the trap required (a comment does not run anything)?"""
    return not line.lstrip().startswith("#") and "sudo" in line and "INVPW_REQUIRE_TRAP=1" in line and "python -m pytest" in line


def trap_lines(text: str) -> list:
    return [line for line in text.splitlines() if _is_trap_line(line)]


def workflow_problems(workflows: dict) -> list:
    """-> why the workflows do not run the trap as root through the script (empty if they do). `workflows` is {file name: text}."""
    out = []
    for name, text in sorted(workflows.items()):
        for line in trap_lines(text):
            if WRAPPED not in line:
                out.append("%s: a line runs pytest as root with the trap required and does not go through `%s`: %s" % (name, WRAPPED, line.strip()[:120]))
        if name != E2E:
            out += ["%s: a line runs the trap as root and is in no step named in STEPS: %s" % (name, line.strip()[:120]) for line in trap_lines(text)]
    found = {}
    for step, body in _steps(workflows.get(E2E, "")):
        count = len(trap_lines(body))
        if count:
            found[step] = count
    for step, count in sorted(STEPS.items()):
        if found.get(step) != count:
            out.append("%s: the step %r has %s lines that run the trap as root, expected %d" % (E2E, step, found.get(step, 0), count))
    for step in sorted(set(found) - set(STEPS)):
        out.append("%s: the step %r runs the trap as root and is not one of the three: name it in STEPS with its reason, or take the line out" % (E2E, step))
    return out


def script_problems(text: str) -> list:
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    out = ["the script lacks `%s`: %s" % (need, why) for need, why in SCRIPT_NEEDS if need not in code]
    if "set -eu" in code and "set -eu" in code.split("unshare", 1)[-1] and "set -eu" not in code.split("unshare", 1)[0]:
        out.append("`set -eu` comes after `unshare`: it must be the first thing the script does")
    return out


def watchdog_problems(text: str) -> list:
    """-> each step of STEPS that has no INVPW_TEST_WATCHDOG_FILE in its env (the lines before `run: |`)."""
    steps = dict(_steps(text))
    return ["%s: the step %r has no `%s` in its env" % (E2E, step, WATCHDOG) for step in sorted(STEPS) if WATCHDOG not in steps.get(step, "").partition("run: |")[0]]


def _workflows() -> dict:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(WORKFLOWS.glob("*.yml"))}


def _e2e() -> str:
    return (WORKFLOWS / E2E).read_text(encoding="utf-8")


def test_every_run_of_the_trap_as_root_goes_through_the_private_resolver_and_the_steps_are_the_three():
    assert workflow_problems(_workflows()) == []


def test_the_script_gives_the_command_a_private_resolv_conf_and_becomes_it():
    assert script_problems(SCRIPT.read_text(encoding="utf-8")) == []


def test_the_steps_that_run_the_trap_as_root_arm_the_watchdog():
    assert watchdog_problems(_e2e()) == []


def test_the_three_lines_are_found_where_the_state_of_the_repository_has_them():
    """A search that found nothing would be green: the lines are there, two in the root step of part 1 and one in the trap step of part 3."""
    text = _e2e()
    assert len(trap_lines(text)) == 3 and all(WRAPPED in line for line in trap_lines(text))
    assert [len(trap_lines(body)) for step, body in _steps(text) if step in STEPS] == [2, 1]


def test_a_line_that_runs_the_trap_as_root_without_the_script_is_refused():
    """The workflow as it was before the script: `sudo ... INVPW_REQUIRE_TRAP=1 ... python -m pytest` with nothing between."""
    workflows = _workflows()
    workflows[E2E] = _e2e().replace(WRAPPED, "python -m pytest", 1)
    assert any("does not go through" in p for p in workflow_problems(workflows))
    workflows[E2E] = _e2e().replace("bash scripts/ci_run_in_private_resolver.sh ", "")
    assert len([p for p in workflow_problems(workflows) if "does not go through" in p]) == 3


def test_a_fourth_line_that_runs_the_trap_as_root_is_refused_in_e2e_yml_and_in_any_other_workflow():
    extra = "          sudo -H -E env INVPW_REQUIRE_TRAP=1 %s tests/x.py\n" % WRAPPED
    workflows = _workflows()
    workflows[E2E] = _e2e() + "      - name: Another\n        run: |\n" + extra
    assert any("'Another'" in p and "not one of the three" in p for p in workflow_problems(workflows))
    workflows = _workflows()
    workflows["other.yml"] = "jobs:\n  a:\n    steps:\n      - name: Elsewhere\n        run: |\n" + extra
    assert any("other.yml" in p and "no step named in STEPS" in p for p in workflow_problems(workflows))


def test_a_comment_that_names_the_trap_and_pytest_is_not_a_line_that_runs():
    workflows = _workflows()
    workflows["other.yml"] = "      # sudo with INVPW_REQUIRE_TRAP=1 runs python -m pytest as root\n"
    assert workflow_problems(workflows) == []


def test_a_step_that_lost_its_line_or_one_that_was_renamed_is_refused():
    workflows = _workflows()
    text = _e2e()
    workflows[E2E] = text.replace("- name: The e2e of the context rows that ask for the resolver trap, as root, with the trap required", "- name: Renamed", 1)
    found = workflow_problems(workflows)
    assert any("has 0 lines" in p for p in found) and any("'Renamed'" in p for p in found)
    one = next(line for line in trap_lines(dict(_steps(text))[next(iter(STEPS))]) if "$TRAP_NODES" in line)
    workflows[E2E] = text.replace(one + "\n", "", 1)
    assert any("has 1 lines" in p and "expected 2" in p for p in workflow_problems(workflows))


def test_a_script_without_one_of_its_four_lines_is_refused():
    text = SCRIPT.read_text(encoding="utf-8")
    for need, _why in SCRIPT_NEEDS:
        assert need in text and any(need in p for p in script_problems(text.replace(need, "true"))), need
    assert any("--propagation private" in p for p in script_problems(text.replace("--propagation private", "")))


def test_a_script_that_only_names_its_lines_in_a_comment_is_refused():
    commented = "\n".join("# " + line if "mount --bind" in line else line for line in SCRIPT.read_text(encoding="utf-8").splitlines())
    assert any("mount --bind" in p for p in script_problems(commented))


def test_a_script_that_sets_its_options_after_the_namespace_is_refused():
    text = SCRIPT.read_text(encoding="utf-8")
    late = text.replace("set -eu\n", "", 1) + "\nset -eu\n"
    assert any("comes after" in p for p in script_problems(late))


def test_a_step_without_the_watchdog_is_refused():
    text = _e2e()
    steps = dict(_steps(text))
    for step in STEPS:
        body = steps[step]
        assert WATCHDOG in body
        bare = text.replace(body, body.replace(WATCHDOG, "PYTHONUNBUFFERED: \"1\"", 1), 1)
        found = watchdog_problems(bare)
        assert len(found) == 1 and step in found[0]


def test_the_search_for_the_lines_reads_a_line_in_the_form_the_workflow_has_it():
    line = 'sudo -H -E env -u PYTEST_ADDOPTS INVPW_REQUIRE_TRAP=1 "PATH=$PATH" %s $X -m e2e || true' % WRAPPED
    assert _is_trap_line(line) and re.search(r"\|\| true", line)
    assert not _is_trap_line("python -m pytest tests -m unit") and not _is_trap_line("# " + line)
