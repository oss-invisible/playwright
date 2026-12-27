"""A step of a workflow that asks the network for a commit, or the index for a version, asks more than once.

The defect: a job of the round of main on ecd81cf8 (157779384623, 2026-12-22) got "Could not resolve host: github.com" for its `git fetch` of main. The
network of the runner was away for some seconds, the command had one try, and the release that waited for that round waited for another commit. Three
more requests stood between a tag and its upload with one try each: a tag cannot be moved, so one lost there is a version number that never comes out.

* no step of a workflow or of an action of the repository sends git to the network by itself: it goes through scripts/ci_git_network.py;
* a `curl` that reads has `--retry`, with `--retry-all-errors`: without it curl does not try again a name that did not resolve;
* and its tries are at least a minute apart from first to last: curl's own pauses (1, 2, 4 s) end in 7 s, and a host that answers 503 for longer is a red
  round (job 160718900559, 2026-12-26);
* the script tries again whatever the error, waits longer each time, ends a command that hangs, and a command that never works is red with git's exit code;
* the gate of a tag that asks whether the e2e is green (scripts/e2e_is_green.py) asks again when nothing was read, and never passes on a reading it does not have.
"""
from __future__ import annotations

import importlib
import io
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import e2e_is_green as gate  # noqa: E402
from _module_time import own_time

GIT_ON_THE_NETWORK = re.compile(r"\bgit\s+(?:-[cC]\s+\S+\s+|--\S+\s+)*(?:fetch|clone|ls-remote|pull)\b")
THROUGH = "python scripts/ci_git_network.py "


@pytest.fixture
def network():
    """The script, read by the tests that run it: the tests that read the workflows say what is wrong in them also where the script is not there."""
    return importlib.import_module("ci_git_network")


def _commands():
    """(file:line, command) for every line of the workflows and of the actions that is not a comment, a line that ends with a backslash joined with the next."""
    for path in sorted((ROOT / ".github").rglob("*.yml")):
        held, first = "", 0
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if not held and line.lstrip().startswith("#"):
                continue
            first = first if held else number
            held += line.strip() + " "
            if line.rstrip().endswith("\\"):
                held = held.rstrip()[:-1]
                continue
            yield "%s:%d" % (path.relative_to(ROOT).as_posix(), first), held.strip()
            held = ""


def _alone(command):
    return any(not command[:found.start()].endswith(THROUGH) for found in GIT_ON_THE_NETWORK.finditer(command))


def test_no_step_sends_git_to_the_network_by_itself():
    asking = [(where, command) for where, command in _commands() if GIT_ON_THE_NETWORK.search(command)]
    assert {where.split(":")[0].rsplit("/", 1)[-1] for where, _ in asking} >= {"tests.yml", "e2e.yml", "user-install.yml", "publish-wiki.yml"}, asking
    alone = ["%s: %s" % (where, command[:120]) for where, command in asking if _alone(command)]
    assert alone == [], "one lost second of the runner's network is a red round here: put `%s` before `git`\n%s" % (THROUGH.strip(), "\n".join(alone))


@pytest.mark.parametrize("command, alone", [
    ("run: git fetch --no-tags --depth=1 origin main", True),
    ("git -c protocol.version=2 ls-remote --heads https://github.com/o/r", True),
    ("python scripts/ci_git_network.py git fetch origin main && git clone https://github.com/o/r", True),
    ("run: python scripts/ci_git_network.py git fetch origin main", False),
    ("git show origin/main:ci/regressions.json", False),
])
def test_the_reader_of_the_steps_knows_a_command_that_goes_alone(command, alone):
    assert _alone(command) is alone


def _curl_reads():
    return [(where, command) for where, command in _commands() if re.search(r"(?:^|[\s(])curl\s", command) and "-X POST" not in command]


def test_a_curl_that_reads_asks_again_even_when_the_name_did_not_resolve():
    reads = _curl_reads()
    assert len([where for where, _ in reads if where.startswith(".github/workflows/publish.yml")]) == 2, "the index is asked twice before an upload: %s" % reads
    once = ["%s: %s" % (where, command[:160]) for where, command in reads if not ("--retry " in command and "--retry-all-errors" in command)]
    assert once == [], "these ask once:\n%s" % "\n".join(once)


