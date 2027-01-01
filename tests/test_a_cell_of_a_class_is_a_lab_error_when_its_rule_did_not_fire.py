"""A cell of a class of proxies that is green proves something only if the rule of its double fired: when it did not fire in a leg that was due, that is an error of the laboratory, never a finding.

* The verification (``_dualstack_matrix.verify_class_rule_fired``, the third row of ``OUTCOME_VERIFICATIONS``): for each leg (ours, retail) of a cell whose road has a class that the registry holds and has written, the module of the
  class says whether the rule fired in the records of that leg. A due leg where it did not is a ``lab error`` in ``reference_problems``; a leg declared without the request (``LEGS_WITHOUT_THE_REQUEST``) where the rule did fire
  is a lab error too (the declaration is false); a cell with no class, a class whose module is outside the registry, and a leg declared and not fired say nothing. The records the module is given are those of the road of the cell.
* ``rule_fired`` of each of the five modules (the connect that waits five seconds, the CONNECT left unanswered, reply 4 late, 522 late, 525 late), on records written by ``Proxy._record`` itself, as the process of the doubles
  writes them: one case where the rule fired and one where it did not, for the leg that is due.
* The waits of the five modules are the median of the field of the catalogue they cite, rounded half up.

* The second rule of reply 4 (the class ``socks-reply-4-to-every-name-but-the-document``, the cell ``socks5-reply4-every-name-but-the-document-names-only``): which names its double answers with reply 4 and which it tunnels, the
  cell in the catalogue with its retail through the same double and no expectation declared, the precondition of its leg of ours (a refusal of the name of the DoH) and the readings of its two legs.

No test waits for a time, reads a clock or asserts a number of seconds as a duration.
"""
from __future__ import annotations

import inspect
import math
import sys
import types
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

import _dualstack_matrix as m
import _dualstack_proxies as px
import _doh_servers as doh
import _proxy_class_522_late as late522
import _proxy_class_connect_5s as connect5s
import _proxy_class_http525 as http525
import _proxy_class_reply4_late as reply4
import _proxy_class_unanswered as unanswered
import _proxy_classes as pc
from test_proxy_classes import decisions, running

pytestmark = pytest.mark.unit

FAKE_MODULE, FAKE_CLASS, FAKE_CELL = "_proxy_class_fake_for_the_test", "a-fake-class", "a-fake-cell"
ROAD = m.road(px.HTTP, px.V4, klass=FAKE_CLASS)
OTHER_ROAD = m.road(px.SOCKS5, px.V4, px.UDP_NONE, klass=FAKE_CLASS)
MODULES = (connect5s, unanswered, reply4, late522, http525)


def write(records: List[Dict[str, Any]], command: str, outcome: str, proxy_kind: str = px.HTTP, name: str = "a-road", **fields: Any) -> None:
    """A record as ``Proxy._record`` writes it (the same function, so the keys and the order are the proxy's); ``kind`` among the fields is the kind of the target."""
    config = px.ProxyConfig(name=name, kind=proxy_kind, host="127.0.0.1")
    px.Proxy._record(types.SimpleNamespace(log=records.append, config=config), command, outcome, **fields)


def connect(records: List[Dict[str, Any]], outcome: str = px.OK, target: str = "dual.test", port: int = 443, kind: str = px.KIND_NAME, proxy_kind: str = px.HTTP, **fields: Any) -> None:
    write(records, "CONNECT", outcome, proxy_kind, kind=kind, target=target, port=port, order=1, **fields)


CELL = types.SimpleNamespace(id=FAKE_CELL, road=ROAD)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verification
class Module:
    """A module of a class as the verification reads it: ``rule_fired`` records what it was given and answers from ``answers`` (leg -> text or None)."""

    def __init__(self, answers: Dict[str, Optional[str]], legs: Optional[Dict[str, Dict[str, str]]] = None) -> None:
        self.calls: List[Any] = []
        self.answers = answers
        if legs is not None:
            self.LEGS_WITHOUT_THE_REQUEST = legs

    def rule_fired(self, cell: Any, leg: str, records: List[Dict[str, Any]]) -> Optional[str]:
        self.calls.append((cell, leg, list(records)))
        return self.answers[leg]


@pytest.fixture
def registered(monkeypatch):
    """The registry holds one class with a module of the test; ``install(module)`` puts the module where ``load_module`` finds it."""
    monkeypatch.setattr(pc, "CLASSES", {FAKE_CLASS: pc.ClassEntry(FAKE_CLASS, module=FAKE_MODULE)})

    def install(module: Any) -> Any:
        monkeypatch.setitem(sys.modules, FAKE_MODULE, module)
        return module

    return install


def verify(cell: Any, ours: List[Dict[str, Any]], retail: List[Dict[str, Any]]) -> List[str]:
    result = m.CellResult(cell.id, [])
    m.verify_class_rule_fired(cell, types.SimpleNamespace(proxy_log=ours), types.SimpleNamespace(proxy_log=retail), object(), result)
    assert result.differences == [], "a rule that did not fire is a lab error, never a finding about ours"
    return result.reference_problems


def test_the_verification_is_the_third_row_of_the_verifications_of_an_outcome_and_has_their_signature():
    assert m.OUTCOME_VERIFICATIONS[2] == ("_dualstack_matrix", "verify_class_rule_fired") and len(set(m.OUTCOME_VERIFICATIONS)) == len(m.OUTCOME_VERIFICATIONS)
    rows = m.outcome_verifications()
    assert rows[2][1] is m.verify_class_rule_fired
    assert list(inspect.signature(m.verify_class_rule_fired).parameters) == ["cell", "ours", "outcome_run", "ports", "result"]


