"""The input of a client reaches a page no earlier than the input of a user could, and none of it is lost.

Firefox takes no input of the user in the first moments of a document: its refresh driver must have ticked a few times since the document began and
``dom.input_events.security.minTimeElapsedInMS`` must have passed (``PresShell::CanHandleUserInputEvents``), and what arrives before is dropped. A frame of another
site is a document of another process, with first moments of its own. A page reads the rule as the age of the first key, move, press and wheel it receives, counted from
the response of its own document, so the input of a client follows it too.

The input of a client is born after the document takes input, so both its birth and its receipt are at least that long after the response, and both are judged here.
The receipt is ``performance.now()`` at the listener, held to the age exactly. The birth is the ``timeStamp`` of the event, which is the tick of the clock of the input
messages at or before the instant, as in retail Firefox on Windows (``_input_clock``): it is held one step short of the age. An input of the system can be born before
and wait in the queue of a busy document; the time a page receives it is what the two have in common, and it is compared in the other file.

THE SOURCE OF THE EXPECTATION is retail Firefox 162 in the same run. The preference is read from its chrome scope; it counts from the beginning of a document, which is
never before the response, so a user is heard no earlier than that long after the response. What a page of retail receives from the input of the system is compared in
``test_the_first_input_of_a_client_is_heard_no_earlier_than_retail_hears_a_user_e2e.py``.

Every load sends ONE command as early as a client can, so that the first event of each kind is the one measured; an event that never arrives is red. The loads of the
grid are at least 600 on each system.

A new document under a resting pointer gets a move from Gecko itself, at the point where the pointer rests, and that move is no input of anyone: it passes before the
document takes input, on retail as here. Each of our pages is told that point (``rested``) and takes no move at it.
"""
from __future__ import annotations

import json

import pytest

from _fission_frames import launch, new_page
from _input_of_a_client import CELLS, heard_too_early, input_sites, run_loads
from _retail_input_floor import retail_floor_ms

pytestmark = pytest.mark.e2e

_LOADS = 60               # of each cell of the grid
_HUMANIZED_LOADS = 10     # of each cell of the humanized ones
_HUMANIZED_CELLS = [("top", "move"), ("top", "click"), ("born", "click")]


@pytest.fixture(scope="module")
def floor_ms() -> int:
    return retail_floor_ms()


@pytest.mark.parametrize("place,command", CELLS, ids=["%s-%s" % cell for cell in CELLS])
def test_no_input_of_a_client_is_lost_or_heard_before_a_user_could_be(firefox_binary, floor_ms, record_property, place, command):
    with input_sites() as sites:
        with launch(firefox_binary) as browser:
            _context, page = new_page(browser)
            events = run_loads(page, sites, place, command, _LOADS, 0, [None])
    record_property("first_ages_ms", json.dumps(sorted((round(born), round(received)) for _kind, born, received in events)))
    early = heard_too_early(events, floor_ms)
    assert not early, "a page heard the input of the client (received, stamped, event) %r ms after its response; a user is heard no earlier than %d ms" % (early, floor_ms)


@pytest.mark.parametrize("place,command", _HUMANIZED_CELLS, ids=["%s-%s" % cell for cell in _HUMANIZED_CELLS])
def test_a_humanized_gesture_is_heard_no_earlier_than_a_user_could_be(firefox_binary, floor_ms, record_property, place, command):
    with input_sites() as sites:
        with launch(firefox_binary, humanize=True) as browser:
            _context, page = new_page(browser)
            events = run_loads(page, sites, place, command, _HUMANIZED_LOADS, 0, [None])
    record_property("first_ages_ms", json.dumps(sorted((round(born), round(received)) for _kind, born, received in events)))
    early = heard_too_early(events, floor_ms)
    assert not early, "a page heard the gesture of the client (received, stamped, event) %r ms after its response; a user is heard no earlier than %d ms" % (early, floor_ms)
