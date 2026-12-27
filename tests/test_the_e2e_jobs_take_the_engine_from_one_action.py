"""The e2e jobs take their engine from ONE action, `.github/actions/engine`, and never fetch the published engine themselves.

A round of a line (its core comes from a branch) runs the e2e on the engine of the candidate that `ci/engine-candidate.json` names; a round of main, or of a branch off the line,
runs on the published engine; the pointer is there if and only if the core of the round comes from a branch (scripts/ci_engine_candidate.py). Before the action, 17 steps of
e2e.yml ran `python -m invisible_playwright fetch`, so a branch round could only ever test the published engine: a cell that the branch's core fixes for an engine of the line
still fell at the launch ("the engine refused the proxy ... setBrowserProxy"), and nothing said that the round tested the wrong engine.

What is held here, by the text of the workflows (no YAML library is a dependency of the tests):

* no step of e2e.yml runs `invisible_playwright fetch`: the one place that does is the action, in its branch without the pointer;
* every job of e2e.yml that launches the engine (it reads `$FF`) uses the action, once, AFTER the step that installs the core of the round and the step that installs the package,
  with `core-source` and `core-sha` from the core-on-index job of the round (never a literal: a literal would answer for every round the same);
* the action reads whether the pointer is there, makes the token of the engine's repository (which is private) only when it is, asks `ci_engine_candidate.py resolve`,
  takes the candidate's engine (download, sha256, seal with the tag of the candidate, the three variables the gate sets)
  only when the answer is `candidate`, and fetches the published engine only when it is `published`; neither branch is `continue-on-error` or `|| true`;
* the `walk` legs of fakeweb.yml and the `smoke` cells of firefox-launch-matrix.yml take their engine from the same action, after the core, the package and the security state,
  and the matrix says in its log which engine it ran (the candidate the pointer names, or the published sealed binary);
* core-on-index.yml hands on the commit of the core it built (`core_sha`), which is what the engine's core is compared with;
* the pointer, when a tree has one, is one `set` could have written.
"""
import importlib.util
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
ACTION = ROOT / ".github" / "actions" / "engine" / "action.yml"
USE = "uses: ./.github/actions/engine\n"
USE_CORE = "uses: ./.github/actions/core-from-branch\n"
PACKAGE = "python -m pip install \".[dev]\""
POINTER = ROOT / "ci" / "engine-candidate.json"
SCRIPT = ROOT / "scripts" / "ci_engine_candidate.py"


def _text(name):
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _action():
    assert ACTION.is_file(), ".github/actions/engine/action.yml is missing: the e2e jobs have no one place that makes their engine"
    return ACTION.read_text(encoding="utf-8")


def _jobs(text):
    """{name: text} of the jobs of a workflow (a line of two spaces of indent under `jobs:`)."""
    body = text[text.index("\njobs:\n"):]
    heads = list(re.finditer(r"(?m)^  ([A-Za-z0-9_-]+):[ ]*$", body))
    return {m.group(1): body[m.start():(heads[i + 1].start() if i + 1 < len(heads) else len(body))] for i, m in enumerate(heads)}


def _steps(job):
    """The steps of a job, each as its text without the leading dash (a step starts with six spaces and a dash)."""
    return re.split(r"(?m)^      - ", job)[1:]


def _launching_jobs():
    return {name: job for name, job in _jobs(_text("e2e.yml")).items() if re.search(r"\$FF\b|\$\{FF\}|env\.FF\b", job)}


def test_no_step_of_the_e2e_workflow_fetches_the_published_engine_outside_the_action():
    text = _text("e2e.yml")
    # engine-cost compares the two engines: its one extra step fetches the published one as OLD_FF, beside the engine of the round
    cost = _jobs(text)["engine-cost"]
    old = [s for s in _steps(cost) if s.startswith("name: The published engine (the old package)\n")]
    assert len(old) == 1 and old[0].count("invisible_playwright fetch") == 1 and "OLD_FF=$OLD" in old[0] and not re.search(r"\bFF=", old[0].replace("OLD_FF=", ""))
    text = text.replace(old[0], "")
    assert "invisible_playwright fetch" not in text, (
        "e2e.yml fetches the published engine in %d place(s): every job takes its engine from `uses: ./.github/actions/engine`, which fetches it only when the round has no pointer"
        % text.count("invisible_playwright fetch"))
    assert "Fetch the published firefox binary" not in text
    assert "python -m invisible_playwright fetch" in _action(), "the action is the one place that fetches the published engine"


