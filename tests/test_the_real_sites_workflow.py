"""The wiring of .github/workflows/real-sites.yml that its rules rest on, read from the file (no browser, no network).

* called with a built package, the version is the one of the build and the round installs that wheel;
  the other events ask the index;
* the token of the workflow is in three named steps (the plan, the admission report, the install and fetch of the round) and nowhere else: a step that opens real
  sites never sees it, and the install and fetch step launches no browser;
* a pull request that touches the list runs the admission AND the round: the round does not wait on the admission and is not skipped by it.
"""
import re
import textwrap
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

TEXT = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "real-sites.yml").read_text(encoding="utf-8")
HEAD, JOBS = TEXT.split("\njobs:\n", 1)


def _code(text):
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _jobs():
    marks = list(re.finditer(r"^  ([a-z-]+):\s*$", JOBS, re.M))
    return {m.group(1): JOBS[m.start():(marks[i + 1].start() if i + 1 < len(marks) else len(JOBS))] for i, m in enumerate(marks)}


def _steps():
    return re.split(r"(?m)^      - ", JOBS)[1:]


def test_the_version_of_the_round_on_a_built_package_is_the_one_of_the_build():
    plan = _code(_jobs()["plan"])
    built = re.search(r'if \[ -n "\$INPUT_DIGESTS" \]; then(.*?)\n\s*else\n(.*?)\n\s*fi\n', plan, re.S)
    assert built, "the plan tells a built package from the other events"
    assert 'version="$INPUT_VERSION"' in built.group(1) and "admission=false" in built.group(1)
    assert "pypi.org/pypi/invisible-playwright/json" in built.group(2), "the other events read the index"
    assert '"${BUILT_WHEEL:-invisible-playwright==$VERSION}"' in _code(_jobs()["round"]), "the round installs the built wheel"


# A token of GitHub, or a secret; the one secret that is not a token has its own test and its one place.
TOKEN = re.compile(r"GITHUB_TOKEN|GH_TOKEN|github\.token|secrets\.(?!TRACKING_LAB_KEY\b)")
# The laboratory secret signs the tracking key of the run (a browser starts only with one). It writes nothing on GitHub.
LAB_KEY = "TRACKING_LAB_KEY: ${{ secrets.TRACKING_LAB_KEY }}"
# The fetch of the engine of a line reads the repository of the engine with its read key: a step of its own, which opens no page.
THE_ENGINE_OF_THE_LINE = "name: The engine of the line, where fetch looks (a line round)"
STEPS_WITH_THE_TOKEN = ["id: plan", THE_ENGINE_OF_THE_LINE, "name: The two clean venvs",
                        "name: Which sites are the same five of five, and the minimum to write"]


def _first_line(step):
    return step.splitlines()[0].strip()


def test_the_token_is_in_exactly_three_named_steps_and_in_none_that_opens_real_sites():
    assert not TOKEN.search(_code(HEAD)), "no token at the level of the workflow"
    for name, job in _jobs().items():
        assert not TOKEN.search(_code(job.split("    steps:", 1)[0])), "%s has a token at the level of the job" % name
    steps = _steps()
    assert [_first_line(s) for s in steps if TOKEN.search(_code(s))] == STEPS_WITH_THE_TOKEN
    for step in steps:
        if "run_real_sites.py" in step:
            assert not TOKEN.search(_code(step)), "a step that runs the passes sees the token: " + _first_line(step)
    engine = next(s for s in steps if _first_line(s) == THE_ENGINE_OF_THE_LINE)
    assert "uses: ./.github/actions/line-engine" in engine and "run:" not in _code(engine)
    # the step of the install and the fetch launches no browser, and the steps that call gh carry the token
    install = next(s for s in steps if _first_line(s) == "name: The two clean venvs")
    assert "invisible_playwright fetch" in install and "run_real_sites.py" not in install and "xvfb-run" not in install
    for step in steps:
        if re.search(r"\bgh (api|run) ", _code(step)):
            assert "GH_TOKEN: ${{ github.token }}" in step
    assert "GH_TOKEN: ${{ github.token }}" in install


def _the_laboratory_secret_is_in_its_one_place(text):
    code = _code(text)
    assert len(re.findall(r"secrets\b[^}\n]*TRACKING_LAB_KEY", code)) == 1, "the laboratory secret is read once"
    opens = re.split(r"(?m)^  (?=[a-z-]+:\s*$)", code.split("\njobs:\n", 1)[1])
    job = next(j for j in opens if j.startswith("round:"))
    assert "\n      %s\n" % LAB_KEY in job.split("    steps:", 1)[0], "it is in the env of the job that opens the browsers"


def test_the_laboratory_secret_is_read_once_by_the_job_that_opens_the_browsers():
    _the_laboratory_secret_is_in_its_one_place(TEXT)


