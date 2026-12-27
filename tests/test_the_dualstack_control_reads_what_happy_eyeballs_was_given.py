"""The control column of the dual-stack matrix (``he.control``, ``_dualstack_heorder.py``): a run is given the network the lab says, or the cell is red and prints what Happy Eyeballs was given.

The cases that were seen are the fragments of run 49732743388 (wrapper#690, cell windows.1), kept in ``tests/data/dualstack_he``: the Firefox log (the lines of Happy Eyeballs of the first attempt for h3hint.test)
and the questions the lab's DNS answered for the attempt, of the retail run (``cli46/standard``: the A reached Happy Eyeballs 37 ms after the call, the AAAA 42 ms, and the first connection was over IPv4) and of
ours (``direct-cli46``: both answers within a millisecond of the call, the first connection over IPv6). Windows' DNS client sent retail's questions 37-42 ms after the call and ours at once: the family of the
first visit was the machine's, not the browser's. The control reads the same two things of any run: that the lab held the answer of one type behind the other, and that Happy Eyeballs saw them in that order.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_heorder as he  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / "data" / "dualstack_he"
HOST = "h3hint.test"
DELAY_S = he.resolution_delay_ms() / 1000.0


def lab_rows(side: str) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in (DATA / (side + ".dns-log.jsonl")).read_text(encoding="utf-8").splitlines() if line.strip()]


def attempt_lines(started: float, answers: Dict[str, float], timer_ms: int = 24, pointer: str = "20abc", https: Optional[float] = None, connected: Optional[float] = None, ip_pref: Optional[int] = 0) -> str:
    """The lines of Happy Eyeballs of one attempt of ``HOST`` as Firefox writes them, from ``started`` (epoch seconds): the call, the preference it was created with (``CreateHappyEyeballs ipPref=N``, the line after the ctor; 0 is
    the dual-stack attempt that prefers IPv6, None writes no line), the three questions, each answer at its offset (in seconds) and the end.
    ``https`` is the offset of the answer of the HTTPS record (``OnHTTPSRecord ... status=0``, the hints of the record) and ``connected`` that of the first connection result, as Firefox writes them."""
    def stamp(at: float) -> str:
        import datetime
        return datetime.datetime.fromtimestamp(at, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f") + " UTC"

    head = "%s - [Parent 1: Socket Thread]: V/nsHttp " % stamp(started)
    out = [head + "HappyEyeballsConnectionAttempt ctor %s retryWithoutTRR=0\n" % pointer]
    if ip_pref is not None:
        out.append(head + "CreateHappyEyeballs ipPref=%d\n" % ip_pref)
    for index in (0, 1, 2):
        out.append(head + "HappyEyeballsEvent::Tag::SendDnsQuery id=%d hostname=%s\n" % (index, HOST))
        out.append(head + "HappyEyeballsConnectionAttempt::SetupDnsFlags [this=%s aType=%d] \n" % (pointer, index))
    out.append(head + "HappyEyeballsConnectionAttempt::SetupTimer to %dus [this=%s].\n" % (timer_ms * 1000, pointer))
    for kind, offset in sorted(answers.items(), key=lambda item: item[1]):
        tag = "[Parent 1: Socket Thread]: V/nsHttp HappyEyeballsConnectionAttempt::On%sRecord: this=%s status 0 id=%d\n" % (kind, pointer, 1 if kind == "AAAA" else 2)
        out.append("%s - %s" % (stamp(started + offset), tag))
    if https is not None:
        out.append("%s - [Parent 1: Socket Thread]: V/nsHttp HappyEyeballsConnectionAttempt::OnHTTPSRecord %s status=0 id=0\n" % (stamp(started + https), pointer))
    if connected is not None:
        out.append("%s - [Parent 1: Socket Thread]: V/nsHttp HappyEyeballsConnectionAttempt::HandleConnectionResult %s addr=[2001:db8:651::65] family=[10] id=3 isUDP=1\n" % (stamp(started + connected), pointer))
    out.append(head + "HappyEyeballsConnectionAttempt dtor %s\n" % pointer)
    return "".join(out)


def served(tmp_path: Path, started: float, answers: Dict[str, float], timer_ms: int = 24, **hint: float) -> List[Path]:
    path = tmp_path / "run.moz.log"
    path.write_text(attempt_lines(started, answers, timer_ms, **hint), encoding="utf-8")
    return [path]


def lab_log(started: float, held: str, hold: float, quick: float = 0.0001, released_on: Optional[str] = "accept") -> List[Dict[str, Any]]:
    """The two questions of an attempt as the lab's DNS records them: the held type answered after ``hold`` seconds, the other after ``quick``. The held answer says what released it (``released_on``: the accept of the connection
    of the other family; None writes no such field, a record of a lab that did not say)."""
    rows = []
    for kind in ("AAAA", "A"):
        seconds = hold if kind == held else quick
        row = {"name": HOST, "type": kind, "arrived_wall": started + 0.001, "sent_wall": started + 0.001 + seconds, "client": "unknown"}
        if kind == held and released_on is not None:
            row["released_on"] = released_on
        rows.append(row)
    return rows


def unheld_log(started: float, quick: float = 0.0001, **held: float) -> List[Dict[str, Any]]:
    """The two questions of an attempt as the lab's DNS records them on the network that holds nothing: both answered after ``quick``, each with the ``held`` of 0 the server writes (``held`` names a type to give another value)."""
    return [{"name": HOST, "type": kind, "arrived_wall": started + 0.001, "sent_wall": started + 0.001 + quick, "client": "unknown", "held": held.get(kind, 0.0)} for kind in ("AAAA", "A")]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the runs of wrapper#690