def test_every_job_that_launches_the_engine_takes_it_from_the_action_after_the_core_and_the_package_of_the_round():
    jobs = _launching_jobs()
    assert len(jobs) == 24, "the jobs of e2e.yml that read $FF are 24 (%d now: %s): a job that launches the engine is added here and uses the action" % (len(jobs), sorted(jobs))
    for name, job in sorted(jobs.items()):
        assert job.count(USE) == 1, "%s uses the action %d times, once is expected" % (name, job.count(USE))
        assert job.count(USE_CORE) == 1, "%s installs the core of the round %d times, once is expected" % (name, job.count(USE_CORE))
        assert job.index(USE_CORE) < job.index(PACKAGE) < job.index(USE), "%s: the engine comes after the core of the round and after the package (the seal and `fetch` are the core's)" % name
        step = next(s for s in _steps(job) if USE in s)
        assert step.startswith("name: The engine of the round\n"), "%s: the step is not named 'The engine of the round': %r" % (name, step.splitlines()[0])
        assert "          core-source: ${{ needs.core-on-index.outputs.source }}\n" in step, "%s does not hand on how the core of this round was made" % name
        assert "          core-sha: ${{ needs.core-on-index.outputs.core_sha }}\n" in step, "%s does not hand on the commit of the core of this round" % name
        assert "core-on-index" in job.split("    steps:")[0], "%s does not wait for core-on-index, whose outputs it reads" % name
        assert "continue-on-error" not in step and "\n        if:" not in step, "%s: the engine step has no condition and cannot fail silently" % name


def test_the_action_has_a_branch_with_the_pointer_and_a_branch_without():
    action = _action()
    steps = re.split(r"(?m)^    - ", action[action.index("  steps:\n"):])[1:]
    by_id = {re.match(r"id: (\w+)\n", s).group(1): s for s in steps if re.match(r"id: (\w+)\n", s)}
    assert {"pointer", "series", "resolve", "published", "candidate"} <= set(by_id), "the action has the steps pointer, series, resolve, published and candidate: %s" % sorted(by_id)
    assert [s.split("\n", 1)[0] for s in steps[:3]] == ["id: pointer", "id: series", "id: resolve"], "the pointer is read, then the token of the engine, then the question is asked"
    pointer, series, resolve, published, candidate = (by_id[name] for name in ("pointer", "series", "resolve", "published", "candidate"))
    assert "[ -f ci/engine-candidate.json ]" in pointer and "present=yes" in pointer and "present=no" in pointer
    assert "if: steps.pointer.outputs.present == 'yes'\n" in series and "uses: ./.github/actions/engine-token\n" in series, "the token is made only when a candidate is named"
    assert "client-id: ${{ inputs.client-id }}" in series and "private-key: ${{ inputs.private-key }}" in series
    assert 'python scripts/ci_engine_candidate.py resolve --os "$SYSTEM" --core-source "$CORE_SOURCE" --core-sha "$CORE_SHA"' in resolve
    assert 'GH_TOKEN: ${{ steps.series.outputs.token }}' in resolve and 'PACKAGES_TOKEN: ${{ github.token }}' in resolve and "CORE_SOURCE: ${{ inputs.core-source }}" in resolve and "CORE_SHA: ${{ inputs.core-sha }}" in resolve
    assert ">> \"$GITHUB_OUTPUT\"" in resolve
    # the branch without the pointer: the engine the core is sealed to, as it always was
    assert "if: steps.resolve.outputs.mode == 'published'" in published and "python -m invisible_playwright fetch" in published
    assert 'if [ "$RUNNER_OS" = Windows ]; then cd "$RUNNER_TEMP"; fi' in published, "on Windows `fetch` runs from the temp folder, as the steps it replaces did"
    assert 'echo "FF=$FF" >> "$GITHUB_ENV"' in published
    # the branch with the pointer: the candidate's engine, checked, sealed, and the variables the gate sets
    assert "if: steps.resolve.outputs.mode == 'candidate'" in candidate and "invisible_playwright fetch" not in candidate, "a round with the pointer never fetches the published engine"
    assert 'python scripts/ci_engine_candidate.py download --plan "$TEMP_DIR/engine-plan.json" --dest "$TEMP_DIR/engine"' in candidate
    assert "SEAL_TAG: ${{ steps.resolve.outputs.seal_tag }}" in candidate and "GH_TOKEN: ${{ steps.series.outputs.token }}" in candidate
    assert 'INVISIBLE_CORE_AUTOFIX=off INVISIBLE_CORE_PIN=allow python -m invisible_core seal --binary "$FF" --tag "$SEAL_TAG" -o "$SEAL"' in candidate
    for line in ('echo "FF=$FF"', 'echo "INVPW_BINARY_PATH=$FF"', 'echo "INVISIBLE_SEAL_FILE=$SEAL"'):
        assert line in candidate, "the candidate branch does not set %s" % line
    assert candidate.index("ci_engine_candidate.py download") < candidate.index("invisible_core seal") < candidate.index('echo "FF=$FF"'), "download, then seal, then the variables"
    assert "ff:" in action and "steps.published.outputs.ff || steps.candidate.outputs.ff" in action, "the action answers `ff` on both branches"
    for step in steps:
        assert "continue-on-error" not in step and "|| true" not in step, "a step of the action that fails silently is a round on the wrong engine: %s" % step.splitlines()[0]
        assert step == series or "shell: bash" in step, "every step that runs a command runs it in bash: %s" % step.splitlines()[0]


