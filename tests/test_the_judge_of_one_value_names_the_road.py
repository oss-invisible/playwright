"""The judge of the coherence bench (`_coherence.py`) names the value and the road, for each of its three verdicts."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))
from _coherence import DOCUMENT_ROADS, ROADS, disagreements, shape_differences, undeclared, verdicts  # noqa: E402


def _reads():
    return {road: {"nav.language": "it-IT", "gl.params": [1, 2]} for road in ROADS}


def test_roads_that_say_the_same_are_not_reported():
    assert disagreements(_reads()) == []


def test_a_road_that_says_something_else_is_named():
    reads = _reads()
    reads["worker"]["nav.language"] = "en-US"
    assert disagreements(reads) == [("nav.language", "worker", "en-US", "it-IT")]


def test_a_road_that_says_nothing_does_not_agree():
    reads = _reads()
    del reads[DOCUMENT_ROADS[3]]["nav.language"]
    assert disagreements(reads) == [("nav.language", DOCUMENT_ROADS[3], "<absent>", "it-IT")]


def test_a_value_that_is_not_the_declared_one_is_named_in_every_road_that_reads_it():
    found = undeclared(_reads(), {"nav.language": "de-DE"})
    assert {(name, road) for name, road, _, _ in found} == {("nav.language", road) for road in ROADS}


def test_the_shape_is_compared_road_by_road():
    retail, ours = _reads(), _reads()
    ours["popup"]["gl.params"] = [1, "2"]
    ours["blank"]["gl.params"] = [7, 9]
    assert [(name, road) for name, road, _, _ in shape_differences(ours, retail)] == [("gl.params", "popup")]


def test_a_difference_between_two_roads_that_the_retail_also_has_is_not_reported():
    retail, ours = _reads(), _reads()
    retail["worker"]["nav.language"] = ours["worker"]["nav.language"] = "en-US"
    assert verdicts(ours, retail) == []
    ours["popup"]["nav.language"] = "de-DE"
    assert any(line.startswith("disagreement nav.language in popup") for line in verdicts(ours, retail))


def test_a_value_every_machine_shares_is_the_retail_one():
    retail, ours = _reads(), _reads()
    for road in ROADS:
        retail[road]["gzip.os"], ours[road]["gzip.os"] = 10, 3
    assert {name for name, _, _, _ in shape_differences(ours, retail)} == {"gzip.os"}


def test_the_linux_judge_is_red_without_both_readings_and_names_the_seed(tmp_path):
    from coherence_judge import judge

    assert "no comparison" in judge(tmp_path)[0]
    ours = _reads()
    ours["worker"]["nav.language"] = "en-US"
    (tmp_path / "retail-windows.json").write_text(json.dumps(_reads()), encoding="utf-8")
    (tmp_path / "ours-linux-42.json").write_text(json.dumps(ours), encoding="utf-8")
    assert judge(tmp_path)[0].startswith("ours-linux-42: disagreement nav.language in worker")