def test_a_cell_whose_rule_fired_in_both_legs_has_no_lab_error(registered):
    module = registered(Module({"ours": None, "retail": None}))
    assert verify(CELL, [], []) == []
    assert [call[1] for call in module.calls] == ["ours", "retail"]


@pytest.mark.parametrize("leg", ["ours", "retail"])
def test_a_leg_that_is_due_and_whose_rule_did_not_fire_is_a_lab_error_that_names_the_leg_the_cell_and_what_was_missing(registered, leg):
    answers: Dict[str, Optional[str]] = {"ours": None, "retail": None}
    answers[leg] = "no CONNECT was held"
    registered(Module(answers))
    problems = verify(CELL, [], [])
    assert len(problems) == 1 and problems[0].startswith("lab error: ")
    assert FAKE_CLASS in problems[0] and FAKE_CELL in problems[0] and "leg " + leg in problems[0] and "no CONNECT was held" in problems[0]


def test_a_leg_declared_without_the_request_whose_rule_did_not_fire_says_nothing_and_one_whose_rule_fired_is_a_lab_error(registered):
    registered(Module({"ours": "missing", "retail": None}, {FAKE_CELL: {"ours": "ours sends the address, the rule is by name"}}))
    assert verify(CELL, [], []) == []
    registered(Module({"ours": None, "retail": None}, {FAKE_CELL: {"ours": "ours sends the address, the rule is by name"}}))
    problems = verify(CELL, [], [])
    assert len(problems) == 1 and problems[0].startswith("lab error: ") and "declared without the request" in problems[0] and "ours sends the address, the rule is by name" in problems[0]
    assert "leg ours" in problems[0] and FAKE_CELL in problems[0]


def test_a_declaration_for_another_cell_does_not_excuse_this_one(registered):
    registered(Module({"ours": "missing", "retail": None}, {"another-cell": {"ours": "why"}}))
    problems = verify(CELL, [], [])
    assert len(problems) == 1 and "missing" in problems[0]


def test_a_cell_with_no_class_is_not_read(registered):
    module = registered(Module({"ours": "missing", "retail": "missing"}))
    assert verify(types.SimpleNamespace(id="a-plain-cell", road=m.road(px.HTTP, px.V4)), [], []) == []
    assert verify(types.SimpleNamespace(id="a-direct-cell", road=None), [], []) == []
    assert module.calls == []


def test_a_class_whose_module_the_registry_does_not_hold_is_not_read(registered):
    module = registered(Module({"ours": "missing", "retail": "missing"}))
    pc.CLASSES.clear()
    assert verify(CELL, [], []) == []
    pc.CLASSES.update({FAKE_CLASS: pc.ClassEntry(FAKE_CLASS, module=FAKE_MODULE, pending=True, note="not written yet")})
    assert verify(CELL, [], []) == []
    assert module.calls == []


def test_the_module_is_given_the_records_of_the_road_of_the_cell_in_each_leg_and_no_other(registered):
    module = registered(Module({"ours": None, "retail": None}))
    ours: List[Dict[str, Any]] = []
    retail: List[Dict[str, Any]] = []
    connect(ours, name=ROAD.name)
    connect(ours, name=OTHER_ROAD.name, target="elsewhere.test")
    connect(retail, name=ROAD.name, target="retail.test")
    write(retail, px.MARK, px.MARKED, name=OTHER_ROAD.name, seq=3)
    assert verify(CELL, ours, retail) == []
    (_c1, leg1, given_ours), (_c2, leg2, given_retail) = module.calls
    assert (leg1, leg2) == ("ours", "retail")
    assert [r["target"] for r in given_ours] == ["dual.test"] and [r["target"] for r in given_retail] == ["retail.test"]
    assert all(r["proxy"] == ROAD.name for r in given_ours + given_retail)


@pytest.mark.parametrize("answer", [None, "no CONNECT was held"])
def test_a_leg_that_owes_nothing_says_nothing_whether_its_rule_fired_or_not(registered, answer):
    module = Module({"ours": answer, "retail": None})
    module.LEGS_NOT_OWED = {FAKE_CELL: {"ours": "ours asks the name only when its DoH has no answer"}}
    registered(module)
    assert verify(CELL, [], []) == []


def test_a_module_that_is_written_and_has_no_rule_fired_is_a_lab_error_that_names_it(registered):
    registered(types.ModuleType(FAKE_MODULE))
    problems = verify(CELL, [], [])
    assert len(problems) == 1 and problems[0].startswith("lab error: ") and FAKE_MODULE in problems[0] and "rule_fired" in problems[0]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the five modules
@pytest.mark.parametrize("module", MODULES, ids=lambda module: module.__name__)
def test_a_module_has_rule_fired_and_its_declarations_name_cells_of_its_own_and_legs_that_exist(module):
    assert list(inspect.signature(module.rule_fired).parameters) == ["cell", "leg", "records"]
    ids = {cell.id for cell in module.cells()}
    for cell_id, legs in getattr(module, "LEGS_WITHOUT_THE_REQUEST", {}).items():
        assert cell_id in ids, "%s declares legs of a cell that is not its own: %s" % (module.__name__, cell_id)
        assert legs and set(legs) <= {"ours", "retail"}
        assert all(isinstance(why, str) and why.strip() for why in legs.values())
        assert set(legs) != {"ours", "retail"}, "a cell with no leg that sends the request proves nothing"


@pytest.mark.parametrize("module", MODULES, ids=lambda module: module.__name__)
def test_a_module_that_has_no_record_of_its_rule_says_what_was_missing_and_for_which_leg_and_cell(module):
    texts = [module.rule_fired(types.SimpleNamespace(id="a-cell"), leg, []) for leg in ("ours", "retail")]
    assert all(isinstance(text, str) and "a-cell" in text for text in texts)
    assert "ours" in texts[0] and "retail" in texts[1]


