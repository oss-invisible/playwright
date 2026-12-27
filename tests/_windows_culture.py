"""The Windows regional format of the runner, set for one reading of retail and put back.

Retail takes the format of its dates and numbers from the regional format of Windows, ours takes it from what the core declares. The user of a Japanese Firefox has a
Japanese Windows format, so the retail a test compares with is read under the format Windows gives the language. A runner of GitHub has `en-US`.
"""
from __future__ import annotations

import contextlib
import subprocess
import sys
from typing import Iterator

from _stock_twin import BrokenControl

#: The format Windows gives each language of the tests (its default region: `ResolveLocaleName`).
FORMAT_OF = {"de": "de-DE", "ja": "ja-JP", "ar": "ar-SA", "pt-BR": "pt-BR", "zh-CN": "zh-CN", "it-IT": "it-IT", "en-US": "en-US"}


def _powershell(command: str) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-Command", command], check=True, capture_output=True, text=True).stdout.strip()


#: Asked of Windows as a browser asks it. PowerShell's own `CurrentCulture` is not that answer: it did not name ar-SA on a runner after `Set-Culture ar-SA`.
_ASK_WINDOWS = ("import ctypes; name = ctypes.create_unicode_buffer(85); "
                "ctypes.windll.kernel32.GetUserDefaultLocaleName(name, 85); print(name.value)")


def _current() -> str:
    """The format a process started now reads."""
    return subprocess.run([sys.executable, "-c", _ASK_WINDOWS], check=True, capture_output=True, text=True).stdout.strip()


@contextlib.contextmanager
def windows_regional_format(name: str) -> Iterator[None]:
    before = _current()
    _powershell("Set-Culture " + name)
    try:
        taken = _current()
        if taken != name:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the runner did not take the regional format %s, it has %s" % (name, taken))
        yield
    finally:
        _powershell("Set-Culture " + before)
