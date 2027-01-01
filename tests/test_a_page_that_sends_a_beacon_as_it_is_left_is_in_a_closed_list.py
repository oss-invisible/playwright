"""A page of the tests that sends a beacon as it is left is in the closed list below, with why the loss of that beacon blocks no test.

A ``sendBeacon`` from ``pagehide``, ``visibilitychange`` or ``unload`` can be dropped by Firefox, retail too, when the process of the page goes with its tab or context (run
50978364452: 4 of 6090 on retail 159.0, Windows). A test that owes the arrival of such a beacon is red by chance. So each file of ``tests/`` that sends a beacon and names
one of those events is listed here with the number of ``sendBeacon(`` calls it holds: a new page in a new file, or one more call in a listed file, is red until somebody
writes why its loss blocks nothing.
"""
from __future__ import annotations

import pathlib
import re

import pytest

pytestmark = pytest.mark.unit

TESTS = pathlib.Path(__file__).resolve().parent
LEAVING = re.compile(r"pagehide|visibilitychange|unload")
BEACON = re.compile(r"sendBeacon\(")

#: file under tests/ -> (number of ``sendBeacon(`` calls, why the loss of a beacon sent on leaving blocks no test)
LISTED = {
    "bench/record.js": (1, "the bench owes the rows of no one beacon: a trial whose page hands over nothing is left out of the shares, the table prints in how many "
                           "trials each arm was heard, and an arm heard in none is red"),
    "test_context_locale_e2e.py": (1, "the test owes one beacon over ten closed pages, not the beacon of a given page"),
    "fakeweb/journey_site.py": (4, "the beacon of pagehide is sent only by a page left with a navigation within one site, which keeps its process; a page whose tab closes "
                                   "sends the keepalive POST alone (profile_p4.TAB_CLOSES)"),
    "fakeweb/sites.py": (10, "the pages of the fake web are judged on networkidle and on the ends the client hears, against stock Firefox; no verdict owes the arrival of a "
                             "beacon sent on leaving"),
    "test_networkidle_through_a_served_browser_with_routes_e2e.py": (5, "the test waits for networkidle; its one assertion on a beacon is a POST to /beacon in the hits "
                                                                        "(the query is not kept), which the beacon every page sends on load satisfies"),
    "test_nothing_of_a_context_leaves_the_windows_and_the_ocsp_e2e.py": (1, "the test waits for the keepalive POST of the same pagehide; the name of the beacon may never "
                                                                            "be asked"),
    "test_the_ordinary_loads_of_a_page_are_not_held_back_e2e.py": (1, "the test owes the beacon of a page left by a navigation within one site, which keeps its process; "
                                                                     "of a closed tab it owes the keepalive POST alone"),
    "test_the_beacon_of_a_closing_tab_arrives_e2e.py": (1, "the test owes one beacon over ten closed tabs, not the beacon of a given tab"),
    "test_what_was_withdrawn_reads_as_a_real_firefox_e2e.py": (8, "the beacons a case waits for are sent by a page that stays (at its birth, after its load, once it takes input, at a move of "
                                                                  "the mouse, under the prompt of beforeunload that keeps it)"),
}


def pages_that_send_as_they_are_left(root):
    """file under `root` -> how many ``sendBeacon(`` it holds, for the files that hold one and name an event of leaving."""
    found = {}
    for path in sorted(root.rglob("*")):
        if path.suffix not in (".py", ".js", ".html") or "__pycache__" in path.parts or path.name == pathlib.Path(__file__).name:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        calls = len(BEACON.findall(text))
        if calls and LEAVING.search(text):
            found[path.relative_to(root).as_posix()] = calls
    return found


def test_every_page_that_sends_a_beacon_as_it_is_left_is_listed_with_its_reason():
    found = pages_that_send_as_they_are_left(TESTS)
    listed = {name: calls for name, (calls, _why) in LISTED.items()}
    assert found == listed, "pages that send a beacon as they are left, not listed (or listed with another count): %s; listed and gone: %s" % (
        sorted(set(found.items()) - set(listed.items())), sorted(set(listed.items()) - set(found.items())))
    assert all(why for _calls, why in LISTED.values())


def test_a_new_page_that_sends_a_beacon_from_pagehide_is_seen(tmp_path):
    (tmp_path / "page.py").write_text("PAGE = \"addEventListener('pagehide', () => navigator.sendBeacon('/b', 'x'))\"\n", encoding="utf-8")
    (tmp_path / "load.py").write_text("PAGE = \"navigator.sendBeacon('/b', 'x')\"\n", encoding="utf-8")
    assert pages_that_send_as_they_are_left(tmp_path) == {"page.py": 1}
