"""The job `route` of a branch round asks the pulls API again when it answered a 5xx or a reply that is not JSON, and only then.

The defect (runs 50618611442, 50619183842 and 50619333554): the step "look for an open pull request of this branch against main" of the job `route` of
`.github/workflows/branch.yml` called `gh api repos/$REPO/pulls` once, and a 503 of the API, or a reply that was not JSON ("invalid character 'S' looking
for beginning of value"), was a red `route` and so a red round, with no test to blame. The call is the infrastructure that asks a question, not a test that
is run again. The step may never read a call that could not be answered as "no pull request" (that would double the round), so the answer to a fall is a
second try and, at the end, a red step.

The rule (the step and its script are read, and the script is run under bash with a stand-in `gh` and a stand-in `sleep`; no network):

* the step runs `scripts/ci_open_pull_requests.sh` (checked out for it) and keeps the test of `$open` and the two lines it echoes; the output `run` is what it was;
* an answer of HTTP 500 to 599, or one that gh could not read as JSON, is tried again, at most three tries in all, with a growing wait (5 s, then 15 s), and
  every fall says which error, which try of 3 and how long it waits;
* three falls end in a FAIL that says the API answered a 5xx or a reply that is not JSON three times (never an empty list, never "no pull request");
* any other error (401, 403, 404, 422, any other text) is the end at once: one try, no wait, a FAIL that names the status and the first line of the body;
* what the script writes on stdout is the numbers of the pull requests and nothing else, whatever fell before;
* every base the script asks for is one that the round of a pull request (`on.pull_request` of tests.yml) listens to, and that block narrows nothing but
  the base: a pull request the branch round leaves the commit to always starts a round (a pull request stacked on another branch is not one).
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ci_open_pull_requests.sh"
BRANCH_YML = ROOT / ".github" / "workflows" / "branch.yml"
TESTS_YML = ROOT / ".github" / "workflows" / "tests.yml"

# The n-th call answers the file answer.<n> (the last answer repeats): line 1 the exit code, line 2 what is written on stdout, the rest on stderr.
_GH = """#!/usr/bin/env bash
dir="$FAKE_DIR"
n=$(cat "$dir/count" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$dir/count"
echo "$*" >> "$dir/gh.args"
f="$dir/answer.$n"
[ -f "$f" ] || f="$dir/answer.last"
rc=$(sed -n 1p "$f")
out=$(sed -n 2p "$f")
[ -z "$out" ] || echo "$out"
tail -n +3 "$f" >&2
exit "$rc"
"""
# A function of the shell, read from BASH_ENV: the `sleep` of the system comes before any directory the test puts on PATH (the bash of Git for Windows puts
# /usr/bin first), a function does not.
_SLEEP = """sleep() { echo "$1" >> "$FAKE_DIR/sleep.args"; }
"""

SERVER_ERRORS = {
    500: "gh: Internal Server Error (HTTP 500)",
    502: "gh: <html><head><title>502 Bad Gateway</title></head></html> (HTTP 502)",
    503: "gh: Service Unavailable (HTTP 503)",
    504: "gh: Gateway Timeout (HTTP 504)",
}
NOT_JSON = [
    "invalid character 'S' looking for beginning of value",
    "invalid character '<' looking for beginning of value",
    "unexpected end of JSON input",
]
OTHER_ERRORS = {
    401: "gh: Bad credentials (HTTP 401)",
    403: "gh: Resource not accessible by integration (HTTP 403)",
    404: "gh: Not Found (HTTP 404)",
    422: "gh: Validation Failed (HTTP 422)",
    "text": "error connecting to api.github.com",
}


def _bash():
    if os.name == "nt":  # never the bash.exe of the Windows subsystem for Linux that sits in System32: the one of Git for Windows is on every runner
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramW6432"), "C:/Program Files"):
            candidate = Path(base or "C:/Program Files") / "Git" / "bin" / "bash.exe"
            if candidate.is_file():
                return str(candidate)
    found = shutil.which("bash")
    assert found, "no bash on this machine, and every runner of the rounds has one"
    return found


def _run(tmp_path, answers, **env_changes):
    """Run the script with a stand-in gh whose n-th call answers answers[n-1] = (exit code, stdout, stderr), the last one repeating:
    (exit code, stdout, stderr, gh args, sleeps)."""
    assert SCRIPT.is_file(), "scripts/ci_open_pull_requests.sh is missing: nothing tells a 5xx of the pulls API from any other error"
    fake = tmp_path / "fake"
    bindir = fake / "bin"
    bindir.mkdir(parents=True)
    with open(bindir / "gh", "w", encoding="utf-8", newline="\n") as f:
        f.write(_GH)
    # Executable, or the bash of a Linux runner skips it on PATH and runs the real gh.
    os.chmod(bindir / "gh", 0o755)
    with open(fake / "sleep.sh", "w", encoding="utf-8", newline="\n") as f:
        f.write(_SLEEP)
    for i, (rc, out, err) in enumerate(answers, start=1):
        with open(fake / ("answer.%d" % i), "w", encoding="utf-8", newline="\n") as f:
            f.write("%d\n%s\n%s\n" % (rc, out, err))
    shutil.copy(fake / ("answer.%d" % len(answers)), fake / "answer.last")
    env = dict(os.environ)
    env.update(
        FAKE_DIR=fake.as_posix(),
        BASH_ENV=(fake / "sleep.sh").as_posix(),
        PATH=bindir.as_posix() + os.pathsep + env.get("PATH", ""),
        GH_TOKEN="token-of-the-run",
        REPO="oss-invisible/playwright",
        OWNER="oss-invisible",
        BRANCH="e77/some-branch",
    )
    env.update(env_changes)
    for name in [k for k, v in env.items() if v is None]:
        del env[name]
    done = subprocess.run([_bash(), "scripts/ci_open_pull_requests.sh"], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)

    def lines(name):
        p = fake / name
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    return done.returncode, done.stdout or "", done.stderr or "", lines("gh.args"), lines("sleep.args")


# ---------------------------------------------------------------------------------------------------------- the step


def test_the_step_runs_the_script_and_keeps_its_two_answers_and_its_output():
    text = BRANCH_YML.read_text(encoding="utf-8")
    route = re.search(r"(?ms)^  route:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n)", text).group(1)
    assert "open=$(bash scripts/ci_open_pull_requests.sh)" in route, "the step asks the script, which is the one that tries again"
    assert "gh api" not in route.replace("scripts/ci_open_pull_requests.sh", ""), "no call of the API of its own in the step"
    assert "set -euo pipefail" in route, "a FAIL of the script is a red step"
    assert 'if [ -n "$open" ]; then' in route
    assert 'echo "pull request(s) against main already run the round on this commit: $open"' in route
    assert 'echo "no open pull request against main: the round runs here"' in route
    assert 'echo "run=false" >> "$GITHUB_OUTPUT"' in route and 'echo "run=true" >> "$GITHUB_OUTPUT"' in route
    assert "continue-on-error" not in route and "|| true" not in route, "a call that could not be answered is never read as no pull request"
    assert re.search(r"(?m)^      run: \$\{\{ steps\.pr\.outputs\.run \}\}$", route), "the output of the job is the output run of the step pr"
    for line in ("GH_TOKEN: ${{ github.token }}", "REPO: ${{ github.repository }}", "OWNER: ${{ github.repository_owner }}", "BRANCH: ${{ github.ref_name }}"):
        assert line in route, "the step passes %r to the script" % line
    assert "scripts/ci_open_pull_requests.sh" in route.split("- name:")[0], "the script is checked out before the step that runs it"
    assert "persist-credentials: false" in route


# ---------------------------------------------------------------------------------------------------------- the script, on a stand-in gh


@pytest.mark.parametrize("numbers", ["", "7", "7 9"])
def test_the_numbers_of_the_open_pull_requests_are_all_it_prints_and_nothing_waits_when_the_first_try_works(tmp_path, numbers):
    rc, out, err, args, sleeps = _run(tmp_path, [(0, numbers, "")])
    assert rc == 0, err
    assert out.strip() == numbers and err.strip() == "", (out, err)
    assert len(args) == 1 and args[0].startswith("api -X GET repos/oss-invisible/playwright/pulls -f state=open -f base=main -f head=oss-invisible:e77/some-branch --jq"), args
    assert sleeps == [], "a call that works waits for nothing"


@pytest.mark.parametrize("status", sorted(SERVER_ERRORS))
def test_a_5xx_is_tried_again_and_the_log_says_what_happened(tmp_path, status):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", SERVER_ERRORS[status]), (0, "7 9", "")])
    assert rc == 0, err
    assert out.strip() == "7 9", "stdout holds the numbers and not a word of the fall: %r" % out
    assert len(args) == 2, "one fall, one more try: %r" % args
    assert sleeps == ["5"], sleeps
    assert "try 1 of 3 fell, waiting 5 s before try 2" in err and "HTTP %d" % status in err, err
    assert SERVER_ERRORS[status] in err, "the text of the error stays in the log"


@pytest.mark.parametrize("text", NOT_JSON)
def test_a_reply_that_is_not_json_is_tried_again_and_the_log_says_what_happened(tmp_path, text):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", text), (0, "7", "")])
    assert rc == 0, err
    assert out.strip() == "7", out
    assert len(args) == 2 and sleeps == ["5"], (args, sleeps)
    assert "try 1 of 3 fell, waiting 5 s before try 2" in err and text in err, err


@pytest.mark.parametrize("error", [SERVER_ERRORS[503], NOT_JSON[0]])
def test_three_tries_in_all_with_a_growing_wait_then_a_fail_that_says_the_api_answered_so_three_times(tmp_path, error):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", error)])
    assert rc == 1, err
    assert out.strip() == "", "never a list, never an empty answer that reads as no pull request: %r" % out
    assert len(args) == 3, "at most three tries in all: %r" % args
    assert sleeps == ["5", "15"], "the wait grows between the tries and there is none after the last: %r" % sleeps
    assert "try 1 of 3 fell, waiting 5 s before try 2" in err and "try 2 of 3 fell, waiting 15 s before try 3" in err, err
    assert "FAIL the pulls API answered with a 5xx or a reply that is not JSON 3 times in a row" in err, err


def test_the_third_try_can_still_win(tmp_path):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", SERVER_ERRORS[503]), (1, "", NOT_JSON[0]), (0, "12", "")])
    assert rc == 0 and out.strip() == "12" and len(args) == 3 and sleeps == ["5", "15"], (rc, out, args, sleeps, err)


@pytest.mark.parametrize("key", list(OTHER_ERRORS), ids=[str(k) for k in OTHER_ERRORS])
def test_any_other_error_ends_at_once_with_no_second_try_and_no_wait(tmp_path, key):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", OTHER_ERRORS[key]), (0, "7", "")])
    assert rc == 1, "an error that is not a 5xx nor a reply that is not JSON is a red step: %s" % err
    assert out.strip() == ""
    assert len(args) == 1, "no second try: %r" % args
    assert sleeps == [], "no wait"
    assert "FAIL the list of the open pull requests of e77/some-branch failed with an error that is not a 5xx nor a reply that is not JSON" in err, err
    assert OTHER_ERRORS[key] in err, "the status and the body are in the line: %s" % err
    if key != "text":
        assert "HTTP %d" % key in err


def test_an_error_that_is_not_a_5xx_after_a_5xx_ends_there(tmp_path):
    rc, out, err, args, sleeps = _run(tmp_path, [(1, "", SERVER_ERRORS[503]), (1, "", OTHER_ERRORS[404]), (0, "7", "")])
    assert rc == 1 and len(args) == 2 and sleeps == ["5"], (rc, args, sleeps, err)
    assert "HTTP 404" in err and "FAIL the list of the open pull requests" in err and out.strip() == ""


@pytest.mark.parametrize("missing", ["GH_TOKEN", "REPO", "OWNER", "BRANCH"])
def test_a_missing_input_is_a_fail_before_any_call(tmp_path, missing):
    rc, out, err, args, sleeps = _run(tmp_path, [(0, "7", "")], **{missing: None})
    assert rc == 1 and args == [] and "FAIL ci_open_pull_requests.sh needs %s" % missing in err, (rc, args, err)


# ---------------------------------------------------------------------------------------- a round is left to a pull request only if one starts there


def _left_to_nobody(script: str, workflow: str) -> list[str]:
    """Why a pull request the script finds might start no round of tests.yml (empty: every one it can find starts one)."""
    block = re.search(r"(?m)^  pull_request:\n((?:    .*\n)+)", workflow)
    assert block, "tests.yml runs on pull requests"
    keys = re.findall(r"(?m)^    ([a-z-]+):", block.group(1))
    faults = ["the trigger is narrowed by %s" % key for key in keys if key != "branches"]
    listened = re.search(r"(?m)^    branches: \[(.*)\]$", block.group(1))
    assert listened, "the bases of a pull request round are one line: branches: [...]"
    patterns = [name.strip().strip("'\"") for name in listened.group(1).split(",")]
    calls = [line for line in script.splitlines() if re.search(r"\bgh api\b.*/pulls\b", line)]
    assert calls, "the script asks the pulls API"
    for call in calls:
        base = re.search(r"-f base=([^\s\"']+)", call)
        if not base:
            faults.append("a call asks for the pull requests of every base")
        elif not any(fnmatch.fnmatchcase(base.group(1), pattern) for pattern in patterns):
            faults.append("tests.yml does not listen to the base %s" % base.group(1))
    return faults


def test_the_pull_request_the_branch_round_leaves_the_commit_to_starts_a_round():
    assert _left_to_nobody(SCRIPT.read_text(encoding="utf-8"), TESTS_YML.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("old, new, fault", [
    ("-f base=main", "", "every base"),
    ("-f base=main", "-f base=next", "does not listen to the base next"),
], ids=["no-base-filter", "a-base-nobody-listens-to"])
def test_a_script_that_could_find_a_pull_request_without_a_round_is_caught(old, new, fault):
    script = SCRIPT.read_text(encoding="utf-8")
    assert old in script
    faults = _left_to_nobody(script.replace(old, new), TESTS_YML.read_text(encoding="utf-8"))
    assert faults and fault in faults[0], faults


def test_a_trigger_narrowed_by_more_than_the_base_is_caught():
    workflow = TESTS_YML.read_text(encoding="utf-8")
    narrowed = workflow.replace("  pull_request:\n", "  pull_request:\n    paths-ignore: ['docs/**']\n", 1)
    assert narrowed != workflow
    faults = _left_to_nobody(SCRIPT.read_text(encoding="utf-8"), narrowed)
    assert faults == ["the trigger is narrowed by paths-ignore"], faults
