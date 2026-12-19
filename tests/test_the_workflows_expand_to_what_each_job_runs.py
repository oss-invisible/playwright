"""scripts/ci_expand_workflows.py expands the workflows into what each job runs, so a restructuring can be proved to change nothing that runs.

What is held, on small workflow trees written to a folder (no network, no browser, one process): a job is its ordered steps; a local composite action is
inlined in place with its inputs replaced, and equals the same job with the steps copied in; a wrong input value is a difference that names the job and the
step; a literal matrix is one entry per combination (include and exclude as GitHub reads them) and equals the same jobs written out by hand, a dynamic one is
kept once and marked; a local reusable workflow is inlined under `<caller> / <called>` with its inputs replaced; the name of a step and the form of an `if`
change nothing, one character of a script (a comment line or a blank line too), a timeout or an `if` does; a remote reusable workflow is never guessed.

What moving steps into a composite action must not hide, each held by a pair of trees: the `if` of a step with a status function (`always()`), the
`continue-on-error` and `timeout-minutes` of the call, the shell and working directory a `run` step really gets (runner default, `defaults.run`, the shell
an action must name), the scope of `steps.<id>` (an id moved into an action is not visible outside it, a declared output is), `secrets` in an action, a
workflow `name`. The last tests run the tool on this repository: every workflow file is in the output, there are at least 40 jobs, two runs give the same
bytes, and no note says that something was guessed.

Known-bad inputs: an input that has a wrong value, a script that differs by one character, a step whose id is read by `steps.<id>` and is renamed.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("ci_expand_workflows_under_test", ROOT / "scripts" / "ci_expand_workflows.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


tool = _load()


def _tree(base: Path, name: str, files: dict) -> Path:
    """A repository folder `base/name` holding the given files (path -> text)."""
    root = base / name
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    return root


def _expand(root: Path, out: Path | None = None, workflows=()) -> dict:
    out = out or (root.parent / (root.name + ".json"))
    argv = ["--root", str(root), "--out", str(out)]
    for name in workflows:
        argv += ["--workflow", name]
    assert tool.main(argv) == 0
    return json.loads(out.read_text(encoding="utf-8"))


def _jobs(data: dict, workflow: str = "w.yml") -> dict:
    return data["workflows"][workflow]["jobs"]


def _compare(before: Path, after: Path, capsys):
    """(exit code, printed text) of the comparison of the expansions of two trees."""
    _expand(before)
    _expand(after)
    capsys.readouterr()
    code = tool.main(["--compare", str(before.parent / (before.name + ".json")), str(after.parent / (after.name + ".json"))])
    return code, capsys.readouterr().out


def _w(body: str) -> dict:
    return {".github/workflows/w.yml": body}


# 1. a job is its steps -----------------------------------------------------------------------------------------------------------------------------
def test_a_job_with_two_run_steps_expands_to_those_two_steps(tmp_path):
    root = _tree(tmp_path, "r", _w("on: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo one\n      - run: echo two\n"))
    job = _jobs(_expand(root))["build"]
    assert [step["run"] for step in job["steps"]] == ["echo one", "echo two"]
    assert job["runs-on"] == "ubuntu-latest"


# 2 and 3. a local composite action ----------------------------------------------------------------------------------------------------------------
ACTION = """name: setup
inputs:
  version:
    default: '3.11'
  extra: {}
runs:
  using: composite
  steps:
    - uses: actions/setup-python@v5
      with:
        python-version: ${{ inputs.version }}
    - shell: bash
      if: inputs.extra != ''
      run: pip install ${{ inputs.extra }}
"""


def _with_action(version_line: str) -> dict:
    return {
        ".github/actions/setup/action.yml": ACTION,
        ".github/workflows/w.yml": "on: push\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo before\n"
        "      - uses: ./.github/actions/setup\n        with:\n%s          extra: pytest\n      - run: echo after\n" % version_line,
    }


COPIED = """on: push
jobs:
  t:
    runs-on: ubuntu-latest
    steps:
      - run: echo before
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - shell: bash
        if: "'pytest' != ''"
        run: pip install pytest
      - run: echo after