def test_a_curl_that_reads_waits_a_minute_between_its_first_try_and_its_last():
    short = []
    for where, command in _curl_reads():
        # The download of the Linux libraries has a loop of its own, over other addresses of the archive: each curl there is one try of that loop.
        own_loop = where.startswith(".github/workflows/linux-deps.yml") and "--retry-max-time " in command
        retries, delay = re.search(r"--retry (\d+)", command), re.search(r"--retry-delay (\d+)", command)
        if not own_loop and not (retries and delay and int(retries[1]) * int(delay[1]) >= 60):
            short.append("%s: %s" % (where, command[:160]))
    assert short == [], "these give up in less than a minute:\n%s" % "\n".join(short)


class Git:
    """A `subprocess.run` that answers what the test says, one answer for each try: 0, an exit code, or None for a command that hangs."""

    def __init__(self, *answers):
        self.answers, self.calls, self.waits, self.said = list(answers), [], [], []

    def __call__(self, cmd, *, check, timeout, env):
        assert check is True and timeout == 120
        self.calls.append((cmd, env))
        answer = self.answers.pop(0)
        if answer is None:
            raise subprocess.TimeoutExpired(cmd, timeout)
        if answer:
            raise subprocess.CalledProcessError(answer, cmd)
        return "done"

    def seams(self):
        return {"once": self, "sleep": self.waits.append, "say": self.said.append}


FETCH = ["git", "fetch", "--no-tags", "--depth=1", "origin", "main:refs/remotes/origin/main"]


def test_a_try_that_fails_or_hangs_is_followed_by_another_and_the_first_that_works_is_the_last(network, monkeypatch):
    for name in network.STANDS_STILL:  # the workflows set their own, and what the script sets itself is what this test reads
        monkeypatch.delenv(name, raising=False)
    git = Git(128, None, 1, 0)
    assert network.run(FETCH, **git.seams()) == "done"
    assert [cmd for cmd, _ in git.calls] == [FETCH] * 4 and git.waits == [5, 15, 30]
    assert git.said == ["git fetch exited 128, try 1 of 5: again in 5 s", "git fetch gave no answer in 120 s, try 2 of 5: again in 15 s",
                        "git fetch exited 1, try 3 of 5: again in 30 s"]
    assert all(env["GIT_HTTP_LOW_SPEED_TIME"] == "30" and env["GIT_HTTP_LOW_SPEED_LIMIT"] == "1000" for _, env in git.calls), "git gives up a transfer that stands still"


@pytest.mark.parametrize("answer, code", [(128, 128), (None, 124)])
def test_a_command_that_never_works_is_red_after_the_last_try_and_its_arguments_are_not_printed(network, answer, code, capsys):
    git = Git(*[answer] * 5)
    assert network.main(["git", "clone", "https://example.com/SECRET.git"], **git.seams()) == code
    assert len(git.calls) == 5 and git.waits == list(network.WAITS_S) == [5, 15, 30, 60]
    printed = capsys.readouterr()
    assert git.said[-1].endswith("try 5 of 5") and "SECRET" not in "".join(git.said) + printed.out + printed.err


def test_the_script_runs_git_and_nothing_else(network, capsys):
    assert network.main([]) == network.main(["git"]) == network.main(["curl", "https://example.com"]) == 2
    assert "usage" in capsys.readouterr().err


def test_the_command_of_the_workflows_brings_main_into_a_checkout_that_does_not_have_it(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}

    def git(folder, *args):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, env=env, capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    far, near = tmp_path / "far", tmp_path / "near"
    far.mkdir()
    near.mkdir()
    git(far, "init", "-q", "-b", "main")
    git(far, "commit", "-q", "--allow-empty", "-m", "one")
    git(near, "init", "-q")
    git(near, "remote", "add", "origin", far.as_uri())
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "ci_git_network.py"), *FETCH], cwd=near, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert git(near, "rev-parse", "refs/remotes/origin/main") == git(far, "rev-parse", "HEAD")


