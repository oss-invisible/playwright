"""The rule of the broken-sites bench for the one reading both browsers race on (``secureConnectionStart > 0``): a share compared with Fisher's exact test."""
import json

import _broken_sites as sites
import _broken_sites_parts


def _pairs(ours_open: int, retail_open: int, extra_ours: str = "http/1.1"):
    def reading(opened: bool, protocol: str):
        return {"nav": json.dumps(["navigate", 0, protocol, 200, 10, 10, opened, False, True, True]), "requests": []}
    return [(reading(n < ours_open, extra_ours), reading(n < retail_open, "http/1.1")) for n in range(sites.SHARE_READINGS)]


def _lines(pairs):
    row = sites.ROWS["secure-connection-share"]
    return sites.over_the_readings(row, "click", pairs)[0]


def test_fisher_is_the_two_sided_exact_test():
    assert round(sites.fisher_exact(3, 4, 1, 4), 6) == round(34 / 70, 6)
    assert sites.fisher_exact(5, 10, 5, 10) == 1.0


def test_two_shares_of_one_race_are_not_a_difference():
    assert _lines(_pairs(20, 27)) == []


def test_a_share_that_is_not_the_retail_one_is_a_difference():
    lines = _lines(_pairs(30, 9))
    assert len(lines) == 1 and lines[0].startswith("nav: secureConnectionStart > 0 in 30 of 30")


def test_the_other_values_of_nav_are_still_compared_as_a_set():
    lines = _lines(_pairs(9, 9, extra_ours="h2"))
    assert len(lines) == 1 and lines[0].startswith("nav: in 30 readings each, ours gives")


def test_the_share_is_judged_on_its_page_only():
    lines = sites.over_the_readings(sites.ROWS["control"], "click", _pairs(30, 9))[0]
    assert lines == []


def test_every_row_is_shared_out_to_one_leg():
    """CI walks a row only if _broken_sites_parts has its seconds: a row without them would be on no leg."""
    for group, of in (("direct", 8), ("proxy", 5)):
        legs = [_broken_sites_parts.rows(group, part, of) for part in range(1, of + 1)]
        assert sorted(name for leg in legs for name in leg) == sorted(sites.ROWS), group
