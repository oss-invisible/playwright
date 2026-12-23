"""A fake clock belongs to the module under test: the ``time`` module of the process is never changed."""
import importlib
import time
import types


def own_time(monkeypatch, module, **functions):
    """``module`` (the module, or its dotted name) reads a copy of its ``time`` with ``functions`` replaced; every other
    thread and module keeps the real clock. Replacing ``time.monotonic`` on the ``time`` module itself would give the
    next reading of a list to whichever thread asks first, and a clock that stands still to every thread that waits on it."""
    if isinstance(module, str):
        module = importlib.import_module(module)
    copy = types.ModuleType("time")
    copy.__dict__.update(module.time.__dict__)
    copy.__dict__.update(functions)
    monkeypatch.setattr(module, "time", copy)
