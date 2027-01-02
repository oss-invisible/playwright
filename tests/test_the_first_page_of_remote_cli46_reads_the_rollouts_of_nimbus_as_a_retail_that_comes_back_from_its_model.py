"""The first page of ``remote-cli46`` reads what the rollouts of Nimbus change for a page, and ours is judged against a retail that comes back from its model (``_dualstack_services``, ``_dualstack_cells``, ``_dualstack_matrix``).

THE KNOWN-BAD INPUT. Ours (``launch_server``, a new profile) has the prefs of the rollouts of Mozilla at birth, as a browser that has been running for a while has them (``invisible_core.prefs``, ``ROLLOUTS``): a rollout that a browser
that comes back has and ours does not is visible to a page, and the matrix read nothing of what a rollout changes. So the reference of ``remote-cli46`` is retail that comes back from its model (enrolled before its first page), in a run of
its own because the reads add requests to the site. The retail of that run has the prefs of the rollouts from the enrollments of its model and not from the core, which is what is judged. Two prefs that rollouts of Mozilla have set change what a page reads:

* ``network.http.dictionaries.enable``: the ``Accept-Encoding`` of a request changes only when a dictionary is saved for its URL (``netwerk/protocol/http/nsHttpHandler.cpp`` 685-745: ``Available-Dictionary``, ``Dictionary-Id`` and an
  ``Accept-Encoding`` with ``dcb, dcz``); a dictionary is saved from an HTTPS response with ``Use-As-Dictionary`` (``nsHttpChannel.cpp`` 3812). The lab serves one (``MODEL_DICTIONARY_PATH``) and the path it is for (``MODEL_USE_PATH``), and its
  record of each request keeps ``accept_encoding`` and ``available_dictionary`` as the server sees them;
* ``dom.fetch.streaming_upload``: with it off a ``ReadableStream`` body becomes the text ``[object ReadableStream]`` with a ``Content-Type`` of ``text/plain`` (``dom/fetch/Request.cpp`` 451-458, 481-495), and ``duplex`` is a ``[Pref]``
  (``dom/webidl/Request.webidl`` 51, 117): the page reads whether the constructor read ``duplex``, the ``Content-Type`` and whether the interface has ``duplex`` (``cells.measure_model``). On 2026-12-17 Mozilla replaced the rollout that
  turned it on with one that holds it off (``disable-fetch-streaming-upload-162``, Bug 2106544), which is the compiled value: the read is what catches a pref of ours that says otherwise.

Without a browser: the server (its paths and its record), the key of the case, the catalogue (which cases carry the reads, derived from it), the order of the reads among the visits of the first destination, the reads of the page, and the
verdict of the three columns ``model.accept_encoding.first``, ``model.dictionary`` and ``model.upload`` (each equal to retail or a difference; an absent reading of ours is ``unmeasured``, one of retail a problem of the reference).
"""
from __future__ import annotations

import contextlib
import copy
import http.client
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_cells as cells  # noqa: E402
import _dualstack_lab as lab  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_services as services  # noqa: E402
import test_dualstack_matrix_verdict as verdict  # noqa: E402
import test_dualstack_services as served  # noqa: E402
from invisible_core.prefs.network import ROLLOUTS  # noqa: E402

pytestmark = pytest.mark.unit

LOOP4, h2_request, requests_since = served.LOOP4, served.h2_request, served.requests_since

SITE_PORT = 4431
BROTLI = "gzip, deflate, br, zstd"
WITH_DICTIONARIES = BROTLI + ", dcb, dcz"
UPLOAD_OFF = {"duplex_read": False, "content_type": "text/plain;charset=UTF-8", "duplex_in_prototype": False, "error": None}
UPLOAD_ON = {"duplex_read": True, "content_type": None, "duplex_in_prototype": True, "error": None}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the server

@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory):
    """The services of the lab on loopback, as ``test_dualstack_services`` starts them."""
    served._need_ipv6_loopback()
    group = services.Services(services.loopback_plan(), tmp_path_factory.mktemp("services"), namespace="unit")
    ports = group.start()
    try:
        yield served.Running(group, ports, group.ca_bundle)
    finally:
        leftovers = group.stop()
        assert leftovers == [], "threads of the services outlived their close: %s" % leftovers