def test_the_retail_run_of_the_red_cell_is_red_with_the_a_before_the_aaaa_and_the_inputs_printed():
    problems = he.control("retail", "A", [HOST], lab_rows("retail"), [DATA / "retail.moz.log"], happy_eyeballs=True)
    assert problems, "the retail run of run 49732743388 got its A 37 ms and its AAAA 42 ms after the call: it was not given the network of the lab"
    text = "\n".join(problems)
    assert "the A answer reached Happy Eyeballs before the AAAA answer" in text
    assert "A +37 ms" in text and "AAAA +42 ms" in text, "the message prints when each answer reached Happy Eyeballs, from the call"
    assert "asked +37 ms" in text and "asked +42 ms" in text, "and when each question reached the lab"
    assert "held the A answer" in text, "the lab's input is read too: it held nothing"


def test_the_ours_run_of_the_red_cell_is_red_because_its_answers_came_within_the_same_millisecond():
    problems = he.control("ours", "A", [HOST], lab_rows("ours"), [DATA / "ours.moz.log"], happy_eyeballs=True)
    assert problems and any("held the A answer" in p for p in problems)
    assert any("before the AAAA answer" in p or "within the" in p for p in problems), "both answers reached Happy Eyeballs at +0 ms: nothing separated them"


def test_the_lines_of_happy_eyeballs_a_log_holds_are_judged_whatever_the_preferences_of_the_case_say(tmp_path):
    """On a direct cell of Windows Happy Eyeballs comes from the live rollout, not from a preference: ``happy_eyeballs_on`` of the case is false, and the log of wrapper#690 has the lines all the same."""
    for side, name in (("retail", "retail.moz.log"), ("ours", "ours.moz.log")):
        rows = lab_rows(side)
        on = he.control(side, "A", [HOST], rows, [DATA / name], happy_eyeballs=True)
        off = he.control(side, "A", [HOST], rows, [DATA / name], happy_eyeballs=False)
        assert on and off == on, "%s: the same problems with the preference off as with it on, the lines are there and are judged" % side
        assert any("before the AAAA answer" in p or "within the" in p for p in off)