GREEN = [{"name": "e2e (linux, part 1)", "status": "completed", "conclusion": "success"}]


def _http(code):
    return urllib.error.HTTPError("https://api.github.com/x", code, "said so", {}, io.BytesIO(b""))


def _ask(monkeypatch, answers, minutes="30"):
    """The gate with a checks API that answers `answers`, one for each question (the last one repeats): (exit code, how many questions)."""
    asked = []

    def fetch(repo, sha, token):
        asked.append(sha)
        answer = answers[min(len(asked), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(gate, "fetch", fetch)
    own_time(monkeypatch, gate, sleep=lambda s: None)
    monkeypatch.setenv("GITHUB_TOKEN", "token-of-the-run")
    return gate.main(["--repo", "o/r", "--sha", "a" * 40, "--wait-minutes", minutes]), len(asked)


@pytest.mark.parametrize("conclusion, code", [("success", 0), ("failure", gate.REFUSED_RED), (None, None)])
def test_a_check_run_has_ended_when_it_has_a_conclusion_whatever_its_status_says(conclusion, code):
    """GitHub can leave `status` at in_progress for ever on a check-run that has ended."""
    run = {"name": "e2e (linux, part 1)", "status": "in_progress", "conclusion": conclusion}
    assert gate.verdict([run], "e2e")[0] == code


def test_the_gate_of_a_tag_asks_again_when_the_checks_were_not_read(monkeypatch):
    lost = [urllib.error.URLError("[Errno -3] Temporary failure in name resolution"), _http(502), TimeoutError("timed out"), ValueError("half an answer")]
    assert _ask(monkeypatch, [*lost, GREEN]) == (0, 5)


@pytest.mark.parametrize("answers, code, asked", [
    ([urllib.error.URLError("no network")], gate.REFUSED_TIMEOUT, 1),
    ([_http(403)], gate.REFUSED_ABSENT, 1),
    ([urllib.error.URLError("no network"), [dict(GREEN[0], conclusion="failure")]], gate.REFUSED_RED, 2),
])
def test_the_gate_of_a_tag_never_passes_on_a_reading_it_does_not_have(monkeypatch, answers, code, asked):
    assert _ask(monkeypatch, answers, minutes="0" if asked == 1 else "30") == (code, asked)


def _checks_api(monkeypatch, module, runs, total):
    """The checks API itself: at most 100 check-runs a page, and the count of them all."""
    def urlopen(req, timeout):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(req.full_url).query))
        first = (int(query.get("page", 1)) - 1) * int(query["per_page"])
        return io.BytesIO(json.dumps({"total_count": total, "check_runs": runs[first:first + int(query["per_page"])]}).encode())

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("GITHUB_TOKEN", "token-of-the-run")


def _many(red=None):
    return [{"id": i, "name": "e2e (linux, part %d)" % i, "status": "completed", "conclusion": "failure" if i == red else "success"} for i in range(147)]


def test_a_red_e2e_past_the_first_hundred_check_runs_refuses(monkeypatch):
    _checks_api(monkeypatch, gate, _many(red=120), 147)
    assert gate.main(["--repo", "o/r", "--sha", "a" * 40]) == gate.REFUSED_RED


def test_fewer_check_runs_than_the_api_announces_is_not_a_reading(monkeypatch):
    _checks_api(monkeypatch, gate, _many()[:100], 147)
    own_time(monkeypatch, gate, sleep=lambda s: None)
    argv = ["--repo", "o/r", "--sha", "a" * 40, "--wait-minutes", "0"]
    assert gate.main(argv) == gate.REFUSED_TIMEOUT


def test_a_check_run_read_twice_is_not_a_reading(monkeypatch):
    """A re-run between two pages shifts them: one check-run comes twice, a red one never, and the total still holds."""
    runs = _many(red=120)
    runs[120] = runs[99]
    _checks_api(monkeypatch, gate, runs, 147)
    own_time(monkeypatch, gate, sleep=lambda s: None)
    assert gate.main(["--repo", "o/r", "--sha", "a" * 40, "--wait-minutes", "0"]) == gate.REFUSED_TIMEOUT