# The wait of each module is the median of a field of the catalogue (``classes/<id>.json``), a whole number of milliseconds, and a median that ends in .5 is rounded half up.
WAITS = (
    (connect5s, "ACCEPT_AFTER_MS", "accepts-connect-after-about-five-seconds", "response.slow_accept_ms.median", 5391),
    (reply4, "REPLY_AFTER_MS", "socks-reply-4-after-three-seconds-to-connect-by-name", "response.refuses.after_ms.median", 3029.5),
    (late522, "REPLY_AFTER_MS", "http-522-after-three-seconds-to-connect-by-name", "response.refuses.after_ms.median", 3051),
    (http525, "REFUSE_AFTER_MS", "http-525-after-about-ten-seconds", "response.answers.after_ms.median", 10341),
    (http525, "V6_AFTER_MS", "http-525-after-about-ten-seconds", 'response.ipv6_family_in_all_sessions["400"].ms.median', 3245.5),
    (http525, "FIRST_OK_AFTER_MS", "http-525-after-about-ten-seconds", "response.same_session_others[0].after_ms", 2181),
    (http525, "SECOND_OK_AFTER_MS", "http-525-after-about-ten-seconds", "response.same_session_others[1].after_ms", 8223),
)


@pytest.mark.parametrize("module, name, klass, field, median", WAITS, ids=lambda value: value if isinstance(value, str) and value.endswith("_MS") else None)
def test_a_wait_of_a_double_is_the_median_of_the_field_it_cites_rounded_half_up(module, name, klass, field, median):
    assert getattr(module, name) == math.floor(median + 0.5)
    source = inspect.getsource(module)
    assert klass in source and field in source, "the constant %s of %s names the entry and the field of the catalogue it comes from" % (name, module.__name__)


# ---------------------------------------------------------------------------------------------------------------------------------------------- connect_5s
def test_the_connect_that_waits_fired_when_a_connect_was_accepted_late_or_the_client_left_during_the_wait():
    cell = types.SimpleNamespace(id="connect-5s-doh")
    late, gone, quick, other_wait = [], [], [], []
    connect(late, delay_ms=connect5s.ACCEPT_AFTER_MS, seq=1, form="connect")
    connect(gone, px.CLIENT_GONE, target="doh.gateway.test")
    connect(quick, seq=1, form="connect")
    connect(other_wait, delay_ms=connect5s.ACCEPT_AFTER_MS - 1)
    write(quick, "GET", px.OK, kind=px.KIND_NAME, target="dual.test", port=80, form="absolute", delay_ms=connect5s.ACCEPT_AFTER_MS)
    assert connect5s.rule_fired(cell, "retail", late) is None
    assert connect5s.rule_fired(cell, "ours", gone) is None
    for records in (quick, other_wait, []):
        text = connect5s.rule_fired(cell, "retail", records)
        assert text is not None and "retail" in text and "connect-5s-doh" in text


# ---------------------------------------------------------------------------------------------------------------------------------------------- unanswered
def test_the_connect_left_unanswered_fired_when_a_connect_to_a_port_outside_443_and_80_was_held_and_not_when_only_those_ports_or_the_greeting_were():
    cell = types.SimpleNamespace(id="unanswered-socks5")
    page_port = 43315
    held_page, held_page_by_address, only_request_ports, greeting, served = [], [], [], [], []
    connect(held_page, px.HELD, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, port=page_port)
    connect(held_page_by_address, px.HELD, proxy_kind=px.SOCKS5, atyp=px.ATYP_V6, kind=px.KIND_LIT6, target="2001:db8:651::65", port=page_port)
    connect(only_request_ports, px.HELD, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, port=443)
    connect(only_request_ports, px.HELD, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, port=80)
    write(greeting, "AUTH", px.HELD, px.SOCKS5, order=2)
    connect(served, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, port=page_port)
    connect(served, px.CLIENT_GONE, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, port=page_port)
    assert unanswered.rule_fired(cell, "ours", held_page) is None and unanswered.rule_fired(cell, "retail", held_page_by_address) is None
    for records in (only_request_ports, greeting, served, []):
        text = unanswered.rule_fired(cell, "ours", records)
        assert text is not None and "ours" in text and "unanswered-socks5" in text
    assert page_port not in unanswered.REQUEST_PORTS and unanswered.REQUEST_PORTS == (443, 80)


# ---------------------------------------------------------------------------------------------------------------------------------------------- reply 4
def test_reply_4_late_fired_when_a_connect_was_answered_4_after_the_wait_or_a_name_that_fails_was_left_during_it(monkeypatch):
    monkeypatch.setattr(reply4, "_mozilla_hosts", lambda: ("settings.mozilla.test",))
    monkeypatch.setattr(reply4, "_core_start_names", lambda: ("echo.lab.test",))
    cell = types.SimpleNamespace(id="socks5-reply4-late-by-name-names-only")
    answered, gone_mozilla, gone_echo = [], [], []
    connect(answered, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="settings.mozilla.test", code=reply4.REPLY_CODE, delay_ms=reply4.REPLY_AFTER_MS)
    connect(gone_mozilla, px.CLIENT_GONE, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="settings.mozilla.test")
    connect(gone_echo, px.CLIENT_GONE, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="echo.lab.test")
    assert reply4.rule_fired(cell, "retail", answered) is None
    assert reply4.rule_fired(cell, "ours", gone_mozilla) is None
    assert reply4.rule_fired(cell, "ours", gone_echo) is None
    other_code, other_wait, page, literal, tunnelled = [], [], [], [], []
    connect(other_code, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, code=2, delay_ms=reply4.REPLY_AFTER_MS)
    connect(other_wait, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, code=reply4.REPLY_CODE, delay_ms=0)
    connect(page, px.CLIENT_GONE, proxy_kind=px.SOCKS5, target="dual.test")
    connect(literal, px.CLIENT_GONE, proxy_kind=px.SOCKS5, kind=px.KIND_LIT4, target="198.51.100.9", atyp=px.ATYP_V4)
    connect(tunnelled, px.OK, proxy_kind=px.SOCKS5, target="settings.mozilla.test")
    for records in (other_code, other_wait, page, literal, tunnelled, []):
        text = reply4.rule_fired(cell, "ours", records)
        assert text is not None and "ours" in text and cell.id in text


