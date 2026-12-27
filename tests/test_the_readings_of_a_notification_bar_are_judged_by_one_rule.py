"""What the notification-bar files call a right change (``_notification_bar.broken_facts``), on readings a browser gave and on readings it must not give.

A reading is ``[innerHeight, mozInnerScreenY - screenY, outerHeight]``. The first four lists below are readings of CI (Linux, run 52086118731) that a rule asking
every single frame to add up called wrong: the distance is behind the height, as it is in retail Firefox too.
"""
from __future__ import annotations

import pytest

from _notification_bar import broken_facts

pytestmark = pytest.mark.unit

BEHIND = {
    "default viewport, scale 1": [[947, 93, 1048], [922, 93, 1048], [907, 93, 1048], [907, 133, 1048]],
    "default viewport, scale 1.25": [[731, 91.80000305175781, 830], [706, 116.5999984741211, 830], [694, 128.5999984741211, 830], [693, 129.4000015258789, 830],
                                     [692, 129.4000015258789, 830], [692, 131, 830], [691, 131, 830], [691, 131.8000030517578, 830]],
    "chosen viewport": [[600, 73, 681], [575, 98, 681], [566, 107, 681], [561, 107, 681], [560, 107, 681], [560, 113, 681]],
    "viewport set with the bar up": [[700, 85, 793], [675, 110, 793], [663, 110, 793], [662, 123, 793], [661, 124, 793], [660, 125, 793]],
}


@pytest.mark.parametrize("steps", BEHIND.values(), ids=BEHIND.keys())
def test_a_distance_that_follows_the_height_is_right(steps):
    assert broken_facts(steps) == []


def test_the_bar_leaving_is_judged_the_same_way():
    assert broken_facts([[907, 133, 1048], [932, 133, 1048], [947, 93, 1048]]) == []


@pytest.mark.parametrize("steps, broken", [
    # one frame of a window a pixel taller than the others
    ([[640, 85, 733], [640, 86, 734], [615, 110, 733], [600, 125, 733]], ["the window keeps its height"]),
    # the content moves before the page has lost the height
    ([[640, 85, 733], [626, 113, 733], [600, 125, 733]], ["the content is never ahead of the height"]),
    # the content stops halfway
    ([[640, 85, 733], [615, 110, 733], [600, 110, 733]], ["the page adds up when it stops"]),
    # the content goes down, back up and down
    ([[640, 85, 733], [600, 110, 733], [600, 105, 733], [600, 125, 733]], ["the content goes one way"]),
    # the height goes down, back up and down
    ([[640, 85, 733], [610, 110, 733], [620, 105, 733], [600, 125, 733]], ["the height goes one way", "the content goes one way"]),
], ids=["a taller window for a frame", "the content ahead", "the content halfway", "the content there and back", "the height there and back"])
def test_a_window_that_changes_or_a_content_that_runs_ahead_or_stays_behind_is_wrong(steps, broken):
    assert broken_facts(steps) == broken
