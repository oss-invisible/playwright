"""A PAGE THAT ASKS FOR FRAMES AGAIN AFTER A PAUSE FINDS THE CLOCK OF THE FRAMES WHERE IT WAS.

The source is Firefox on a screen: ``D3DVsyncSource::VBlankLoop`` (gfx/thebes/gfxWindowsPlatform.cpp) sleeps in ``IDXGIOutput::WaitForVBlank``, which returns at the next vblank of the screen, and
the vblanks of a screen fall one period P apart whether a page asks for frames or not. A page that asks after a pause asks at an instant unrelated to them: its first two callbacks run at once
(the tick the refresh driver posts to catch up, ``nsRefreshDriver``), the third at the next vblank. So the time from the ask to the third callback is, in periods, ``U + r/P``: U uniform on
(0, 1], r the work of the frames.

The reference is this formula and not the retail Firefox of the machine of a round: a runner has no screen, and the vblanks its retail waits for are not those of one. The clock that declares
the points is measured by the gtests of its grid in the engine; this test reads what a page sees of it.

What tells a clock that starts again with the call from one that was there all along: started with the call, the third frame always comes a whole period later, and no time is under half a period.
A frame the machine dropped makes a time late on either kind of clock (on a loaded runner a quarter of Mozilla's own times are), so late times are refused only when they are most of them.
"""
from __future__ import annotations

import pytest
from _frames_after_a_pause import third_frames_after_a_pause

#: Pauses read. With U uniform and r up to 0.2 P, each falls under half a period with probability 0.3 at least: under 6 of 60 is then 2 in 10000.
PAUSES = 60


@pytest.mark.e2e
@pytest.mark.wall_clock       # it reads times of frames: the machine is the job's alone
def test_the_third_frame_after_a_pause_waits_for_the_next_point_of_the_clock_of_the_frames(firefox_binary, engine_at_least):
    engine_at_least("firefox-80")
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        page = browser.new_context().new_page()
        page.set_content("<p>frames</p>")
        times = sorted(third_frames_after_a_pause(page, PAUSES))
    under_half = sum(time < 0.5 for time in times) / len(times)
    late = sum(time > 1.25 for time in times) / len(times)
    assert len(times) == PAUSES and under_half >= 0.1 and under_half <= 0.8 and late <= 0.5, (
        "the third frame after a pause, in periods of the frames: %.0f%% under half a period (the next point of a clock that runs: about half of them less the work of the frames), "
        "%.0f%% over 1.25: %s" % (under_half * 100, late * 100, ", ".join("%.2f" % time for time in times)))
