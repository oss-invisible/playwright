"""Where a page learns of the resource timing entry of a refused fetch is judged on three loads of each browser (tests/test_a_refused_h3_address_leaves_nothing_of_the_attempt_behind_the_proxy_e2e.py).

The entry is made when the channel of the fetch stops, the image starts when the promise of the fetch resolves, and nothing orders the two: one load where retail learnt of the entry after the image was red
(run 51907520012) with nothing different. What one browser always does and the other never is still red, and so is every other difference of any load.
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence

import pytest

import test_a_refused_h3_address_leaves_nothing_of_the_attempt_behind_the_proxy_e2e as e2e

pytestmark = pytest.mark.unit

#: The order a page learns of them in most loads, and the order where the entry of the fetch comes last.
BEFORE = ("fetch resolved", "entry fetch", "entry img", "img error")
AFTER = ("fetch resolved", "entry img", "img error", "entry fetch")
#: The load whose entry of the fetch never came.
MISSING = ("fetch resolved", "entry img", "img error")


def _load(events: Sequence[str], **other: Any) -> Dict[str, Any]:
    return dict({"fetch": "resolved", "img": "error", "entries": [["f", "fetch"], ["i", "img"]], "events": list(events)}, **other)


def _judged(retail: List[Dict[str, Any]], ours: List[Dict[str, Any]]):
    assert hasattr(e2e, "_what_differs_over_the_loads"), "the order in which a page learns of the entries is compared on one load, which nothing in Firefox fixes"
    return e2e._what_differs_over_the_loads("both", retail, ours)


USUAL = [_load(BEFORE)] * 3


@pytest.mark.parametrize("retail, ours", [
    (USUAL, USUAL),
    ([_load(BEFORE), _load(AFTER), _load(BEFORE)], USUAL),
    (USUAL, [_load(BEFORE), _load(BEFORE), _load(AFTER)]),
    (USUAL, [_load(AFTER), _load(AFTER), _load(BEFORE)]),
    ([_load(AFTER)] * 3, [_load(BEFORE), _load(AFTER), _load(BEFORE)]),
    ([_load(AFTER)] * 3, [_load(AFTER)] * 3),
], ids=["always-before-in-both", "retail-after-once", "ours-after-once", "ours-after-twice", "retail-after-always-ours-once", "always-after-in-both"])
def test_a_mixture_of_places_of_the_entry_of_the_fetch_is_not_a_difference(retail, ours):
    problems, _counts = _judged(retail, ours)
    assert not problems, problems


@pytest.mark.parametrize("retail, ours, counted", [
    (USUAL, [_load(AFTER)] * 3, "3/3 loads of ours and 0/3 of retail"),
    ([_load(AFTER)] * 3, USUAL, "0/3 loads of ours and 3/3 of retail"),
], ids=["ours", "retail"])
def test_the_entry_after_the_image_on_every_load_of_one_browser_and_none_of_the_other_is_a_difference(retail, ours, counted):
    problems, counts = _judged(retail, ours)
    assert counted in counts, counts
    assert len(problems) == 1 and counted in problems[0], problems


@pytest.mark.parametrize("retail, ours", [
    (USUAL, [_load(BEFORE), _load(MISSING), _load(BEFORE)]),
    ([_load(MISSING), _load(BEFORE), _load(BEFORE)], USUAL),
    (USUAL, [_load(BEFORE), _load(BEFORE), _load(AFTER, entries=[["i", "img"]])]),
    (USUAL, [_load(BEFORE), _load(("entry fetch", "fetch resolved", "entry img", "img error")), _load(BEFORE)]),
    (USUAL, [_load(BEFORE), _load(("fetch resolved", "entry img", "img error", "entry fetch", "entry fetch")), _load(BEFORE)]),
    (USUAL, [_load(BEFORE), _load(("fetch resolved", "img error", "entry img", "entry fetch")), _load(BEFORE)]),
    (USUAL, [_load(AFTER, img="load"), _load(BEFORE), _load(BEFORE)]),
    (USUAL, USUAL[:2]),
], ids=["ours-entry-missing", "retail-entry-missing", "entry-gone-from-the-timeline", "entry-before-the-promise", "entry-twice", "image-entry-after-its-error", "another-value-of-a-late-load", "a-load-fewer"])
def test_any_other_difference_of_any_load_is_a_difference(retail, ours):
    problems, _counts = _judged(retail, ours)
    assert problems
