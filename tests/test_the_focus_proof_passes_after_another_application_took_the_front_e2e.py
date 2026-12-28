"""The focus proof passes when another application holds the front of the desktop and has had the last input.

Windows gives the foreground only to a process whose input is the last one. The popup proof (``test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e.py``)
has another application take the front with a key of its own, over windows of a session, and in a job that ran the focus proof after it
(``test_focus_survives_os_deactivation_e2e.py``) the first window never took the focus of the system: the system refused it to the test process.

This runs the popup proof and then the focus proof, and does not count on what the first one leaves behind: on a fresh machine it leaves nothing in front, and the
system grants the request. So another application, alive, takes the front with its key and stays there, and a new process asks for a window of its own: the
refusal is read from the system, by a request with no input of its own (a machine that grants it cannot judge this case, and the test fails saying so), and then
the helper that the focus proof asks through (``_os_focus.ForegroundWindow``) has to get the foreground for that same window. The focus proof then runs behind
the same application.

The request is made by a new process, started before that key, because a test process that once took the foreground with a key of its own is given it again
afterwards, over another application and its key: from the second run in one process the refusal could not be read there.

Red when the helper produces no input of its own after a refusal. The focus proof alone does not show it there: the window of a browser just started can be given
the foreground with no request of the helper. Windows only, as the foreground window of a desktop is; ``wall_clock``: a desktop has one foreground window, and
both proofs take it from whatever else runs on it.
"""
from __future__ import annotations

import sys

import pytest

from _foreign_window import foreign_window, new_process
from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import site  # noqa: F401  (the fixture of the popup proof)
from test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e import test_a_popup_takes_the_focus_and_gives_it_back_behind_no_strangers_window as the_popup_proof
from test_focus_survives_os_deactivation_e2e import test_a_page_keeps_focus_when_another_session_takes_the_display as the_focus_proof

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]


@pytest.mark.skipif(sys.platform != "win32", reason="the foreground window of the desktop is Windows'")
def test_the_focus_proof_passes_after_another_application_took_the_front(firefox_binary, monkeypatch, site):  # noqa: F811
    the_popup_proof(firefox_binary, site)
    with foreign_window() as other_application:
        with new_process() as asker:
            other_application.front()
            said = asker.ask()
        assert said["refused"], ("this machine cannot judge the case: the system gave the foreground to a request with no input of its own "
                                 "(SetForegroundWindow answered %r, the foreground was then %r)" % (said["answer"], said["front"]))
        assert said["got"], "after the system refused a plain request, the helper of the lab never got the foreground: %r holds it" % said["holder"]
        other_application.front()
        the_focus_proof(firefox_binary, monkeypatch)
