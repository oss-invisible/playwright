"""The two lists of ci/ab-oracle-expected.json that hold the leaves no exact row can name: "families" (pixels bounded by the formula of a noise) and "digests" (all the
differences of one leaf, by count and sha256). Each of the ways they must stay red is a case here."""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_ab_oracle as ab  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "ci" / "ab-oracle-expected.json"
#: The rows of the live file while the candidate was firefox-79 (byte for byte): the names of their tests are still held.
ROWS_OF_79 = ROOT / "tests" / "data" / "ab_oracle_expected_firefox_79.json"
VISITS = ((1.0, 2), (1.25, 10))


@pytest.fixture(autouse=True)
def small_floor(monkeypatch):
    monkeypatch.setattr(ab, "MIN_LEAVES", {1.0: 1, 1.25: 1})


def image(pixels) -> dict:
    return {"w": len(pixels), "h": 1, "enc": "rgba8", "data": base64.b64encode(bytes(v for p in pixels for v in p)).decode()}


BASE = [(10, 20, 30, 255), (40, 50, 60, 255)]


def dumps(webgl, text="a") -> dict:
    return {key: {"control": {"webgl1": image(webgl)}, "text": {"glyph": text}} for key in VISITS}


def family(os_name="linux", leaf="control.webgl[12]", channel_max=2) -> dict:
    return {"id": "f-" + leaf, "os": os_name, "leaf": leaf, "channel_max": channel_max, "cause": "c", "test": "t", "reason": "r"}


def judge(candidate, families=None, digests=None, published=None):
    return ab.judge(published or dumps(BASE), candidate, [], expected=VISITS, os_name="linux", families=families, digests=digests)


def test_a_difference_within_the_limit_with_the_same_alpha_is_covered():
    report = judge(dumps([(12, 20, 30, 255), (40, 48, 60, 255)]), [family()])
    assert report["verdict"] == "green", report["problems"]
    assert {d["id"] for d in report["declared"]} == {"f-control.webgl[12]"} and len(report["declared"]) == len(VISITS)


@pytest.mark.parametrize("pixels", [[(13, 20, 30, 255), (40, 50, 60, 255)], [(10, 20, 30, 254), (40, 50, 60, 255)]], ids=["over-the-limit", "another-alpha"])
def test_a_leaf_of_a_family_over_its_limit_or_with_another_alpha_stays_red(pixels):
    report = judge(dumps(pixels), [family()])
    assert report["verdict"] == "red" and report["declared"] == [] and [d["leaf"] for d in report["differences"]] == ["control.webgl1"] * len(VISITS)


def test_a_leaf_that_is_not_two_images_is_not_covered_by_a_family():
    report = judge(dumps(BASE, "b"), [family(leaf="text.*")])
    assert report["verdict"] == "red" and [d["leaf"] for d in report["differences"]] == ["text.glyph"] * len(VISITS)


def test_a_family_with_no_different_leaf_is_red():
    report = judge(dumps(BASE), [family()])
    assert report["verdict"] == "red" and report["stale"] == ["f-control.webgl[12]"]


def test_a_leaf_outside_the_family_stays_red():
    report = judge(dumps([(11, 20, 30, 255), (40, 50, 60, 255)], "b"), [family()])
    assert report["verdict"] == "red" and [d["leaf"] for d in report["differences"]] == ["text.glyph"] * len(VISITS)


def rows_of(candidate) -> list:
    found = judge(candidate)["differences"]
    return ab.digest_rows(found, "linux", VISITS, "text.*", "c", "t", "r")


def test_the_generated_digest_rows_cover_the_run_they_were_generated_from():
    rows = rows_of(dumps(BASE, "b"))
    assert [(r["leaf"], r["count"], r["visits"]) for r in rows] == [("text.glyph", 2, [[1.0, 2], [1.25, 10]])]
    report = judge(dumps(BASE, "b"), digests=rows)
    assert report["verdict"] == "green", report["problems"]
    assert len(report["declared"]) == 2


def test_one_value_that_changes_in_one_visit_makes_every_difference_of_the_digest_red():
    rows = rows_of(dumps(BASE, "b"))
    candidate = dumps(BASE, "b")
    candidate[(1.25, 10)]["text"]["glyph"] = "c"
    report = judge(candidate, digests=rows)
    assert report["verdict"] == "red" and len(report["differences"]) == 2 and report["declared"] == []


def test_a_digest_whose_leaf_no_longer_differs_is_stale():
    report = judge(dumps(BASE), digests=rows_of(dumps(BASE, "b")))
    assert report["verdict"] == "red" and report["stale"] == ["linux-text.glyph"]


@pytest.mark.parametrize("candidate", [dumps(BASE, "c"), {key: {**value, "text": {"glyph": "b", "other": "x"}} for key, value in dumps(BASE).items()}], ids=["another-value", "one-leaf-more"])
def test_a_family_digest_is_red_on_another_value_or_another_leaf(candidate):
    found = ab.judge(dumps(BASE), dumps(BASE, "b"), [], expected=VISITS, os_name="linux", digests=[])["differences"]
    row = ab.digest_family_row(found, "linux", VISITS, "text.*", "c", "t", "r")
    assert judge(dumps(BASE, "b"), digests=[row])["verdict"] == "green"
    assert judge(candidate, digests=[row])["verdict"] == "red"


def test_a_digest_of_visits_this_run_did_not_make_is_not_judged():
    rows = [dict(r, visits=[[1.0, 2], [3.0, 666]]) for r in rows_of(dumps(BASE, "b"))]
    report = judge(dumps(BASE, "b"), digests=rows)
    assert report["verdict"] == "red" and report["stale"] == [] and len(report["differences"]) == 2


@pytest.mark.parametrize("broken", [{"channel_max": 0}, {"test": ""}, {"os": "mac"}, {"extra": 1}], ids=str)
def test_a_family_row_that_is_not_complete_is_refused(tmp_path, broken):
    path = tmp_path / "e.json"
    path.write_text(json.dumps({"format": ab.EXPECTED_FORMAT, "differences": [], "families": [dict(family(), **broken)]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        ab.load_families(path)


def test_the_test_each_row_names_exists():
    # A digest row of the fonts may name this one study only while the record of retail's text leaves is not in the repo.
    study_allowed = not (ROOT / "tests" / "data" / "text_leaves_retail_159.json").exists()
    for row in [f for path in (FILE, ROWS_OF_79) for f in ab.load_families(path)] + [r for path in (FILE, ROWS_OF_79) for r in ab.load_digests(path) if not (study_allowed and r["test"] == "oss-invisible/Fonts@160c31a data/textleaves-20261224")]:
        file, _, name = row["test"].partition("::")
        assert (ROOT / file).is_file() and (not name or "def %s(" % name in (ROOT / file).read_text(encoding="utf-8")), row["id"]
