"""Every workflow that checks a repository out ends a git transfer that stands still or crawls.

actions/checkout tries a failed fetch again, but a fetch the server never answers, or answers very slowly, does not fail: it holds its job until the
time limit of the job. The two variables in an `env` block make git give such a transfer up (under LIMIT bytes a second for TIME seconds), and the
retry starts. What they say depends on the time limit of the job. In 5000 fetches measured on the runners, 14 crawled, 70 to 140 kB/s on average:

- a job of ten minutes or less would not survive one of those, so it gives up under 500 kB/s for 20 s (a healthy fetch of this repository is never
  there for 5 s);
- a longer job lets a slow fetch finish, and gives up only one that would not finish: under 50 kB/s for 60 s.

The `env` of the workflow says the second, and a short job says the first in its own `env`. One job cannot: `published-names` is fixed whole, the same
in every repository and with no `env`, by its own test, so while it is that job it keeps the limits of the workflow. A reusable workflow of another repository runs with its
own `env`, not the one of the workflow that calls it, so its file needs the limits too. The shortest job that checks out must hold the worst case:
three attempts that all stand still, and its own work. A git command of a `run` step that fetches blobs by itself (`sparse-checkout add` in a partial
clone) is not tried again by anything, so its step tries it three times, and its third try waits for a slow transfer: the tries of one job crawl
together too often to cut all three. actions/checkout does not try again what its own `git checkout` fetches, so a tree whose folders a step adds
with retries takes only named files in the action.

The limits watch the transfer only: a connection that never gets through the handshake is not ended by them."""
from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from _round_workflows import every_workflow, jobs
from test_every_action_is_pinned_by_commit_sha import REUSABLE, VENDORED
from test_published_names_job import JOB as PINNED_WHOLE  # the job every repository has as it is, with no `env`

pytestmark = pytest.mark.unit

# (bytes a second, seconds) of a job whose time limit is SHORT_CEILING_MIN minutes or less, and of a longer one.
SHORT_CEILING_MIN = 10
SHORT = (500000, 20)
LONG = (50000, 60)
GIVEN_UP_AFTER = LONG[1]
# What the reusable workflow of the core says at the commit we call: it moves with that pin.
STALL = ('GIT_HTTP_LOW_SPEED_LIMIT: "1000"', 'GIT_HTTP_LOW_SPEED_TIME: "60"')
# actions/checkout (src/retry-helper.ts at the commits we pin): 3 attempts, a wait of 10 to 20 s before each of the last two.
WORST_STALLED_FETCH = 3 * GIVEN_UP_AFTER + 2 * 20
# What is left for the job itself: the five-minute jobs that check out take 5 to 15 s.
OWN_WORK = 60
REMOTE_CALL = re.compile(r"(?m)^    uses: (?!\./)([^@\s]+/\.github/workflows/[^@\s]+)@([0-9a-f]{40})")


def _top_env(text: str) -> str:
    """The lines of the `env:` block of the workflow itself, not of a job or of a step."""
    found = re.search(r"(?m)^env:[ \t]*(?:#.*)?\n((?:(?:[ \t]+.*|#.*)?\n)*)", text)
    return found.group(1) if found else ""


def unbounded(docs: dict) -> list:
    """The workflows that check a repository out and leave a stalled fetch to the time limit of its job."""
    return sorted(name for name, text in docs.items()
                  if "actions/checkout@" in re.sub(r"(?m)^[ \t]*#.*$", "", text)
                  and not all(re.search(r"(?m)^  %s[ \t]*(?:#.*)?$" % re.escape(line), _top_env(text)) for line in STALL))


def _ceiling(block: str) -> int | None:
    """The shortest time limit in minutes a job can run under (360 where it says none), None where what it says has no number."""
    said = re.search(r"(?m)^    timeout-minutes:([^#\n]*)", block)
    minutes = [int(n) for n in re.findall(r"\d+", said.group(1))] if said else [360]
    return min(minutes) if minutes else None


def _set_limits(env: str) -> dict:
    return {name: int(value) for name, value in re.findall(r'(?m)^[ \t]+GIT_HTTP_LOW_SPEED_(LIMIT|TIME): "(\d+)"[ \t]*(?:#.*)?$', env)}


def _job_env(block: str) -> str:
    """The lines of the `env:` block of the job itself, not of one of its steps."""
    found = re.search(r"(?m)^    env:[ \t]*(?:#.*)?\n((?:(?:      .*)?\n)*)", block)
    return found.group(1) if found else ""


