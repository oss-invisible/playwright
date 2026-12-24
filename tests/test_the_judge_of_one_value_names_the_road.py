"""The judge of the coherence bench (`_coherence.py`) names the value and the road, for each of its three verdicts."""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "scripts"))
from _coherence import BEFORE_78_ON_LINUX, DOCUMENT_ROADS, ROADS, SEEDS, SEEDS_OF_ALL_VALUES, disagreements, key_mismatches, names_of, shape_differences, undeclared, unread, verdicts  # noqa: E402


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


def test_a_pressure_of_the_click_that_is_not_the_retail_s_is_named():
    retail, ours = _reads(), _reads()
    retail["input"] = {"pointer.events": ["pointerdown 0.5 mouse 0 0 1 0"]}
    ours["input"] = {"pointer.events": ["pointerdown 0 mouse 0 0 1 0"]}
    assert [(name, road) for name, road, _, _ in shape_differences(ours, retail)] == [("pointer.events", "input")]


def test_a_name_declared_for_an_engine_before_78_is_expected_as_declared_and_only_so():
    retail, ours = _reads(), _reads()
    retail["worker"]["opfs.backslash"], ours["worker"]["opfs.backslash"] = "error:TypeError", "created"
    assert shape_differences(ours, retail, BEFORE_78_ON_LINUX) == []
    assert [(name, road) for name, road, _, _ in shape_differences(ours, retail)] == [("opfs.backslash", "worker")]
    ours["worker"]["opfs.backslash"] = "error:TypeError"
    assert [(name, road) for name, road, _, _ in shape_differences(ours, retail, BEFORE_78_ON_LINUX)] == [("opfs.backslash", "worker")]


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


def test_a_road_that_did_not_read_a_name_is_named():
    reads = {road: {name: 1 for name in names_of(road)} for road in ROADS}
    assert unread(reads) == []
    del reads["worker"]["gl.params"]
    reads["popup"] = {}
    assert unread(reads) == [("popup", name) for name in names_of("popup")] + [("worker", "gl.params")]


def test_the_retail_excuses_only_a_disagreement_of_the_same_shape():
    retail, ours = _reads(), _reads()
    retail["header"]["nav.language"] = "|it-IT"
    ours["header"]["nav.language"] = "xx"
    assert any(line.startswith("disagreement nav.language in header") for line in verdicts(ours, retail))
    ours["header"]["nav.language"] = "|it-IT"
    assert verdicts(ours, retail) == []


def test_the_linux_judge_is_red_without_every_reading_names_the_seed_and_takes_the_last_attempt(tmp_path):
    from coherence_judge import judge

    full = {road: {name: "it-IT" for name in names_of(road)} for road in ROADS}

    def keep(attempt, name, reads):
        folder = tmp_path / ("invpw-evidence-linux-6-77-%d" % attempt)
        folder.mkdir(exist_ok=True)
        (folder / name).write_text(json.dumps(reads), encoding="utf-8")

    for seed, _ in SEEDS:
        keep(1, "retail-windows-%d.json" % seed, full)
    keep(1, "ours-linux-%d.json" % SEEDS[0][0], full)
    for seed, _ in SEEDS:
        keep(1, "expected-linux-%d.json" % seed, {})
    assert "no comparison" in judge(tmp_path)[0]
    wrong = json.loads(json.dumps(full))
    wrong["worker"]["nav.language"] = "en-US"
    for seed, _ in SEEDS:
        keep(1, "ours-linux-%d.json" % seed, wrong)
    assert judge(tmp_path)[0].startswith("ours-linux-%d: disagreement nav.language in worker" % SEEDS[0][0])
    for seed, _ in SEEDS:
        keep(2, "ours-linux-%d.json" % seed, full)
    assert judge(tmp_path) == []

    # The names the parts of a row upload (--all-values): the last attempt wins there too, and one seed of the 71 with no reading is red.
    rows = tmp_path / "rows"

    def keep_row(attempt, seed, name, reads):
        folder = rows / ("invpw-evidence-rows-linux-wrapper.e2e.coherence.1-1-77-%d" % attempt) / "coherence"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (name % seed)).write_text(json.dumps(reads), encoding="utf-8")

    for seed, _ in SEEDS_OF_ALL_VALUES:
        keep_row(1, seed, "retail-windows-%d.json", full)
        keep_row(1, seed, "expected-linux-%d.json", {})
        keep_row(1, seed, "ours-linux-%d.json", wrong)
        keep_row(2, seed, "ours-linux-%d.json", full)
    assert judge(rows, SEEDS_OF_ALL_VALUES) == []
    last = SEEDS_OF_ALL_VALUES[-1][0]
    for found in rows.rglob("ours-linux-%d.json" % last):
        found.unlink()
    assert judge(rows, SEEDS_OF_ALL_VALUES)[0].startswith("no comparison")
    assert "ours-linux-%d.json" % last in judge(rows, SEEDS_OF_ALL_VALUES)[0]


def test_what_the_machine_of_the_retail_has_of_its_own_is_compared_as_a_list_and_no_more():
    ours = {"document": {"speech.voices": ["a|en-US|0|1"], "media.devices": ["audioinput|"], "font.present": ["Arial"]}}
    retail = {"document": {"speech.voices": ["b|it-IT|0|1", "c|it-IT|0|1"], "media.devices": [], "font.present": []}}
    assert shape_differences(ours, retail) == []
    broken = {"document": dict(ours["document"], **{"speech.voices": "error:TypeError"})}
    assert [row[0] for row in shape_differences(broken, retail)] == ["speech.voices"]


def test_a_key_event_that_is_not_the_layout_s_is_named_with_its_road():
    declared = [["\u00f2", "Semicolon", 192]]
    reads = {"document": declared, "frame_cross": [["\u00f2", "Semicolon", 186]]}
    assert [road for road, _, _ in key_mismatches(reads, declared)] == ["frame_cross"]
