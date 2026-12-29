"""A step of a workflow that asks the network for a commit, or the index for a version, asks more than once.

The defect: a job of the round of main on ecd81cf8 (157779384623, 2026-12-22) got "Could not resolve host: github.com" for its `git fetch` of main. The
network of the runner was away for some seconds, the command had one try, and the release that waited for that round waited for another commit. Three
more requests stood between a tag and its upload with one try each: a tag cannot be moved, so one lost there is a version number that never comes out.

* no step of a workflow or of an action of the repository sends git to the network by itself: it goes through scripts/ci_git_network.py;
* a `curl` that reads has `--retry`, with `--retry-all-errors`: without it curl does not try again a name that did not resolve;
* and its tries are at least a minute apart from first to last: curl's own pauses (1, 2, 4 s) end in 7 s, and a host that answers 503 for longer is a red
  round (job 160718900559, 2026-12-26);
* the script tries again whatever the error, waits longer each time, ends a command that hangs, and a command that never works is red with git's exit code;
* ending a command ends its whole tree, and only the lock files born during that try are removed: an ended git leaves them, and every try after it stops at
  the first of them (job 161659522241: `shallow.lock` after a fetch ended at 120 s);
* `scripts/ci_git_network.py` is a copy of the core's script, byte for byte: its sha256 is pinned here.
* the gate of a tag that asks whether the e2e is green (scripts/e2e_is_green.py) asks again when nothing was read, and never passes on a reading it does not have.
"""
from __future__ import annotations

import hashlib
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

import psutil
import pytest

#: The limit of the mark only ends a test whose fake git neither says it is ready nor ends.
pytestmark = [pytest.mark.unit, pytest.mark.timeout(120)]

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


@pytest.mark.parametrize("given", [False, True], ids=["the-environment-of-the-step", "an-environment-of-the-caller"])
def test_the_limits_of_the_script_are_the_ones_git_gets_whatever_the_environment_says(network, monkeypatch, given):
    other = {"GIT_HTTP_LOW_SPEED_LIMIT": "1", "GIT_HTTP_LOW_SPEED_TIME": "60"}
    for name, value in other.items():
        monkeypatch.setenv(name, value)
    git = Git(1, 0)
    network.run(FETCH, **git.seams(), **({"env": {**other, "KEPT": "yes"}} if given else {}))
    assert [{name: env[name] for name in other} for _, env in git.calls] == [network.STANDS_STILL] * 2
    assert all(env.get("KEPT") == ("yes" if given else None) for _, env in git.calls), "the rest of the environment is left as it is"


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


# A git that hangs, with no network: it takes the lock a fetch takes, starts a child as git does for its transfer, and never answers. Every later try
# stops at a lock that is there, with git's words, and works where none is.
HANGING_GIT = """
import subprocess, sys, time
from pathlib import Path

state, repo = Path(sys.argv[-1]), sys.argv[sys.argv.index("-C") + 1] if "-C" in sys.argv else "."
folder = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, check=True)
lock = Path(folder.stdout.strip()) / "shallow.lock"
if not (state / "child").exists():
    if not lock.exists():
        lock.write_text("of the try that hangs", encoding="utf-8")
    # the child holds none of the pipe the fake git writes to, so ending the fake git alone closes it
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    (state / "child").write_text(str(child.pid), encoding="utf-8")
    print("ready", flush=True)
    time.sleep(120)
if lock.exists():
    print("fatal: Unable to create '%s': File exists." % lock, file=sys.stderr)
    sys.exit(128)
"""
# how long a try may take where the script has no seam to end it sooner: the fake git is ready well inside it
HANG_LIMIT_S = 10


class Hanging:
    """A repository, a linked worktree of it, and the fake git that hangs on its first try."""

    def __init__(self, network, monkeypatch, tmp_path):
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.repo, self.tree, self.state = tmp_path / "repo", tmp_path / "tree", tmp_path / "state"
        self.repo.mkdir()
        self.state.mkdir()
        for args in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t", "commit", "-q", "--allow-empty", "-m", "one"],
                     ["worktree", "add", "-q", "--detach", str(self.tree)]):
            subprocess.run(["git", *args], cwd=self.repo, env=self.env, check=True, capture_output=True, timeout=60)
        self.fake = tmp_path / "git.py"
        self.fake.write_text(HANGING_GIT, encoding="utf-8")
        self.shallow = self.repo / ".git" / "shallow.lock"
        self.said, self.ended, self.process = [], 0, None
        monkeypatch.setattr(network, "TRY_LIMIT_S", HANG_LIMIT_S)
        # the limit of the hanging try is reached when the fake git says it is ready, so no outcome here depends on the load of the runner
        monkeypatch.setattr(network, "_wait", self._wait, raising=False)

    def _wait(self, proc, timeout):
        # the read returns when the fake git says it is ready, and hangs from then on, or when it ends without a word
        with proc.stdout:
            ready = proc.stdout.readline()
        if ready:
            self.ended += 1
            self._child_process()      # made while the child lives
            raise subprocess.TimeoutExpired(proc.args, timeout)
        return proc.wait()

    def child(self):
        return int((self.state / "child").read_text(encoding="utf-8"))

    def fetch(self, network, *where):
        """The exit code the script would end with."""
        try:
            network.run([sys.executable, str(self.fake), *where, "fetch", str(self.state)], cwd=self.repo if not where else self.state, env=self.env,
                        stdout=subprocess.PIPE, sleep=lambda seconds: None,
                        say=self.said.append)
        except subprocess.CalledProcessError as exc:
            return exc.returncode
        return 0

    def _child_process(self):
        """The child of the fake git, as an object made once: it holds the birth time, so a number the system gives again is not taken for it.
        None when it ended before anything asked."""
        if self.process is None:
            try:
                self.process = psutil.Process(self.child())
            except psutil.NoSuchProcess:
                pass
        return self.process

    def child_runs(self):
        """Whether the child still runs; a dead one that nobody has read yet (a zombie) neither writes nor holds a file."""
        process = self._child_process()
        try:
            return process is not None and process.is_running() and process.status() != psutil.STATUS_ZOMBIE
        except psutil.NoSuchProcess:
            return False

    def clean_up(self):
        if (self.state / "child").exists() and self.child_runs():
            self.process.kill()


