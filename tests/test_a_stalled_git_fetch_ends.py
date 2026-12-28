"""Every workflow that checks a repository out ends a git transfer that stands still.

actions/checkout tries a failed fetch again, but a fetch the server never answers does not fail: it holds its job until the time limit of the job. The two
variables in the top `env` of a workflow make git give such a transfer up (under 1000 B/s for 60 s), and the retry starts."""
from __future__ import annotations

import re

import pytest
from _round_workflows import every_workflow

pytestmark = pytest.mark.unit

STALL = ('GIT_HTTP_LOW_SPEED_LIMIT: "1000"', 'GIT_HTTP_LOW_SPEED_TIME: "60"')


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
