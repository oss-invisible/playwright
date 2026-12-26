"""The walk of a held key (test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e.py) keeps red every symptom of a popup that was never focused unless the popup and its own
window carry the whole signature of Mozilla bug 2110359, the row D83 of ci/mozilla-defects.json: the popup never said it has the focus, its window painted nothing after its
``MozLayerTreeReady``, and that window is the active one. The judgment is read here with the copy of the core's matcher beside the evidence (tests/data/known_mozilla_defects/),
with no network and no browser.

The window of the green case is the one of run 51898156983 of oss-invisible/playwright (artifact popup-focus-17-1, window 11): eight ``MozAfterPaint``, ``MozLayerTreeReady``, then
nothing, with the window active and the popup never focused. Each red case changes one thing of it."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ci_crash_evidence as crash  # noqa: E402

import test_a_key_let_go_reaches_what_was_in_front_at_that_instant_e2e as walk  # noqa: E402

pytestmark = pytest.mark.unit

DATA = Path(__file__).resolve().parent / "data" / "known_mozilla_defects"
PAINTS = ["MozAfterPaint"] * 8
SEEN = [{"events": PAINTS + ["MozLayerTreeReady"], "active": True}]


@pytest.fixture()
def binary(tmp_path, monkeypatch):
    """A Firefox 159 to read the version of, and the matcher the walk would download."""
    matcher = tmp_path / "ci_mozilla_defects.py"
    matcher.write_bytes((DATA / "ci_mozilla_defects.py.txt").read_bytes())
    monkeypatch.setenv(crash.MATCHER_ENV, str(matcher))
    (tmp_path / "application.ini").write_text("[App]\nVersion=159.0\n", encoding="utf-8")
    return str(tmp_path / "firefox")


def test_the_window_of_the_recorded_case_is_d83_and_the_walk_says_so(binary):
    red, said = walk._judge([("window held 400 ms, round 0: the popup never said it has the focus", False, SEEN)], binary)
    assert red == []
    assert len(said) == 2 and said[0].startswith("MATCHED D83 (https://bugzilla.mozilla.org/show_bug.cgi?id=2110359): ") and said[1] == "COUNT D83: 1 case(s)"


@pytest.mark.parametrize("had_focus, windows", [
    pytest.param(False, [{"events": PAINTS + ["MozLayerTreeReady", "MozAfterPaint"], "active": True}], id="a-paint-after-the-layer-tree-is-ready"),
    pytest.param(False, [{"events": PAINTS, "active": True}], id="no-layer-tree-ready"),
    pytest.param(False, [{"events": PAINTS + ["MozLayerTreeReady"], "active": False}], id="the-window-is-not-active"),
    pytest.param(True, SEEN, id="the-popup-had-the-focus"),
    pytest.param(False, [], id="no-popup-window"),
    pytest.param(False, SEEN + SEEN, id="two-popup-windows"),
])
def test_a_symptom_without_the_whole_signature_stays_red(binary, had_focus, windows):
    red, said = walk._judge([("a case: nobody heard the release", had_focus, windows)], binary)
    assert len(red) == 1 and red[0].startswith("a case: nobody heard the release; no known Mozilla defect: ") and said == []


def test_one_case_with_the_signature_excuses_no_other(binary):
    painted = [{"events": PAINTS + ["MozLayerTreeReady", "MozAfterPaint"], "active": True}]
    red, said = walk._judge([("first", False, SEEN), ("second", False, painted)], binary)
    assert [line.split(";")[0] for line in red] == ["second"]
    assert said[-1] == "COUNT D83: 1 case(s)"


def test_the_row_is_of_the_engine_it_was_seen_on(binary):
    (Path(binary).parent / "application.ini").write_text("[App]\nVersion=160.0\n", encoding="utf-8")
    red, said = walk._judge([("a case", False, SEEN)], binary)
    assert len(red) == 1 and said == []


def test_a_matcher_that_cannot_be_read_excuses_nothing(binary, tmp_path, monkeypatch):
    monkeypatch.setenv(crash.MATCHER_ENV, str(tmp_path / "gone.py"))
    red, said = walk._judge([("a case", False, SEEN)], binary)
    assert len(red) == 1 and "could not judge it" in red[0] and said == []
