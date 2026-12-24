"""The judgement of the e2e of the H.264 times on Windows (`tests/_h264_times.py`): which successions of times the rule of Firefox can give."""
from __future__ import annotations

import json
from pathlib import Path

from _h264_times import some_delivery_order_gives

STREAMS = json.loads((Path(__file__).parent / "data" / "webcodecs_h264_times.json").read_text(encoding="utf-8"))
#: chunk `i` of the e2e has the time 1000 - i
ENTERED = [1000 - i for i in range(24)]


def test_the_successions_recorded_from_retail_are_of_a_delivery_order():
    for stream in STREAMS:
        entered = [1000 - i for i in range(len(stream["chunks"]))]
        assert some_delivery_order_gives(stream["retail_times"], entered), stream["name"]


def test_the_other_succession_the_stock_firefox_gives_is_of_a_delivery_order():
    # Stock Firefox 159 on a windows-latest runner, 1 of 200 decodes of the `base` stream: the first frame came out with two chunks entered.
    assert some_delivery_order_gives([999, 1000] + ENTERED[2:], ENTERED)


def test_a_succession_the_rule_cannot_give_is_refused():
    outside = {
        "998 comes out first, so 999 was in the list when 1000 is taken": [998, 1000, 999] + ENTERED[3:],
        "a time comes out twice": [1000, 1000] + ENTERED[2:],
        "a time is missing": ENTERED[:-1],
        "a time of no chunk": [1001] + ENTERED[1:],
        "the times of the chunks in increasing order, but for the last two": sorted(ENTERED)[:-2] + [1000, 999],
    }
    for why, times in outside.items():
        assert not some_delivery_order_gives(times, ENTERED), why