def test_the_two_runs_of_the_red_cell_were_not_given_the_same_input_as_each_other_either():
    ours = he.control("ours", "A", [HOST], lab_rows("ours"), [DATA / "ours.moz.log"], happy_eyeballs=True)
    retail = he.control("retail", "A", [HOST], lab_rows("retail"), [DATA / "retail.moz.log"], happy_eyeballs=True)
    assert ours and retail, "neither run of the cell was the network of the lab: the family of the first visit was the machine's DNS client, as run 49732743388 read it (ok/4 against ok/6)"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the network of the lab

def test_a_run_whose_a_was_held_and_whose_aaaa_came_first_is_given_the_network(tmp_path):
    started = 1_800_000_000.0
    hold = he.held_seconds()
    # the AAAA reaches Happy Eyeballs at once and the A is held 100 ms behind it; the connection over IPv6 ends the attempt before the A comes
    assert he.control("ours", "A", [HOST], lab_log(started, "A", hold), served(tmp_path, started, {"AAAA": 0.003}), happy_eyeballs=True) == []
    # the A came too, long after the AAAA: the same fact
    assert he.control("retail", "A", [HOST], lab_log(started, "A", hold), served(tmp_path, started, {"AAAA": 0.003, "A": 0.003 + hold}), happy_eyeballs=True) == []


def test_the_twin_network_holds_the_aaaa_and_a_run_given_it_reads_the_a_first(tmp_path):
    started = 1_800_000_000.0
    hold = he.held_seconds()
    assert he.control("retail", "AAAA", [HOST], lab_log(started, "AAAA", hold), served(tmp_path, started, {"A": 0.003, "AAAA": 0.003 + hold}), happy_eyeballs=True) == []
    assert he.control("retail", "A", [HOST], lab_log(started, "AAAA", hold), served(tmp_path, started, {"A": 0.003, "AAAA": 0.003 + hold}), happy_eyeballs=True), "the run was given the twin network and judged by the first one: red"


def test_the_held_answer_first_is_red(tmp_path):
    started = 1_800_000_000.0
    problems = he.control("ours", "A", [HOST], lab_log(started, "A", he.held_seconds()), served(tmp_path, started, {"A": 0.002, "AAAA": 0.060}), happy_eyeballs=True)
    assert any("the A answer reached Happy Eyeballs before the AAAA answer" in p for p in problems)


def test_a_gap_within_the_wait_of_happy_eyeballs_is_red_and_one_beyond_it_is_not(tmp_path):
    started = 1_800_000_000.0
    hold = he.held_seconds()
    inside = he.control("ours", "A", [HOST], lab_log(started, "A", hold), served(tmp_path, started, {"AAAA": 0.003, "A": 0.003 + DELAY_S - 0.005}), happy_eyeballs=True)
    assert any("within the 24 ms Happy Eyeballs waits" in p for p in inside)
    beyond = he.control("ours", "A", [HOST], lab_log(started, "A", hold), served(tmp_path, started, {"AAAA": 0.003, "A": 0.003 + DELAY_S + 0.005}), happy_eyeballs=True)
    assert beyond == []


def test_a_network_whose_held_answer_the_accept_did_not_release_is_red_whatever_the_browser_read(tmp_path):
    """A lab that did not say the accept of the other family released the held answer: a run that happens to read the AAAA first is red all the same, because the input was not the network: the control does not depend on the race it controls."""
    started = 1_800_000_000.0
    problems = he.control("ours", "A", [HOST], lab_log(started, "A", 0.003, released_on=None), served(tmp_path, started, {"AAAA": 0.003}), happy_eyeballs=True)
    assert len(problems) == 1 and "held the A answer" in problems[0] and "did not release it" in problems[0] and "released_on None" in problems[0], problems


