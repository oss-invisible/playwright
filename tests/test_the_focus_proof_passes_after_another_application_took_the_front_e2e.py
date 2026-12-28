"""The focus proof passes whatever ran on the desktop before it: here, after the popup proof, where another application took the front.

Windows gives the foreground only to a process whose input is the last one. The popup proof (``test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e.py``)
has another application take the front with a key of its own, over windows of a session, and after it the system refused the foreground to the test process: the
focus proof (``test_focus_survives_os_deactivation_e2e.py``), when the same job ran it after the popup proof, never saw its first window take the focus of the
system.

This runs the two proofs in that order in one test. Red when the helper that asks for the foreground (``_os_focus.ForegroundWindow``) produces no input of its
own after a refusal. Windows only, as the foreground window of a desktop is; ``wall_clock``: a desktop has one foreground window, and both proofs take it from
whatever else runs on it.
"""
from __future__ import annotations

import sys

import pytest

from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import site  # noqa: F401  (the fixture of the popup proof)
from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import test_a_popup_takes_the_focus_and_gives_it_back_behind_no_strangers_window as the_popup_proof
from test_focus_survives_os_deactivation_e2e import test_a_page_keeps_focus_when_another_session_takes_the_display as the_focus_proof

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]


@pytest.mark.skipif(sys.platform != "win32", reason="the foreground window of the desktop is Windows'")
def test_the_focus_proof_passes_after_another_application_took_the_front(firefox_binary, monkeypatch, site):  # noqa: F811
    the_popup_proof(firefox_binary, site)
    the_focus_proof(firefox_binary, monkeypatch)
