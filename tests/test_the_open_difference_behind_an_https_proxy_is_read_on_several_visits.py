"""The difference left open behind an HTTPS proxy is judged on several visits of one browser (tests/test_one_connection_per_site_behind_a_proxy_e2e.py).

How many connections Firefox opens for six requests made at once is a race of its own: one visit that opened one was red with the difference still there (run 51879663702). What does not change is the second
name, on a connection of its own.
"""
from __future__ import annotations

import test_one_connection_per_site_behind_a_proxy_e2e as e2e

#: The visit of the red: the six requests on one connection, the second name on its own.
RED = {"burst_connections": 1, "second_on_the_first": False, "connect": [227, 0, 0, 0, 0, 0, 206, 206]}
USUAL = {"burst_connections": 6, "second_on_the_first": False}


def _visits_read():
    assert hasattr(e2e, "_difference_holds"), "the difference behind an HTTPS proxy is judged on one visit"
    return e2e.HTTPS_VISITS


def test_one_visit_with_a_single_connection_for_the_six_leaves_the_difference_there():
    visits = _visits_read()
    assert e2e._difference_holds([RED] + [USUAL] * (visits - 1))


def test_a_single_connection_on_every_visit_is_red():
    visits = _visits_read()
    assert not e2e._difference_holds([RED] * visits)


def test_the_second_name_on_the_first_connection_once_is_red():
    visits = _visits_read()
    assert not e2e._difference_holds([USUAL] * (visits - 1) + [dict(USUAL, second_on_the_first=True)])