def test_no_cell_of_reply_4_declares_a_leg_without_the_request_because_ours_asks_its_exit_by_name_on_the_road_of_addresses_too(monkeypatch):
    """Run 50514651613, ``proxies-px-log`` of the road of the class (job 155866680603, pair 4, part 7): the leg of ours of ``socks5-reply4-late-by-name`` (the road that takes addresses) has the core's exit measurement by
    literals (CONNECT 1.0.0.1, 1.1.1.1, 162.159.36.1: ok; the IPv6 literals: family_not_allowed) and by names: ``api.ipify.org`` answered 4 after 3030 ms (``scripted_reply``, ports 443 and 80), ``api6.ipify.org`` left by the core
    during the wait (``client_gone``, ports 443 and 80), ``ipv6.icanhazip.com`` and the other names served or ``no_address``. The rule fired in ours, so the declaration that said it did not was false and the leg is due."""
    monkeypatch.setattr(reply4, "_mozilla_hosts", lambda: ("settings.mozilla.test",))
    monkeypatch.setattr(reply4, "_core_start_names", lambda: ("api.ipify.org", "api6.ipify.org"))
    assert reply4.LEGS_WITHOUT_THE_REQUEST == {}
    assert {cell.id for cell in reply4.cells()} == {"socks5-reply4-late-by-name", "socks5-reply4-late-by-name-names-only", "socks5-reply4-every-name-but-the-document-names-only"}
    cell = types.SimpleNamespace(id="socks5-reply4-late-by-name")
    ours: List[Dict[str, Any]] = []
    connect(ours, px.OK, proxy_kind=px.SOCKS5, kind=px.KIND_LIT4, target="1.0.0.1", atyp=px.ATYP_V4, family=4)
    connect(ours, px.FAMILY_NOT_ALLOWED, proxy_kind=px.SOCKS5, kind=px.KIND_LIT6, target="2606:4700:4700::1111", atyp=px.ATYP_V6)
    connect(ours, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="ipv4.icanhazip.com", family=4)
    connect(ours, px.NO_ADDRESS, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="ipv6.icanhazip.com")
    assert reply4.rule_fired(cell, "ours", ours) is not None
    connect(ours, px.CLIENT_GONE, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="api6.ipify.org")
    connect(ours, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="api.ipify.org", code=reply4.REPLY_CODE, delay_ms=reply4.REPLY_AFTER_MS)
    assert reply4.rule_fired(cell, "ours", ours) is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- reply 4 to every name but the document
EVERY_NAME_CLASS = "socks-reply-4-to-every-name-but-the-document"
EVERY_NAME_CELL = "socks5-reply4-every-name-but-the-document-names-only"
START_NAMES = ("echo-a.lab.test", "echo-b.lab.test")
OTHER_NAME = "somewhere.example.test"
ANSWERED = px.reply_after(reply4.REPLY_CODE, reply4.REPLY_AFTER_MS)      # the answer of the first rule, with no number of its own


def the_cell_of_every_name() -> Any:
    """The cell of the second rule as the catalogue of the matrix holds it; its absence is the assertion every test of the section starts with."""
    found = [cell for cell in m.cells_catalogue() if cell.id == EVERY_NAME_CELL]
    assert len(found) == 1, "the catalogue of cells of the matrix has no cell %s (the variant of reply 4 that fails every name but the document)" % EVERY_NAME_CELL
    assert EVERY_NAME_CLASS in pc.CLASSES, "the registry of the classes has no class %s" % EVERY_NAME_CLASS
    return found[0]


@pytest.fixture
def start_names(monkeypatch):
    """The names the core asks at its start are fixed; the hosts of Mozilla are the lab's own."""
    monkeypatch.setattr(reply4, "_core_start_names", lambda: START_NAMES)
    return START_NAMES


def test_the_cell_of_every_name_is_in_the_catalogue_on_a_road_of_names_only_with_retail_through_the_same_double_and_no_expectation(start_names):
    cell = the_cell_of_every_name()
    road = cell.road
    assert (road.kind, road.policy, road.udp, road.names_only, road.klass, road.by_name) == (px.SOCKS5, px.V4, px.UDP_NONE, True, EVERY_NAME_CLASS, False)
    assert cell.workload == "dual-only" and cell.checks == ("exit-asked",) and cell.unreachable == () and not cell.refusal
    assert cell.ref_outcome == m.retail_through("dual-only", road), "retail loads through the same double: the outcome is what is judged"
    assert m.WORKLOADS[cell.workload]["destinations"] == ["dual"] and px.lab.NAMES["dual"] == "dual.test"
    assert cell.id in {c.id for c in reply4.cells()} and road.name not in {c.road.name for c in m.cells_catalogue() if c.id != cell.id and c.road is not None}, "the road, so the double, is the cell's own"
    assert [c.id for c in m.cells_catalogue() if c.road is not None and c.road.klass == EVERY_NAME_CLASS] == [EVERY_NAME_CELL], "only the road of names has the variant: on the road of addresses the DoH goes by address and the rule would not fire"
    assert pc.CLASSES[EVERY_NAME_CLASS].module == "_proxy_class_reply4_late" and not pc.CLASSES[EVERY_NAME_CLASS].path and pc.proxy_class(EVERY_NAME_CLASS) is reply4.PROXY
    assert EVERY_NAME_CLASS in pc.CLASSES_OF_THE_DECLARED_LIST and pc.CLASSES[EVERY_NAME_CLASS].declared_list == "engine-doh-tunnel" and not pc.CLASSES[EVERY_NAME_CLASS].sometimes, "a class of the declared list, never presented as a class seen"
    assert getattr(reply4, "LEGS_WITHOUT_THE_REQUEST", {}) == {}, "no leg is declared without the request"
    assert not [e for e in m.read_known()["differences"] if e["cell"] == cell.id], "no difference and no expectation is declared for the cell: if ours does not load where retail loads, the cell is red"
    assert EVERY_NAME_CELL not in (Path(m.__file__).resolve().parent.parent / "ci" / "differences-have-a-stock-test.json").read_text(encoding="utf-8"), "and no test of stock stands for a difference of the cell"


