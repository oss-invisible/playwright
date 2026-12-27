"""Every workflow that checks a repository out ends a git transfer that stands still.

actions/checkout tries a failed fetch again, but a fetch the server never answers does not fail: it holds its job until the time limit of the job. The two
variables in the top `env` of a workflow make git give such a transfer up (under 1000 B/s for 60 s), and the retry starts."""
from __future__ import annotations

from pathlib import Path

from test_the_round_of_the_merge_queue_runs_the_jobs_of_a_pull_request import read

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
STALL = {"GIT_HTTP_LOW_SPEED_LIMIT": "1000", "GIT_HTTP_LOW_SPEED_TIME": "60"}


def unbounded(docs: dict) -> list:
    """The workflows that check a repository out and leave a stalled fetch to the time limit of its job."""
    return sorted(name for name, doc in docs.items()
                  if any(str(step.get("uses", "")).startswith("actions/checkout@")
                         for job in (doc.get("jobs") or {}).values() for step in (job or {}).get("steps") or [])
                  and {key: str((doc.get("env") or {}).get(key)) for key in STALL} != STALL)


def test_every_workflow_that_checks_out_ends_a_stalled_fetch():
    docs = {path.name: read(path.read_text(encoding="utf-8")) for path in WORKFLOWS.glob("*.yml")}
    checking_out = sorted(name for name, doc in docs.items() if "actions/checkout@" in str(doc))
    assert "publish.yml" in checking_out, checking_out
    assert unbounded(docs) == []


def test_a_workflow_without_the_limits_is_named():
    step = {"uses": "actions/checkout@0000"}
    docs = {"bare.yml": {"jobs": {"a": {"steps": [step]}}},
            "half.yml": {"env": {"GIT_HTTP_LOW_SPEED_TIME": "60"}, "jobs": {"a": {"steps": [step]}}},
            "bound.yml": {"env": dict(STALL), "jobs": {"a": {"steps": [step]}}},
            "no-checkout.yml": {"jobs": {"a": {"steps": [{"run": "true"}]}}}}
    assert unbounded(docs) == ["bare.yml", "half.yml"]
