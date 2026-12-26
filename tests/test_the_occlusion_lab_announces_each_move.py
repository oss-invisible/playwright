"""The signal of the Windows lab of the occlusion e2e: a move of one pixel, then the announcement that the move is over.

The tracker hears ``EVENT_OBJECT_LOCATIONCHANGE`` only from the processes whose windows could cover others at its last calculation, so a calculation made in
the middle of the arrangement left every later move unheard; ``EVENT_SYSTEM_MOVESIZEEND`` is hooked for every process.
"""
from __future__ import annotations

import pytest

from test_window_occlusion_e2e import CoveringOnWindows


@pytest.mark.unit
def test_every_signal_is_a_move_followed_by_the_announcement_of_its_end():
    calls = []

    class Recorder:
        def nudge(self, hwnd, step):
            calls.append(("nudge", hwnd, step))

        def move_ended(self, hwnd):
            calls.append(("move_ended", hwnd))

    lab = CoveringOnWindows.__new__(CoveringOnWindows)
    lab.win, lab.first, lab.signals = Recorder(), 101, 0
    lab.signal()
    lab.signal()
    assert calls == [("nudge", 101, 1), ("move_ended", 101), ("nudge", 101, -1), ("move_ended", 101)]