def test_a_name_asked_for_one_type_only_has_no_race_to_control_and_the_family_it_chose_is_read_by_the_column(tmp_path):
    started = 1_800_000_000.0
    only_a = [row for row in lab_log(started, "A", he.held_seconds()) if row["type"] == "A"]
    assert he.control("ours", "A", [HOST], only_a, served(tmp_path, started, {"A": 0.003}), happy_eyeballs=True) == [], "IPv6 off in the browser: it asked the A alone, nothing to order"


def test_a_run_that_was_observed_and_left_no_file_is_red_and_one_that_was_not_observed_is_not(tmp_path):
    assert he.control("ours", "A", [HOST], [], [], happy_eyeballs=True) and "no file" in he.control("ours", "A", [HOST], [], [], happy_eyeballs=True)[0]
    assert he.control("ours", "A", [HOST], [], None, happy_eyeballs=True) == []


def test_a_log_with_no_line_of_happy_eyeballs_is_red_where_it_is_on_and_not_judged_where_it_is_off(tmp_path):
    path = tmp_path / "plain.moz.log"
    path.write_text("2026-12-16 06:28:51.742000 UTC - [Parent 1: Main Thread]: V/nsHttp nothing of it\n", encoding="utf-8")
    started = 1_800_000_000.0
    held = lab_log(started, "A", he.held_seconds())
    on = he.control("ours", "A", [HOST], held, [path], happy_eyeballs=True)
    assert len(on) == 1 and "Happy Eyeballs is on in this run" in on[0] and "has no Happy Eyeballs line" in on[0] and "not measured" in on[0], on
    assert he.control("ours", "A", [HOST], held, [path], happy_eyeballs=False) == [], "Happy Eyeballs is off in the run: nothing of it to judge"
    assert he.control("ours", "A", [HOST], lab_log(started, "A", 0.001, released_on=None), [path], happy_eyeballs=False), "the lab's input is judged all the same"


def test_the_state_of_happy_eyeballs_is_the_preference_of_the_case_else_the_default_of_the_release_build():
    data = json.loads((ROOT / "ci" / "firefox-happy-eyeballs-delay.json").read_text(encoding="utf-8"))
    assert data["enabled_by_default"]["value"] == "@IS_NIGHTLY_BUILD@" and he.happy_eyeballs_default() is False
    assert he.happy_eyeballs_on(()) is False and he.happy_eyeballs_on(None) is False
    assert he.happy_eyeballs_on(matrix.HAPPY_EYEBALLS) is True and he.happy_eyeballs_on(matrix.HAPPY_EYEBALLS_OFF) is False


