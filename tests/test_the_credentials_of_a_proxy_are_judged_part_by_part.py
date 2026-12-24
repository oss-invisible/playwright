"""The judgement of the e2e of ``test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e.py`` is the one written there (no browser, no lab).

The e2e reads the records of a proxy that asks for credentials: for the birth (before the first ``MARK``) and each part of a visit (between two ``MARK`` records), the requests the proxy answered ``auth_failed`` (sent with no
``Proxy-Authorization``) at EVERY destination (any port, host or command), and, at the port of the site, the CONNECTs it served. Retail has a few at the start and none after. How many ours has in the START (the birth) is not compared: what is judged there is that no destination asked again after a request without credentials is left without them; in every part of the visit ours has
none where retail has none in every later part. A judge that looked at the first part only would pass a driver of tunnels that sends its CONNECTs with no credentials in every later part
(``test_a_judge_of_the_first_part_alone_passes_the_defect``), and a judge that counted the port of the site only, or left the birth out (the judge the e2e was before: ``site_port_parts_only``, ``site_port_with_birth_only``), would pass a
request without credentials to the DoH, to the echoes of the exit, to port 80 or to a service of the background in a later part (``test_a_request_without_credentials_to_another_destination_in_a_later_part_is_red_and_the_judges_of_the_site_port_pass_it``).

The exit of ours is discovered through the double and the verdict of ours holds that the question went through it and an echo answered it (``exit_problem``): the questions of the exit are CONNECTs to ports that are not the one of the
sites and come before the first ``MARK``, so they move no count of a part (``test_the_questions_of_the_exit_move_no_count_of_a_part``).

The retail arm is two launches of one profile and every failure of it is a ``BrokenControl`` (no browser here: a fake driver and a fake session stand for the retail browser, and a fake lab proxy records what reaches it).
"""
from __future__ import annotations

import contextlib
import json
import shutil
import socket
import types
from typing import Any, Dict, List

import pytest

import _proxy_lab
import test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e as e2e

pytestmark = pytest.mark.unit

PORT = 4433


def an_arm(unsigned: List[int], served: List[int] = None, problems: List[str] = None, birth: int = 0, birth_served: int = 0, elsewhere: List[int] = None, unnumbered: int = 0) -> Dict[str, Any]:
    """An arm as ``read_arm`` makes it: the vectors of the SEGMENTS parts at the port of the site (``unsigned``, ``served``) with the birth in front of them, ``all`` (the requests without credentials at every destination: the site's plus
    ``elsewhere``, one number for the birth and each part), and the records with no seq."""
    site_vector = [birth] + unsigned
    more = elsewhere or [0] * len(site_vector)
    return {"unsigned": site_vector, "served": [birth_served] + ([1] * len(unsigned) if served is None else served), "all": [a + b for a, b in zip(site_vector, more)], "where": [{} for _ in site_vector],
            "problems": problems or [], "never": [], "unnumbered": unnumbered}


RETAIL = an_arm([3, 0, 0, 0])


def first_part_only(ours: Dict[str, Any], retail: Dict[str, Any]) -> List[str]:
    """The judge the e2e must not be: the CONNECTs without credentials of the first part alone."""
    return ["part 1"] if ours["unsigned"][1] > retail["unsigned"][1] else []


# ------------------------------------------------------------------------------------------------------- ours
def test_ours_with_no_connect_without_credentials_in_any_part_is_green():
    assert e2e.ours_problems(an_arm([0, 0, 0, 0]), RETAIL) == []


@pytest.mark.parametrize("ours", [[3, 0, 0, 0], [1, 0, 0, 0], [2, 0, 0, 0]])
def test_ours_with_no_more_than_retail_at_the_start_and_none_after_is_green(ours):
    assert e2e.ours_problems(an_arm(ours), RETAIL) == []


@pytest.mark.parametrize("part", [2, 3, 4])
def test_a_connect_without_credentials_in_a_part_after_the_first_is_red_and_names_the_part(part):
    unsigned = [0, 0, 0, 0]
    unsigned[part - 1] = 1
    red = e2e.ours_problems(an_arm(unsigned), RETAIL)
    assert len(red) == 1 and red[0].startswith("part %d:" % part) and "retail sent 0" in red[0], red


def test_a_connect_without_credentials_in_every_part_is_red_in_every_part():
    red = e2e.ours_problems(an_arm([3, 1, 1, 1]), RETAIL)
    assert [line.split(":")[0] for line in red] == ["part 2", "part 3", "part 4"], red


def test_more_connects_without_credentials_than_retail_at_the_start_is_red():
    red = e2e.ours_problems(an_arm([4, 0, 0, 0]), RETAIL)
    assert len(red) == 1 and red[0].startswith("part 1:") and "retail sent 3" in red[0], red


def test_a_judge_of_the_first_part_alone_passes_the_defect():
    defect = an_arm([3, 1, 2, 1])
    assert first_part_only(defect, RETAIL) == [], "the first part alone sees nothing: ours has as many as retail there"
    assert e2e.ours_problems(defect, RETAIL) != [], "the judge of the e2e sees the later parts"


def test_a_part_with_no_connect_served_is_red_even_with_no_connect_without_credentials():
    red = e2e.ours_problems(an_arm([0, 0, 0, 0], served=[2, 1, 0, 1]), RETAIL)
    assert len(red) == 1 and red[0].startswith("part 3:") and "no CONNECT served" in red[0], red


def test_what_went_wrong_in_the_visit_of_ours_is_kept():
    red = e2e.ours_problems(an_arm([0, 0, 0, 0], problems=["part 2: the page x did not load"]), RETAIL)
    assert red == ["part 2: the page x did not load"], red


def test_ours_with_a_missing_mark_is_red_not_green():
    red = e2e.ours_problems(an_arm([0, 0, 0]), RETAIL)
    assert len(red) == 1 and "MARK" in red[0], red


def test_the_count_of_the_start_is_not_compared():
    assert e2e.ours_problems(an_arm([0, 0, 0, 0], birth=8), an_arm([0, 0, 0, 0], birth=3)) == []


