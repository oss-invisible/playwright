"""The page of the notification-bar files: it notes its own size on every frame, and opens a window with no gesture of the user when the test asks.

The popup blocker of Firefox refuses that window and says so in a notification bar, which is the one bar a page can bring up by itself. A reading is
``[innerHeight, mozInnerScreenY - screenY, outerHeight]``: the height of the page, where its content starts in its window, and the height of the window.
The page is written once for both browsers of a comparison with retail, so it leaves everything it says in its DOM (a variable of the page is not visible
to a script of the retail's driver).
"""
from __future__ import annotations

import json
from typing import Any, Callable, List

from _window_origin import DEADLINE_S, wait_for

#: Frames with the same reading before the page counts as still, and after the bar before it counts as arrived (its transition is 300 ms).
STILL_FRAMES = 30
ARRIVED_FRAMES = 60

PAGE = """<!doctype html><meta charset=utf-8><title>notification bar</title>
<body style="margin:0">
<script>
var steps = [], quiet = 0, resizes = 0;
addEventListener("resize", () => document.documentElement.dataset.resizes = ++resizes);
addEventListener("click", event => document.documentElement.dataset.click = JSON.stringify([event.clientX, event.clientY]));
function sample() {
  // the window is asked from a frame of the page: a script of a driver is not on the stack, so nothing of it can pass for a gesture
  if (document.documentElement.dataset.go) {
    delete document.documentElement.dataset.go;
    window.open("/opened");
  }
  const now = [innerHeight, mozInnerScreenY - screenY, outerHeight];
  if (steps.length && steps[steps.length - 1].join() === now.join()) {
    quiet++;
  } else {
    steps.push(now);
    quiet = 0;
  }
  document.documentElement.dataset.quiet = quiet;
  document.documentElement.dataset.steps = JSON.stringify(steps);
  requestAnimationFrame(sample);
}
requestAnimationFrame(sample);
</script>"""

_STEPS = "document.documentElement.dataset.steps"
_QUIET = "Number(document.documentElement.dataset.quiet || 0)"


def readings(evaluate: Callable[[str], Any]) -> List[List[float]]:
    """The distinct readings of the page so far, in the order they were seen."""
    return json.loads(evaluate(_STEPS))


def still(pump, evaluate: Callable[[str], Any], frames: int = STILL_FRAMES) -> List[float]:
    """The reading of the page once it has been the same for ``frames`` frames."""
    wait_for(pump, lambda: evaluate(_QUIET) >= frames, DEADLINE_S)
    assert evaluate(_QUIET) >= frames, "the page never stopped changing size: %r" % (readings(evaluate),)
    return readings(evaluate)[-1]


def after_change(pump, evaluate: Callable[[str], Any], act: Callable[[], Any]) -> List[List[float]]:
    """Calls ``act()`` on a still page and returns the distinct readings of the page from the one before it to the one it ends at."""
    still(pump, evaluate)
    before = len(readings(evaluate))
    act()
    wait_for(pump, lambda: len(readings(evaluate)) > before and evaluate(_QUIET) >= ARRIVED_FRAMES, DEADLINE_S)
    steps = readings(evaluate)
    assert len(steps) > before, "the page never changed size: it stayed %r" % (steps,)
    return steps[before - 1:]


def broken_facts(steps: List[List[float]], device_pixel: float = 0.0) -> List[str]:
    """What the readings of a change of the bar break: the facts below that are not true, none when the change reads as in a Firefox of a user.

    A page reads two messages. ``innerHeight`` comes with the new size from layout (``UpdateDimensions``); ``mozInnerScreenY`` comes from the matrix the
    parent sends once a frame has been composited (``BrowserParent::SetChildToParentConversionMatrix``). So in every Firefox the distance follows the
    height by one or more frames, more under load, never the other way round: the retail 162 on Linux (run 52086118731) reads [910, 113] after [919, 113].
    The height of the window is the real window's, and no frame of the slide changes it.

    ``device_pixel`` is the CSS size of a device pixel at a scale where it is not a whole CSS pixel, 0 elsewhere: the height is a rounded CSS number and the
    content sits on a device pixel, so the two part by that much more (retail 162 on Windows at 125%, run 52146997504)."""
    first, last = steps[0], steps[-1]
    heights = [step[0] for step in steps]
    tops = [step[1] for step in steps]
    facts = {
        "the window keeps its height": all(step[2] == first[2] for step in steps),
        "the height goes one way": heights in (sorted(heights), sorted(heights, reverse=True)),
        "the content goes one way": tops in (sorted(tops), sorted(tops, reverse=True)),
        "the content is never ahead of the height": all(abs(step[1] - first[1]) <= abs(step[0] - first[0]) + 1 + device_pixel for step in steps),
        "the page adds up when it stops": abs((first[0] - last[0]) - (last[1] - first[1])) <= 1,
    }
    return [fact for fact, true in facts.items() if not true]


def open_refused_window(evaluate: Callable[[str], Any]) -> None:
    """Makes the page open a window with no gesture, which the blocker refuses and says in its notification bar."""
    evaluate("document.documentElement.setAttribute('data-go', '1')")


def bar_arrives(pump, evaluate: Callable[[str], Any]) -> List[List[float]]:
    """Brings the popup blocker's bar up, and returns the distinct readings of the page from the one before the bar to the one it ends at.

    ``pump`` is what waits between two looks (a page of ours, or a driver of a comparison), ``evaluate`` reads an expression in the page."""
    return after_change(pump, evaluate, lambda: open_refused_window(evaluate))
