"""The key of a round names the image of every runner the round judges on.

The job ``image`` of tests.yml writes the image of each runner label, and ``scripts/ci_round.py`` puts them all in the key of the round: with one image
left out, main would reuse a verdict taken on another machine. The labels are read from the ``runs-on`` of tests.yml and of every workflow it calls:

* a label used by any of them that the matrix of ``image``, its outputs or the ``IMAGES`` of the route do not name is red;
* a ``runs-on`` that cannot be read is red;
* a job that no round runs is named here, with the condition that keeps it out;
* a workflow of another repository has no ``runs-on`` to read here: it is pinned by commit and runs again on every reuse;
* one image that is missing gives no key, and another image gives another key.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from _round_workflows import called, closure, every_workflow, jobs, labels, values

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]

# A job of a called workflow that no round runs: its `if` asks for an input that no call of the round gives.
NOT_OF_A_ROUND = {("e2e.yml", "e2e-windows-arm-fonts"): ("inputs.only == 'font-package'", "only")}


def _round():
    spec = importlib.util.spec_from_file_location("ci_round", ROOT / "scripts" / "ci_round.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _judged_on(documents):
    """Every runner label a job of the round runs on."""
    found = set()
    for name in closure(documents):
        for job, block in jobs(documents[name]).items():
            if (name, job) != ("tests.yml", "image") and (name, job) not in NOT_OF_A_ROUND:
                found |= labels(block)
    return found


def _asked(documents):
    """The labels the job `image` reads."""
    return set(values(jobs(documents["tests.yml"])["image"], "label"))


def _given_to_the_key(documents):
    """{label: expression} of the IMAGES of the step that computes the key."""
    lines = re.search(r"(?m)^          IMAGES: \|\n((?:            .*\n)+)", jobs(documents["tests.yml"])["route"]).group(1)
    return dict(line.strip().split("=", 1) for line in lines.splitlines())


def test_every_runner_label_of_the_round_is_read_and_given_to_the_key():
    documents = every_workflow()
    judged = _judged_on(documents)
    assert "ubuntu-24.04" in judged and "windows-latest" in judged, "the reading of the workflows is wrong"
    assert _asked(documents) == judged, "the job `image` of tests.yml reads other labels than the round runs on"

    image = jobs(documents["tests.yml"])["image"]
    assert 'echo "${LABEL//[.-]/_}=$ImageOS-$ImageVersion" >> "$GITHUB_OUTPUT"' in image
    given = _given_to_the_key(documents)
    assert set(given) == judged, "the key is computed over other labels than the round runs on"
    for label, expression in given.items():
        name = label.replace(".", "_").replace("-", "_")
        assert expression == "${{ needs.image.outputs.%s }}" % name, label
        assert "%s: ${{ steps.image.outputs.%s }}" % (name, name) in image, label


def test_a_label_the_key_does_not_name_and_a_runs_on_that_cannot_be_read_are_red():
    documents = every_workflow()
    documents["e2e.yml"] += "\n  new-leg:\n    runs-on: ubuntu-22.04\n"
    assert _judged_on(documents) - _asked(documents) == {"ubuntu-22.04"}

    documents["e2e.yml"] += "\n  another-leg:\n    runs-on: ${{ inputs.os }}\n"
    with pytest.raises(AssertionError, match="does not understand"):
        _judged_on(documents)


def test_a_job_left_out_of_the_labels_is_one_no_round_runs():
    documents = every_workflow()
    for (workflow, job), (condition, given) in NOT_OF_A_ROUND.items():
        assert condition in jobs(documents[workflow])[job], "%s no longer asks for %s" % (job, condition)
        calls = [block for name in closure(documents) for block in jobs(documents[name]).values() if called(block) == workflow]
        assert calls and not [block for block in calls if re.search(r"(?m)^      %s:" % given, block)], "a round gives %s to %s" % (given, workflow)


def test_a_workflow_of_another_repository_runs_again_on_every_reuse():
    documents = every_workflow()
    outside = {(name, job): block for name in closure(documents) for job, block in jobs(documents[name]).items()
               if re.search(r"(?m)^    uses: (?!\./)", block)}
    assert set(outside) == {("tests.yml", "noreply-identity")}
    assert re.search(r"(?m)^    uses: \S+@[0-9a-f]{40}\b", outside[("tests.yml", "noreply-identity")])

    needs = {"route": {"result": "success", "outputs": {"mode": "reuse", "run": "11"}},
             "core-on-index": {"result": "success"}, "list-against-main": {"result": "success"},
             "build": {"result": "success"}, "user-install": {"result": "success"}, "install-feed": {"result": "success"}}
    assert _round().gate_faults(needs, "push", "refs/heads/main") == ["noreply-identity: missing"]


def test_every_image_is_part_of_the_key_and_a_missing_one_gives_none():
    round_ = _round()
    images = round_.images_of("ubuntu-latest=u1\nubuntu-24.04=u2\nwindows-2022=w1\n")
    assert images == {"ubuntu-latest": "u1", "ubuntu-24.04": "u2", "windows-2022": "w1"}

    def key(of):
        return round_.key_of("tree", "index", "1.0.0", of, {}, ["x==1"])

    assert len(key(images)) == 64
    for label in images:
        assert key(dict(images, **{label: "other"})) not in ("", key(images)), label
    assert key(round_.images_of("ubuntu-latest=u1\nwindows-2022=\n")) == ""
    assert key(round_.images_of("")) == ""
