"""WHEN THE THIRD FRAME COMES FOR A PAGE THAT ASKS AGAIN AFTER A PAUSE.

The page stops asking for frames for ``PAUSE_MS`` (plus up to one frame drawn at random, so that the call does not fall on one phase of the clock of the frames), asks for three in a row, and then for
thirteen more, whose timestamps give the period of the frames under that load. What it reads is the time from the first ask to the third callback, in periods: a period is 16.7 ms on a screen of
60 Hz and 15.6 ms on one of 64 Hz, so a time in periods compares two clocks and a time in ms does not.
"""
from __future__ import annotations

from typing import Any, List

from _waits import wait_until
from _window_origin import DEADLINE_S

PAUSE_MS = 500
_ASK = """(() => { window.afterPause = [];
  const frame = () => new Promise(done => requestAnimationFrame(done));
  (async () => {
    for (let i = 0; i < %(pauses)d; i++) {
      await new Promise(done => setTimeout(done, %(pause)d + Math.random() * 1000 / 60));
      const asked = performance.now();
      await frame(); await frame(); await frame();
      const third = performance.now() - asked;
      const stamps = [];
      for (let j = 0; j < 13; j++) stamps.push(await frame());
      const steps = stamps.slice(1).map((stamp, k) => stamp - stamps[k]).sort((a, b) => a - b);
      window.afterPause.push(third / ((steps[5] + steps[6]) / 2));
    }
  })();
  return true; })()"""


def third_frames_after_a_pause(page: Any, pauses: int) -> List[float]:
    """The time to the third frame after each of ``pauses`` pauses, in periods of the frames. ``page`` is a driver or a Playwright page: it takes ``eval`` or ``evaluate``."""
    read = page.eval if hasattr(page, "eval") else page.evaluate
    read(_ASK % {"pauses": pauses, "pause": PAUSE_MS})
    # the page runs its frames alone: nothing is asked of it until they are about over
    page.wait_for_timeout(pauses * (PAUSE_MS + 300))
    assert wait_until(lambda: read("window.afterPause.length") == pauses, DEADLINE_S, lambda: page.wait_for_timeout(200)), read("window.afterPause.length")
    return read("window.afterPause")