"""


def test_a_local_composite_action_is_inlined_with_its_inputs_and_equals_the_steps_copied_in(tmp_path, capsys):
    root = _tree(tmp_path, "a", _with_action("          version: '3.12'\n"))
    steps = _jobs(_expand(root))["t"]["steps"]
    assert [s.get("uses") or s.get("run") for s in steps] == ["echo before", "actions/setup-python@v5", "pip install pytest", "echo after"]
    assert steps[1]["with"] == {"python-version": "3.12"}
    copied = _tree(tmp_path, "b", _w(COPIED))
    code, text = _compare(root, copied, capsys)
    assert (code, text.strip()) == (0, "equal: every job runs the same")


def test_an_input_that_is_not_given_takes_the_default_of_the_action(tmp_path):
    root = _tree(tmp_path, "a", _with_action(""))
    assert _jobs(_expand(root))["t"]["steps"][1]["with"] == {"python-version": "3.11"}


def test_a_wrong_input_value_is_a_difference_that_names_the_job_and_the_step(tmp_path, capsys):
    good = _tree(tmp_path, "a", _with_action("          version: '3.12'\n"))
    wrong = _tree(tmp_path, "b", _with_action("          version: '3.13'\n"))
    code, text = _compare(good, wrong, capsys)
    assert code == 1
    assert "w.yml: t: step 2" in text and "python-version" in text and "3.12" in text and "3.13" in text, text


def test_a_nested_local_action_is_expanded_too(tmp_path):
    files = {
        ".github/actions/inner/action.yml": "runs:\n  using: composite\n  steps:\n    - shell: bash\n      run: echo ${{ inputs.word }}\ninputs:\n  word: {}\n",
        ".github/actions/outer/action.yml": "inputs:\n  w: {}\nruns:\n  using: composite\n  steps:\n    - uses: ./.github/actions/inner\n      with:\n        word: ${{ inputs.w }}\n",
        ".github/workflows/w.yml": "on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - uses: ./.github/actions/outer\n        with: { w: hello }\n",
    }
    steps = _jobs(_expand(_tree(tmp_path, "r", files)))["t"]["steps"]
    assert [s["run"] for s in steps] == ["echo hello"]


# 4. a literal matrix --------------------------------------------------------------------------------------------------------------------------------
MATRIX = """on: push
jobs:
  unit:
    runs-on: ${{ matrix.os }}
    timeout-minutes: ${{ matrix.minutes }}
    env:
      WHERE: ${{ matrix.os }}
    strategy:
      matrix:
        os: [linux, windows]
        py: ['3.11', '3.14']
        minutes: [20]
        exclude:
          - { os: windows, py: '3.11' }
        include:
          - { os: linux, py: '3.11', extra: slow }
          - { os: mac, py: '3.14', minutes: 5 }
    steps:
      - run: echo ${{ matrix.os }} ${{ matrix.py }}
        if: matrix.os == 'linux'