def test_a_cell_that_sets_happy_eyeballs_on_is_red_when_its_runs_wrote_no_line_of_it_and_one_that_does_not_is_not(tmp_path):
    path = tmp_path / "plain.moz.log"
    path.write_text("2026-12-16 06:28:51.742000 UTC - [Parent 1: Main Thread]: V/nsHttp nothing of it\n", encoding="utf-8")
    quiet = [matrix.he_control(cell, matrix.RunData({}, dns_log=lab_rows("ours"), mozlog=[path]), matrix.RunData({}, dns_log=lab_rows("retail"), mozlog=[path]))
             for cell in (next(c for c in matrix.cells_catalogue() if c.id == "e4-sym"), next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46"))]
    on_problems = [p for p in quiet[0][0] if "has no Happy Eyeballs line" in p]
    assert len(on_problems) == 2 and quiet[0][1]["he.control"].startswith("red") and quiet[0][2]["he.control"].startswith("red"), "e4-sym sets the preference on, for ours and for retail"
    assert not [p for p in quiet[1][0] if "has no Happy Eyeballs line" in p], "direct-cli46 sets no preference: the default of the release build is off"


def test_a_log_that_has_attempts_and_none_for_the_name_is_red(tmp_path):
    started = 1_800_000_000.0
    path = tmp_path / "run.moz.log"
    path.write_text(attempt_lines(started, {"AAAA": 0.003}).replace(HOST, "other.test"), encoding="utf-8")
    assert any("made no attempt for the name" in p for p in he.control("ours", "A", [HOST], lab_log(started, "A", he.held_seconds()), [path], happy_eyeballs=True))


def test_the_delay_is_read_from_the_file_the_extractor_writes_and_the_hold_is_four_times_it_and_the_prefetch_of_the_channel():
    data = json.loads((Path(__file__).resolve().parent.parent / "ci" / "firefox-happy-eyeballs-delay.json").read_text(encoding="utf-8"))
    assert data["pref"] == "network.http.happy_eyeballs_resolution_delay" and he.resolution_delay_ms() == data["value_ms"]
    assert he.held_seconds() == pytest.approx(4 * (he.G_MAX_MS + data["value_ms"]) / 1000.0)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the cell

def test_a_direct_cell_that_was_observed_is_red_through_its_references_and_one_that_was_not_is_not():
    cell = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    retail = matrix.RunData({}, dns_log=lab_rows("retail"), mozlog=[DATA / "retail.moz.log"])
    ours = matrix.RunData({}, dns_log=lab_rows("ours"), mozlog=[DATA / "ours.moz.log"])
    problems, mine, theirs = matrix.he_control(cell, ours, retail)
    assert problems and all(p.startswith("he.control ") for p in problems)
    assert mine["he.control"].startswith("red") and theirs["he.control"].startswith("red")
    quiet = matrix.he_control(cell, matrix.RunData({}), matrix.RunData({}))
    assert quiet == ([], {}, {}), "a run the harness did not observe is not judged"


def test_the_problems_of_the_control_column_are_controls_of_the_lab_with_their_cell_and_other_problems_are_not():
    mine = matrix.CellResult("direct-cli46", [], ["he.control ours dual.test: the network held nothing", "the retail reading tcp.dual was not measured"])
    assert matrix.he_control_problems([mine, matrix.CellResult("e4-sym", [])]) == ["direct-cli46: he.control ours dual.test: the network held nothing"]


def test_a_run_behind_a_road_resolves_nothing_itself_and_is_not_observed():
    proxy = next(c for c in matrix.cells_catalogue() if c.road is not None and c.executor == matrix.EXECUTOR_CELLS)
    assert not matrix.observed_by_the_control(proxy.executor, proxy.road, proxy.workload)
    direct = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    assert matrix.observed_by_the_control(direct.executor, direct.road, direct.workload)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the hint of the HTTPS record

def hint_run(tmp_path: Path, name: str, started: float, answers: Dict[str, float], **hint: float) -> List[Path]:
    folder = tmp_path / name
    folder.mkdir()
    return served(folder, started, answers, **hint)


def test_a_connection_started_from_the_hint_of_the_https_record_is_a_third_source_and_is_not_judged_by_the_order_of_the_answers(tmp_path):
    """Run 49763501227, Linux pair 2: ``OnHTTPSRecord status=0`` at +0.1 ms and ``HandleConnectionResult addr=[2001:db8:651::65] isUDP=1`` at +32 ms, with no ``OnARecord`` or ``OnAAAARecord`` before it, in the Firefox log of
    ours (e4-sym) and of retail (``mozlog-retail-cli46_hint_network.http.happy_eyeballs_enabled_True``). The control said ``neither address answer reached Happy Eyeballs`` for both."""
    started = 1_800_000_000.0
    log = hint_run(tmp_path, "hint", started, {}, https=0.0001, connected=0.032)
    lab = lab_log(started, "A", he.held_seconds())
    assert he.control("ours", "A", [HOST], lab, log, happy_eyeballs=True) == []
    assert he.control("retail", "A", [HOST], lab, log, happy_eyeballs=True) == []
    assert he.sources([HOST], lab, log) == {HOST: he.HINT}


def test_an_address_answer_before_the_connection_is_the_source_whatever_the_hint_says(tmp_path):
    started = 1_800_000_000.0
    lab = lab_log(started, "A", he.held_seconds())
    log = hint_run(tmp_path, "aaaa", started, {"AAAA": 0.003}, https=0.0001, connected=0.032)
    assert he.control("ours", "A", [HOST], lab, log, happy_eyeballs=True) == []
    assert he.sources([HOST], lab, log) == {HOST: "AAAA"}
    # the held answer first is red whether or not the hint is there to be had
    late = hint_run(tmp_path, "held-first", started, {"A": 0.002, "AAAA": 0.060}, https=0.0001, connected=0.080)
    assert any("the A answer reached Happy Eyeballs before the AAAA answer" in p for p in he.control("ours", "A", [HOST], lab, late, happy_eyeballs=True))


def test_a_hint_that_failed_is_no_source_and_a_log_with_no_answer_at_all_is_still_red(tmp_path):
    started = 1_800_000_000.0
    lab = lab_log(started, "A", he.held_seconds())
    log = hint_run(tmp_path, "failed", started, {}, connected=0.032)
    problems = he.control("ours", "A", [HOST], lab, log, happy_eyeballs=True)
    assert len(problems) == 1 and "neither address answer reached Happy Eyeballs" in problems[0]
    assert he.sources([HOST], lab, log) == {HOST: None}


def test_ours_and_retail_that_took_their_first_address_from_the_hint_are_the_same_as_each_other(tmp_path):
    started = 1_800_000_000.0
    cell = next(c for c in matrix.cells_catalogue() if c.id == "e4-sym")
    ours = matrix.RunData({}, dns_log=unheld_log(started), mozlog=hint_run(tmp_path, "ours", started, {}, https=0.0001, connected=0.032))
    retail = matrix.RunData({}, dns_log=unheld_log(started), mozlog=hint_run(tmp_path, "retail", started, {}, https=0.0001, connected=0.036))
    problems, mine, theirs = matrix.he_control(cell, ours, retail)
    assert problems == [] and mine["he.control"] == "ok" and theirs["he.control"] == "ok", problems


def test_ours_from_the_hint_and_retail_from_the_aaaa_are_red_because_ours_is_not_the_same_as_retail(tmp_path):
    started = 1_800_000_000.0
    cell = next(c for c in matrix.cells_catalogue() if c.id == "e4-sym")
    ours = matrix.RunData({}, dns_log=unheld_log(started), mozlog=hint_run(tmp_path, "ours", started, {}, https=0.0001, connected=0.032))
    retail = matrix.RunData({}, dns_log=unheld_log(started), mozlog=hint_run(tmp_path, "retail", started, {"AAAA": 0.003}, https=0.0001, connected=0.032))
    problems, mine, theirs = matrix.he_control(cell, ours, retail)
    assert len(problems) == 1 and problems[0].startswith("he.control ours %s: " % HOST) and "from the HTTPS hint and retail's from the address answer" in problems[0] and "not the same as retail" in problems[0], problems
    assert mine["he.control"] == "red (1)" and theirs["he.control"] == "ok"
    assert matrix.he_control_problems([matrix.CellResult("e4-sym", [], problems)]) == ["e4-sym: " + problems[0]], "it is a problem of the control: no finding about ours"


def test_a_name_ours_asked_for_one_type_only_has_no_source_to_compare_with_retail_s(tmp_path):
    """IPv6 off in the browser (e4-v6off): the A alone was asked, and its family is the difference ``tcp.<dest>`` reads."""
    started = 1_800_000_000.0
    only_a = [row for row in lab_log(started, "A", he.held_seconds()) if row["type"] == "A"]
    assert he.sources([HOST], only_a, hint_run(tmp_path, "v6off", started, {"A": 0.003})) == {HOST: None}
    assert he.same_source_as_retail([HOST], {HOST: None}, {HOST: he.HINT}) == []
