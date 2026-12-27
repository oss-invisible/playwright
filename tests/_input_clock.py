"""The clock of the input messages of Windows, as a page reads it in the ``timeStamp`` of an input event.

The engine stamps every input event born from the client with the tick of that clock at or before the instant of its birth, in whole milliseconds
(``dom/base/StealthInputEventBirth.h`` of the engine, ``kStealthInputClockStepMs`` = 15.625, since firefox-80): the ticks are 15 or 16 ms apart, as a
retail Firefox on Windows reports them (runs 51601809454 and 51603796416). So the stamp of an event is up to one step before the instant it was born; an
interval between two stamps is within one step of the interval between the two instants; and so is the sum of consecutive intervals, which is the
interval between the first and the last. ``performance.now()`` is not on this clock.

A judgment on the ``timeStamp`` of an input born from the client allows one step, from here, and no more. What the step cannot tell apart is judged on
another reading (``performance.now()`` at the listener) or with a distance far larger than the step.
"""
from __future__ import annotations

#: The step of the system timer of Windows, in ms.
TICK_MS = 15.625
#: One step as a bound on a reading: the ticks in whole milliseconds are 15 or 16 apart.
STEP_MS = 16.0


def interval_read(true_ms: float) -> tuple:
    """``(lowest, highest)`` of what a page reads as the interval between the stamps of two input events born ``true_ms`` apart. A sum of consecutive
    intervals is one interval: one step for the sum, not one for each."""
    return true_ms - STEP_MS, true_ms + STEP_MS


def instant_read(true_ms: float) -> tuple:
    """``(lowest, highest)`` of what a page reads as the stamp of an input event born at ``true_ms``."""
    return true_ms - STEP_MS, true_ms
