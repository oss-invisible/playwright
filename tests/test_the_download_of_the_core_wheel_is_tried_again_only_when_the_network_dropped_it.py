"""The download of the wheel of the core of a branch round is tried again when the network dropped it, and only then.

The defect (job 155951784015 of playwright#709): the action `.github/actions/core-from-branch` downloaded the artifact with `actions/download-artifact` and
no second try, and one reset connection while the artifact was listed ("Failed to ListArtifacts: Unable to make request: ECONNRESET") was a red job of the
round. One in 149 red jobs since 18/12. The download is the infrastructure that fetches a file, not a test that is run again.

The rule (the action and its script are read, and the script is run under bash with a stand-in `gh` and a stand-in `sleep`; no network):

* the action runs `scripts/ci_download_artifact.sh`, which calls `gh run download` for the artifact of THIS run and reads the text of its error; the action
  has no `continue-on-error` and no `actions/download-artifact`, whose error no later step can read;
* a connection that was reset or closed (ECONNRESET, "connection reset by peer", "connection closed", "unexpected EOF", the Windows text "forcibly closed")
  is tried again, at most three tries in all, with a growing wait (5 s, then 10 s), and every fall says which error, which try of 3 and how long it waits;
* three falls end in a FAIL that says the network dropped the download three times;
* any other error (no such artifact, an expired one, no permission) is the end at once: one try, no wait, a FAIL;
* the token of the run has `actions: read` in every workflow that uses the action, or `gh run download` is refused with a 403 and every round is red.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
ACTION = ROOT / ".github" / "actions" / "core-from-branch" / "action.yml"
SCRIPT = ROOT / "scripts" / "ci_download_artifact.sh"
WORKFLOWS = ROOT / ".github" / "workflows"
ARTIFACT = "core-wheel-tests-1"

_GH = """#!/usr/bin/env bash
dir="$FAKE_DIR"
n=$(cat "$dir/count" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$dir/count"
echo "$*" >> "$dir/gh.args"
f="$dir/answer.$n"
[ -f "$f" ] || f="$dir/answer.last"
rc=$(head -n 1 "$f")
tail -n +2 "$f" >&2
exit "$rc"
"""
# A function of the shell, read from BASH_ENV: the `sleep` of the system comes before any directory the test puts on PATH (the bash of Git for Windows puts
# /usr/bin first), a function does not.
_SLEEP = """sleep() { echo "$1" >> "$FAKE_DIR/sleep.args"; }
"""

DROPPED = [
    "Unable to download artifact(s): Failed to ListArtifacts: Unable to make request: ECONNRESET",
    "Get \"https://api.github.com/repos/o/r/actions/runs/1/artifacts\": read tcp 10.0.0.1:1->203.0.113.1:443: read: connection reset by peer",
    "error: connection closed before the artifact was complete",
    "Get \"https://api.github.com/repos/o/r/actions/artifacts/9/zip\": unexpected EOF",
    "Get \"https://api.github.com/x\": read tcp: wsarecv: An existing connection was forcibly closed by the remote host.",
]
NOT_DROPPED = [
    "no valid artifacts found to download",
    "no artifact matches any of the names or patterns provided",
    "HTTP 403: Resource not accessible by integration (https://api.github.com/repos/o/r/actions/runs/1/artifacts)",
    "HTTP 410: Artifact has expired",
    "HTTP 404: Not Found",
]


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
    """Run the script with a stand-in gh whose n-th call answers answers[n-1] (the last answer repeats): (exit code, output, gh args, sleeps)."""
    assert SCRIPT.is_file(), "scripts/ci_download_artifact.sh is missing: nothing tells a dropped connection from any other error of the download"
    fake = tmp_path / "fake"
    bindir = fake / "bin"
    bindir.mkdir(parents=True)
    with open(bindir / "gh", "w", encoding="utf-8", newline="\n") as f:
        f.write(_GH)
    # Executable, or the bash of a Linux runner skips it on PATH and runs the real gh (14 cases red on Linux in run 50547913050, the real gh answering 401).
    os.chmod(bindir / "gh", 0o755)
    with open(fake / "sleep.sh", "w", encoding="utf-8", newline="\n") as f:
        f.write(_SLEEP)
    for i, (rc, text) in enumerate(answers, start=1):
        with open(fake / ("answer.%d" % i), "w", encoding="utf-8", newline="\n") as f:
            f.write("%d\n%s\n" % (rc, text))
    shutil.copy(fake / ("answer.%d" % len(answers)), fake / "answer.last")
    env = dict(os.environ)
    env.update(
        FAKE_DIR=fake.as_posix(),
        BASH_ENV=(fake / "sleep.sh").as_posix(),
        PATH=bindir.as_posix() + os.pathsep + env.get("PATH", ""),
        GH_TOKEN="token-of-the-run",
        REPO="oss-invisible/playwright",
        RUN_ID="4242",
        ARTIFACT=ARTIFACT,
        DEST=(tmp_path / "core-wheel").as_posix(),
    )
    env.update(env_changes)
    for name in [k for k, v in env.items() if v is None]:
        del env[name]
    done = subprocess.run([_bash(), "scripts/ci_download_artifact.sh"], cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)
    out = (done.stdout or "") + (done.stderr or "")

    def lines(name):
        p = fake / name
        return p.read_text(encoding="utf-8").split() if name == "sleep.args" and p.exists() else (p.read_text(encoding="utf-8").splitlines() if p.exists() else [])

    return done.returncode, out, lines("gh.args"), lines("sleep.args")


# ---------------------------------------------------------------------------------------------------------- the action and the workflows


def test_the_action_downloads_with_the_script_that_reads_the_error_and_has_no_silent_pass():
    text = ACTION.read_text(encoding="utf-8")
    steps = re.split(r"(?m)^    - ", text)[1:]
    assert len(steps) == 2 and all(s.startswith("if: inputs.artifact != ''\n") for s in steps)
    download = steps[0]
    assert "bash scripts/ci_download_artifact.sh" in download and "shell: bash" in download
    for line in ("GH_TOKEN: ${{ github.token }}", "RUN_ID: ${{ github.run_id }}", "REPO: ${{ github.repository }}", "ARTIFACT: ${{ inputs.artifact }}"):
        assert line in download, "the step passes %r to the script" % line
    assert "download-artifact" not in text.replace("`actions/download-artifact`", ""), "the action downloads with the script, whose error it can read"
    assert "continue-on-error" not in text, "an error of the download is never passed over in silence"


def test_every_workflow_that_uses_the_action_gives_its_token_actions_read():
    users = [p for p in sorted(WORKFLOWS.glob("*.yml")) if "uses: ./.github/actions/core-from-branch" in p.read_text(encoding="utf-8")]
    assert {p.name for p in users} == {"changed-tests.yml", "tests.yml", "e2e.yml", "fakeweb.yml", "firefox-launch-matrix.yml", "regressions-prove.yml",
                                    "install-lab.yml", "web-tests-part.yml", "official-suite.yml", "e2e-cells.yml", "linux-images.yml",
                                    "changed-browser.yml"}, [p.name for p in users]
    for p in users:
        top = re.search(r"(?m)^permissions:\n((?:  .*\n|\n)+)", p.read_text(encoding="utf-8"))
        assert top and re.search(r"(?m)^  actions: read$", top.group(1)), "%s: `gh run download` is refused (403) without `actions: read` in the permissions of the workflow" % p.name
    branch = (WORKFLOWS / "branch.yml").read_text(encoding="utf-8")
    job = re.search(r"(?ms)^  tests:\n(.*?)(?=^  [A-Za-z0-9_-]+:\n)", branch).group(1)
    assert re.search(r"(?m)^      actions: read$", job), "branch.yml calls tests.yml: a called workflow never has more than its caller gives"


# ---------------------------------------------------------------------------------------------------------- the script, on a stand-in gh


def test_it_downloads_the_artifact_of_this_run_and_does_not_wait_when_the_first_try_works(tmp_path):
    rc, out, args, sleeps = _run(tmp_path, [(0, "")])
    assert rc == 0, out
    assert args == ["run download 4242 --repo oss-invisible/playwright --name %s --dir %s" % (ARTIFACT, (tmp_path / "core-wheel").as_posix())], args
    assert sleeps == [], "a download that works waits for nothing"
    assert "(try 1 of 3)" in out


@pytest.mark.parametrize("error", DROPPED)
def test_a_dropped_connection_is_tried_again_and_the_log_says_what_happened(tmp_path, error):
    rc, out, args, sleeps = _run(tmp_path, [(1, error), (0, "")])
    assert rc == 0, out
    assert len(args) == 2, "one fall, one more try: %r" % args
    assert sleeps == ["5"], sleeps
    assert "try 1 of 3 fell, waiting 5 s before try 2" in out, out
    assert error in out, "the text of the error stays in the log"
    assert "(try 2 of 3)" in out


def test_three_tries_in_all_with_a_growing_wait_then_a_fail_that_says_the_network_dropped_it_three_times(tmp_path):
    rc, out, args, sleeps = _run(tmp_path, [(1, DROPPED[0])])
    assert rc == 1, out
    assert len(args) == 3, "at most three tries in all: %r" % args
    assert sleeps == ["5", "10"], "the wait grows between the tries and there is none after the last: %r" % sleeps
    assert "try 1 of 3 fell, waiting 5 s before try 2" in out and "try 2 of 3 fell, waiting 10 s before try 3" in out, out
    assert "FAIL the download of the artifact %s was dropped by the network 3 times in a row" % ARTIFACT in out, out
    assert "ECONNRESET" in out


def test_the_third_try_can_still_win(tmp_path):
    rc, out, args, sleeps = _run(tmp_path, [(1, DROPPED[0]), (1, DROPPED[1]), (0, "")])
    assert rc == 0 and len(args) == 3 and sleeps == ["5", "10"], (rc, args, sleeps, out)


@pytest.mark.parametrize("error", NOT_DROPPED)
def test_any_other_error_ends_at_once_with_no_second_try_and_no_wait(tmp_path, error):
    rc, out, args, sleeps = _run(tmp_path, [(1, error), (0, "")])
    assert rc == 1, "an error that is not a dropped connection is a red step: %s" % out
    assert len(args) == 1, "no second try: %r" % args
    assert sleeps == [], "no wait"
    assert "FAIL the download of the artifact %s failed with an error that is not a dropped connection" % ARTIFACT in out, out
    assert error in out


def test_a_dropped_connection_after_a_first_error_that_is_not_one_is_not_reached(tmp_path):
    rc, out, args, sleeps = _run(tmp_path, [(1, NOT_DROPPED[2]), (1, DROPPED[0])])
    assert rc == 1 and len(args) == 1 and sleeps == [], (rc, args, sleeps, out)


@pytest.mark.parametrize("missing", ["GH_TOKEN", "REPO", "RUN_ID", "ARTIFACT", "DEST"])
def test_a_missing_input_is_a_fail_before_any_download(tmp_path, missing):
    rc, out, args, sleeps = _run(tmp_path, [(0, "")], **{missing: None})
    assert rc == 1 and args == [] and "FAIL ci_download_artifact.sh needs %s" % missing in out, (rc, args, out)