@pytest.fixture
def hanging(network, monkeypatch, tmp_path):
    made = Hanging(network, monkeypatch, tmp_path)
    yield made
    made.clean_up()


@pytest.mark.parametrize("folder", ["the working folder", "-C", "-C of a linked worktree"])
def test_the_try_after_an_ended_one_does_not_stop_at_the_lock_it_left(network, hanging, folder):
    where = {"the working folder": [], "-C": ["-C", str(hanging.repo)], "-C of a linked worktree": ["-C", str(hanging.tree)]}[folder]
    code = hanging.fetch(network, *where)
    assert code == 0, "the tries after the ended one stopped at its lock: %s" % hanging.said
    assert hanging.said == ["%s %s gave no answer in %d s, try 1 of 5: again in 5 s" % (sys.executable, hanging.fake, HANG_LIMIT_S)]
    assert not hanging.shallow.exists()


def test_a_lock_that_was_there_before_the_try_is_not_touched_and_the_command_is_red(network, hanging):
    hanging.shallow.write_text("of somebody else", encoding="utf-8")
    assert hanging.fetch(network) == 128
    assert len(hanging.said) == 5 and hanging.said[0].endswith("try 1 of 5: again in 5 s") and " exited 128, " in hanging.said[-1], hanging.said
    assert hanging.shallow.read_text(encoding="utf-8") == "of somebody else"


def test_the_processes_of_an_ended_command_are_gone_when_the_next_try_starts(network, hanging, monkeypatch):
    monkeypatch.setattr(network, "WAITS_S", ())
    with pytest.raises(subprocess.TimeoutExpired):
        network.run([sys.executable, str(hanging.fake), "fetch", str(hanging.state)], cwd=hanging.repo, env=hanging.env, stdout=subprocess.PIPE,
                    say=hanging.said.append)
    assert not hanging.child_runs(), "the child of the ended command still runs: it can still write in the repository"


def _alive(pid):
    if os.name == "nt":
        import ctypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel.WaitForSingleObject(handle, 0) == 0x102  # WAIT_TIMEOUT: still running
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat = Path("/proc/%d/stat" % pid)
    try:
        return stat.read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[1].split()[0] not in "ZX"
    except OSError:
        return not Path("/proc/self").exists()


# A parent and a child that holds 50 MB and says its pid: the tree of a command that hangs, without the repository of the cases above.
PARENT_AND_CHILD = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', \"import os, time; held = b'x' * (50 << 20); print(os.getpid(), flush=True); time.sleep(120)\"], "
                    "stdin=subprocess.DEVNULL); time.sleep(120)")
# A job of Windows counts a process out before the process has ended, and a process with memory to give back ends later: on a PC 30 ends in 30 left such a child still there.
ENDS = 10


def _ended_now(pid):
    """A question to ask once the tree is ended: has the process `pid` ended, with no wait? On Windows its handle is opened now, while it runs."""
    if os.name != "nt":
        return lambda: not _alive(pid)
    import ctypes

    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    assert handle, "the child is not there to be watched"

    def ask():
        try:
            return kernel.WaitForSingleObject(handle, 0) == 0  # WAIT_OBJECT_0
        finally:
            kernel.CloseHandle(handle)

    return ask


def test_when_the_end_of_a_tree_returns_its_processes_have_ended(network):
    late = 0
    for _ in range(ENDS):
        tree = network._Tree([sys.executable, "-c", PARENT_AND_CHILD], stdout=subprocess.PIPE, text=True)
        try:
            ended = _ended_now(int(tree.proc.stdout.readline()))
            assert tree.end(sleep=lambda seconds: None), "a process of the tree is still there after the limit"
            late += not ended()
        finally:
            tree.end()
            tree.proc.stdout.close()
            tree.close()
    assert late == 0, "%d times in %d the child had not ended when end() returned: it can still hold a lock file of git" % (late, ENDS)


@pytest.mark.parametrize("command", [["git", "ls-remote", "--heads", "origin"], ["git", "clone", "https://example.com/r.git"], ["git", "status"]])
def test_a_command_that_takes_no_lock_in_the_repository_removes_none(network, command):
    assert network._git_folders(command, cwd=ROOT) == []


PINNED_SHA256 = "37a7d4cd411a4fe84fe27a3d174b140ac6cf9888b6a7ac19150469735e3a3d13"


def test_the_network_script_of_this_repository_is_the_pinned_copy_of_the_core():
    found = hashlib.sha256((ROOT / "scripts" / "ci_git_network.py").read_bytes()).hexdigest()
    assert found == PINNED_SHA256, (
        "scripts/ci_git_network.py is not the pinned copy: the reference is the same file in the core (`oss-invisible/core`). A change is made there, "
        "copied byte for byte here, and PINNED_SHA256 is updated (found %s)" % found)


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
