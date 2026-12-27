"""On a GitHub-hosted Windows runner the system animations are on before a browser reads them (tests/_runner_animations.py).

The runner image has them off and a home Windows has them on, as ours declares. The switch of Windows here is a double: nothing of the machine that runs this file
is read or written.
"""
from __future__ import annotations

from pathlib import Path

import _runner_animations
import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted"}


class Switch:
    def __init__(self, on, sticks=True):
        self.value, self.sticks, self.written = on, sticks, []

    def on(self):
        return self.value

    def set(self, on):
        self.written.append(on)
        if self.sticks:
            self.value = on


def test_animations_that_are_off_are_turned_on_and_put_back_after():
    switch = Switch(False)

    put_back = _runner_animations.before_the_tests("win32", RUNNER, False, lambda: switch)

    assert switch.value is True
    put_back()
    assert switch.value is False and switch.written == [True, False]


def test_animations_that_are_on_are_left_alone_and_nothing_is_put_back():
    switch = Switch(True)

    assert _runner_animations.before_the_tests("win32", RUNNER, False, lambda: switch) is None
    assert switch.written == []


@pytest.mark.parametrize("platform, environ, is_worker", [("linux", RUNNER, False), ("win32", {}, False), ("win32", RUNNER, True)],
                         ids=["linux", "a-pc", "an-xdist-worker"])
def test_nothing_is_read_or_written_elsewhere(platform, environ, is_worker):
    def switch():
        raise AssertionError("the switch of Windows was asked")

    assert _runner_animations.before_the_tests(platform, environ, is_worker, switch) is None


def test_a_switch_that_stays_off_stops_the_session():
    with pytest.raises(RuntimeError, match="still off"):
        _runner_animations.before_the_tests("win32", RUNNER, False, lambda: Switch(False, sticks=False))


def test_a_job_that_compares_without_pytest_turns_them_on_with_the_retail_action():
    action = (ROOT / ".github" / "actions" / "retail-firefox" / "action.yml").read_text(encoding="utf-8")

    assert "run: python tests/_runner_animations.py\n" in action
    assert action.index("tests/_runner_animations.py") < action.index("firefox_build.py fetch")
