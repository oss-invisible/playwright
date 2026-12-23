"""A launch can outlive the server's shutdown (its caller was cancelled): what it registers then is run at once, once.

Without it the persona watcher a cancelled launch started was never stopped: its thread stayed for the life of the process."""
from __future__ import annotations

from invisible_playwright._juggler._reaped import SessionRemoval
from invisible_playwright._juggler.server import JugglerServer


def test_a_hook_registered_after_the_shutdown_runs_at_once_and_once():
    server, ran = JugglerServer(), []
    server.shutdown()
    server.on_shutdown(lambda: ran.append("hook"))
    assert ran == ["hook"]
    server.shutdown()
    assert ran == ["hook"]


def test_a_step_registered_after_the_shutdown_runs_at_once_and_once():
    server, ran = JugglerServer(), []
    server.shutdown()
    server.after_shutdown(lambda: ran.append("step"))
    assert ran == ["step"]
    server.shutdown()
    assert ran == ["step"]


def test_a_late_step_that_raises_does_not_reach_whoever_registered_it():
    server = JugglerServer()
    server.shutdown()

    def refuse():
        raise OSError("gone")

    server.on_shutdown(refuse)
    server.after_shutdown(refuse)


def test_a_hook_registered_while_the_hooks_run_is_run_too():
    server, ran = JugglerServer(), []
    server.on_shutdown(lambda: server.on_shutdown(lambda: ran.append("late")))
    server.after_shutdown(lambda: ran.append("step"))
    server.shutdown()
    assert ran == ["late", "step"]


def test_the_server_says_it_is_ending_from_the_start_of_the_shutdown():
    server, seen = JugglerServer(), []
    assert not server.ending
    server.on_shutdown(lambda: seen.append(server.ending))
    server.shutdown()
    assert seen == [True]


class _Reaper:
    def then(self, step):
        step()


class _Connection:
    def __init__(self, reaper):
        self.reaper = reaper

    def close(self):
        pass


def test_a_removal_made_before_the_browser_had_exited_is_made_again():
    for reaper in (_Reaper(), None):
        removed = []
        removal = SessionRemoval(lambda removed=removed: removed.append(1))
        removal.after_shutdown()
        removal.close(_Connection(reaper))
        assert len(removed) == 2, reaper