def test_the_path_of_the_dictionary_answers_with_use_as_dictionary_for_the_path_that_uses_it(site) -> None:
    port = site.ports["site"]
    status, headers, body = h2_request(LOOP4, port, site.bundle, "GET", services.MODEL_DICTIONARY_PATH, server_name=lab.NAMES["dual"])
    assert services.MODEL_DICTIONARY_PATH == "/model/dictionary" and services.MODEL_USE_PATH == "/model/use"
    assert status == 200 and body == services.MODEL_DICTIONARY_BODY and 100 <= len(body) <= 1000, "a fixed body of a few hundred bytes: %d bytes" % len(body)
    assert headers["use-as-dictionary"] == 'match="/model/use"', headers
    assert headers["cache-control"] == "max-age=86400" and headers["content-type"].startswith("text/plain") and headers["content-length"] == str(len(body))
    assert headers["alt-svc"] == 'h3=":%d"' % port, "the same Alt-Svc as the other answers of the site"
    assert "content-encoding" not in headers, "the lab never answers with a dictionary-compressed body"


def test_the_path_that_uses_the_dictionary_answers_without_saving_anything(site) -> None:
    port = site.ports["site"]
    status, headers, body = h2_request(LOOP4, port, site.bundle, "GET", services.MODEL_USE_PATH, server_name=lab.NAMES["dual"])
    assert status == 200 and len(body) < 100, (status, body)
    assert headers["cache-control"] == "no-store" and headers["alt-svc"] == 'h3=":%d"' % port and headers["content-type"].startswith("text/plain")
    assert "use-as-dictionary" not in headers and "content-encoding" not in headers, headers


def test_the_record_of_a_request_over_h2_holds_the_accept_encoding_and_the_available_dictionary_as_the_server_saw_them(site) -> None:
    before = len(site.records())
    port = site.ports["site"]
    h2_request(LOOP4, port, site.bundle, "GET", services.MODEL_USE_PATH, headers=(("accept-encoding", WITH_DICTIONARIES), ("available-dictionary", ":cGlu:")), server_name=lab.NAMES["dual"])
    h2_request(LOOP4, port, site.bundle, "GET", services.MODEL_USE_PATH, server_name=lab.NAMES["dual"])
    seen = [(r["alpn"], r["path"], r["accept_encoding"], r["available_dictionary"]) for r in requests_since(site, before)]
    assert seen == [("h2", services.MODEL_USE_PATH, WITH_DICTIONARIES, ":cGlu:"), ("h2", services.MODEL_USE_PATH, None, None)], seen


def test_the_record_of_a_request_over_h1_holds_the_accept_encoding_and_the_available_dictionary_as_the_server_saw_them(site) -> None:
    before = len(site.records())
    connection = http.client.HTTPSConnection(LOOP4, site.ports["site"], context=served._context(site.bundle), timeout=30.0)
    try:
        connection.request("GET", services.MODEL_USE_PATH, headers={"Accept-Encoding": BROTLI, "Available-Dictionary": ":cGlu:"})
        assert connection.getresponse().read() == b""
    finally:
        connection.close()
    seen = [(r["alpn"], r["path"], r["accept_encoding"], r["available_dictionary"]) for r in requests_since(site, before)]
    assert seen == [("http/1.1", services.MODEL_USE_PATH, BROTLI, ":cGlu:")], seen


# ---------------------------------------------------------------------------------------------------------------------------------------------- the key of the case

def case_of(**changes: Any) -> Dict[str, Any]:
    raw: Dict[str, Any] = {"name": "unit", "destinations": ["dual", "v6only"], "site_port": SITE_PORT}
    raw.update(changes)
    return raw


def test_a_case_has_no_reads_of_the_rollouts_unless_it_asks_for_them() -> None:
    assert cells.parse_case(case_of(), "ours-remote")["model_reads"] is False
    for side in cells.SIDES:
        assert cells.parse_case(case_of(model_reads=True), side)["model_reads"] is True
        assert cells.parse_case(case_of(model_reads=False), side)["model_reads"] is False


@pytest.mark.parametrize("value", [None, 1, 0, "true", "yes", [True]])
def test_the_key_of_the_reads_is_refused_when_it_is_not_a_boolean(value: Any) -> None:
    with pytest.raises(cells.CaseError) as refused:
        cells.parse_case(case_of(model_reads=value), "ours-remote")
    assert "model_reads" in str(refused.value) and "true or false" in str(refused.value), "where, what and how to correct it: %s" % refused.value