def test_a_destination_asked_without_credentials_and_never_with_them_is_red_and_the_counter_is_not():
    ours = dict(an_arm([0, 0, 0, 0]), never=["a.test:443", e2e.COUNTER_DESTINATION])
    red = e2e.ours_problems(ours, RETAIL)
    assert red == ["asked without credentials and never after with them: a.test:443"], red
    assert e2e.ours_problems(dict(an_arm([0, 0, 0, 0]), never=[e2e.COUNTER_DESTINATION]), RETAIL) == []


def test_read_arm_names_the_destination_asked_again_and_never_with_the_credentials():
    records = [record("CONNECT", "auth_failed", 1, target="a.test"), record("CONNECT", "auth_failed", 2, target="a.test"), record("CONNECT", "auth_failed", 3, target="b.test"), record("CONNECT", "ok", 4, target="b.test")]
    assert e2e.read_arm(records, PORT, [])["never"] == ["a.test:%d" % PORT]


# ------------------------------------------------------------------------------------------------------- the control
def test_a_retail_run_that_was_asked_in_the_start_and_served_in_every_part_is_a_control():
    assert e2e.control_problems(RETAIL) == []


def test_a_retail_run_that_was_asked_only_at_the_birth_at_another_destination_and_served_in_every_part_is_a_control():
    """The retail of the run 50553578019: with the login saved it met the demand at the birth (3 CONNECTs of the remote settings answered ``auth_failed``) and sent the credentials from the first request, so none is left at the port of the site."""
    assert e2e.control_problems(an_arm([0, 0, 0, 0], served=[2, 2, 2, 2], elsewhere=[3, 0, 0, 0, 0])) == []


def test_a_retail_run_that_was_asked_only_in_a_part_after_the_first_is_a_broken_control():
    broken = e2e.control_problems(an_arm([0, 0, 0, 0], served=[2, 2, 2, 2], elsewhere=[0, 0, 2, 0, 0]))
    assert len(broken) == 1 and "start" in broken[0], broken


def test_retail_that_never_sent_the_credentials_to_a_destination_is_a_broken_control():
    broken = e2e.control_problems(dict(an_arm([3, 0, 0, 0]), never=["a.test:443"]))
    assert len(broken) == 1 and "a.test:443" in broken[0], broken


def test_retail_never_asked_for_the_credentials_is_a_broken_control():
    broken = e2e.control_problems(an_arm([0, 0, 0, 0]))
    assert len(broken) == 1 and "start" in broken[0], broken


def test_retail_with_a_part_that_had_no_tunnel_served_is_a_broken_control():
    broken = e2e.control_problems(an_arm([3, 0, 0, 0], served=[1, 1, 0, 1]))
    assert len(broken) == 1 and "part 3" in broken[0], broken


def test_retail_that_did_not_load_a_page_is_a_broken_control():
    assert e2e.control_problems(an_arm([3, 0, 0, 0], problems=["part 2: the page x did not load"])) == ["part 2: the page x did not load"]


def test_a_retail_run_with_a_missing_mark_is_a_broken_control():
    broken = e2e.control_problems(an_arm([3, 0, 0]))
    assert len(broken) == 1 and "MARK" in broken[0], broken


