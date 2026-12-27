"""The one signer of a run of the tests.

``invisible_core.testing.tracking.Signer`` reads the run's ``TRACKING_LAB_KEY`` once and takes it out of the environment, so a second signer made
later in the same process has nothing to sign with and an engine that tracks refuses its keys. Every laboratory key that this suite hands to a
browser is made by the signer held here: the key of the session (``conftest.py``), the keys of the local tracking server (``_tracking_server.py``)
and the keys a test asks for. ``invisible_core`` is imported on the first call, because some runs collect these files without it.
"""
from __future__ import annotations

from typing import Any, List

_HELD: List[Any] = []


def signer() -> Any:
    """The signer of this process, made on the first call."""
    if not _HELD:
        from invisible_core.testing.tracking import Signer

        _HELD.append(Signer())
    return _HELD[0]


def lab_key(*args: Any, **kwargs: Any) -> Any:
    """``Signer.lab_key`` of the signer of this process."""
    return signer().lab_key(*args, **kwargs)


def write_lab_key(*args: Any, **kwargs: Any) -> str:
    """``Signer.write_lab_key`` of the signer of this process."""
    return signer().write_lab_key(*args, **kwargs)