def _the_engine_step(job, where):
    """The step that uses the action, once, named as the e2e jobs name it, with the two inputs from the core-on-index job of the round and no condition."""
    assert job.count(USE) == 1, "%s uses the action %d times, once is expected" % (where, job.count(USE))
    step = next(s for s in _steps(job) if USE in s)
    assert step.startswith("name: The engine of the round\n"), "%s: the step is not named 'The engine of the round': %r" % (where, step.splitlines()[0])
    assert "          core-source: ${{ needs.core-on-index.outputs.source }}\n" in step, "%s does not hand on how the core of this round was made" % where
    assert "          core-sha: ${{ needs.core-on-index.outputs.core_sha }}\n" in step, "%s does not hand on the commit of the core of this round" % where
    assert "continue-on-error" not in step and "\n        if:" not in step, "%s: the engine step has no condition and cannot fail silently" % where
    assert "core-on-index" in job.split("    steps:")[0], "%s does not wait for core-on-index, whose outputs it reads" % where
    return step


def test_the_walk_legs_of_the_fake_web_take_their_engine_from_the_action_and_no_leg_fetches_the_published_one():
    """fakeweb.yml: a round of a line ran its `walk` legs on the published engine (red at the launch with the line's core, in every round of a branch)."""
    text = _text("fakeweb.yml")
    assert "invisible_playwright fetch" not in text.split("\njobs:\n")[1], (
        "fakeweb.yml fetches the published engine in a step: the legs take their engine from `uses: ./.github/actions/engine`, which fetches it only when the round has no pointer")
    assert "Fetch the published firefox binary" not in text
    job = _jobs(text)["walk"]
    _the_engine_step(job, "walk")
    assert job.count(USE_CORE) == 1, "walk installs the core of the round %d times, once is expected" % job.count(USE_CORE)
    state = "python scripts/ci_lab_security_state.py set --pin ci/security-state.pin.json"
    assert job.index(USE_CORE) < job.index(PACKAGE) < job.index(state) < job.index(USE) < job.index("scripts/run_fakeweb.py"), (
        "walk: the engine comes after the core of the round, the package and the security state (the seal and `fetch` are the core's), and before the first leg that reads $FF")