def test_the_reads_of_a_case_that_visits_nothing_are_refused() -> None:
    with pytest.raises(cells.CaseError) as refused:
        cells.parse_case(case_of(destinations=[], model_reads=True), "ours-remote")
    assert "model_reads" in str(refused.value) and "visits no destination" in str(refused.value), "the refusal says why: the reads need the document of a first visit: %s" % refused.value


# ---------------------------------------------------------------------------------------------------------------------------------------------- the catalogue

def test_the_cell_of_remote_cli46_and_its_reference_carry_the_reads_and_no_other_case_of_the_matrix_does() -> None:
    with_the_check = [cell for cell in matrix.cells_catalogue() if "model" in cell.checks]
    assert [cell.id for cell in with_the_check] == ["remote-cli46"], "only remote-cli46 reads the rollouts: ours has them at birth, and its retail comes back from its model"
    for cell in matrix.cells_catalogue():
        if cell.executor != matrix.EXECUTOR_CELLS:
            continue
        ours = matrix.build_case(cell, verdict.fake_ports(), "ca.pem", "geo.mmdb", engine=74, platform="linux")
        assert ("model_reads" in ours) == ("model" in cell.checks), "%s: the case of ours has the reads exactly when the cell has the check" % cell.id
        assert ours.get("model_reads", True) is True
        for reference in cell.references:
            theirs = matrix.build_reference_case(reference, verdict.fake_ports(), "ca.pem")
            assert ("model_reads" in theirs) == reference.model_reads, "%s: the case of %s has the reads exactly when its reference says so" % (cell.id, reference.id)
            assert reference.model_reads == (cell.id == "remote-cli46" and reference is cell.ref_family), "%s: no other run of the matrix makes the reads" % cell.id
            assert theirs.get("model_reads", True) is True
    cell = matrix.cell_by_id("remote-cli46")
    assert matrix.build_case(cell, verdict.fake_ports(), "ca.pem", "geo.mmdb", engine=74, platform="linux")["model_reads"] is True
    assert matrix.build_reference_case(cell.ref_family, verdict.fake_ports(), "ca.pem")["model_reads"] is True


def test_every_cell_that_reads_the_rollouts_is_read_against_a_retail_that_comes_back_from_its_model() -> None:
    import test_dualstack_matrix_e2e as e2e

    cells_with_the_check = [cell for cell in matrix.cells_catalogue() if "model" in cell.checks]
    assert cells_with_the_check, "the check is in no cell of the catalogue"
    for cell in cells_with_the_check:
        assert cell.ref_family is not None and cell.ref_family.model_reads is True, "%s: its reference makes the reads" % cell.id
        assert e2e.returns_reference(cell.ref_family) is True, "%s: the retail that makes the reads has the rollouts before its first page" % cell.id
        case = matrix.build_reference_case(cell.ref_family, verdict.fake_ports(), "ca.pem")
        assert "first_startup" not in case, "%s: no run of retail is started as the Firefox installer starts it" % cell.id
    reference = matrix.cell_by_id("remote-cli46").ref_family
    assert reference.id == "cli46/standard/model-reads" != matrix.cell_by_id("direct-cli46").ref_family.id, "a run of its own: the reads add requests to the site"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the prefs of that retail

