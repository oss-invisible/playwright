"""The names the font test keeps as "after the loader" are all read after the change it waited for.

Firefox publishes every ``local()`` name at once when its font loader ends, and the page asks the names one after the other: the read that first differs
from "before" can hold the first names old and the others new.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_the_font_names_are_those_of_retail_e2e as e2e


class _LoaderEndsInTheMiddleOfARead:
    """A retail whose loader publishes the names after the page has asked the first one of the read that follows the trigger."""

    kind = "retail"

    def __init__(self) -> None:
        self.result = None
        self.triggered = False
        self.published = False

    def goto(self, url):
        pass

    def wait_for_timeout(self, ms):
        pass

    def scales(self):
        return {}

    def _local(self, name):
        answer = self.published
        if self.triggered:
            self.published = True
        return answer

    def eval(self, script):
        if script == "window.result !== null":
            return True
        if script == "window.result":
            return self.result
        if not script.startswith("(window."):
            self.triggered = True
            return 1
        function, arguments = script[len("(window."):-len("), 1)")].split("(", 1)
        asked = json.loads(arguments)
        if function == "readLocal":
            self.result = {name: self._local(name) for name in asked}
        elif function == "readAll":
            self.result = {name: [True, 1 if name == e2e.NONE else 2] for name in asked}
        else:
            self.result = {}
        return 1


def test_the_names_kept_after_the_loader_are_read_after_the_change_that_shows_it():
    measured = e2e._measure(_LoaderEndsInTheMiddleOfARead(), "http://page/")
    assert measured["before"] == {name: False for name in e2e.LOCAL_NAMES}
    assert measured["after"] == {name: True for name in e2e.LOCAL_NAMES}