def test_the_launch_matrix_takes_its_engine_from_the_action_and_says_in_its_log_which_one_it_ran():
    """firefox-launch-matrix.yml: a round of a line runs the matrix on the engine of the candidate, a round of main or of a publication on the published sealed binary, and the log says which."""
    text = _text("firefox-launch-matrix.yml")
    assert "invisible_playwright fetch" not in text.split("\njobs:\n")[1], "the matrix fetches the published engine in a step: only the action does, in its branch without the pointer"
    assert "Fetch the sealed binary" not in text
    job = _jobs(text)["smoke"]
    _the_engine_step(job, "smoke")
    assert job.count(USE_CORE) == 1
    state = next(s for s in _steps(job) if "ci_lab_security_state.py set --pin ci/security-state.pin.json" in s)
    assert "        if: needs.core-on-index.outputs.source == 'branch'\n" in state, (
        "the security state is set only on a round of a line: on the published path `fetch` makes it, and a round of main stays what it was")
    said = next(s for s in _steps(job) if "ENGINE:" in s)
    assert 'FF_PATH=$ffPath' in said and "$env:FF" in said and "ci/engine-candidate.json" in said and "the published sealed binary" in said, (
        "the step that says which engine the cell runs on names the candidate (from the pointer) or the published binary, and hands FF on as FF_PATH")
    assert job.index(USE_CORE) < job.index("pip install .") < job.index(state) < job.index(USE) < job.index(said) < job.index("name: Verify firefox.exe can launch standalone"), (
        "smoke: core of the round, package, security state, the engine of the round, the line that says which, and only then the launch")
    snippet = next(s for s in _steps(job) if "Run reporter's exact InvisiblePlaywright snippet" in s)
    assert 'binary_path = os.environ.get("INVPW_BINARY_PATH") or None' in snippet and "InvisiblePlaywright(seed=9128, binary_path=binary_path)" in snippet, (
        "a candidate is sealed locally and the library does not read INVPW_BINARY_PATH (run 50827061857: SealError on every cell): the snippet hands the path on as binary_path=")


def test_the_launch_matrix_reads_the_pointer_only_when_the_action_ran_the_candidate():
    """A line of the published engine builds its core from a branch and has no ci/engine-candidate.json: asking how the core was made, not which engine the action
    ran, made every cell red at the step that only says which engine it runs (run 51200720610)."""
    assert "  mode:\n" in _action() and "value: ${{ steps.resolve.outputs.mode }}" in _action(), "the action does not say which engine it made"
    job = _jobs(_text("firefox-launch-matrix.yml"))["smoke"]
    said = next(s for s in _steps(job) if "ENGINE:" in s)
    assert "ENGINE_MODE: ${{ steps.engine.outputs.mode }}" in said, "the step does not take the answer of the action"
    before_the_pointer = said[:said.index("Get-Content ci/engine-candidate.json")]
    assert "if ($env:ENGINE_MODE -eq 'candidate') {" in before_the_pointer, "the pointer is read on another question than the one the action answered"
    assert "CORE_SOURCE" not in said, "how the core of the round was made does not say which engine it runs on"


def test_the_core_workflow_hands_on_the_commit_of_the_core_it_built():
    text = _text("core-on-index.yml")
    declared = text[text.index("    outputs:\n"):text.index("\npermissions:")]
    assert "      core_sha:\n" in declared and "value: ${{ jobs.from-branch.outputs.core_sha }}" in declared, "core-on-index.yml does not answer `core_sha`"
    job = _jobs(text)["from-branch"]
    assert "    outputs:\n      core_sha: ${{ steps.which.outputs.sha || steps.signed.outputs.sha }}\n" in job, \
        "the commit is the one the job checked the core out at, or the one whose line run built the wheel, not a name that can move"
    assert "ref: ${{ steps.which.outputs.sha }}" in job


def test_a_pointer_that_a_tree_carries_is_one_set_could_have_written():
    """A line carries the pointer, main does not (the round says so, scripts/ci_engine_candidate.py resolve): where it is, it holds."""
    spec = importlib.util.spec_from_file_location("ci_engine_candidate_pointer_check", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if POINTER.is_file():
        pointer = module.read_pointer(POINTER, "ci/engine-candidate.json")
        assert sorted(pointer["systems"]) == sorted(module.SYSTEMS.values()), "the pointer names the engine of both systems"