"""


def _written(os_, py, minutes, extra=None) -> str:
    label = ["minutes=%s" % minutes, "os=%s" % os_, "py=%s" % py]
    if extra:
        label.insert(0, "extra=%s" % extra)
        label.sort()
    return (
        "  'unit (%s)':\n    runs-on: %s\n    timeout-minutes: %s\n    env:\n      WHERE: %s\n    steps:\n      - run: echo %s %s\n        if: \"%s == 'linux'\"\n"
        % (", ".join(label), os_, minutes, os_, os_, py, "'%s'" % os_)
    )


def test_a_literal_matrix_is_one_entry_per_combination_and_equals_the_jobs_written_out(tmp_path, capsys):
    root = _tree(tmp_path, "m", _w(MATRIX))
    jobs = _jobs(_expand(root))
    assert sorted(jobs) == [
        "unit (extra=slow, minutes=20, os=linux, py=3.11)",
        "unit (minutes=20, os=linux, py=3.14)",
        "unit (minutes=20, os=windows, py=3.14)",
        "unit (minutes=5, os=mac, py=3.14)",
    ]
    assert jobs["unit (minutes=5, os=mac, py=3.14)"]["timeout-minutes"] == 5
    by_hand = "on: push\njobs:\n" + _written("linux", "3.11", 20, "slow") + _written("linux", "3.14", 20) + _written("windows", "3.14", 20) + _written("mac", "3.14", 5)
    code, text = _compare(root, _tree(tmp_path, "h", _w(by_hand)), capsys)
    assert (code, text.strip()) == (0, "equal: every job runs the same")


def test_a_matrix_that_loses_a_combination_is_a_difference(tmp_path, capsys):
    root = _tree(tmp_path, "m", _w(MATRIX))
    fewer = _tree(tmp_path, "f", _w(MATRIX.replace("          - { os: mac, py: '3.14', minutes: 5 }\n", "")))
    code, text = _compare(root, fewer, capsys)
    assert code == 1 and "unit (minutes=5, os=mac, py=3.14): job only in the before description" in text, text


# 5. a dynamic matrix --------------------------------------------------------------------------------------------------------------------------------
def test_a_dynamic_matrix_is_kept_once_and_marked(tmp_path):
    root = _tree(
        tmp_path,
        "d",
        _w(
            "on: push\njobs:\n  plan:\n    runs-on: x\n    steps:\n      - run: echo plan\n  each:\n    needs: plan\n    runs-on: ${{ matrix.os }}\n"
            "    strategy:\n      matrix: ${{ fromJSON(needs.plan.outputs.matrix) }}\n    steps:\n      - run: echo ${{ matrix.os }}\n"
        ),
    )
    data = _expand(root)
    jobs = _jobs(data)
    assert sorted(jobs) == ["each", "plan"]
    assert jobs["each"]["matrix"] == "dynamic: ${{ fromJSON(needs.plan.outputs.matrix) }}"
    assert jobs["each"]["steps"][0]["run"] == "echo ${{ matrix.os }}"
    assert [item["kind"] for item in data["unexpanded"]] == ["dynamic-matrix"]


# 6. a local reusable workflow ----------------------------------------------------------------------------------------------------------------------
CALLED = """on:
  workflow_call:
    inputs:
      name: { type: string, required: true }
      flag: { type: string, default: 'off' }
jobs:
  debs:
    runs-on: ubuntu-24.04
    if: inputs.flag != 'on'
    steps:
      - run: echo ${{ inputs.name }} ${{ inputs.flag }}
  next:
    needs: debs
    runs-on: ubuntu-24.04
    steps:
      - run: echo done
