"""The reader of the workflows loads on a tree that holds nothing but itself.

The proof of a registry row runs its test on the parent of the fix, with the helpers of the test taken from today. A helper that reads another file of the
tree while it is imported makes every such row whose fix is older than that file no proof: the old code fails to import and shows no defect."""
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

HELPER = Path(__file__).resolve().parent / "test_the_round_of_the_merge_queue_runs_the_jobs_of_a_pull_request.py"


def test_the_reader_of_the_workflows_loads_on_a_tree_without_the_pinned_files(tmp_path):
    alone = tmp_path / "tests" / HELPER.name
    alone.parent.mkdir()
    shutil.copyfile(HELPER, alone)
    spec = importlib.util.spec_from_file_location("the_reader_alone", alone)
    reader = importlib.util.module_from_spec(spec)
    absent = None
    try:
        spec.loader.exec_module(reader)
    except FileNotFoundError as error:
        absent = error
    assert absent is None, "the reader reads another file of the tree while it is imported: %s" % absent
    assert reader.read("jobs:\n  a:\n    runs-on: x\n") == {"jobs": {"a": {"runs-on": "x"}}}
