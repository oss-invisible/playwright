"""The holds a double really slept: a test reads them instead of judging a delay, or the lack of one, by the time it took.

Only the ``time`` of the module under test is replaced, never the ``time`` of the interpreter; every recorded sleep still sleeps.
"""
import time
from types import SimpleNamespace


def recorded_sleeps(monkeypatch, module):
    """The list that receives the seconds of every ``time.sleep`` that ``module`` makes from now on."""
    slept = []

    def sleep(seconds):
        slept.append(seconds)
        time.sleep(seconds)

    monkeypatch.setattr(module, "time", SimpleNamespace(sleep=sleep, monotonic=time.monotonic, perf_counter=time.perf_counter, time=time.time))
    return slept