"""


def test_a_local_reusable_workflow_is_inlined_with_its_inputs(tmp_path, capsys):
    caller = "on: push\njobs:\n  deps:\n    needs: first\n    uses: ./.github/workflows/called.yml\n    with:\n      name: e2e\n  first:\n    runs-on: x\n    steps:\n      - run: echo first\n"
    root = _tree(tmp_path, "r", {".github/workflows/called.yml": CALLED, ".github/workflows/w.yml": caller})
    jobs = _jobs(_expand(root))
    assert sorted(jobs) == ["deps", "deps / debs", "deps / next", "first"]
    assert jobs["deps"]["uses"] == "./.github/workflows/called.yml" and jobs["deps"]["needs"] == ["first"]
    assert jobs["deps / debs"]["steps"][0]["run"] == "echo e2e off"
    assert jobs["deps / debs"]["if"] == "'off' != 'on'"
    assert jobs["deps / next"]["needs"] == ["deps / debs"]
    changed = _tree(tmp_path, "c", {".github/workflows/called.yml": CALLED, ".github/workflows/w.yml": caller.replace("name: e2e", "name: e2e\n      flag: 'on'")})
    code, text = _compare(root, changed, capsys)
    assert code == 1 and "deps / debs" in text and "step 1" in text, text


def test_a_remote_reusable_workflow_and_a_remote_action_stay_as_they_are(tmp_path):
    root = _tree(
        tmp_path,
        "r",
        _w(
            "on: push\njobs:\n  far:\n    uses: someone/else/.github/workflows/x.yml@abc123\n    with: { a: 1 }\n  near:\n    runs-on: x\n    steps:\n"
            "      - uses: someone/action@v1\n        with: { b: 2 }\n"
        ),
    )
    data = _expand(root)
    jobs = _jobs(data)
    assert jobs["far"]["uses"] == "someone/else/.github/workflows/x.yml@abc123" and "steps" not in jobs["far"]
    assert jobs["near"]["steps"] == [{"uses": "someone/action@v1", "with": {"b": 2}}]
    assert [(item["kind"], item["job"]) for item in data["unexpanded"]] == [("remote-reusable-workflow", "far")]


# 7. what is a difference and what is not -----------------------------------------------------------------------------------------------------------
BASE = """on: push
jobs:
  t:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: First
        id: first
        run: |
          # a comment
          echo one

          echo two   
      - if: github.event_name == 'push'
        run: echo ${{ steps.first.outcome }}