def test_the_double_of_the_second_rule_answers_reply_4_to_every_name_but_the_document_and_the_start_of_the_core(start_names):
    the_cell_of_every_name()
    mozilla = reply4._mozilla_hosts()[0]
    sequence = [(doh.DOH_HOST, 443, None), (doh.DOH_HOST.upper() + ".", 443, None), (mozilla, 443, None), (OTHER_NAME, 80, None), ("dual.test", 443, None), ("DUAL.test.", 8443, None),
                (START_NAMES[0], 443, None), (START_NAMES[1], 80, None), (doh.DOH_BOOTSTRAP, 443, 4)]
    with running(pc.proxy_class(EVERY_NAME_CLASS), px.SOCKS5, udp=px.UDP_NONE, names_only=True, klass=EVERY_NAME_CLASS) as (proxy, _records):
        answers = decisions(proxy, sequence)
    assert answers[:4] == [ANSWERED] * 4, "the name of the DoH (in any case, with a dot), a host of Mozilla and any other name get reply 4 after the wait of the class"
    assert answers[4:] == [px.SERVE_NOW] * 5, "the document (any port), the names of the start of the core and an address are tunnelled at once"


def test_the_first_rule_keeps_its_own_names_and_serves_the_name_of_the_doh(start_names):
    the_cell_of_every_name()
    klass = reply4.KLASS
    mozilla = reply4._mozilla_hosts()[0]
    with running(pc.proxy_class(klass), px.SOCKS5, udp=px.UDP_NONE, names_only=True, klass=klass) as (proxy, _records):
        answers = decisions(proxy, [(mozilla, 443, None), (START_NAMES[0], 443, None), (doh.DOH_HOST, 443, None), (OTHER_NAME, 443, None), ("dual.test", 443, None)])
    assert answers == [ANSWERED, ANSWERED, px.SERVE_NOW, px.SERVE_NOW, px.SERVE_NOW], "the class of the first rule is what it was: Mozilla and the start of the core fail, the name of the DoH does not"
    assert reply4.RULES == {klass: reply4.fails_by_name, EVERY_NAME_CLASS: reply4.fails_every_name_but_the_document}


def refusal(records: List[Dict[str, Any]], target: str, seq: int, outcome: str = px.SCRIPTED_REPLY, name: str = "a-road") -> None:
    extra = dict(code=reply4.REPLY_CODE, delay_ms=reply4.REPLY_AFTER_MS) if outcome == px.SCRIPTED_REPLY else {}
    connect(records, outcome, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=target, seq=seq, name=name, **extra)


