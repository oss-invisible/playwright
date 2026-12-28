"""The connections of a site behind an HTTPS proxy are read on several visits of one browser, and every visit has to read what retail connected directly reads
(tests/test_one_connection_per_site_behind_a_proxy_e2e.py).

How many connections Firefox opens for six requests made at once is a race of its own: a visit that reads what retail reads proves nothing about the next one.
"""
from __future__ import annotations

import test_one_connection_per_site_behind_a_proxy_e2e as e2e

RETAIL = {"burst_connections": 1, "second_on_the_first": True, "connect": [227, 0, 0, 0, 0, 0, 0, 0]}
#: The same readings at other times: the times are not judged.
SAME = dict(RETAIL, connect=[231, 230, 228, 0, 0, 0, 0, 0])
#: Six connections for the six requests.
SPLIT = dict(RETAIL, burst_connections=6)


def test_one_visit_unlike_retail_among_the_right_ones_is_red():
    assert getattr(e2e, "HTTPS_VISITS", 1) > 1, "the connections behind an HTTPS proxy are read on one visit, and one visit says nothing about the next"
    visits = [SAME] * (e2e.HTTPS_VISITS - 1) + [SPLIT]
    assert e2e._unlike_retail(visits, RETAIL) == [SPLIT]


def test_visits_that_read_what_retail_reads_are_not_red_for_their_connect_times():
    assert e2e._unlike_retail([SAME] * e2e.HTTPS_VISITS, RETAIL) == []