def limits_of(text: str, block: str) -> tuple:
    """The (bytes a second, seconds) git has in this job: what the job says, over what the workflow says."""
    said = {**_set_limits(_top_env(text)), **_set_limits(_job_env(block))}
    return said.get("LIMIT"), said.get("TIME")


def _pinned_whole(block: str) -> bool:
    lines = [line for line in block.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    return bool(PINNED_WHOLE.fullmatch("".join(line + "\n" for line in lines)))


def wrong_limits(docs: dict) -> list:
    """`file / job` of every job that checks out without the limits of its time limit."""
    out = []
    for name, text in docs.items():
        for job, block in jobs(text).items():
            if "actions/checkout@" not in block:
                continue
            ceiling = _ceiling(block)
            short = ceiling is not None and ceiling <= SHORT_CEILING_MIN and not _pinned_whole(block)
            if ceiling is None or limits_of(text, block) != (SHORT if short else LONG):
                out.append("%s / %s" % (name, job))
    return sorted(out)


def set_elsewhere(docs: dict) -> list:
    """The workflows that set a limit outside the `env` of the workflow and of its jobs: a step or a command would undo what the test reads.
    The one line that lowers the limit for the third try of a loop of retries is not one."""
    out = []
    for name, text in docs.items():
        said = len(re.findall("GIT_HTTP_LOW_SPEED_", TRIED.sub(lambda loop: PATIENT.sub("", loop.group(0)), re.sub(r"(?m)^[ \t]*#.*$", "", text))))
        read = len(_set_limits(_top_env(text))) + sum(len(_set_limits(_job_env(block))) for block in jobs(text).values())
        if said != read:
            out.append(name)
    return sorted(out)


def test_every_workflow_that_checks_out_ends_a_stalled_fetch():
    docs = every_workflow()
    checking_out = sorted(name for name, text in docs.items() if "actions/checkout@" in text)
    assert "publish.yml" in checking_out, checking_out
    ceilings = [_ceiling(block) for text in docs.values() if "\njobs:\n" in text for block in jobs(text).values() if "actions/checkout@" in block]
    assert min(ceilings) <= SHORT_CEILING_MIN < max(ceilings), "both kinds of job are there to be read"
    assert wrong_limits(docs) == []
    assert set_elsewhere(docs) == []


def test_a_job_with_the_limits_of_another_time_limit_is_named():
    def env(indent, limits):
        return "%senv:\n" % indent + "".join('%s  GIT_HTTP_LOW_SPEED_%s: "%d"\n' % (indent, key, value) for key, value in zip(("LIMIT", "TIME"), limits))

    def job(name, minutes, limits=None):
        said = "  %s:\n" % name + ("    timeout-minutes: %s\n" % minutes if minutes else "")
        return said + (env("    ", limits) if limits else "") + "    steps:\n      - uses: actions/checkout@0000\n"

    docs = {"w.yml": "on: push\n" + env("", LONG) + "jobs:\n" + job("short", 5, SHORT) + job("short-as-long", 5) + job("ten", 10, SHORT)
                     + job("eleven", 11) + job("long-as-short", 30, SHORT) + job("none", None)
                     + job("either", "${{ inputs.x && 95 || 5 }}", SHORT) + job("unread", "${{ matrix.m }}"),
            "bare.yml": "on: push\njobs:\n" + job("long", 30) + job("short", 5, SHORT),
            "old.yml": "on: push\n" + env("", (1000, 60)) + "jobs:\n" + job("long", 30)}
    assert wrong_limits(docs) == ["bare.yml / long", "old.yml / long", "w.yml / long-as-short", "w.yml / short-as-long", "w.yml / unread"]
    assert set_elsewhere(docs) == []
    step = docs["w.yml"] + "      - run: export GIT_HTTP_LOW_SPEED_LIMIT=0\n"
    assert set_elsewhere({"w.yml": step}) == ["w.yml"]
    pinned = ("  names:\n    runs-on: ubuntu-latest\n    timeout-minutes: 5\n    permissions:\n      contents: read\n      pull-requests: read\n"
              "    steps:\n      - uses: actions/checkout@%s\n        with:\n          fetch-depth: 0\n          persist-credentials: false\n"
              "      - uses: oss-invisible/core/.github/actions/published-names@%s\n        with:\n          key: ${{ secrets.INVISIBLE_NAMES_KEY }}\n"
              % ("0" * 40, "1" * 40))
    head = "on: push\n" + env("", LONG) + "jobs:\n"
    assert wrong_limits({"p.yml": head + pinned}) == []
    # with one step more it is not the job that is fixed, and its time limit decides again
    assert wrong_limits({"p.yml": head + pinned + "      - run: echo\n"}) == ["p.yml / names"]


def _pkt(line: str) -> bytes:
    return b"%04x" % (len(line) + 4) + line.encode("ascii")


def _crawl(rate: int, stop: threading.Event) -> ThreadingHTTPServer:
    """A git server that answers at once and then sends `rate` bytes a second until `stop` is set."""
    class Crawl(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/x-git-upload-pack-advertisement")
            self.end_headers()
            started, sent, ref = time.monotonic(), 0, 0
            held = _pkt("# service=git-upload-pack\n") + b"0000"  # an advertisement of refs that never ends, well formed all along
            while not stop.wait(0.05):
                due = int((time.monotonic() - started) * rate) - sent
                while len(held) < due:
                    held += _pkt("%040x refs/heads/b%07d\n" % (ref + 1, ref))
                    ref += 1
                try:
                    self.wfile.write(held[:due])
                except OSError:
                    return
                held, sent = held[due:], sent + due

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Crawl)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.timeout(120)
@pytest.mark.parametrize("workflow, job, rate, given_up", [
    ("tests.yml", "short", 100_000, True),
    ("web-tests-part.yml", "bank", 24_000, True),
    ("web-tests-part.yml", "bank", 100_000, False),
], ids=["short-job-100k", "long-job-24k", "long-job-keeps-100k"])
def test_git_ends_a_crawl_under_the_limit_of_its_job(tmp_path, workflow, job, rate, given_up):
    text = every_workflow()[workflow]
    limit, _seconds = limits_of(text, jobs(text)[job])
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and not k.lower().endswith("_proxy")}
    # The seconds are cut to 3 so that the test does not wait: what is tried here is the speed; the seconds are asserted above.
    env.update(GIT_HTTP_LOW_SPEED_LIMIT=str(limit), GIT_HTTP_LOW_SPEED_TIME="3", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", NO_PROXY="127.0.0.1")
    stop = threading.Event()
    server = _crawl(rate, stop)
    git = subprocess.Popen(["git", "ls-remote", "http://127.0.0.1:%d/r.git" % server.server_address[1]], cwd=tmp_path, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        try:
            git.wait(timeout=30 if given_up else 12)
            ended = True
        except subprocess.TimeoutExpired:
            ended = False
    finally:
        stop.set()  # the server closes, so git and the helper it started end by themselves
        said = git.communicate(timeout=30)[1]
        server.shutdown()
        server.server_close()
    assert ended is given_up, said
    assert ("too slow" in said) is given_up, said


# A `sparse-checkout add` of a partial clone fetches the blobs it brings in, and nothing tries that fetch again.
SPARSE = re.compile(r"\bgit\s+(?:-[cC]\s+\S+\s+|--\S+\s+)*sparse-checkout\s+(?:add|set)\b")
TRIED = re.compile(r"(?m)^[ \t]*for attempt in 1 2 3; do\n(?:(?![ \t]*done$).*\n)*?[ \t]*git [^\n]*sparse-checkout (?:add|set) [^\n]*&& exit 0\n"
                   r"(?:(?![ \t]*done$).*\n)*?[ \t]*done\n[ \t]*exit 1$")


def tried_once(docs: dict) -> list:
    """The workflows with a `git sparse-checkout add` that is not tried three times, red after the third."""
    return sorted(name for name, text in docs.items() if SPARSE.search(TRIED.sub("", re.sub(r"(?m)^[ \t]*#.*$", "", text))))


def test_a_step_that_fetches_blobs_by_itself_is_tried_three_times():
    docs = every_workflow()
    assert any(SPARSE.search(text) for text in docs.values()), "no step adds to a sparse checkout: this test reads nothing"
    assert tried_once(docs) == []


def test_a_step_that_fetches_blobs_once_is_named():
    add = "git -C wpt sparse-checkout add $folders"
    loop = "        run: |\n          for attempt in 1 2 3; do\n            %s && exit 0\n            sleep 15\n          done\n%s"
    docs = {"once.yml": "        run: %s\n" % add,
            "tried.yml": loop % (add, "          exit 1\n"),
            "green-after-three.yml": loop % (add, "          true\n"),
            "after-the-loop.yml": loop % ("true", "          %s\n          exit 1\n" % add)}
    assert tried_once(docs) == ["after-the-loop.yml", "green-after-three.yml", "once.yml"]


PATIENT = re.compile(r"(?m)^[ \t]*if \[ \$attempt = 3 \]; then export GIT_HTTP_LOW_SPEED_LIMIT=1000; fi\n")


def unpatient(docs: dict) -> list:
    """The workflows with a loop of retries around a fetch of blobs whose third try cuts a slow transfer like the first two."""
    return sorted(name for name, text in docs.items()
                  if any(not PATIENT.search(loop) for loop in TRIED.findall(re.sub(r"(?m)^[ \t]*#.*$", "", text))))


def test_the_third_try_waits_for_a_slow_transfer():
    docs = every_workflow()
    assert any(TRIED.search(text) for text in docs.values()), "no step tries a fetch of blobs: this test reads nothing"
    assert unpatient(docs) == []


def test_a_third_try_that_cuts_a_slow_transfer_is_named():
    loop = ("        run: |\n          for attempt in 1 2 3; do\n%s            git -C wpt sparse-checkout add $folders && exit 0\n"
            "          done\n          exit 1\n")
    third = "            if [ $attempt = 3 ]; then export GIT_HTTP_LOW_SPEED_LIMIT=1000; fi\n"
    docs = {"patient.yml": loop % third, "cuts.yml": loop % "", "every-try.yml": loop % "            export GIT_HTTP_LOW_SPEED_LIMIT=1000\n"}
    assert unpatient(docs) == ["cuts.yml", "every-try.yml"]
    assert set_elsewhere({name: "on: push\njobs:\n  a:\n    steps:\n%s" % text for name, text in docs.items()}) == ["every-try.yml"]
    assert set_elsewhere({"outside.yml": "on: push\njobs:\n  a:\n    steps:\n      - run: |\n%s" % third}) == ["outside.yml"]


ADDS = re.compile(r"\bgit\s+-C\s+(\S+)\s+sparse-checkout\s+(?:add|set)\b")


def fetched_by_halves(docs: dict) -> list:
    """`file / tree` of every tree whose folders a step adds with retries while its actions/checkout fetches more than named files: what the
    action fetches, nothing tries again."""
    out = []
    for name, text in docs.items():
        said = re.sub(r"(?m)^[ \t]*#.*$\n?", "", text)
        for tree in sorted(set(ADDS.findall(said))):
            for step in re.split(r"(?m)^(?=      - )", said):
                if "actions/checkout@" not in step or not re.search(r"(?m)^          path: %s$" % re.escape(tree), step):
                    continue
                found = re.search(r"(?m)^          sparse-checkout:[ \t]*(?:\|\n((?:            .*\n)+)|(\S.*)$)", step)
                patterns = (found.group(1) or found.group(2)).split() if found else []
                named = patterns and all(p.startswith("/") and not p.endswith("/") and "*" not in p for p in patterns)
                if not named or "sparse-checkout-cone-mode: false" not in step:
                    out.append("%s / %s" % (name, tree))
    return sorted(out)


def test_a_tree_whose_folders_a_step_tries_is_not_fetched_by_the_action():
    docs = every_workflow()
    assert any(ADDS.search(text) for text in docs.values()), "no step adds folders to a tree: this test reads nothing"
    assert fetched_by_halves(docs) == []


def test_a_tree_fetched_by_halves_is_named():
    step = ("      - uses: actions/checkout@0000\n        with:\n          path: wpt\n%s"
            "      - run: git -C wpt sparse-checkout set docs\n")
    one = "          sparse-checkout: /README.md\n          sparse-checkout-cone-mode: false\n"
    docs = {"named.yml": step % one,
            "folders.yml": step % "          sparse-checkout: |\n            docs\n            tools\n",
            "a-folder.yml": step % "          sparse-checkout: /docs/\n          sparse-checkout-cone-mode: false\n",
            "cone.yml": step % "          sparse-checkout: /README.md\n",
            "everything.yml": step % ""}
    assert fetched_by_halves(docs) == ["a-folder.yml / wpt", "cone.yml / wpt", "everything.yml / wpt", "folders.yml / wpt"]


def test_a_workflow_without_the_limits_is_named():
    job = "jobs:\n  a:\n    steps:\n      - uses: actions/checkout@0000\n"
    limits = "env:\n" + "".join("  %s\n" % line for line in STALL)
    docs = {"bare.yml": "on: push\n" + job,
            "half.yml": 'env:\n  GIT_HTTP_LOW_SPEED_TIME: "60"\n' + job,
            "of-a-job.yml": job + '    env:\n      GIT_HTTP_LOW_SPEED_LIMIT: "1000"\n      GIT_HTTP_LOW_SPEED_TIME: "60"\n',
            "bound.yml": limits + job,
            "no-checkout.yml": "jobs:\n  a:\n    steps:\n      # - uses: actions/checkout@0000\n      - run: \"true\"\n"}
    assert unbounded(docs) == ["bare.yml", "half.yml", "of-a-job.yml"]


def called_elsewhere(docs: dict) -> dict:
    """{`owner/repo/.github/workflows/x.yml`: commit} of the reusable workflows of another repository that the jobs call."""
    return {target: commit for text in docs.values() for target, commit in REMOTE_CALL.findall(text)}


def unbounded_elsewhere(docs: dict, copies: dict) -> list:
    """The reusable workflows of another repository we call whose file, at the commit we call, is not held here or leaves a stalled fetch alone.
    `copies` is {target: (commit of the copy, its text)}."""
    out = []
    for target, commit in sorted(called_elsewhere(docs).items()):
        held = copies.get(target)
        if held is None or held[0] != commit or unbounded({target: held[1]}):
            out.append(target)
    return out


def test_every_workflow_of_another_repository_that_checks_out_for_us_ends_a_stalled_fetch():
    docs = every_workflow()
    copies = {target: (commit, (VENDORED / copy).read_text(encoding="utf-8").replace("\r\n", "\n"))
              for target, (commit, _blob, copy) in REUSABLE.items()}
    assert "actions/checkout@" in copies["oss-invisible/core/.github/workflows/noreply-identity.yml"][1]
    assert called_elsewhere(docs), "no reusable workflow of another repository is called: this test reads nothing"
    assert unbounded_elsewhere(docs, copies) == []


def test_a_called_workflow_without_the_limits_is_named():
    sha, other = "a" * 40, "b" * 40
    job = "jobs:\n  a:\n    steps:\n      - uses: actions/checkout@0000\n"
    limits = "env:\n" + "".join("  %s\n" % line for line in STALL)
    call = "jobs:\n  %s:\n    uses: o/r/.github/workflows/%s.yml@%s\n"
    docs = {"w.yml": call % ("bare", "bare", sha), "x.yml": call % ("bound", "bound", sha),
            "y.yml": call % ("stale", "stale", other), "z.yml": call % ("unheld", "unheld", sha)}
    at = "o/r/.github/workflows/%s.yml"
    copies = {at % "bare": (sha, job), at % "bound": (sha, limits + job), at % "stale": (sha, limits + job)}
    assert unbounded_elsewhere(docs, copies) == [at % "bare", at % "stale", at % "unheld"]


def too_short(docs: dict) -> list:
    """`file / job` of every job that checks out and whose time limit cannot hold a fetch that stands still at every attempt, and its own work."""
    out = []
    for name, text in docs.items():
        for job, block in jobs(text).items():
            if "actions/checkout@" not in block:
                continue
            said = re.search(r"(?m)^    timeout-minutes:([^#\n]*)", block)
            minutes = [int(n) for n in re.findall(r"\d+", said.group(1))] if said else [360]
            if not minutes or min(minutes) * 60 < WORST_STALLED_FETCH + OWN_WORK:
                out.append("%s / %s" % (name, job))
    return sorted(out)


def test_every_job_that_checks_out_holds_a_fetch_that_stands_still_at_every_attempt():
    docs = every_workflow()
    docs.update({target: (VENDORED / copy).read_text(encoding="utf-8").replace("\r\n", "\n") for target, (_c, _b, copy) in REUSABLE.items()})
    assert any("    timeout-minutes: 5\n" in block and "actions/checkout@" in block for block in jobs(docs["e2e.yml"]).values())
    assert too_short(docs) == []


def test_a_job_too_short_for_a_stalled_fetch_is_named():
    steps = "    steps:\n      - uses: actions/checkout@0000\n"
    docs = {"w.yml": "on: push\njobs:\n  four:\n    timeout-minutes: 4\n" + steps + "  five:\n    timeout-minutes: 5\n" + steps
                     + "  either:\n    timeout-minutes: ${{ inputs.x && 95 || 3 }}\n" + steps + "  unread:\n    timeout-minutes: ${{ matrix.m }}\n"
                     + steps + "  none:\n" + steps + "  no-checkout:\n    timeout-minutes: 1\n    steps:\n      - run: \"true\"\n"}
    assert too_short(docs) == ["w.yml / either", "w.yml / four", "w.yml / unread"]