def test_the_leg_of_ours_of_the_second_rule_needs_a_refusal_of_the_name_of_the_doh_or_it_is_not_measured(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    mozilla = reply4._mozilla_hosts()[0]
    by_doh, doh_left, only_mozilla, only_page = [], [], [], []
    refusal(by_doh, doh.DOH_HOST, 3)
    refusal(doh_left, doh.DOH_HOST, 3, px.CLIENT_GONE)      # a client that left during the wait is not a refusal of the proxy
    refusal(only_mozilla, mozilla, 3)
    connect(only_page, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1)
    assert reply4.rule_fired(cell, "ours", by_doh) is None
    for records in (doh_left, only_mozilla, only_page, []):
        text = reply4.rule_fired(cell, "ours", records)
        assert text is not None and text.startswith("not measured") and cell.id in text and doh.DOH_HOST in text and "ours" in text
    wrong_code, wrong_wait, document, start, literal = [], [], [], [], []
    connect(wrong_code, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, target=doh.DOH_HOST, code=2, delay_ms=reply4.REPLY_AFTER_MS)
    connect(wrong_wait, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, target=doh.DOH_HOST, code=reply4.REPLY_CODE, delay_ms=0)
    refusal(document, "dual.test", 2, px.CLIENT_GONE)
    refusal(start, START_NAMES[0], 2, px.CLIENT_GONE)
    connect(literal, px.CLIENT_GONE, proxy_kind=px.SOCKS5, kind=px.KIND_LIT4, target=doh.DOH_BOOTSTRAP, atyp=px.ATYP_V4)
    for records in (wrong_code, wrong_wait, document, start, literal):
        assert reply4.rule_fired(cell, "ours", records) is not None, records


def test_the_leg_of_retail_of_the_second_rule_is_due_when_any_name_it_fails_was_refused(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    mozilla_refused, document_only, mozilla_left = [], [], []
    refusal(mozilla_refused, reply4._mozilla_hosts()[0], 4)
    refusal(mozilla_left, reply4._mozilla_hosts()[0], 4, px.CLIENT_GONE)
    connect(document_only, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1)
    assert reply4.rule_fired(cell, "retail", mozilla_refused) is None
    assert reply4.rule_fired(cell, "retail", mozilla_left) is None, "the decision to refuse is taken when the request arrives: a browser that left during the wait still asked a name the rule fails"
    for records in (document_only, []):
        text = reply4.rule_fired(cell, "retail", records)
        assert text is not None and text.startswith("not measured") and "retail" in text and cell.id in text


def _gone(records: List[Dict[str, Any]], target: str, seq: int) -> None:
    """The record the double writes for a client that left during the wait of a refusal: the keys of ``Proxy._record`` and no ``code`` and no ``delay_ms``."""
    connect(records, px.CLIENT_GONE, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=target, seq=seq)


def test_the_leg_of_retail_of_the_second_rule_is_due_when_a_name_it_fails_was_asked_and_the_client_left_during_the_wait(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    mozilla = reply4._mozilla_hosts()[0]
    only_left, with_document, scripted_with_fields = [], [], []
    _gone(only_left, mozilla, 4)
    _gone(only_left, OTHER_NAME, 5)
    connect(with_document, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1)
    _gone(with_document, doh.DOH_HOST, 2)
    refusal(scripted_with_fields, OTHER_NAME, 3)
    assert all("code" not in r and "delay_ms" not in r for r in only_left + with_document), "the double writes no code and no delay for a client that left"
    for records in (only_left, with_document, scripted_with_fields):
        assert reply4.rule_fired(cell, "retail", records) is None, records


def test_the_leg_of_retail_of_the_second_rule_is_not_measured_when_it_asked_only_the_document_the_start_of_the_core_addresses_or_answered_requests(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    mozilla = reply4._mozilla_hosts()[0]
    document, document_left, start, literals, served = [], [], [], [], []
    connect(document, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1)
    _gone(document_left, "dual.test", 1)
    _gone(start, START_NAMES[0], 1)
    _gone(start, START_NAMES[1], 2)
    connect(literals, px.CLIENT_GONE, proxy_kind=px.SOCKS5, kind=px.KIND_LIT4, atyp=px.ATYP_V4, target=doh.DOH_BOOTSTRAP, seq=1)
    connect(literals, px.CLIENT_GONE, proxy_kind=px.SOCKS5, kind=px.KIND_LIT6, atyp=px.ATYP_V6, target="2001:db8::1", seq=2)
    connect(served, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=mozilla, seq=1)
    connect(served, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=OTHER_NAME, seq=2)
    for records in (document, document_left, start, literals, served, document + start + literals + served):
        text = reply4.rule_fired(cell, "retail", records)
        assert text is not None and text.startswith("not measured") and "retail" in text and cell.id in text, records


def test_the_leg_of_ours_of_the_second_rule_stays_not_measured_when_the_client_left_during_the_wait_for_the_name_of_the_doh(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    left_doh, left_others = [], []
    _gone(left_doh, doh.DOH_HOST, 3)
    _gone(left_others, reply4._mozilla_hosts()[0], 3)
    _gone(left_others, OTHER_NAME, 4)
    for records in (left_doh, left_others):
        text = reply4.rule_fired(cell, "ours", records)
        assert text is not None and text.startswith("not measured") and cell.id in text and doh.DOH_HOST in text and "ours" in text


def test_the_text_of_a_retail_leg_that_is_not_measured_lists_the_names_it_asked_by_name_with_their_outcome_sorted_once_and_at_most_twelve(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    records: List[Dict[str, Any]] = []
    connect(records, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1)
    connect(records, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=2)
    _gone(records, START_NAMES[0], 3)
    connect(records, px.CLIENT_GONE, proxy_kind=px.SOCKS5, kind=px.KIND_LIT4, atyp=px.ATYP_V4, target=doh.DOH_BOOTSTRAP, seq=4)
    text = reply4.rule_fired(cell, "retail", records)
    assert text is not None and text.startswith("not measured")
    assert text.count("dual.test (ok)") == 1, "a name with the same outcome is listed once"
    assert "%s (%s)" % (START_NAMES[0], px.CLIENT_GONE) in text and text.index("dual.test (ok)") < text.index("%s (%s)" % (START_NAMES[0], px.CLIENT_GONE)), "sorted"
    assert doh.DOH_BOOTSTRAP not in text, "an address is no name"
    many: List[Dict[str, Any]] = []
    names = ["n%02d.document.test" % n for n in range(15)]
    for n, name in enumerate(names):
        connect(many, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=name, seq=n)
    text = reply4.rule_fired(cell, "retail", many)
    assert text is not None and all("%s (ok)" % name in text for name in names[:12]) and not any(name in text for name in names[12:])


def test_the_second_rule_changes_nothing_for_the_other_two_cells_of_the_module(start_names):
    the_cell_of_every_name()
    answered, served = [], []
    refusal(answered, doh.DOH_HOST, 3)
    connect(served, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target=doh.DOH_HOST, seq=3)
    for cell_id in ("socks5-reply4-late-by-name", "socks5-reply4-late-by-name-names-only"):
        cell = types.SimpleNamespace(id=cell_id)
        assert reply4.rule_fired(cell, "ours", answered) is None, "the first rule is read as it was: an answer of the class is enough"
        text = reply4.rule_fired(cell, "ours", served)
        assert text is not None and cell_id in text and not text.startswith("not measured")
        assert reply4.readings(cell, "ours", answered) == {}, "the cells of the first rule add no column"


def test_the_readings_of_the_second_rule_count_the_refusals_and_order_the_document_by_the_arrival_of_the_requests(start_names):
    the_cell_of_every_name()
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    mozilla = reply4._mozilla_hosts()[0]
    column = m.CLASS_READINGS_COLUMN

    def read(*steps: Any) -> Dict[str, str]:
        records: List[Dict[str, Any]] = []
        for step in steps:
            step(records)
        return reply4.readings(cell, "ours", records)

    def page(outcome: str = px.OK, seq: int = 1):
        return lambda records: connect(records, outcome, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=seq)

    def refused(target: str, seq: int, outcome: str = px.SCRIPTED_REPLY):
        return lambda records: refusal(records, target, seq, outcome)

    assert read() == {column + "names.refused": "0", column + "names.refused.doh": "0", column + "names.left": "0", column + "document": "not reached"}
    assert read(page(seq=1), refused(doh.DOH_HOST, 2), refused(mozilla, 3), refused(OTHER_NAME, 4, px.CLIENT_GONE), refused(START_NAMES[0], 5), refused("dual.test", 6, px.CLIENT_GONE)) == {
        column + "names.refused": "2", column + "names.refused.doh": "1", column + "names.left": "1", column + "document": "served before the first refusal"}
    assert read(refused(mozilla, 1), page(seq=2))[column + "document"] == "served after the first refusal"
    assert read(page(seq=4), refused(doh.DOH_HOST, 2))[column + "document"] == "served after the first refusal", "by the arrival of the requests, whatever the order the records were written in"
    assert read(refused(mozilla, 5, px.CLIENT_GONE), refused(doh.DOH_HOST, 4), page(seq=3))[column + "document"] == "served before the first refusal", "the first refusal is the first to arrive, whatever the order the records were written in"
    assert read(page())[column + "document"] == "served no refusal"
    assert read(page(px.NO_ADDRESS, 4), refused(doh.DOH_HOST, 2))[column + "document"] == "not served (%s) after the first refusal" % px.NO_ADDRESS
    unordered: List[Dict[str, Any]] = []
    connect(unordered, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test")
    connect(unordered, px.SCRIPTED_REPLY, proxy_kind=px.SOCKS5, target=doh.DOH_HOST, code=reply4.REPLY_CODE, delay_ms=reply4.REPLY_AFTER_MS)
    assert reply4.readings(cell, "retail", unordered)[column + "document"] == "served order unknown"


def test_the_matrix_puts_the_readings_of_a_class_in_the_readings_of_each_leg_and_the_missing_precondition_is_a_lab_error_that_names_the_cell(start_names):
    cell = the_cell_of_every_name()
    name = cell.road.name
    column = m.CLASS_READINGS_COLUMN
    ours: List[Dict[str, Any]] = []
    retail: List[Dict[str, Any]] = []
    refusal(ours, doh.DOH_HOST, 2, name=name)
    connect(ours, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1, name=name)
    refusal(retail, reply4._mozilla_hosts()[0], 2, name=name)
    connect(retail, px.OK, proxy_kind=px.SOCKS5, atyp=px.ATYP_NAME, target="dual.test", seq=1, name=name)
    result = m.CellResult(cell.id, [])
    m.verify_class_rule_fired(cell, types.SimpleNamespace(proxy_log=ours), types.SimpleNamespace(proxy_log=retail), object(), result)
    assert result.reference_problems == [] and result.differences == []
    assert result.readings_ours[column + "document"] == result.readings_retail[column + "document"] == "served before the first refusal"
    assert (result.readings_ours[column + "names.refused.doh"], result.readings_retail[column + "names.refused.doh"]) == ("1", "0")
    without_doh = m.CellResult(cell.id, [])
    m.verify_class_rule_fired(cell, types.SimpleNamespace(proxy_log=retail), types.SimpleNamespace(proxy_log=retail), object(), without_doh)
    assert len(without_doh.reference_problems) == 1 and without_doh.reference_problems[0].startswith("lab error: the rule of the class %s did not fire in the leg ours of the cell %s" % (EVERY_NAME_CLASS, cell.id))
    assert "not measured" in without_doh.reference_problems[0]


def test_the_declared_list_names_the_cell_of_the_second_rule_for_the_tunnel_of_the_doh_and_for_no_other_entry(start_names):
    """RED before: the entry ``engine-doh-tunnel`` named no cell in which the proxy refuses the DoH tunnel. The rule of the list: for every entry, the DoH tunnel included, a cell in which the proxy refuses it."""
    import _proxy_requests_beyond_stock as listed
    cell = the_cell_of_every_name()
    entries = {entry["id"]: entry for entry in listed.load_declared()}
    assert cell.id in entries["engine-doh-tunnel"]["cells"], "the cell that has the proxy refuse the name of the DoH is a cell of the entry that declares the tunnel"
    assert [i for i, entry in entries.items() if cell.id in entry.get("cells", [])] == ["engine-doh-tunnel"], "and of no other entry: its refusals are of the tunnel of the DoH"
    assert cell.ref_outcome is not None, "a cell of the list is judged against retail through the same proxy (test_proxy_requests_beyond_stock_judge)"


def test_the_columns_a_class_adds_have_a_prefix_of_their_own_that_the_matrix_keeps_and_does_not_judge_as_the_time_of_the_page(start_names):
    """RED before: the columns started with ``connect.``, the prefix of the time of the page, which ``judge_cell`` judges; the prefix of a class is its own and is held by name."""
    cell = types.SimpleNamespace(id=EVERY_NAME_CELL)
    assert m.CLASS_READINGS_COLUMN in m.SHOWN_WITH_THE_READINGS and m.CONNECT_START_COLUMN in m.SHOWN_WITH_THE_READINGS
    assert not m.CLASS_READINGS_COLUMN.startswith(m.CONNECT_START_COLUMN) and not m.CONNECT_START_COLUMN.startswith(m.CLASS_READINGS_COLUMN)
    found = reply4.readings(cell, "ours", [])
    assert found and all(column.startswith(m.CLASS_READINGS_COLUMN) for column in found), sorted(found)
    assert not [column for column in found if column.startswith(m.CONNECT_START_COLUMN)], "none of its columns is read as the time of the page"


def test_the_contract_of_a_module_checks_the_signature_of_its_readings(start_names):
    the_cell_of_every_name()
    found = reply4.cells()
    pc.check_rule_contract("_proxy_class_reply4_late", reply4, found, pc.modules()["_proxy_class_reply4_late"])
    for bad in (types.SimpleNamespace(rule_fired=reply4.rule_fired, readings=lambda cell: {}), types.SimpleNamespace(rule_fired=reply4.rule_fired, readings=None)):
        with pytest.raises(ValueError, match="readings of"):
            pc.check_rule_contract("_proxy_class_reply4_late", bad, found, pc.modules()["_proxy_class_reply4_late"])


# ---------------------------------------------------------------------------------------------------------------------------------------------- 522
def test_522_late_fired_when_a_connect_was_answered_522_after_the_wait_or_the_name_of_the_chain_was_left_during_it(monkeypatch):
    monkeypatch.setattr(late522, "failing_name", lambda: "chain.mozilla.test")
    cell = types.SimpleNamespace(id="http-522-late-names-only")
    answered, gone = [], []
    connect(answered, px.SCRIPTED_REPLY, target="chain.mozilla.test", code=late522.REPLY_STATUS, delay_ms=late522.REPLY_AFTER_MS)
    connect(gone, px.CLIENT_GONE, target="Chain.Mozilla.Test.")
    assert late522.rule_fired(cell, "retail", answered) is None
    assert late522.rule_fired(cell, "ours", gone) is None
    other_status, other_name, tunnelled = [], [], []
    connect(other_status, px.SCRIPTED_REPLY, target="chain.mozilla.test", code=400, delay_ms=late522.REPLY_AFTER_MS)
    connect(other_name, px.CLIENT_GONE, target="dual.test")
    connect(tunnelled, px.OK, target="chain.mozilla.test")
    for records in (other_status, other_name, tunnelled, []):
        text = late522.rule_fired(cell, "ours", records)
        assert text is not None and "ours" in text and cell.id in text


def test_the_cells_of_522_on_the_roads_of_addresses_owe_nothing_of_ours_and_the_cell_that_takes_names_only_has_both_legs_due():
    cells = {cell.id: cell for cell in late522.cells()}
    assert set(cells) == {"http-522-late-v4first", "http-522-late-v6first", "http-522-late-names-only"}
    assert {cell_id: set(legs) for cell_id, legs in late522.LEGS_NOT_OWED.items()} == {"http-522-late-v4first": {"ours"}, "http-522-late-v6first": {"ours"}}
    assert getattr(late522, "LEGS_WITHOUT_THE_REQUEST", {}) == {}, "ours sends the name when its DoH has no answer: no leg of ours is declared never to send it"
    road = cells["http-522-late-names-only"].road
    assert road.names_only and road.kind == px.HTTP and road.klass == late522.KLASS
    assert cells["http-522-late-names-only"].ref_outcome.road == road, "retail goes through the same double"


# ---------------------------------------------------------------------------------------------------------------------------------------------- 525
def test_525_late_fired_when_a_connect_was_answered_with_a_code_of_the_class_after_its_wait_or_served_after_one_of_its_waits_or_left_during_a_wait():
    cell = types.SimpleNamespace(id=http525.CELL_ID)
    refused, refused_v6, first, second, gone = [], [], [], [], []
    connect(refused, px.SCRIPTED_REPLY, kind=px.KIND_LIT4, target="198.51.100.9", code=http525.REFUSE_STATUS, delay_ms=http525.REFUSE_AFTER_MS)
    connect(refused_v6, px.SCRIPTED_REPLY, kind=px.KIND_LIT6, target="2001:db8::1", code=http525.V6_STATUS, delay_ms=http525.V6_AFTER_MS, port=80)
    connect(first, px.OK, kind=px.KIND_LIT4, target="198.51.100.9", delay_ms=http525.FIRST_OK_AFTER_MS)
    connect(second, px.OK, kind=px.KIND_LIT4, target="198.51.100.9", delay_ms=http525.SECOND_OK_AFTER_MS)
    connect(gone, px.CLIENT_GONE, kind=px.KIND_LIT4, target="198.51.100.9")
    for records in (refused, refused_v6, first, second, gone):
        assert http525.rule_fired(cell, "ours", records) is None
    wrong_wait, wrong_code, quick, other_port, other_command = [], [], [], [], []
    connect(wrong_wait, px.SCRIPTED_REPLY, code=http525.REFUSE_STATUS, delay_ms=http525.REFUSE_AFTER_MS - 1)
    connect(wrong_code, px.SCRIPTED_REPLY, code=502, delay_ms=http525.REFUSE_AFTER_MS)
    connect(quick, px.OK)
    connect(other_port, px.CLIENT_GONE, port=8080)
    write(other_command, "GET", px.CLIENT_GONE, kind=px.KIND_NAME, target="dual.test", port=80, form="absolute")
    for records in (wrong_wait, wrong_code, quick, other_port, other_command, []):
        text = http525.rule_fired(cell, "ours", records)
        assert text is not None and "ours" in text and http525.CELL_ID in text


def test_the_cell_of_525_declares_retail_without_the_request_and_ours_is_due():
    assert list(http525.LEGS_WITHOUT_THE_REQUEST) == [http525.CELL_ID] and set(http525.LEGS_WITHOUT_THE_REQUEST[http525.CELL_ID]) == {"retail"}