def test_the_retail_that_makes_the_reads_has_the_prefs_of_the_rollouts_from_its_enrollments_and_never_from_the_core(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given: List[Dict[str, Any]] = []

    class Session(cells.CellRetailSession):
        def __enter__(self) -> "Session":
            given.append(self.profile_prefs())
            return self

        def __exit__(self, *exc: Any) -> None:
            return None

    monkeypatch.setattr(cells, "CellRetailSession", Session)
    monkeypatch.setattr(cells.nimbus, "enrolled_pref", lambda model, name: (name, "default", True))
    monkeypatch.setattr(cells, "wait_for_rollout", lambda session, rollout: {})
    for reads in (True, False):
        case = cells.parse_case(case_of(model_reads=reads, profile_model=str(tmp_path)), "retail")
        with contextlib.ExitStack() as stack:
            cells.launch_retail(stack, case, "firefox")
    rollouts = {rollout.pref for rollout in ROLLOUTS}
    assert rollouts, "the core declares no rollout: nothing is checked"
    assert not rollouts & set(given[0]), "the retail of the reads was given by user.js what the core says a rollout sets: a value of the core that no Firefox of a user has reads as equal"
    assert rollouts <= set(given[1]), "a run that reads nothing of the rollouts is started as before"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the reads of the page

class ReadingTab(cells.Tab):
    """A tab that records what it is asked, in order. ``log`` (a path) is the lab's record of the sites: a visit with ``?v=n`` for n >= ``quic_from`` adds a request over QUIC to it."""

    def __init__(self, state: Optional[Dict[str, Any]] = None, ok: bool = True, log: Optional[Path] = None, case: Optional[Dict[str, Any]] = None, quic_from: int = 2) -> None:
        self.events: List[Any] = []
        self.state, self.ok, self.log, self.case, self.quic_from, self.seq = state, ok, log, case, quic_from, 0
        self.url: Optional[str] = None

    def goto(self, url: str) -> Optional[str]:
        parts = urllib.parse.urlsplit(url)
        self.events.append((parts.hostname, parts.query))
        self.url = url
        if self.log is not None and int(parts.query.split("=")[1]) >= self.quic_from:
            self.seq += 1
            row = {"seq": self.seq, "service": "site", "transport": "quic", "event": "request", "port": self.case["site_port"], "path": services.FAMILY_PATH, "query": "?" + parts.query, "host": parts.hostname, "family": 4}
            with self.log.open("a", encoding="utf-8") as out:
                out.write(json.dumps(row) + "\n")
        return None if self.ok else "page.goto: Timeout 5ms exceeded."

    def current_url(self) -> Optional[str]:
        return self.url

    def page_eval(self, code: str) -> Any:
        if code == cells.READ_JS:
            return {"uri": self.url, "text": json.dumps({"family": 4, "protocol": "h2"}), "hop": "h2"}
        if code == cells.model_start_js():
            self.events.append("model-start")
            return None
        if code == cells.MODEL_READ_JS:
            self.events.append("model-read")
            return self.state
        raise AssertionError("a script the cell does not know: %s" % code[:80])

    def pause(self) -> None:
        return None


def done(**changes: Any) -> Dict[str, Any]:
    state: Dict[str, Any] = {"done": True, "upload": dict(UPLOAD_OFF), "error": None}
    state.update(changes)
    return state


def started(tab: ReadingTab) -> List[Any]:
    """The events of the tab without the looks at the state (their number is the pace of a wait)."""
    return [event for event in tab.events if event != "model-read"]


@pytest.fixture(autouse=True)
def no_settling_deadline(monkeypatch) -> None:
    monkeypatch.setattr(cells, "SETTLE_DEADLINE_S", 0.0)


def test_the_reads_are_made_once_after_the_first_visit_of_the_first_destination_and_before_its_second() -> None:
    case = cells.parse_case(case_of(h3_visits=2, model_reads=True), "ours-remote")
    tab = ReadingTab(done())
    record = cells.new_record("ours-remote", "unit")
    cells.measure_tabs(cells.Opened(tab), case, record)
    assert started(tab) == [("dual.test", "v=1"), "model-start", ("dual.test", "v=2"), ("dual.test", "v=3"), ("v6only.test", "v=1"), ("v6only.test", "v=2"), ("v6only.test", "v=3")], started(tab)
    assert record["model"] == {"upload": UPLOAD_OFF, "error": None}
    assert [row["n"] for row in record["visits"]] == [1, 2, 3, 1, 2, 3]


def test_the_reads_are_made_between_the_first_and_the_second_visit_where_the_visits_wait_for_quic(tmp_path: Path) -> None:
    log = tmp_path / "site.jsonl"
    raw = case_of(destinations=["dual"], h3_visits=2, quic_road=True, site_log=str(log), model_reads=True)
    case = cells.parse_case(raw, "ours-remote")
    tab = ReadingTab(done(), log=log, case=case)
    record = cells.new_record("ours-remote", "unit")
    cells.measure_tabs(cells.Opened(tab), case, record)
    assert started(tab) == [("dual.test", "v=1"), "model-start", ("dual.test", "v=2"), ("dual.test", "v=3")], "the first visit does not use QUIC, the second does, the third confirms: %s" % started(tab)
    assert [row["quic"]["request"] for row in record["visits"]] == [False, True, True]
    assert record["model"]["upload"] == UPLOAD_OFF


def test_a_case_that_does_not_ask_for_the_reads_makes_none() -> None:
    case = cells.parse_case(case_of(h3_visits=1), "ours-remote")
    assert case["model_reads"] is False
    tab = ReadingTab(done())
    record = cells.new_record("ours-remote", "unit")
    cells.measure_tabs(cells.Opened(tab), case, record)
    assert started(tab) == [("dual.test", "v=1"), ("dual.test", "v=2"), ("v6only.test", "v=1"), ("v6only.test", "v=2")]
    assert "model" not in record, "the output of a case that asked for no read is as it was (the fixed keys of ``new_record``)"


def test_a_first_visit_that_is_not_ok_leaves_the_reads_unmeasured_with_the_reason() -> None:
    case = cells.parse_case(case_of(destinations=["dual"], model_reads=True), "ours-remote")
    tab = ReadingTab(done(), ok=False)
    record = cells.new_record("ours-remote", "unit")
    cells.measure_tabs(cells.Opened(tab), case, record)
    assert "model-start" not in tab.events, "there is no document to read on"
    assert record["model"]["upload"] == cells.UNMEASURED and record["model"]["error"] == cells.UNMEASURED and "error:timeout" in record["model"]["reason"]
    assert any(line.startswith("model: not read") for line in record["errors"])


def test_reads_that_do_not_end_before_the_deadline_are_unmeasured_and_the_error_is_in_the_record(monkeypatch) -> None:
    monkeypatch.setattr(cells, "MODEL_DEADLINE_S", 0.0)
    case = cells.parse_case(case_of(destinations=["dual"], model_reads=True), "ours-remote")
    tab = ReadingTab(done(done=False))
    record = cells.new_record("ours-remote", "unit")
    cells.measure_tabs(cells.Opened(tab), case, record)
    assert record["model"]["upload"] == cells.UNMEASURED and record["model"]["error"] == cells.UNMEASURED
    assert any("deadline" in line for line in record["errors"]), record["errors"]


def test_the_deadline_of_the_reads_only_ends_a_hang_and_the_script_has_no_timer() -> None:
    assert cells.MODEL_DEADLINE_S >= 30.0, "a deadline of a wait for an event ends a hang, it is never the pace"
    text = cells.model_start_js()
    assert "setTimeout" not in text and "setInterval" not in text and "requestAnimationFrame" not in text
    assert services.MODEL_DICTIONARY_PATH in text and services.MODEL_USE_PATH in text, "the page fetches the two paths of the lab"
    assert "ReadableStream" in text and "get duplex()" in text and "Request.prototype" in text, "it reads what the constructor does with a stream body and the interface"
    assert text.count("fetch(") == 2, "the dictionary, then the path it is for"
    assert cells.MODEL_READ_JS in ("window.__cellModel || null",), "the state is kept in window.__cellModel"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the verdict

def request_log(first: Optional[str], use: Optional[str], dictionary: Optional[str] = None) -> List[Dict[str, Any]]:
    """The records of the sites of a run: the document (``/family``, with the ``Accept-Encoding`` of ``first``) and then the path the dictionary is for (``use``, ``dictionary`` as ``Available-Dictionary``)."""
    return [{"service": "site", "event": "handshake", "alpn": "h2"},
            {"service": "site", "event": "request", "path": services.FAMILY_PATH, "accept_encoding": first, "available_dictionary": None},
            {"service": "site", "event": "request", "path": services.MODEL_DICTIONARY_PATH, "accept_encoding": first, "available_dictionary": None},
            {"service": "site", "event": "request", "path": services.MODEL_USE_PATH, "accept_encoding": use, "available_dictionary": dictionary}]


def model_run(first: Optional[str] = BROTLI, use: Optional[str] = BROTLI, dictionary: Optional[str] = None, upload: Any = UPLOAD_OFF, log: bool = True) -> matrix.RunData:
    rec = verdict.standard_record()
    rec["model"] = {"upload": copy.deepcopy(upload), "error": None} if upload is not None else None
    return verdict.run(rec, site_log=request_log(first, use, dictionary) if log else [])


def test_readings_that_are_equal_to_retails_are_no_difference() -> None:
    differences, problems, ours, retail = matrix.check_model(model_run(), model_run())
    assert differences == [] and problems == []
    assert sorted(ours) == sorted(retail) == ["model.accept_encoding.first", "model.dictionary", "model.upload"]
    assert ours == retail
    assert ours["model.accept_encoding.first"] == BROTLI
    assert ours["model.dictionary"] == "accept-encoding=%s; available-dictionary=none" % BROTLI
    assert ours["model.upload"] == "duplex_read=no; content_type=text/plain;charset=UTF-8; duplex_in_prototype=no"


def test_an_upload_that_differs_is_a_difference_of_its_column_and_of_no_other() -> None:
    differences, problems, ours, retail = matrix.check_model(model_run(upload=UPLOAD_OFF), model_run(upload=UPLOAD_ON))
    assert [d.column for d in differences] == ["model.upload"] and problems == []
    assert differences[0].signature == "model.upload ours=%s retail=%s" % (ours["model.upload"], retail["model.upload"]) and not differences[0].unmeasured
    assert retail["model.upload"] == "duplex_read=yes; content_type=none; duplex_in_prototype=yes"


def test_a_dictionary_that_retail_is_offered_and_ours_is_not_is_a_difference_of_the_dictionary_column() -> None:
    offered = model_run(use=WITH_DICTIONARIES, dictionary=":cGlu:")
    differences, problems, ours, retail = matrix.check_model(model_run(), offered)
    assert [d.column for d in differences] == ["model.dictionary"] and problems == []
    assert retail["model.dictionary"] == "accept-encoding=%s; available-dictionary=:cGlu:" % WITH_DICTIONARIES
    assert differences[0].signature == "model.dictionary ours=accept-encoding=%s; available-dictionary=none retail=%s" % (BROTLI, retail["model.dictionary"])


def test_the_accept_encoding_of_the_first_request_is_its_own_column() -> None:
    differences, problems, ours, retail = matrix.check_model(model_run(first=BROTLI, use=BROTLI), model_run(first=BROTLI + ", dcb", use=BROTLI))
    assert [d.column for d in differences] == ["model.accept_encoding.first"] and problems == []


def test_a_reading_of_ours_that_is_absent_is_an_unmeasured_difference_and_never_a_pass() -> None:
    differences, problems, ours, retail = matrix.check_model(model_run(upload=None, log=False), model_run())
    assert sorted(d.column for d in differences) == ["model.accept_encoding.first", "model.dictionary", "model.upload"] and problems == []
    assert all(d.unmeasured for d in differences) and all(value == cells.UNMEASURED for value in ours.values())
    assert differences[0].signature.startswith("model.accept_encoding.first ours=unmeasured expected=")
    only_the_upload = matrix.check_model(model_run(upload=cells.UNMEASURED), model_run())[0]
    assert [(d.column, d.unmeasured) for d in only_the_upload] == [("model.upload", True)]
    never_asked = model_run()
    never_asked.site_log = [r for r in never_asked.site_log if r.get("path") != services.MODEL_USE_PATH]
    assert [(d.column, d.unmeasured) for d in matrix.check_model(never_asked, model_run())[0]] == [("model.dictionary", True)]


def test_a_reading_of_retail_that_is_absent_is_a_problem_of_the_reference_and_not_a_difference() -> None:
    differences, problems, ours, retail = matrix.check_model(model_run(), model_run(upload=None, log=False))
    assert differences == [], "ours was read and retail was not: nothing to compare with"
    assert problems == ["the retail reading %s was not measured" % column for column in ("model.accept_encoding.first", "model.dictionary", "model.upload")]
    assert all(value == cells.UNMEASURED for value in retail.values())


def test_the_cell_judges_the_reads_and_shows_them_next_to_its_other_readings() -> None:
    cell = matrix.cell_by_id("remote-cli46")
    ours_rec = verdict.standard_record()
    ours_rec["model"] = {"upload": dict(UPLOAD_OFF), "error": None}
    references = {r.id: verdict.run(copy.deepcopy(ours_rec), site_log=request_log(BROTLI, BROTLI)) for r in cell.references}
    ours = verdict.run(ours_rec, verdict.declared(1), site_log=request_log(BROTLI, BROTLI))
    zones = {matrix.address_seen("cli46", 6): "Europe/Lisbon"}.get
    same = matrix.judge_cell(cell, ours, references, verdict.fake_ports(), zones)
    assert [d.signature for d in same.differences] == [] and same.reference_problems == []
    assert {"model.accept_encoding.first", "model.dictionary", "model.upload"} <= set(same.readings_ours) and set(same.readings_ours) & set(same.readings_retail) >= {"model.upload"}
    other = {r.id: verdict.run(copy.deepcopy(ours_rec), site_log=request_log(BROTLI, BROTLI)) for r in cell.references}
    for run_ in other.values():
        run_.record["model"] = {"upload": dict(UPLOAD_ON), "error": None}
    differs = matrix.judge_cell(cell, verdict.run(copy.deepcopy(ours_rec), verdict.declared(1), site_log=request_log(BROTLI, BROTLI)), other, verdict.fake_ports(), zones)
    assert [d.column for d in differs.differences] == ["model.upload"], [d.signature for d in differs.differences]
