"""The judgement of the e2e of ``test_the_links_of_a_page_are_resolved_as_on_retail_behind_a_proxy_e2e.py`` is the one written there (no browser, no lab).

``_why(kind, retail_asked, ours_asked)`` says why a round of ours is red, from the questions the FakeDoh was asked for each of the three links (``<prefix><type>``): ours must have been asked exactly what retail was asked (the address,
the IPv6 address and the HTTPS record), no type missing, AAAA included, nothing that retail was not asked, and something for every link. ``_why_control(retail_asked)`` says why a round of retail is no control: the address (A)
and the HTTPS record of each link are not both there. A judge that was silent about a missing AAAA, that took a missing HTTPS record for another type, or that was silent about a link nobody asked for, would turn that e2e green on the core that asks nothing for the links.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

import test_the_links_of_a_page_are_resolved_as_on_retail_behind_a_proxy_e2e as e2e
from _doh_servers import DohQuery, QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS

pytestmark = pytest.mark.unit

HTTPS_OF_A_PORT = "_8123._https.HTTPS"
#: What retail is asked for the three links, as the lab reads it: the address, the IPv6 address and the HTTPS record of each name (the http link has a port, so its HTTPS record is the one of ``_<port>._https.<name>``).
RETAIL: Dict[str, List[str]] = {
    "http link": ["A", "AAAA", HTTPS_OF_A_PORT],
    "https link": ["A", "AAAA", "HTTPS"],
    "dns-prefetch link": ["A", "AAAA", "HTTPS"],
}


def less_aaaa(asked: Dict[str, List[str]]) -> Dict[str, List[str]]:
    return {link: [q for q in questions if not q.endswith("AAAA")] for link, questions in asked.items()}


def changed(asked: Dict[str, List[str]], link: str, questions: List[str]) -> Dict[str, List[str]]:
    return dict(asked, **{link: questions})


@pytest.mark.parametrize("kind", ["http", "https", "socks5"])
def test_what_retail_is_asked_is_ok_for_every_kind(kind):
    assert e2e._why(kind, RETAIL, RETAIL) == []


def test_the_order_of_the_questions_does_not_matter():
    assert e2e._why("socks5", RETAIL, {link: list(reversed(q)) for link, q in RETAIL.items()}) == []


@pytest.mark.parametrize("link", e2e.LINKS)
def test_a_missing_https_record_is_red_for_the_link_that_lacks_it_and_says_so(link):
    ours = dict(RETAIL, **{link: [q for q in RETAIL[link] if not q.endswith("HTTPS")]})
    why = e2e._why("http", RETAIL, ours)
    assert len(why) == 1 and link in why[0] and "HTTPS" in why[0] and "was not asked" in why[0], why


def test_a_missing_address_is_red():
    why = e2e._why("https", RETAIL, changed(RETAIL, "https link", ["AAAA", "HTTPS"]))
    assert len(why) == 1 and "https link" in why[0] and "['A']" in why[0], why


@pytest.mark.parametrize("link", e2e.LINKS)
def test_nothing_asked_for_a_link_is_red_for_it(link):
    why = e2e._why("socks5", RETAIL, changed(RETAIL, link, []))
    assert len(why) == 1 and "nothing was asked for the %s" % link in why[0], why


def test_the_old_core_asks_nothing_for_any_link_and_every_link_is_red():
    why = e2e._why("socks5", RETAIL, {})
    assert len(why) == 3 and all("nothing was asked" in line for line in why), why
    assert len(e2e._why("http", RETAIL, {link: [] for link in e2e.LINKS})) == 3


def test_a_type_more_than_retail_is_red():
    why = e2e._why("https", RETAIL, changed(RETAIL, "dns-prefetch link", ["A", "AAAA", "HTTPS", "SVCB"]))
    assert len(why) == 1 and "dns-prefetch link" in why[0] and "SVCB" in why[0] and "retail never was" in why[0], why


def test_a_question_with_a_prefix_retail_never_had_is_red():
    why = e2e._why("http", RETAIL, changed(RETAIL, "https link", ["A", "AAAA", "HTTPS", "_443._https.HTTPS"]))
    assert len(why) == 1 and "_443._https.HTTPS" in why[0], why


@pytest.mark.parametrize("kind", ["http", "https", "socks5"])
def test_aaaa_not_asked_by_ours_where_retail_asks_it_is_red_for_every_link_and_says_so(kind):
    why = e2e._why(kind, RETAIL, less_aaaa(RETAIL))
    assert len(why) == 3, why
    assert all("was not asked ['AAAA']" in line and kind in line for line in why), why


def test_aaaa_missing_for_one_link_only_is_red_for_that_link_alone():
    why = e2e._why("socks5", RETAIL, changed(RETAIL, "http link", ["A", HTTPS_OF_A_PORT]))
    assert len(why) == 1 and "http link" in why[0] and "was not asked ['AAAA']" in why[0], why


def test_aaaa_asked_where_retail_was_not_asked_it_is_a_type_more():
    retail = less_aaaa(RETAIL)
    why = e2e._why("http", retail, changed(retail, "https link", ["A", "AAAA", "HTTPS"]))
    assert len(why) == 1 and "retail never was" in why[0] and "['AAAA']" in why[0], why


def test_a_missing_https_record_is_not_hidden_by_the_aaaa_that_is_asked():
    ours = changed(RETAIL, "https link", ["A", "AAAA"])
    why = e2e._why("http", RETAIL, ours)
    assert len(why) == 1 and "https link" in why[0] and "was not asked ['HTTPS']" in why[0], why


def test_a_link_that_is_fine_does_not_hide_one_that_is_not():
    why = e2e._why("https", RETAIL, changed(RETAIL, "http link", ["A", "AAAA"]))
    assert len(why) == 1 and "http link" in why[0] and HTTPS_OF_A_PORT in why[0], why


# ------------------------------------------------------------------------------------------------------------ the control
def test_retail_with_the_address_and_the_https_record_of_every_link_is_a_control():
    assert e2e._why_control(RETAIL) == []
    assert e2e._why_control(less_aaaa(RETAIL)) == []  # the control needs A and HTTPS; AAAA is judged on ours against what retail was asked


@pytest.mark.parametrize("link", e2e.LINKS)
def test_retail_without_the_https_record_of_a_link_breaks_the_control(link):
    asked = changed(RETAIL, link, [q for q in RETAIL[link] if not q.endswith("HTTPS")])
    why = e2e._why_control(asked)
    assert len(why) == 1 and link in why[0] and "no HTTPS question" in why[0], why


def test_retail_without_the_address_of_a_link_breaks_the_control():
    why = e2e._why_control(changed(RETAIL, "https link", ["AAAA", "HTTPS"]))
    assert len(why) == 1 and "https link" in why[0] and "no A question" in why[0], why


def test_retail_asked_nothing_breaks_the_control_for_every_link_and_both_types():
    assert len(e2e._why_control({})) == 6


# ------------------------------------------------------------------------------------------------------ what is read
def question(name: str, qtype: int) -> Any:
    return DohQuery(name, qtype, "direct")


def test_the_types_of_a_name_are_read_with_the_prefix_the_browser_put_before_it():
    name = "http1234.dns-timing.test"
    seen = [question(name, QTYPE_A), question(name, QTYPE_AAAA), question("_8123._https." + name, QTYPE_HTTPS), question(name, 99)]
    assert e2e._labels_of(seen, name) == {"A", "AAAA", HTTPS_OF_A_PORT, "99"}


def test_a_name_that_only_ends_like_another_is_not_that_name():
    name = "https1234.dns-timing.test"
    seen = [question("x" + name, QTYPE_A), question("other.dns-timing.test", QTYPE_A), question(name, QTYPE_HTTPS)]
    assert e2e._labels_of(seen, name) == {"HTTPS"}


def test_the_type_of_a_question_is_what_follows_the_last_dot():
    assert [e2e._type_of(q) for q in ("A", "AAAA", "HTTPS", HTTPS_OF_A_PORT)] == ["A", "AAAA", "HTTPS", "HTTPS"]


def test_what_retail_was_asked_is_the_union_of_its_rounds():
    rounds = [{"asked": {link: ["A"] for link in e2e.LINKS}}, {"asked": {link: ["A", "HTTPS"] for link in e2e.LINKS}}]
    assert e2e._union(rounds) == {link: ["A", "HTTPS"] for link in e2e.LINKS}