@pytest.mark.parametrize("keeps_the_first", [False, True], ids=["moved", "added"])
def test_the_laboratory_secret_in_another_step_is_red(keeps_the_first):
    step, line = "      - name: The two clean venvs\n", "      %s\n" % LAB_KEY
    assert TEXT.count(step) == 1 and TEXT.count(line) == 1
    text = TEXT if keeps_the_first else TEXT.replace(line, "")
    text = text.replace(step, step + "        env:\n          %s\n" % LAB_KEY)
    with pytest.raises(AssertionError):
        _the_laboratory_secret_is_in_its_one_place(text)


def test_a_pull_request_that_touches_the_list_runs_the_admission_and_the_round():
    jobs = _jobs()
    assert "admission: ${{ steps.plan.outputs.admission }}" in jobs["plan"]
    assert re.search(r"(?m)^    if: needs\.plan\.outputs\.admission == 'true'$", jobs["admit"])
    assert not re.search(r"(?m)^    if:.*admission", jobs["round"]), "the round is not skipped by the admission"
    assert "needs: [plan, linux-deps-real-sites]" in jobs["round"] and "outputs.mode" not in _code(jobs["round"])


# --- the admission is decided per push -----------------------------------------------------------------------------------------------------
# The plan step holds the decision as Python in a heredoc; the tests run that very code with a fake `gh`, so what is asserted is what the workflow does.
LIST = "tests/realsites/sites.json"
ZEROS = "0" * 40


def _decide():
    plan = next(s for s in _steps() if _first_line(s) == "id: plan")
    lines = plan.splitlines()
    start = next((i for i, line in enumerate(lines) if "<<'PY'" in line), None)
    assert start is not None, "the plan step holds no Python that decides the admission"
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "PY")
    namespace = {"__name__": "plan"}
    exec(textwrap.dedent("\n".join(lines[start + 1:end])), namespace)    # defines `decide`; its main part does not run on import
    return namespace["decide"]


class _Gh:
    """A fake `gh api`: answers each endpoint from a table, or fails like a call that could not be made."""

    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def __call__(self, endpoint, jq):
        self.asked.append(endpoint)
        answer = self.answers.get(endpoint)
        if answer is None:
            raise RuntimeError("gh api %s: not found" % endpoint)
        return answer


def _plan(action, gh, before="b" * 40, head="c" * 40, event="pull_request"):
    return _decide()(event, action, before, head, "o/r", "7", gh)


def test_a_push_that_does_not_change_the_list_does_no_admission():
    gh = _Gh({"repos/o/r/compare/%s...%s" % ("b" * 40, "c" * 40): ["tests/test_x.py", "scripts/run_real_sites.py"]})
    assert _plan("synchronize", gh) is False
    assert gh.asked == ["repos/o/r/compare/%s...%s" % ("b" * 40, "c" * 40)], "a push is compared with the head it replaced, not with the base of the pull request"


def test_a_push_that_changes_the_list_does_the_admission():
    gh = _Gh({"repos/o/r/compare/%s...%s" % ("b" * 40, "c" * 40): ["tests/test_x.py", LIST]})
    assert _plan("synchronize", gh) is True


@pytest.mark.parametrize("before", [ZEROS, "", "d" * 40], ids=["all zeros", "missing", "a commit the compare does not know"])
def test_a_compare_that_cannot_be_made_does_the_admission(before):
    gh = _Gh({"repos/o/r/compare/%s...%s" % ("b" * 40, "c" * 40): ["tests/test_x.py"]})   # nothing about `before`: the call fails
    assert _plan("synchronize", gh, before=before) is True, "in doubt, measure"
    assert _plan("synchronize", _Gh({}), head="") is True


@pytest.mark.parametrize("action", ["opened", "reopened"])
def test_a_pull_request_that_is_opened_is_judged_on_all_its_files(action):
    assert _plan(action, _Gh({"repos/o/r/pulls/7/files": ["a.py", LIST]})) is True
    assert _plan(action, _Gh({"repos/o/r/pulls/7/files": ["a.py"]})) is False
    assert _plan(action, _Gh({})) is True, "the list of the files cannot be read: in doubt, measure"


def test_an_event_that_is_not_a_pull_request_does_no_admission():
    for event in ("push", "workflow_dispatch", "workflow_run"):
        assert _plan("", _Gh({}), event=event) is False


def test_the_plan_gives_the_decision_what_the_event_says():
    plan = _code(next(s for s in _steps() if _first_line(s) == "id: plan"))
    for name, expression in (("ACTION", "github.event.action"), ("BEFORE", "github.event.before"), ("HEAD_SHA", "github.event.pull_request.head.sha")):
        assert "%s: ${{ %s }}" % (name, expression) in plan, name
