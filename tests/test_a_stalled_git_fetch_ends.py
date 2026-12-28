"""Every workflow that checks a repository out ends a git transfer that stands still.

actions/checkout tries a failed fetch again, but a fetch the server never answers does not fail: it holds its job until the time limit of the job. The two
variables in the top `env` of a workflow make git give such a transfer up (under 1000 B/s for 60 s), and the retry starts. A reusable workflow of
another repository runs with its own `env`, not the one of the workflow that calls it, so its file needs them too. And the shortest job that checks out
must hold the worst case: three attempts that all stand still, and its own work."""
from __future__ import annotations

import re

import pytest
from _round_workflows import every_workflow, jobs
from test_every_action_is_pinned_by_commit_sha import REUSABLE, VENDORED

pytestmark = pytest.mark.unit

GIVEN_UP_AFTER = 60
STALL = ('GIT_HTTP_LOW_SPEED_LIMIT: "1000"', 'GIT_HTTP_LOW_SPEED_TIME: "%d"' % GIVEN_UP_AFTER)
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


def test_every_workflow_that_checks_out_ends_a_stalled_fetch():
    docs = every_workflow()
    checking_out = sorted(name for name, text in docs.items() if "actions/checkout@" in text)
    assert "publish.yml" in checking_out, checking_out
    assert unbounded(docs) == []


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