"""


def _variant(old: str, new: str) -> str:
    assert old in BASE
    return BASE.replace(old, new)


def test_renaming_a_step_a_trailing_blank_or_the_form_of_an_if_is_equal(tmp_path, capsys):
    root = _tree(tmp_path, "a", _w(BASE))
    for number, text in enumerate(
        [
            _variant("name: First", "name: Other name"),
            _variant("echo two   ", "echo two"),
            _variant("if: github.event_name == 'push'", "if: ${{ github.event_name == 'push' }}"),
        ]
    ):
        code, text_out = _compare(root, _tree(tmp_path, "v%d" % number, _w(text)), capsys)
        assert (code, text_out.strip()) == (0, "equal: every job runs the same"), (number, text_out)


def test_the_id_of_a_step_is_ignored_only_when_nothing_reads_it(tmp_path, capsys):
    one = _tree(tmp_path, "a", _w("on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - id: unread\n        run: echo a\n"))
    two = _tree(tmp_path, "b", _w("on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - id: other\n        run: echo a\n"))
    assert _compare(one, two, capsys)[0] == 0
    read = _w(BASE)
    renamed = _w(BASE.replace("id: first", "id: second"))
    code, text = _compare(_tree(tmp_path, "c", read), _tree(tmp_path, "d", renamed), capsys)
    assert code == 1 and "w.yml: t: step 2" in text and "steps.#1.outcome" in text and "steps.<unresolved:first>.outcome" in text, text


@pytest.mark.parametrize(
    "old,new,field",
    [
        ("echo one", "echo onf", "run"),
        ("echo two   ", "echo two # not a comment-only line", "run"),
        ("timeout-minutes: 10", "timeout-minutes: 11", "timeout-minutes"),
        ("github.event_name == 'push'", "github.event_name == 'pull_request'", "if"),
        ("runs-on: ubuntu-latest", "runs-on: windows-latest", "runs-on"),
    ],
)
def test_a_changed_script_timeout_if_or_runner_is_a_difference_that_says_where(tmp_path, capsys, old, new, field):
    code, text = _compare(_tree(tmp_path, "a", _w(BASE)), _tree(tmp_path, "b", _w(_variant(old, new))), capsys)
    assert code == 1 and field in text and "w.yml: t:" in text, text
    if field in ("run", "if"):
        assert "step" in text


def test_a_step_removed_or_added_is_a_difference(tmp_path, capsys):
    one = _tree(tmp_path, "a", _w("on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n      - run: echo b\n"))
    two = _tree(tmp_path, "b", _w("on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    code, text = _compare(one, two, capsys)
    assert code == 1 and "w.yml: t: step 2: removed" in text, text


def test_a_job_that_is_only_renamed_is_reported_as_renamed(tmp_path, capsys):
    one = _tree(tmp_path, "a", _w("on: push\njobs:\n  old:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    two = _tree(tmp_path, "b", _w("on: push\njobs:\n  new:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    code, text = _compare(one, two, capsys)
    assert code == 1 and "old: job: renamed to new" in text, text


def test_the_triggers_of_a_workflow_are_compared(tmp_path, capsys):
    one = _tree(tmp_path, "a", _w("on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    two = _tree(tmp_path, "b", _w("on: pull_request\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    code, text = _compare(one, two, capsys)
    assert code == 1 and "workflow: on" in text, text


def test_the_environment_of_a_workflow_is_the_environment_of_its_jobs(tmp_path, capsys):
    top = _tree(tmp_path, "a", _w("on: push\nenv:\n  A: '1'\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"))
    inside = _tree(tmp_path, "b", _w("on: push\njobs:\n  t:\n    runs-on: x\n    env:\n      A: '1'\n    steps:\n      - run: echo a\n"))
    assert _compare(top, inside, capsys)[0] == 0


def test_an_on_key_and_an_off_value_are_strings_as_github_reads_them(tmp_path):
    root = _tree(tmp_path, "r", _w("on: push\njobs:\n  t:\n    runs-on: x\n    env:\n      FLAG: off\n      ANSWER: yes\n    steps:\n      - run: echo a\n"))
    data = _expand(root)
    assert data["workflows"]["w.yml"]["on"] == "push"
    assert _jobs(data)["t"]["env"] == {"ANSWER": "yes", "FLAG": "off"}


def test_the_workflow_option_expands_only_the_files_named(tmp_path):
    files = {
        ".github/workflows/w.yml": "on: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n",
        ".github/workflows/z.yml": "on: push\njobs:\n  u:\n    runs-on: x\n    steps:\n      - run: echo b\n",
    }
    root = _tree(tmp_path, "r", files)
    assert sorted(_expand(root, workflows=["z.yml"])["workflows"]) == ["z.yml"]
    assert sorted(_expand(root)["workflows"]) == ["w.yml", "z.yml"]


# 8. what moving steps into a composite action must not hide --------------------------------------------------------------------------------------
SH = "      shell: 'bash -e {0}'\n"


def _wf(steps: str, runs_on: str = "ubuntu-latest", job_extra: str = "") -> dict:
    return {".github/workflows/w.yml": "on: push\njobs:\n  t:\n    runs-on: %s\n%s    steps:\n%s" % (runs_on, job_extra, steps)}


def _act(steps: str, header: str = "", name: str = "a") -> dict:
    return {".github/actions/%s/action.yml" % name: "%sruns:\n  using: composite\n  steps:\n%s" % (header, steps)}


def _step(run: str, extra: str = "", shell: str | None = "bash -e {0}") -> str:
    """A job-level step (6 spaces) with an explicit shell, so that only what a test moves differs."""
    lines = ["      - run: %s\n" % run] + (["        shell: '%s'\n" % shell] if shell else []) + [("        %s\n" % line) for line in extra.splitlines()]
    return "".join(lines)


def _inner(run: str, extra: str = "", shell: str | None = "bash -e {0}") -> str:
    """The same step inside an action (4 spaces)."""
    lines = ["    - run: %s\n" % run] + (["      shell: '%s'\n" % shell] if shell else []) + [("      %s\n" % line) for line in extra.splitlines()]
    return "".join(lines)


CALL = "      - uses: ./.github/actions/a\n"


def _notes(root: Path, kind: str) -> list:
    return [item for item in _expand(root)["unexpanded"] if item["kind"] == kind]


def test_an_if_always_step_moved_into_an_action_called_without_if_is_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", "if: always()")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", "if: always()")), **_wf(CALL)})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "step 1" in text and "success() && (always())" in text, text


def test_two_if_always_steps_replaced_by_one_call_with_if_always_to_steps_without_if_are_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", "if: always()") + _step("echo b", "if: always()")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a") + _inner("echo b")), **_wf(CALL + "        if: always()\n")})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "step 2" in text and "success inside the action" in text, text


def test_two_if_always_steps_replaced_by_one_call_with_if_always_to_steps_that_say_if_always_are_equal(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", "if: always()") + _step("echo b", "if: always()")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", "if: always()") + _inner("echo b", "if: always()")), **_wf(CALL + "        if: always()\n")})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


def test_a_call_with_an_if_without_status_function_equals_job_steps_that_each_carry_that_if(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", "if: matrix.os == 'x'") + _step("echo b", "if: matrix.os == 'x'")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a") + _inner("echo b")), **_wf(CALL + "        if: matrix.os == 'x'\n")})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


READER = _step("echo ${{ steps.a.outputs.x }}")
WRITER = 'echo x=1 >> "$GITHUB_OUTPUT"'


def test_a_step_id_moved_into_an_action_that_declares_no_output_is_unresolved_for_the_step_that_reads_it(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step(WRITER, "id: a") + READER))
    after = _tree(tmp_path, "a", {**_act(_inner(WRITER, "id: a")), **_wf(CALL + READER)})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "steps.#1.outputs.x" in text and "steps.<unresolved:a>.outputs.x" in text, text
    assert [(item["kind"], item["detail"]) for item in _notes(after, "unresolved-step-reference")] == [("unresolved-step-reference", "a")]
    assert _notes(before, "unresolved-step-reference") == []


def test_a_step_id_moved_into_an_action_that_declares_the_output_is_read_through_the_call_and_equal(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step(WRITER, "id: a") + READER))
    header = "outputs:\n  x:\n    value: ${{ steps.a.outputs.x }}\n"
    reader = _step("echo ${{ steps.c.outputs.x }}")
    after = _tree(tmp_path, "a", {**_act(_inner(WRITER, "id: a"), header), **_wf(CALL + "        id: c\n" + reader)})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")
    assert _notes(after, "unresolved-step-reference") == []


def test_an_output_the_action_does_not_declare_is_unresolved(tmp_path):
    header = "outputs:\n  y:\n    value: ${{ steps.a.outputs.x }}\n"
    root = _tree(tmp_path, "a", {**_act(_inner(WRITER, "id: a"), header), **_wf(CALL + "        id: c\n" + _step("echo ${{ steps.c.outputs.x }}"))})
    assert [item["detail"] for item in _notes(root, "unresolved-step-reference")] == ["c.outputs.x"]


def test_the_outcome_of_a_call_is_the_range_of_its_steps_and_not_the_outcome_of_one_of_them(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a") + _step("echo b", "id: b") + _step("echo ${{ steps.b.outcome }}")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a") + _inner("echo b")), **_wf(CALL + "        id: c\n" + _step("echo ${{ steps.c.outcome }}"))})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "steps.#2.outcome" in text and "steps.#1-#2.outcome" in text, text


def test_the_outcome_of_a_call_to_one_step_is_the_outcome_of_that_step(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", "id: a") + _step("echo ${{ steps.a.outcome }}")))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a")), **_wf(CALL + "        id: c\n" + _step("echo ${{ steps.c.outcome }}"))})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


def test_an_id_read_before_it_is_defined_does_not_resolve(tmp_path):
    root = _tree(tmp_path, "a", _wf(_step("echo ${{ steps.later.outcome }}") + _step("echo b", "id: later")))
    assert [item["detail"] for item in _notes(root, "unresolved-step-reference")] == ["later"]


def test_a_run_step_without_shell_moved_into_an_action_with_shell_bash_is_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None)))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell="bash")), **_wf(CALL)})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "shell" in text and "bash -e {0}" in text, text


def test_a_run_step_without_shell_moved_into_an_action_with_shell_bash_e_is_equal_on_ubuntu(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None)))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell="bash -e {0}")), **_wf(CALL)})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


def test_a_run_step_without_shell_moved_into_an_action_that_names_no_shell_is_a_difference_and_a_note(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None)))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell=None)), **_wf(CALL)})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "shell" in text, text
    assert [item["detail"] for item in _notes(after, "composite-run-without-shell")] == ["a"]


def test_a_job_default_shell_bash_equals_an_action_step_with_shell_bash_and_leaves_no_difference_in_the_job_fields(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None), job_extra="    defaults:\n      run:\n        shell: bash\n"))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell="bash")), **_wf(CALL)})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")
    assert "defaults" not in _jobs(_expand(before))["t"]


def test_a_workflow_default_shell_and_working_directory_reach_the_steps_and_leave_the_job(tmp_path):
    root = _tree(tmp_path, "r", _w("on: push\ndefaults:\n  run:\n    shell: bash\n    working-directory: sub\njobs:\n  t:\n    runs-on: ubuntu-latest\n    defaults:\n      run:\n        working-directory: other\n    steps:\n      - run: echo a\n"))
    job = _jobs(_expand(root))["t"]
    assert job["steps"] == [{"run": "echo a", "shell": "bash", "working-directory": "other"}] and "defaults" not in job


def test_a_run_step_without_shell_on_windows_equals_an_action_step_with_shell_pwsh(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None), runs_on="windows-latest"))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell="pwsh")), **_wf(CALL, runs_on="windows-latest")})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


def test_a_run_step_without_shell_on_windows_moved_into_an_action_with_shell_bash_is_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("echo a", shell=None), runs_on="windows-latest"))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a", shell="bash")), **_wf(CALL, runs_on="windows-latest")})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "pwsh" in text, text


def test_the_runner_default_shell_is_not_guessed_for_a_runner_that_is_not_a_literal_of_a_known_family(tmp_path):
    root = _tree(tmp_path, "r", _wf(_step("echo a", shell=None), runs_on="[self-hosted, box]"))
    assert _jobs(_expand(root))["t"]["steps"][0]["shell"] == "<runner default>"


@pytest.mark.parametrize("line", ["continue-on-error: true", "timeout-minutes: 5"])
def test_a_call_with_continue_on_error_or_a_timeout_to_two_steps_is_a_difference_from_two_steps_that_each_carry_it(tmp_path, capsys, line):
    before = _tree(tmp_path, "b", _wf(_step("echo a", line) + _step("echo b", line)))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a") + _inner("echo b")), **_wf(CALL + "        %s\n" % line)})
    code, text = _compare(before, after, capsys)
    assert code == 1 and "of the call" in text, text


@pytest.mark.parametrize("line", ["continue-on-error: true", "timeout-minutes: 5"])
def test_a_call_with_continue_on_error_or_a_timeout_to_one_step_equals_the_one_step_that_carries_it(tmp_path, capsys, line):
    before = _tree(tmp_path, "b", _wf(_step("echo a", line)))
    after = _tree(tmp_path, "a", {**_act(_inner("echo a")), **_wf(CALL + "        %s\n" % line)})
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")


def test_secrets_inside_a_local_composite_action_is_a_note(tmp_path):
    root = _tree(tmp_path, "r", {**_act(_inner("echo ${{ secrets.TOKEN }}")), **_wf(CALL)})
    assert [(item["job"], item["detail"]) for item in _notes(root, "secrets-in-composite-action")] == [("t", "a")]


def test_secrets_given_to_an_action_by_its_caller_are_not_a_note(tmp_path):
    action = _act(_inner("echo ${{ inputs.token }}"), "inputs:\n  token: {}\n")
    root = _tree(tmp_path, "r", {**action, **_wf(CALL + "        with:\n          token: ${{ secrets.TOKEN }}\n")})
    assert _notes(root, "secrets-in-composite-action") == []


HEREDOC = "      - run: |\n          cat <<EOF\n          # %s\n          EOF\n        shell: 'bash -e {0}'\n"


def test_a_hash_line_inside_a_here_document_that_changes_is_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(HEREDOC % "data one"))
    after = _tree(tmp_path, "a", _wf(HEREDOC % "data two"))
    code, text = _compare(before, after, capsys)
    assert code == 1 and "line 2" in text and "data two" in text, text


def test_a_blank_line_added_inside_a_script_is_a_difference(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(_step("|\n          echo one\n          echo two", shell=None)))
    after = _tree(tmp_path, "a", _wf(_step("|\n          echo one\n\n          echo two", shell=None)))
    code, text = _compare(before, after, capsys)
    assert code == 1 and "line 2" in text, text


def test_a_trailing_blank_at_the_end_of_a_script_line_and_the_line_ending_form_are_equal(tmp_path, capsys):
    before = _tree(tmp_path, "b", _wf(HEREDOC % "data one"))
    after = _tree(tmp_path, "a", _wf((HEREDOC % "data one").replace("# data one", "# data one   ")))
    assert _compare(before, after, capsys) == (0, "equal: every job runs the same\n")
    assert tool.clean_script("a  \r\nb\r\n\r\n") == tool.clean_script("a\nb") == "a\nb"


def test_the_name_of_a_workflow_is_compared(tmp_path, capsys):
    body = "name: %s\non: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"
    code, text = _compare(_tree(tmp_path, "b", _w(body % "one")), _tree(tmp_path, "a", _w(body % "two")), capsys)
    assert code == 1 and "w.yml: workflow: name" in text, text


def test_the_run_name_of_a_workflow_is_compared(tmp_path, capsys):
    body = "run-name: %s\non: push\njobs:\n  t:\n    runs-on: x\n    steps:\n      - run: echo a\n"
    code, text = _compare(_tree(tmp_path, "b", _w(body % "one")), _tree(tmp_path, "a", _w(body % "two")), capsys)
    assert code == 1 and "w.yml: workflow: run-name" in text, text


# 9. this repository ---------------------------------------------------------------------------------------------------------------------------------
def test_the_tool_on_this_repository_lists_every_workflow_and_gives_the_same_bytes_twice(tmp_path):
    first, second = tmp_path / "one.json", tmp_path / "two.json"
    assert tool.main(["--root", str(ROOT), "--out", str(first)]) == 0
    assert tool.main(["--root", str(ROOT), "--out", str(second)]) == 0
    assert first.read_bytes() == second.read_bytes()
    data = json.loads(first.read_text(encoding="utf-8"))
    files = sorted(p.name for p in (ROOT / ".github" / "workflows").iterdir() if p.suffix in (".yml", ".yaml"))
    assert sorted(data["workflows"]) == files
    assert data["job_count"] == sum(len(w["jobs"]) for w in data["workflows"].values()) >= 40
    assert tool.main(["--compare", str(first), str(second)]) == 0


GUESSED = ("missing-local-action", "missing-local-workflow", "local-action-is-not-composite", "unresolved-step-reference", "secrets-in-composite-action", "composite-run-without-shell")


def test_the_expansion_of_this_repository_has_no_note_that_says_something_was_guessed(tmp_path):
    notes = [item for item in _expand(ROOT, tmp_path / "repository.json")["unexpanded"] if item["kind"] in GUESSED]
    assert notes == [], "\n".join("%(workflow)s: %(job)s: %(kind)s: %(detail)s" % item for item in notes)