# ------------------------------------------------------------------------------------------------------- the records
def record(command: str, outcome: str, seq: Any = None, port: Any = PORT, **more: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {"command": command, "outcome": outcome, "port": port}
    if seq is not None:
        out["seq"] = seq
    out.update(more)
    return out


def mark(part: int, seq: int) -> Dict[str, Any]:
    return {"command": "MARK", "mark": e2e.mark_name(part), "seq": seq}


def test_the_records_are_counted_by_the_part_between_two_marks():
    records = [
        record("CONNECT", "auth_failed", 1),              # the birth: no part
        mark(1, 2), record("CONNECT", "auth_failed", 3), record("CONNECT", "auth_failed", 4), record("CONNECT", "ok", 5),
        mark(2, 6), record("CONNECT", "ok", 7),
        mark(3, 8), record("CONNECT", "auth_failed", 9), record("CONNECT", "ok", 10),
        mark(4, 11), record("CONNECT", "ok", 12), record("CONNECT", "auth_failed", 13),
    ]
    assert e2e.count_by_part(records, PORT, "auth_failed") == [2, 0, 1, 1]
    assert e2e.count_by_part(records, PORT, "ok") == [1, 1, 1, 1]


def test_the_order_of_the_lines_does_not_decide_the_part_the_seq_does():
    records = [mark(1, 2), record("CONNECT", "auth_failed", 3), mark(2, 4), record("CONNECT", "auth_failed", 5)]
    assert e2e.count_by_part(list(reversed(records)), PORT, "auth_failed") == [1, 1]


def test_only_a_connect_to_the_port_of_the_sites_is_counted():
    records = [mark(1, 1), record("CONNECT", "auth_failed", 2, port=PORT + 1), record("GET", "auth_failed", 3), record("CONNECT", "auth_failed", 4, port=None), record("CONNECT", "auth_failed", 5)]
    assert e2e.count_by_part(records, PORT, "auth_failed") == [1]


def test_a_refusal_of_http2_that_has_only_its_authority_is_counted_by_the_port_of_it():
    records = [mark(1, 1), record("CONNECT", "auth_failed", 2, port=None, form="h2", authority="site.test:%d" % PORT),
               record("CONNECT", "auth_failed", 3, port=None, form="h2", authority="site.test:%d" % (PORT + 1))]
    assert e2e.count_by_part(records, PORT, "auth_failed") == [1]


def test_a_record_with_no_seq_is_before_the_first_part_and_counts_for_none():
    records = [record("CONNECT", "auth_failed"), mark(1, 1), record("CONNECT", "ok", 2)]
    assert e2e.count_by_part(records, PORT, "auth_failed") == [0]
    assert e2e.count_by_part(records, PORT, "ok") == [1]


def test_one_number_for_each_mark_and_none_with_no_mark():
    assert e2e.count_by_part([record("CONNECT", "ok", 1)], PORT, "ok") == []
    assert e2e.count_by_part([mark(1, 1), mark(2, 2), mark(3, 3)], PORT, "ok") == [0, 0, 0]


# ------------------------------------------------------------------------------------------------------- the exit of ours
ECHO = 443


def asked(outcome: str = "ok", port: Any = ECHO, command: str = "CONNECT") -> Dict[str, Any]:
    return {"command": command, "outcome": outcome, "port": port}


def test_the_question_of_the_exit_that_went_through_the_proxy_and_was_answered_is_green():
    assert e2e.exit_problem([asked(), asked(port=80, outcome="refused_by_the_lab")], [{"service": "echo"}], []) is None


@pytest.mark.parametrize("proxy_records,echo_records", [
    ([], [{"service": "echo"}]),                                   # nothing asked through the proxy (the exit was declared, or asked another way)
    ([asked("auth_failed")], [{"service": "echo"}]),               # asked, and the proxy never served it
    ([asked(port=PORT)], [{"service": "echo"}]),                   # a CONNECT served, but not to the port of the echoes
    ([asked(command="GET")], [{"service": "echo"}]),               # not a CONNECT
    ([asked()], []),                                               # served by the proxy, and no echo recorded a question
])
def test_a_question_of_the_exit_that_did_not_go_through_the_proxy_or_got_no_answer_is_red(proxy_records, echo_records):
    red = e2e.exit_problem(proxy_records, echo_records, [])
    assert red is not None and "did not discover its exit" in red and "Where:" in red and "What:" in red and "How to fix:" in red, red


def test_the_red_of_the_exit_says_what_the_proxy_and_the_echoes_saw_and_why_the_echoes_could_not_serve():
    red = e2e.exit_problem([asked("auth_failed"), asked("auth_failed")], [], ["echoes: SSLError: certificate verify failed"])
    assert "2 CONNECT(s) to port 443" in red and "0 question(s)" in red and "certificate verify failed" in red and "auth_failed" in red, red


def test_the_exit_of_ours_is_one_more_red_of_ours_and_an_arm_with_no_exit_to_say_is_as_it_was():
    arm = an_arm([0, 0, 0, 0])
    assert e2e.ours_problems(arm, RETAIL) == []
    assert e2e.ours_problems(dict(arm, exit=None), RETAIL) == []
    red = e2e.ours_problems(dict(arm, exit="the exit was not asked"), RETAIL)
    assert red == ["the exit was not asked"], red


def test_the_questions_of_the_exit_move_no_count_of_a_part():
    """The probes of the exit are CONNECTs to the port of the echoes (443) and to port 80, written during the launch, before the first MARK and with no seq or a seq below it: the vectors of the parts count the port of the h2 site and nothing else
    (the ones the proxy answered ``auth_failed`` are requests at another destination: ``test_a_request_without_credentials_to_another_destination_in_a_later_part_is_red_and_the_judges_of_the_site_port_pass_it``)."""
    probes = [record("CONNECT", "ok", port=ECHO), record("CONNECT", "auth_failed", port=80), record("CONNECT", "ok", 1, port=ECHO), record("CONNECT", "refused_by_the_lab", 2, port=80)]
    visit = [mark(1, 3), record("CONNECT", "auth_failed", 4), record("CONNECT", "ok", 5), mark(2, 6), record("CONNECT", "ok", 7)]
    for outcome in ("auth_failed", "ok"):
        assert e2e.count_by_part(probes + visit, PORT, outcome) == e2e.count_by_part(visit, PORT, outcome)


# ------------------------------------------------------------------------------------------------------- the trust the core is given for the question of the exit
def test_the_core_is_given_the_authority_of_the_echoes_and_the_one_that_signed_the_proxy(tmp_path):
    echoes_pem, lab_pem = tmp_path / "echoes.pem", tmp_path / "lab.pem"
    echoes_pem.write_bytes(b"-----BEGIN CERTIFICATE-----\nECHOES\n-----END CERTIFICATE-----\n")
    lab_pem.write_bytes(b"-----BEGIN CERTIFICATE-----\nLAB\n-----END CERTIFICATE-----\n")

    class Ca:
        ca_pem = lab_pem

    class Lab:
        ca = Ca()

    class Echoes:
        bundle = echoes_pem

    folder = tmp_path / "trust"
    folder.mkdir()
    bundle = _proxy_lab._trust_of(folder, Echoes(), Lab())
    assert bundle.parent == folder
    text = bundle.read_text(encoding="ascii")
    assert text.count("-----BEGIN CERTIFICATE-----") == 2 and "ECHOES" in text and "LAB" in text, text
    assert text.index("ECHOES") < text.index("LAB") and "END CERTIFICATE-----\n-----BEGIN" in text, "each certificate on lines of its own: %r" % text


# ------------------------------------------------------------------------------------------------------- the start and the other destinations
DOH_HOST, DOH_PORT = "doh.gateway.test", 5353
ECHO_HOST = "echo.test"
AF, OK = "auth_failed", "ok"


def site(outcome: str) -> Dict[str, Any]:
    return {"command": "CONNECT", "outcome": outcome, "port": PORT, "target": "site.test"}


def to(host: str, port: int, outcome: str = AF, command: str = "CONNECT") -> Dict[str, Any]:
    return {"command": command, "outcome": outcome, "port": port, "target": host}


def numbered(birth: List[Dict[str, Any]], parts: List[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """The records of a proxy numbered from the birth (``number_records`` before the browser starts), a MARK before each part."""
    out: List[Dict[str, Any]] = []
    for number, one in enumerate(list(birth) + [x for n, part in enumerate(parts, 1) for x in [{"command": "MARK", "mark": e2e.mark_name(n)}] + part], 1):
        out.append(dict(one, seq=number))
    return out


RETAIL_RECORDS = numbered([], [[site(AF)] * 3 + [site(OK)]] + [[site(OK)]] * 3)
CLEAN_PARTS = [[site(OK)] for _ in range(4)]


def arm_of(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    return e2e.read_arm(records, PORT, [])


RETAIL_ARM = arm_of(RETAIL_RECORDS)


def site_port_parts_only(ours: List[Dict[str, Any]], retail: List[Dict[str, Any]]) -> List[str]:
    """The judge the e2e was: the CONNECTs without credentials at the port of the site, in the parts of the visit, and nothing else (the birth is left out)."""
    mine, theirs = e2e.count_by_part(ours, PORT, AF), e2e.count_by_part(retail, PORT, AF)
    return ["part %d" % n for n, (o, r) in enumerate(zip(mine, theirs), 1) if o > r]


def site_port_with_birth_only(ours: List[Dict[str, Any]], retail: List[Dict[str, Any]]) -> List[str]:
    """The judge the e2e must not be: the port of the site with the birth, and no other destination."""
    mine, theirs = e2e.count_with_birth(ours, PORT, AF), e2e.count_with_birth(retail, PORT, AF)
    return ["part %d" % n for n, (o, r) in enumerate(zip(mine, theirs)) if o > r]


OTHERS = [
    pytest.param(to(DOH_HOST, DOH_PORT), DOH_HOST + ":" + str(DOH_PORT), id="the DoH of the lab"),
    pytest.param(to(ECHO_HOST, 443), ECHO_HOST + ":443", id="the echo of the question of the exit"),
    pytest.param(to("example.test", 80), "example.test:80", id="port 80"),
    pytest.param(to("detectportal.firefox.com", 80, command="GET"), "detectportal.firefox.com:80", id="a request of the absolute form to port 80"),
    pytest.param(to("firefox.settings.services.mozilla.com", 443), "firefox.settings.services.mozilla.com:443", id="a service of the background"),
    pytest.param({"command": "CONNECT", "outcome": AF, "port": None, "form": "h2", "authority": "counter.test:443", "status": 407}, "counter.test:443", id="a refusal of http2 that has only its authority"),
]


@pytest.mark.parametrize("part", [2, 3, 4])
@pytest.mark.parametrize("extra,named", OTHERS)
def test_a_request_without_credentials_to_another_destination_in_a_later_part_is_red_and_the_judges_of_the_site_port_pass_it(extra, named, part):
    parts = [list(p) for p in CLEAN_PARTS]
    parts[part - 1].append(extra)
    records = numbered([], parts)
    assert site_port_parts_only(records, RETAIL_RECORDS) == [] and site_port_with_birth_only(records, RETAIL_RECORDS) == [], "the judges of the site port see nothing"
    red = e2e.ours_problems(arm_of(records), RETAIL_ARM)
    assert len(red) == 1 and red[0].startswith("part %d:" % part) and named in red[0] and "retail sent 0" in red[0], red


@pytest.mark.parametrize("extra,named", OTHERS)
def test_a_request_without_credentials_to_another_destination_at_the_birth_within_the_start_of_retail_is_green(extra, named):
    """Ours is challenged once at the birth at another destination: the count of the start is not compared, and a destination asked once is not one asked again and never with the credentials."""
    records = numbered([extra], CLEAN_PARTS)
    assert e2e.ours_problems(arm_of(records), RETAIL_ARM) == []


@pytest.mark.parametrize("extra,named", OTHERS[:3])
def test_a_destination_of_the_birth_asked_again_and_never_with_the_credentials_is_red_and_names_it(extra, named):
    records = numbered([extra] * 2, CLEAN_PARTS)
    red = e2e.ours_problems(arm_of(records), RETAIL_ARM)
    assert len(red) == 1 and "never after with them" in red[0] and named in red[0], red
    assert site_port_with_birth_only(records, RETAIL_RECORDS) == [], "the judge of the site port does not see them"


def test_a_later_part_where_retail_has_a_request_without_credentials_allows_as_many():
    retail = arm_of(numbered([], [[site(AF)] * 3 + [site(OK)], [site(OK)], [site(OK), to("bg.test", 80)], [site(OK)]]))
    assert e2e.ours_problems(arm_of(numbered([], [CLEAN_PARTS[0], CLEAN_PARTS[1], [site(OK), to("other.test", 443)], CLEAN_PARTS[3]])), retail) == []
    red = e2e.ours_problems(arm_of(numbered([], [CLEAN_PARTS[0], CLEAN_PARTS[1], [site(OK), to("other.test", 443), to("other.test", 80)], CLEAN_PARTS[3]])), retail)
    assert len(red) == 1 and red[0].startswith("part 3:") and "2 request(s)" in red[0] and "retail sent 1" in red[0], red


def test_the_birth_needs_no_connect_served_and_the_parts_do():
    assert e2e.ours_problems(an_arm([0, 0, 0, 0], birth_served=0), RETAIL) == []
    assert e2e.control_problems(an_arm([3, 0, 0, 0], birth_served=0)) == []


def test_the_birth_is_counted_with_its_own_number_and_the_parts_as_before():
    records = numbered([site(AF), site(AF), site(OK)], [[site(AF), site(OK)], [site(OK)], [site(AF)], [site(OK)]])
    assert e2e.count_with_birth(records, PORT, AF) == [2, 1, 0, 1, 0]
    assert e2e.count_with_birth(records, PORT, OK) == [1, 1, 1, 0, 1]
    assert e2e.count_by_part(records, PORT, AF) == [1, 0, 1, 0]


def test_the_requests_without_credentials_are_counted_at_every_destination_by_part_with_where_they_went():
    records = numbered([to(DOH_HOST, DOH_PORT), site(AF)], [[to("a.test", 80, command="GET"), site(OK)], [to("a.test", 80, outcome=OK)], [], [to("a.test", 80, command="GET")]])
    counts, where = e2e.everywhere_by_part(records, AF)
    assert counts == [2, 1, 0, 0, 1]
    assert where[0] == {"%s:%d" % (DOH_HOST, DOH_PORT): 1, "site.test:%d" % PORT: 1} and where[1] == {"a.test:80": 1} and where[2] == {} and where[4] == {"a.test:80": 1}
    assert e2e.read_arm(records, PORT, [])["all"] == counts


# ------------------------------------------------------------------------------------------------------- a record with no seq
def test_a_record_with_no_seq_is_a_red_of_the_lab_with_its_message_and_is_never_left_out():
    records = numbered([], CLEAN_PARTS)
    records.insert(0, to(DOH_HOST, DOH_PORT))               # the birth written before number_records was called: no seq
    ours = arm_of(records)
    assert ours["unnumbered"] == 1
    red = e2e.ours_problems(ours, RETAIL_ARM)
    assert len(red) == 1 and red[0].startswith("LAB RED, no finding about ours") and "1 record(s) with no seq" in red[0] and "number_records" in red[0] and "Where:" in red[0] and "How to fix:" in red[0], red
    assert site_port_parts_only(records, RETAIL_RECORDS) == [], "the judge of before saw nothing of it"


def test_a_retail_record_with_no_seq_is_a_broken_control():
    records = numbered([], [[site(AF)] * 3 + [site(OK)]] + [[site(OK)]] * 3)
    records.append({"command": "CONNECT", "outcome": OK, "port": PORT})
    broken = e2e.control_problems(arm_of(records))
    assert len(broken) == 1 and broken[0].startswith("LAB RED"), broken


def test_every_record_numbered_is_no_red_of_the_lab():
    assert e2e.lab_problem(RETAIL_ARM) is None and e2e.lab_problem(an_arm([0, 0, 0, 0])) is None


# ------------------------------------------------------------------------------------------------------- the destinations
def test_a_destination_is_the_authority_of_a_refusal_of_http2_or_host_and_port_or_the_command():
    assert e2e.destination({"command": "CONNECT", "authority": "Site.Test:443", "port": None}) == "site.test:443"
    assert e2e.destination({"command": "CONNECT", "target": "Doh.Test", "port": 5353}) == "doh.test:5353"
    assert e2e.destination({"command": "CONNECT", "target": None, "port": 443}) == "?:443"
    assert e2e.destination({"command": "AUTH"}) == "AUTH"


def test_the_message_of_ours_prints_the_vectors_at_the_site_and_at_every_destination_and_where_the_requests_went():
    text = e2e._vectors(arm_of(numbered([site(AF), to(DOH_HOST, DOH_PORT)], [[site(AF), site(OK)]] + [[site(OK)]] * 3)))
    assert "at the port of the site, without credentials: birth [1], parts [1, 0, 0, 0]" in text and "served: birth [0], parts [1, 1, 1, 1]" in text, text
    assert "at every destination, without credentials: birth [2], parts [1, 0, 0, 0]" in text, text
    assert "birth: %s:%d x1, site.test:%d x1" % (DOH_HOST, DOH_PORT, PORT) in text and "part 1: site.test:%d x1" % PORT in text, text


# ------------------------------------------------------------------------------------------------------- the launch of ours is numbered from the first record
def test_the_launch_proxy_of_ours_is_numbered_before_the_browser_starts(monkeypatch, tmp_path):
    seen: Dict[str, Any] = {}

    class Proxy:
        records: List[Dict[str, Any]] = []
        numbered = False

        def number_records(self) -> None:
            self.numbered = True

    proxy = Proxy()

    @contextlib.contextmanager
    def ours_tab(lab, kind, model, directory, **kwargs):
        if "routes" in kwargs:      # the judged launch; the first launch of the profile has no routes
            kwargs["routes"](proxy)          # ``_ours`` calls it with the launch proxy before the browser exists
            seen["numbered when the browser would start"] = proxy.numbered
        yield (lambda expression: None), (lambda: None), (lambda url: None), proxy

    @contextlib.contextmanager
    def echoes(lab):
        yield types.SimpleNamespace(hosts=frozenset({ECHO_HOST}), literals=frozenset({"203.0.113.9"}), records=[], failures=[])

    monkeypatch.setattr(e2e, "ours_tab", ours_tab)
    monkeypatch.setattr(e2e, "_echoes", echoes)
    monkeypatch.setattr(e2e, "_visit", lambda *args, **kwargs: [])
    lab = types.SimpleNamespace(h2_site=types.SimpleNamespace(port=PORT), page_url=lambda: "https://page.test/", doh=types.SimpleNamespace(port=DOH_PORT, arrivals=[], sent=[], cancelled_at=[]))
    e2e._ours_arm(lab, "http", None, tmp_path, [], [], [])
    assert seen == {"numbered when the browser would start": True}


# ------------------------------------------------------------------------------------------------------- the login of the proxy is saved the way Firefox 159 saves it
def test_the_login_of_the_proxy_is_added_with_the_promise_of_firefox_159_and_the_script_returns_it():
    assert "Services.logins.addLoginAsync(info).then(" in e2e.LOGIN_JS and "Services.logins.addLogin(" not in e2e.LOGIN_JS
    assert e2e.LOGIN_JS.index("return Services.logins.addLoginAsync") < e2e.LOGIN_JS.index("signon.autologin.proxy")


def test_the_port_of_the_echoes_is_the_one_the_lab_serves_them_on():
    import _dualstack_services

    assert e2e.ECHO_PORT == _dualstack_services.HTTPS_PORT


# ------------------------------------------------------------------------------------------------------- the retail arm: two launches of one profile, and every failure of it is a broken control
PROXY_PORT = 18080
ORIGIN = "moz-proxy://127.0.0.1:%d" % PROXY_PORT
A_DIALOG = "The proxy 127.0.0.1:%d is requesting a username and password. The site says: \u201clab\u201d" % PROXY_PORT
ALERT_OF_THE_PROXY = RuntimeError('unexpected alert open: Unexpected promptUserAndPass dialog detected. Performed handler "dismiss"')


class FakeProxy:
    """What the retail arm uses of ``LabProxy``: a port, the records, the numbering, the marks and the stop."""

    def __init__(self) -> None:
        self.port, self.records, self.marks, self.numbered, self.stopped = PROXY_PORT, [], [], False, False

    def number_records(self) -> None:
        self.numbered = True

    def mark(self, name: str) -> None:
        self.marks.append(name)

    def stop(self) -> None:
        self.stopped = True


class FakeRetailSession:
    """The part of ``CellRetailSession`` the arm uses: a clean quit, the directory of the profile, the prefs, and ``WebDriver:GetAlertText`` (an open dialog, or ``no such alert``)."""

    def __init__(self, directory, events: List[str], alert: Any) -> None:
        self.directory, self.events, self.alert = directory, events, alert

    def quit(self, seconds: float = 90.0) -> int:
        self.events.append("quit")
        return 0

    @property
    def profile_directory(self):
        return self.directory

    def profile_prefs(self) -> Dict[str, Any]:
        return {"network.proxy.type": 1}

    def call(self, context: str, command: str, params: Dict[str, Any]) -> Any:
        assert command == "WebDriver:GetAlertText", command
        if self.alert is None:
            raise RuntimeError("no such alert: no dialog is open")
        return {"value": self.alert}


class FakeRetail:
    """The retail browser of the arm: ``driver`` replaces ``_proxy_lab._retail_driver``. A launch is on the road to the lab proxy when its prefs name the port of the fake proxy; the failures are raised there (in the old arm, which has only
    that launch, they are raised where it visits), so the same fake judges the arm before and after its two launches. ``options``: ``goto``, ``script`` (what the browser raises), ``alert`` (the dialog still open when it is asked),
    ``launch`` (what the start of the road launch raises), ``logins`` (False: the first launch writes no ``logins.json``), ``saved`` (what the second launch finds), ``reaches`` (the first launch leaves a record at the proxy)."""

    def __init__(self, tmp_path, **options: Any) -> None:
        self.tmp_path, self.options, self.events, self.launches, self.proxy, self.login_args = tmp_path, options, [], [], FakeProxy(), None

    @contextlib.contextmanager
    def driver(self, lab: Any, native: bool = False, prefs: Any = None, profile_model: Any = None):
        on_road = (prefs or {}).get("network.proxy.http_port") == PROXY_PORT
        self.events.append("launch on the road" if on_road else "launch on a closed port")
        launch = {"prefs": dict(prefs or {}), "profile_model": profile_model, "model_has_login": bool(profile_model) and (profile_model / "logins.json").is_file(), "on_road": on_road}
        self.launches.append(launch)
        if on_road and self.options.get("launch"):
            raise self.options["launch"]
        directory = self.tmp_path / ("profile-%d" % len(self.launches))
        if profile_model is not None:
            shutil.copytree(profile_model, directory)
        else:
            directory.mkdir()
            (directory / "prefs.js").write_text('user_pref("network.proxy.type", 1);\n', encoding="utf-8")
            if self.options.get("logins", True):
                (directory / "logins.json").write_text('{"logins":[{"hostname":"%s"}]}' % ORIGIN, encoding="utf-8")
            if self.options.get("reaches"):
                self.proxy.records.append({"command": "CONNECT", "outcome": "auth_failed"})
        session = FakeRetailSession(directory, self.events, self.options.get("alert") if on_road else None)

        def script(source: str, args: Any = ()) -> Dict[str, Any]:
            self.events.append("save the login" if source is e2e.LOGIN_JS else "read the login")
            if source is e2e.LOGIN_JS:
                self.login_args = args
            if on_road and self.options.get("script"):
                raise self.options["script"]
            return {"autologinDefault": False, "autologin": True, "remember": True, "saved": self.options.get("saved", 1)}

        def goto(url: str) -> None:
            if on_road and self.options.get("goto"):
                raise self.options["goto"]

        def evaluate(expression: str) -> Any:
            """What the page answers the visit: the page of the lab is loaded, the preconnect is inserted, the fetch ends with an answer."""
            if expression == "typeof window.__visit":
                return "function"
            if "preconnect" in expression:
                return True
            if expression.startswith("window.__read("):
                return {"status": 200}
            return None

        yield types.SimpleNamespace(session=session, chrome=types.SimpleNamespace(script=script), goto=goto, eval=evaluate), (lambda: None)


def the_arm(monkeypatch, tmp_path, **options: Any):
    """``(retail, run)``: ``run()`` is ``_retail_arm`` for an HTTP proxy on a lab with the fake browser and the fake proxy; the visit itself is the real ``_visit`` unless a test replaces it."""
    retail = FakeRetail(tmp_path, **options)
    monkeypatch.setattr(e2e, "_retail_driver", retail.driver)
    monkeypatch.setattr(e2e, "_start_proxy", lambda lab, kind, name, **kwargs: retail.proxy)
    lab = types.SimpleNamespace(h2_site=types.SimpleNamespace(port=PORT), doh=None)
    return retail, lambda: e2e._retail_arm(lab, "http", ["https://top.test/"], ["https://third.test/x"], ["https://pre.test:%d/" % PORT])


def broken(run) -> str:
    with pytest.raises(e2e.BrokenControl) as seen:
        run()
    return str(seen.value)


@pytest.mark.parametrize("failure", [
    pytest.param(RuntimeError("timeout: Navigation timed out after 300000 ms"), id="a navigation that timed out (Linux, run 50549935938)"),
    pytest.param(TimeoutError("timed out"), id="the socket of Marionette timed out (Windows, run 50549935938)"),
    pytest.param(OSError("Marionette did not answer on port 1 in 120 s"), id="Marionette did not answer"),
    pytest.param(pytest.fail.Exception("the fetch of https://third.test/x did not end within 30 s"), id="a fetch that does not end"),
])
def test_a_failure_of_the_retail_visit_is_a_broken_control_that_names_it_never_the_bare_error(monkeypatch, tmp_path, failure):
    _, run = the_arm(monkeypatch, tmp_path, goto=failure)
    message = broken(run)
    assert message.startswith("BROKEN CONTROL, no finding about ours: retail Firefox 159 behind the http proxy that asks for credentials, " + e2e.SECOND_LAUNCH + ": "), message
    assert "%s: %s" % (type(failure).__name__, failure) in message, message
    assert e2e.DIALOG_OPENED not in message, "no dialog was open: the message must not blame one"


@pytest.mark.parametrize("failure", [RuntimeError("no such window"), OSError("closed")])
def test_a_failure_of_a_chrome_script_of_retail_is_a_broken_control(monkeypatch, tmp_path, failure):
    _, run = the_arm(monkeypatch, tmp_path, script=failure)
    assert "%s: %s" % (type(failure).__name__, failure) in broken(run)


@pytest.mark.parametrize("where", ["script", "goto"])
def test_the_authentication_dialog_of_the_proxy_that_opens_though_the_login_is_saved_is_a_broken_control_that_says_so(monkeypatch, tmp_path, where):
    _, run = the_arm(monkeypatch, tmp_path, **{where: ALERT_OF_THE_PROXY})
    message = broken(run)
    assert e2e.DIALOG_OPENED in message and "promptUserAndPass" in message and "TimeoutError" not in message, message


def test_a_timeout_with_the_authentication_dialog_of_the_proxy_still_open_says_so_with_the_text_of_the_dialog(monkeypatch, tmp_path):
    _, run = the_arm(monkeypatch, tmp_path, goto=RuntimeError("timeout: Navigation timed out after 300000 ms"), alert=A_DIALOG)
    message = broken(run)
    assert e2e.DIALOG_OPENED in message and "Navigation timed out" in message and A_DIALOG in message, message


def test_an_alert_that_is_not_the_one_of_the_proxy_is_not_named_so(monkeypatch, tmp_path):
    _, run = the_arm(monkeypatch, tmp_path, goto=RuntimeError('unexpected alert open: Unexpected alert dialog detected. Performed handler "dismiss"'), alert="A page says hello")
    message = broken(run)
    assert e2e.DIALOG_OPENED not in message and "Unexpected alert dialog" in message, message


@pytest.mark.parametrize("launch", [OSError("Marionette never wrote MarionetteActivePort in 120 s"), RuntimeError("the retail browser did not end")])
def test_a_retail_browser_that_does_not_start_is_a_broken_control(monkeypatch, tmp_path, launch):
    _, run = the_arm(monkeypatch, tmp_path, launch=launch)
    message = broken(run)
    assert "%s: %s" % (type(launch).__name__, launch) in message and message.startswith("BROKEN CONTROL, no finding about ours: retail Firefox 159"), message


def test_the_retail_arm_saves_the_login_on_a_closed_port_and_comes_back_on_the_same_profile_to_the_proxy_of_the_lab(monkeypatch, tmp_path):
    retail, run = the_arm(monkeypatch, tmp_path)
    monkeypatch.setattr(e2e, "_visit", lambda *args, **kwargs: [])
    arm = run()
    assert retail.events == ["launch on a closed port", "save the login", "quit", "launch on the road", "read the login"], retail.events
    first, second = retail.launches
    assert first["profile_model"] is None and second["profile_model"] is not None and second["model_has_login"], "the second launch is a copy of the profile the first one left, with its login"
    closed = first["prefs"]["network.proxy.http_port"]
    assert closed != PROXY_PORT and first["prefs"]["network.proxy.http"] == "127.0.0.1", "the road of the first launch is a port that is not the one of the lab proxy"
    assert second["prefs"]["network.proxy.http_port"] == PROXY_PORT and second["prefs"]["network.proxy.ssl_port"] == PROXY_PORT
    for launch in (first, second):
        assert launch["prefs"]["signon.autologin.proxy"] is True and launch["prefs"]["signon.rememberSignons"] is True
    assert retail.login_args == (ORIGIN, e2e.REALM, e2e.USER, e2e.PASSWORD), "the login is saved for the proxy of the lab, not for the closed port"
    assert retail.proxy.numbered and retail.proxy.stopped and arm["problems"] == []


def test_the_closed_port_refuses_every_connection():
    with e2e._closed_port() as port:
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", port), timeout=10).close()


@pytest.mark.parametrize("options,said", [
    pytest.param({"logins": False}, "logins.json", id="the first launch left no login in its profile"),
    pytest.param({"reaches": True}, "closed port", id="the first launch reached the proxy of the lab"),
    pytest.param({"saved": 0}, "found 0 login(s)", id="the second launch does not find the login"),
])
def test_a_first_launch_that_did_not_save_the_login_or_reached_the_proxy_is_a_broken_control(monkeypatch, tmp_path, options, said):
    _, run = the_arm(monkeypatch, tmp_path, **options)
    monkeypatch.setattr(e2e, "_visit", lambda *args, **kwargs: [])
    message = broken(run)
    assert message.startswith("BROKEN CONTROL, no finding about ours:") and said in message, message


def test_a_broken_control_of_the_arm_is_left_as_it_is_and_not_wrapped_again(monkeypatch, tmp_path):
    _, run = the_arm(monkeypatch, tmp_path, goto=e2e.BrokenControl("BROKEN CONTROL, no finding about ours: the page of retail did not load"))
    assert broken(run) == "BROKEN CONTROL, no finding about ours: the page of retail did not load"


# ------------------------------------------------------------------------------------------------------- the visit: a preconnect to a new name in every part, after the page loads and before the fetch
class RecordedVisit:
    """One ordered list of what the visit does to a browser: the marks of the proxy, the navigations and the expressions the page runs."""

    def __init__(self) -> None:
        self.calls: List[Any] = []

    def mark(self, name: str) -> None:
        self.calls.append(("mark", name))

    def goto(self, url: str) -> None:
        self.calls.append(("goto", url))

    def evaluate(self, expression: str) -> Any:
        self.calls.append(("eval", expression))
        if expression == "typeof window.__visit":
            return "function"
        if "preconnect" in expression:
            return True
        if expression.startswith("window.__read("):
            return {"status": 200}
        return None


def test_every_part_inserts_a_preconnect_to_its_own_new_name_after_the_page_loads_and_before_the_fetch():
    visit = RecordedVisit()
    tops = ["https://top%d.test:%d/" % (k, PORT) for k in range(e2e.SEGMENTS)]
    thirds = ["https://third%d.lab:%d/x" % (k, PORT) for k in range(e2e.SEGMENTS)]
    preconnects = ["https://pre%d.lab:%d/x" % (k, PORT) for k in range(e2e.SEGMENTS)]
    assert e2e._visit(visit.evaluate, lambda: None, visit.goto, visit, tops, thirds, preconnects) == []
    starts = [i for i, call in enumerate(visit.calls) if call[0] == "mark"]
    assert [visit.calls[i] for i in starts] == [("mark", e2e.mark_name(part)) for part in range(1, e2e.SEGMENTS + 1)]
    for part, start in enumerate(starts):
        end = starts[part + 1] if part + 1 < len(starts) else len(visit.calls)
        mine = visit.calls[start:end]
        head = [("mark", e2e.mark_name(part + 1)), ("goto", tops[part]), ("eval", "typeof window.__visit"),
                ("eval", e2e.PRECONNECT_JS % json.dumps("https://pre%d.lab:%d/" % (part, PORT))), ("eval", "window.__visit(%s)" % json.dumps(thirds[part]))]
        assert mine[:5] == head, "part %d: the mark, the page, the preconnect to the origin of preconnects[%d] and only then the fetch: %r" % (part + 1, part, mine[:5])
        assert all(call == ("eval", "window.__read(%s)" % json.dumps(thirds[part])) for call in mine[5:]) and len(mine) > 5, "part %d: after the fetch starts only its end is read: %r" % (part + 1, mine[5:])
    for call in visit.calls:
        if call[0] == "eval" and (call[1].startswith("window.__visit(") or call[1].startswith("window.__read(")):
            assert not any(name.split("/x")[0].split("//")[1] in call[1] for name in preconnects), "no request and no read names a preconnect: %r" % (call,)


def test_a_preconnect_the_page_did_not_insert_is_a_problem_of_the_part_and_the_fetch_still_runs():
    visit = RecordedVisit()
    evaluate = lambda expression: False if "preconnect" in expression else visit.evaluate(expression)       # noqa: E731
    problems = e2e._visit(evaluate, lambda: None, visit.goto, visit, ["https://top.test:%d/" % PORT], ["https://third.lab:%d/x" % PORT], ["https://pre.lab:%d/x" % PORT])
    assert problems == ["part 1: the page did not insert the preconnect to https://pre.lab:%d/" % PORT], problems
    assert ("eval", "window.__visit(%s)" % json.dumps("https://third.lab:%d/x" % PORT)) in visit.calls


class ALabThatNamesNewSites:
    """``Lab.new_url`` and ``Lab.new_top_level_url``: a new name at every call."""

    def __init__(self) -> None:
        self.h2_site = types.SimpleNamespace(port=PORT)
        self.made = 0

    def new_url(self, port: Any = None) -> str:
        self.made += 1
        return "https://n%d.lab.test:%d/x" % (self.made, port)

    def new_top_level_url(self) -> str:
        self.made += 1
        return "https://t%d.test:%d/" % (self.made, self.h2_site.port)


def test_the_names_of_the_preconnects_are_new_names_of_the_h2_site_that_no_third_party_fetch_asks_for():
    tops, thirds, preconnects = e2e.visit_names(ALabThatNamesNewSites())
    assert len(tops) == len(thirds) == len(preconnects) == e2e.SEGMENTS
    assert len(set(preconnects)) == e2e.SEGMENTS, preconnects
    assert not set(preconnects) & set(thirds) and not {e2e.origin_of(p) for p in preconnects} & {e2e.origin_of(t) for t in thirds + tops}, "a preconnect name is never a name the visit asks for"
    assert all(e2e.urlsplit(p).port == PORT for p in preconnects), "the preconnects are at the port of the h2 site, where the proxy serves a tunnel"
    assert e2e.origin_of("https://n7.lab.test:%d/x" % PORT) == "https://n7.lab.test:%d/" % PORT


# ------------------------------------------------------------------------------------------------------- the driver of retail: a profile that has run before, and the default as it was
class RecordedSession:
    made: List[Dict[str, Any]] = []

    def __init__(self, executable: str, prefs: Dict[str, Any], capabilities: Dict[str, Any], **kwargs: Any) -> None:
        self.made.append(dict(kwargs, prefs=prefs))

    def __enter__(self) -> "RecordedSession":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


class ALabThatWouldMakeTheTrustModel:
    def __init__(self, allowed: bool) -> None:
        self.allowed = allowed

    def trust_model(self) -> str:
        assert self.allowed, "the trust model was asked for a profile that already holds the files that trust the CA"
        return "the trust model"


def test_a_driver_of_retail_given_a_profile_that_has_run_does_not_copy_the_trust_model_over_it(monkeypatch, tmp_path):
    RecordedSession.made = []
    monkeypatch.setattr(_proxy_lab.cells, "CellRetailSession", RecordedSession)
    monkeypatch.setattr(_proxy_lab.retail, "retail_executable", lambda: "firefox")
    with _proxy_lab._retail_driver(ALabThatWouldMakeTheTrustModel(False), native=True, profile_model=tmp_path):
        pass
    with _proxy_lab._retail_driver(ALabThatWouldMakeTheTrustModel(True), native=True):
        pass
    given, default = RecordedSession.made
    assert given["profile_model"] == tmp_path and "trust_model" not in given and given["marionette_recommended"] is True
    assert default["trust_model"] == "the trust model" and "profile_model" not in default, "the callers that pass no profile are given the launch they always got"


def test_the_retail_arm_has_the_connectivity_and_captive_portal_checks_on_as_a_user_has_them():
    """The control of a user's Firefox has both checks on (``firefox.js:1492``, ``all.js:3261``): the prefs the retail arm is launched with (``RETAIL_PREFS`` of the lab, then ``_road_prefs``, in ``_retail_driver``'s order) end on true."""
    for kind in ("http", "https"):
        for port in (1, 4433):
            given = dict(_proxy_lab.RETAIL_PREFS, **e2e._road_prefs(kind, port))
            assert given["network.captive-portal-service.enabled"] is True and given["network.connectivity-service.enabled"] is True
