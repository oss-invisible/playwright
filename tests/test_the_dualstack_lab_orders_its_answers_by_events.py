"""The dual-stack lab gives Happy Eyeballs its race by EVENTS, and the control judges it by events (``_dualstack_heorder``, ``_dualstack_latency``, ``_dualstack_dns``, ``_dualstack_services``).

* The control reads the preference of each attempt (``CreateHappyEyeballs ipPref=N``, ``third_party/rust/happy-eyeballs/src/lib.rs`` ``IpPreference``) and, on the network that holds nothing, judges the answer of the family the
  attempt prefers: it reached Happy Eyeballs before the other one or before the timer the attempt had set ran out, else the run is a lab error. The two real attempts below are the cases the rule comes from.
* The held answer of the lab is released when the site has accepted a connection of the same client over the other family, never after a time; a time is only the guard, and a guard that ran out is a lab blocked.
* The A answer of a name of a network that says ``aaaa_first`` is sent after an AAAA answer of the name was sent to the same client in the same run: the first lookup of a run is ordered, a later one finds the AAAA already
  sent and does not wait. A and AAAA are not paired one for one: on Linux glibc sends both of a lookup together from one socket and returns only when it holds both, and the lookup of Firefox that asks the A alone comes from another.
"""
from __future__ import annotations

import datetime
import json
import socket
import struct
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_dns as dns  # noqa: E402
import _dualstack_heorder as he  # noqa: E402
import _dualstack_latency as latency  # noqa: E402
import _dualstack_services as services  # noqa: E402
from test_the_dualstack_control_reads_what_happy_eyeballs_was_given import DATA, HOST, attempt_lines, lab_log, served, unheld_log  # noqa: E402
from test_the_lab_network_holds_one_answer_of_a_name import BOTH, DEADLINE, Running, query, zone  # noqa: E402

pytestmark = pytest.mark.unit

STARTED = 1_800_000_000.0
#: The two attempts of the logs of the runs the rule comes from, cut to the lines of one attempt (the lines of Happy Eyeballs, from its ctor to its dtor, as Firefox wrote them): retail on the IPv4-only home (``cli4``), where the
#: attempt for ``dual.test`` was created with ipPref=1 and the AAAA never reached Happy Eyeballs (run 50536673850, ``names-only-literal``'s reference), and retail on the dual-stack home with a first startup, where the A reached it 59 ms
#: and the AAAA 60 ms after the call, with the timer of 24 ms set at the failure of the HTTPS record (run 50531001205, ``remote-cli46``'s reference).
NAMES_ONLY_LITERAL = DATA / "names-only-literal.retail.moz.log"
REMOTE_CLI46 = DATA / "remote-cli46.retail.moz.log"
DUAL = "dual.test"


def dual_rows() -> List[Dict[str, Any]]:
    """The two questions of ``dual.test`` as the lab's DNS records them on the network that holds nothing."""
    return [{"name": DUAL, "type": kind, "arrived_wall": 1.0, "sent_wall": 1.0001, "answered_after": 0.0001, "client": "unknown", "held": 0.0} for kind in ("AAAA", "A")]


def judge(path: Path, side: str = "retail", **keywords: Any) -> List[str]:
    return he.control(side, None, [DUAL], dual_rows(), [path], happy_eyeballs=True, **keywords)


def stamp(offset: float) -> str:
    return datetime.datetime.fromtimestamp(STARTED + offset, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f") + " UTC"


def attempt_with_timer(tmp_path: Path, name: str, https_at: float, answers: Dict[str, float], timer_ms: int = 24) -> List[Path]:
    """The log of one attempt (ipPref=0) of ``HOST`` whose HTTPS record failed at ``https_at`` and set its timer then, as Firefox writes it (``SetupTimer`` right after the answer that started the wait), and whose address answers came at ``answers``."""
    head = "[Parent 1: Socket Thread]: V/nsHttp "
    lines = [(0.0, "HappyEyeballsConnectionAttempt ctor 20abc retryWithoutTRR=0"), (0.0, "CreateHappyEyeballs ipPref=0")]
    for index in (0, 1, 2):
        lines += [(0.0, "HappyEyeballsEvent::Tag::SendDnsQuery id=%d hostname=%s" % (index, HOST)), (0.0, "HappyEyeballsConnectionAttempt::SetupDnsFlags [this=20abc aType=%d] " % index)]
    lines += [(https_at, "HappyEyeballsConnectionAttempt::OnHTTPSRecord 20abc status=804b001e id=0"), (https_at, "HappyEyeballsConnectionAttempt::SetupTimer to %dus [this=20abc]." % (timer_ms * 1000))]
    lines += [(offset, "HappyEyeballsConnectionAttempt::On%sRecord: this=20abc status 0 id=%d" % (kind, 1 if kind == "AAAA" else 2)) for kind, offset in answers.items()]
    lines.append((max(answers.values()) + 0.001, "HappyEyeballsConnectionAttempt dtor 20abc"))
    path = tmp_path / (name + ".moz.log")
    path.write_text("".join("%s - %s%s\n" % (stamp(offset), head, text) for offset, text in sorted(lines, key=lambda item: item[0])), encoding="utf-8")
    return [path]


# ---------------------------------------------------------------------------------------------------------------------------------------------- what the control reads of an attempt

def test_the_preference_and_the_instant_of_the_first_timer_are_read_from_the_log_of_the_attempt():
    (attempt,) = he.read_attempts(NAMES_ONLY_LITERAL.read_text(encoding="utf-8").splitlines())
    assert getattr(attempt, "ip_pref", None) == 1, "CreateHappyEyeballs ipPref=1 is the line after the ctor of the attempt: it prefers IPv4"
    assert attempt.timer_ms == 24 and getattr(attempt, "timer_at", None) is not None and abs((attempt.timer_at - attempt.started) - 0.000327) < 0.00002, "the first SetupTimer line, 24 ms, 327 us after the call"
    (remote,) = he.read_attempts(REMOTE_CLI46.read_text(encoding="utf-8").splitlines())
    assert getattr(remote, "ip_pref", None) == 0 and remote.timer_ms == 24 and abs((getattr(remote, "timer_at", 0.0) - remote.started) - 0.000096) < 0.00002


def test_the_preference_line_belongs_to_the_attempt_whose_ctor_came_just_before_it():
    def stamp(offset: float) -> str:
        import datetime
        return datetime.datetime.fromtimestamp(STARTED + offset, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f") + " UTC"

    lines = []
    for index, (pointer, pref) in enumerate((("aaa", 0), ("bbb", 1), ("ccc", None))):
        lines.append("%s - [Parent 1: Socket Thread]: V/nsHttp HappyEyeballsConnectionAttempt ctor %s retryWithoutTRR=0" % (stamp(index * 0.001), pointer))
        if pref is not None:
            lines.append("%s - [Parent 1: Socket Thread]: V/nsHttp CreateHappyEyeballs ipPref=%d" % (stamp(index * 0.001), pref))
    assert [getattr(a, "ip_pref", "missing") for a in he.read_attempts(lines)] == [0, 1, None], "an attempt whose ctor has no preference line after it has none"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the preferred answer on the network that holds nothing

def test_the_attempt_is_of_the_name_asked_about_when_the_https_question_carries_the_port():
    """Firefox 162 asks the HTTPS record of a port that is not 443 as ``_<port>._https.<name>``, where Firefox 159 logged the name alone: the attempt is the one of ``<name>`` all the same."""
    head = " - [Parent 7317: Socket Thread]: V/nsHttp "
    events = ["HappyEyeballsConnectionAttempt ctor 7fba22c45bc0 retryWithoutTRR=0", "CreateHappyEyeballs ipPref=0",
              "HappyEyeballsEvent::Tag::SendDnsQuery id=0 hostname=_39543._https.dual.test", "HappyEyeballsConnectionAttempt::SetupDnsFlags [this=7fba22c45bc0 aType=0] ",
              "HappyEyeballsEvent::Tag::SendDnsQuery id=1 hostname=dual.test", "HappyEyeballsConnectionAttempt::SetupDnsFlags [this=7fba22c45bc0 aType=1] "]
    (attempt,) = he.read_attempts(["2026-12-26 23:49:57.%06d UTC%s%s" % (311600 + i, head, event) for i, event in enumerate(events)])
    assert attempt.host == "dual.test"


def test_a_client_with_ipv4_only_that_prefers_the_a_and_got_it_first_is_in_the_conditions_of_the_lab_though_the_aaaa_never_came():
    """names-only-literal: ipPref=1, the A reached Happy Eyeballs 0.34 ms after the call, the IPv4 connection succeeded 7.4 ms after it, the AAAA never reached it. The lab had nothing to order: the preferred answer was first."""
    assert judge(NAMES_ONLY_LITERAL) == []


def test_a_run_whose_preferred_aaaa_came_after_the_a_and_after_its_timer_is_a_lab_error_and_the_message_says_what_was_seen():
    """remote-cli46: ipPref=0, the timer of 24 ms was set at the failure of the HTTPS record (+0.1 ms), the A reached Happy Eyeballs at +59.3 ms and the AAAA at +59.7 ms: the machine ordered the two answers, not the lab."""
    problems = judge(REMOTE_CLI46)
    assert len(problems) == 1, problems
    text = problems[0]
    assert text.startswith("retail %s: lab error: retail was outside the conditions of the lab: " % DUAL), text
    assert "the AAAA answer, the one the attempt prefers (ipPref=0)" in text and "after the A answer" in text, text
    assert "A +59 ms" in text and "AAAA +60 ms" in text and "the timer was set at +0 ms for 24 ms" in text, "the inputs: when each answer reached Happy Eyeballs, the timer and the instant it was set: %s" % text
    assert "the lab's DNS sent it" in text, "and when the lab sent each answer"


def test_the_timer_runs_out_at_the_instant_of_its_line_plus_its_length_not_at_the_start_of_the_attempt(tmp_path):
    """The HTTPS record failed late (+30 ms) and the timer of 24 ms was set then: it runs out at +54 ms. The preferred AAAA that reached Happy Eyeballs at +40 ms, after the A at +31 ms, is inside the wait; at +60 ms it is not."""
    inside = he.control("ours", None, [HOST], unheld_log(STARTED), attempt_with_timer(tmp_path, "inside", 0.030, {"A": 0.031, "AAAA": 0.040}), happy_eyeballs=True)
    assert inside == []
    beyond = he.control("ours", None, [HOST], unheld_log(STARTED), attempt_with_timer(tmp_path, "beyond", 0.030, {"A": 0.031, "AAAA": 0.060}), happy_eyeballs=True)
    assert len(beyond) == 1 and "lab error" in beyond[0] and "6 ms after the timer it had set ran out (the timer was set at +30 ms for 24 ms)" in beyond[0], beyond


def test_an_attempt_that_prefers_the_a_and_got_it_after_the_aaaa_and_after_its_timer_is_a_lab_error(tmp_path):
    started = STARTED
    inside = he.control("ours", None, [HOST], unheld_log(started), served(tmp_path, started, {"AAAA": 0.003, "A": 0.020}, 24, ip_pref=1), happy_eyeballs=True)
    assert inside == [], "the A reached Happy Eyeballs inside the timer"
    (tmp_path / "b").mkdir()
    beyond = he.control("ours", None, [HOST], unheld_log(started), served(tmp_path / "b", started, {"AAAA": 0.003, "A": 0.040}, 24, ip_pref=1), happy_eyeballs=True)
    assert len(beyond) == 1 and "lab error: ours was outside the conditions of the lab" in beyond[0] and "the A answer, the one the attempt prefers (ipPref=1)" in beyond[0], beyond


def test_an_attempt_of_one_family_has_no_race_to_judge(tmp_path):
    started = STARTED
    for pref in (2, 3):      # Ipv6Only, Ipv4Only (the enum of Firefox 159)
        (tmp_path / str(pref)).mkdir()
        assert he.control("ours", None, [HOST], unheld_log(started), served(tmp_path / str(pref), started, {"A": 0.003}, 24, ip_pref=pref), happy_eyeballs=True) == [], pref


def test_an_attempt_with_no_preference_line_is_not_measured_and_is_a_problem(tmp_path):
    started = STARTED
    problems = he.control("ours", None, [HOST], unheld_log(started), served(tmp_path, started, {"AAAA": 0.003}, 24, ip_pref=None), happy_eyeballs=True)
    assert len(problems) == 1 and "not measured" in problems[0] and "ipPref" in problems[0], problems
    (tmp_path / "held").mkdir()
    held = he.control("ours", "A", [HOST], lab_log(started, "A", 0.080), served(tmp_path / "held", started, {"AAAA": 0.003}, 24, ip_pref=None), happy_eyeballs=True)
    assert len(held) == 1 and "not measured" in held[0], "on a network that holds a type too: an absence is not an accord"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab's records: what released the answer, and the order

def test_a_held_answer_with_no_accept_to_release_it_is_a_problem_whatever_time_it_waited(tmp_path):
    """The lab that held the AAAA a long time and did not say the accept of the IPv4 connection released it: the hold was a time."""
    started = STARTED
    files = served(tmp_path, started, {"A": 0.003, "AAAA": 0.080}, 24)
    problems = he.control("ours", "AAAA", [HOST], lab_log(started, "AAAA", 10.0, released_on=None), files, happy_eyeballs=True)
    assert len(problems) == 1 and "held the AAAA answer" in problems[0] and "did not release it" in problems[0], problems
    assert he.control("ours", "AAAA", [HOST], lab_log(started, "AAAA", 0.080), files, happy_eyeballs=True) == []


def test_a_guard_that_ran_out_is_a_lab_blocked_and_is_named_so(tmp_path):
    started = STARTED
    files = served(tmp_path, started, {"A": 0.003, "AAAA": 0.080}, 24)
    problems = he.control("ours", "AAAA", [HOST], lab_log(started, "AAAA", 10.0, released_on="guard"), files, happy_eyeballs=True)
    assert len(problems) == 1 and problems[0].startswith("ours %s: blocked: " % HOST) and "for the client unknown" in problems[0], problems
    rows = [dict(row, order="after-aaaa", order_guard_expired=row["type"] == "A") for row in unheld_log(started)]
    (tmp_path / "order").mkdir()
    order = he.control("retail", None, [HOST], rows, served(tmp_path / "order", started, {"AAAA": 0.003, "A": 0.004}, 24), happy_eyeballs=True)
    assert len(order) == 1 and order[0].startswith("retail %s: blocked: " % HOST) and "AAAA answer of %s having been sent first to the client unknown" % HOST in order[0], order


def test_a_guard_that_ran_out_for_a_name_the_browser_asked_one_type_of_is_a_lab_blocked_too(tmp_path):
    """IPv6 off in the browser: the A alone was asked, and it went at its guard. The control judges no race there, and says the lab was blocked."""
    started = STARTED
    rows = [dict(row, order="after-aaaa", order_guard_expired=True, client="cli46") for row in unheld_log(started) if row["type"] == "A"]
    problems = he.control("ours", None, [HOST], rows, served(tmp_path, started, {"A": 0.003}, 24, ip_pref=3), happy_eyeballs=True)
    assert len(problems) == 1 and problems[0].startswith("ours %s: blocked: " % HOST) and "AAAA answer of %s having been sent first to the client cli46" % HOST in problems[0], problems
    held = [dict(row, released_on="guard", client="cli46") for row in lab_log(started, "A", 10.0, released_on=None) if row["type"] == "A"]
    (tmp_path / "held").mkdir()
    problems = he.control("ours", "A", [HOST], held, served(tmp_path / "held", started, {"A": 0.003}, 24, ip_pref=3), happy_eyeballs=True)
    assert len(problems) == 1 and "blocked: " in problems[0] and "held A answer" in problems[0] and "the client cli46" in problems[0], problems


def test_a_network_that_says_aaaa_first_has_the_lab_say_the_a_was_sent_after_the_aaaa(tmp_path):
    started = STARTED
    files = served(tmp_path, started, {"AAAA": 0.003, "A": 0.004}, 24)
    ordered = [dict(row, order="after-aaaa", order_guard_expired=False) if row["type"] == "A" else row for row in unheld_log(started)]
    assert he.control("ours", None, [HOST], ordered, files, happy_eyeballs=True, aaaa_first=True) == []
    problems = he.control("ours", None, [HOST], unheld_log(started), files, happy_eyeballs=True, aaaa_first=True)
    assert len(problems) == 1 and "was to send the AAAA answer first" in problems[0] and "order None" in problems[0], problems


# ---------------------------------------------------------------------------------------------------------------------------------------------- the profile

def test_the_profile_of_a_network_that_sends_the_aaaa_first_lists_the_names_and_a_held_type_cannot_come_with_it(tmp_path):
    profile = tmp_path / "latency.json"
    with pytest.raises(ValueError):
        latency.write_network(profile, he.HELD_AAAA, [BOTH], aaaa_first=True)
    with pytest.raises(ValueError):
        latency.write_profile(profile, he.HELD_A, [BOTH], 1.0, aaaa_first=True)
    latency.write_network(profile, None, [BOTH], aaaa_first=True)
    on = latency.Profile(profile)
    assert on.aaaa_first(BOTH) and not on.aaaa_first("v4only.test") and on.release_of(BOTH, "A") == latency.AFTER_AAAA and on.release_of(BOTH, "AAAA") is None and on.release_of("v4only.test", "A") is None
    assert on.delay_of(BOTH, "A") == 0.0, "the A is ordered, not held: its record says held 0"
    assert json.loads(profile.read_text(encoding="utf-8"))["aaaa_first"] is True
    latency.write_network(profile, None, [BOTH])
    assert not latency.Profile(profile).aaaa_first(BOTH) and json.loads(profile.read_text(encoding="utf-8"))["aaaa_first"] is False, "the default is the network that holds nothing"


def test_the_channel_of_the_accepts_is_derived_from_the_profile_file_and_counts_the_connections_of_a_client_and_a_family(tmp_path):
    profile = latency.Profile(tmp_path / "latency.json")
    reader = latency.Profile(tmp_path / "latency.json")      # another process: the same path, its own object
    assert reader.accepts.count("cli46", 4) == 0, "no file yet is no connection accepted"
    profile.accepts.record("cli46", 4)
    profile.accepts.record("cli46", 4)
    profile.accepts.record("cli46", 6)
    profile.accepts.record("cli4", 4)
    assert reader.accepts.count("cli46", 4) == 2 and reader.accepts.count("cli46", 6) == 1 and reader.accepts.count("cli4", 4) == 1 and reader.accepts.count("cli6", 4) == 0
    assert reader.accepts.count(None, 4) == 3 and reader.accepts.count(None, 6) == 1, "every client, for a reader that does not know whose question it answers"
    assert latency.Accepts(None).count("cli46", 4) == 0 and latency.Accepts(None).record("cli46", 4) is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab's DNS

def raw_profile(path: Path, held: Optional[str], names: List[str], seconds: float, aaaa_first: bool) -> None:
    """The file the harness writes, as the servers read it (its keys are the contract between the two): written here by hand."""
    path.write_text(json.dumps({"held": held, "names": names, "seconds": seconds, "aaaa_first": aaaa_first}, sort_keys=True) + "\n", encoding="utf-8")


def test_the_a_asked_first_is_answered_after_the_aaaa_on_a_network_that_sends_the_aaaa_first(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        assert lab.ask_together(BOTH, ("A", "AAAA")) == ["AAAA", "A"], "the A was sent first on the wire and the lab answered the AAAA first"
        rows = lab.log()
    a = next(r for r in rows if r["type"] == "A")
    aaaa = next(r for r in rows if r["type"] == "AAAA")
    assert a.get("order") == "after-aaaa" and a.get("order_guard_expired") is False, a
    assert a["sent_mono"] >= aaaa["sent_mono"], "the A answer was sent after the AAAA answer"
    assert a["held"] == 0.0 and aaaa["held"] == 0.0 and "order" not in aaaa, "nothing is held by time, and only the A is ordered"


def test_the_aaaa_asked_first_leaves_the_a_nothing_to_wait_for(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        assert lab.ask_together(BOTH, ("AAAA", "A")) == ["AAAA", "A"]
        rows = lab.log()
    assert next(r for r in rows if r["type"] == "A").get("order") == "after-aaaa"


def test_a_later_lookup_of_the_run_finds_the_aaaa_already_sent_and_its_a_does_not_wait(tmp_path):
    """The first lookup of a run is ordered (its A waits for its AAAA); the lookups that follow in the same run, of both types or of the A alone, find the AAAA sent and go out at once, never at the guard."""
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        assert lab.ask_together(BOTH, ("A", "AAAA")) == ["AAAA", "A"]
        assert sorted(lab.ask_together(BOTH, ("A", "AAAA"))) == ["A", "AAAA"], "the second lookup of the run: both answers came, the A with no wait"
        assert lab.ask_together(BOTH, ("A",)) == ["A"], "the A alone of a later lookup waited for an AAAA that no one asks"
        rows = lab.log()
    a_rows = [r for r in rows if r["type"] == "A"]
    assert len(a_rows) == 3, rows
    assert [(r.get("order"), r.get("order_guard_expired")) for r in a_rows] == [("after-aaaa", False)] * 3, "no A of the run went out at its guard"


def test_the_a_of_the_pair_glibc_sends_from_one_socket_and_the_a_asked_alone_from_another_both_go_after_the_aaaa_of_the_pair(tmp_path):
    """On Linux glibc sends the A and the AAAA of a lookup together from ONE socket (two identifiers) and returns only when it holds both, while the lookup of Firefox that asks the A alone comes from another socket: two A
    questions and one AAAA question of the name. Each A goes out after the AAAA, none at the guard (30 s), so that glibc is given its AAAA and Happy Eyeballs receives it."""
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        alone, pair = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            for sock in (alone, pair):
                sock.settimeout(DEADLINE)
            alone.sendto(query(BOTH, "A", 11), ("127.0.0.1", lab.port))
            pair.sendto(query(BOTH, "A", 21), ("127.0.0.1", lab.port))
            pair.sendto(query(BOTH, "AAAA", 22), ("127.0.0.1", lab.port))
            got = {"alone": [], "pair": []}
            for label, sock, count in (("pair", pair, 2), ("alone", alone, 1)):
                for _ in range(count):
                    try:
                        packet, _source = sock.recvfrom(4096)
                    except socket.timeout:
                        pytest.fail("the lookup of the %s got %s of its %d answers within the deadline: an A waited for an AAAA that was already sent (the guard is 30 s)" % (label, got[label], count))
                    got[label].append(struct.unpack(">H", packet[:2])[0])
        finally:
            alone.close()
            pair.close()
        rows = lab.log()
    assert got["pair"][0] == 22 and sorted(got["pair"]) == [21, 22] and got["alone"] == [11], got
    kinds = [r["type"] for r in rows]
    assert sorted(kinds) == ["A", "A", "AAAA"], kinds
    a_rows = [r for r in rows if r["type"] == "A"]
    aaaa = next(r for r in rows if r["type"] == "AAAA")
    assert all(r["sent_mono"] >= aaaa["sent_mono"] for r in a_rows), "the AAAA answer was sent before both A answers: %s" % [(r["type"], r["sent_mono"]) for r in rows]
    assert len(a_rows) == 2 and all(r.get("order") == "after-aaaa" and r.get("order_guard_expired") is False for r in a_rows), a_rows


def test_a_name_the_profile_does_not_list_is_answered_in_the_order_it_was_asked_on_a_network_that_sends_the_aaaa_first(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        assert lab.ask_together("v4only.test", ("A", "AAAA")) == ["A", "AAAA"]
        rows = lab.log()
    assert all("order" not in r for r in rows if r["name"] == "v4only.test")


def test_an_a_with_no_aaaa_to_follow_goes_when_its_guard_runs_out_and_the_record_says_so(tmp_path):
    """IPv6 off in the browser on a network that says the AAAA is first: the A has no AAAA to wait for. It goes, at the guard, and the record names it (the control reads that as a lab blocked)."""
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 0.05, True)
        assert lab.ask_together(BOTH, ("A",)) == ["A"]
        rows = lab.log()
    assert rows[0].get("order") == "after-aaaa" and rows[0].get("order_guard_expired") is True, rows


def the_worker_of_the_first_answer_writes_last(monkeypatch: pytest.MonkeyPatch, first: Callable[[Dict[str, Any]], bool], second: Callable[[Dict[str, Any]], bool]) -> None:
    """The record of the answer ``first`` reaches the log after the one of the answer ``second``, which was sent later. Each held answer is sent by a worker of its own, which hands its record over after the send: a machine that
    stops the first worker between the two does this by itself (run 51136277135, jobs 157919901839 and 157919901594: a test that read the records by their place was red)."""
    complete, the_second_is_in = dns.ZoneServer._complete, threading.Event()

    def late(server: dns.ZoneServer, exchange: Any) -> None:
        record = exchange.record or {}
        if first(record):
            assert the_second_is_in.wait(DEADLINE), "the test is not the case: the second answer was never recorded"
        complete(server, exchange)
        if second(record):
            the_second_is_in.set()

    monkeypatch.setattr(dns.ZoneServer, "_complete", late)


def the_a_of_two_runs_one_released_by_its_guard_and_one_by_its_aaaa(tmp_path: Path) -> None:
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 0.05, True)
        assert lab.ask_together(BOTH, ("A",)) == ["A"]      # by the guard: no AAAA came
        raw_profile(lab.profile, None, [BOTH], 30.25, True)
        assert lab.ask_together(BOTH, ("A", "AAAA")) == ["AAAA", "A"]
        rows = lab.log()
    by_question = sorted((r for r in rows if r["type"] == "A"), key=lambda r: r["arrived_mono"])      # the first question waited 50 ms at its guard before the second was asked: more than a tick of the clock on any system
    assert [r.get("order_guard_expired") for r in by_question] == [True, False], rows


def test_the_a_that_the_guard_let_go_does_not_release_the_a_of_the_next_run_before_its_aaaa(tmp_path):
    the_a_of_two_runs_one_released_by_its_guard_and_one_by_its_aaaa(tmp_path)


def test_the_two_a_are_told_apart_whichever_worker_wrote_its_record_first(tmp_path, monkeypatch):
    the_worker_of_the_first_answer_writes_last(monkeypatch, lambda r: r.get("order_guard_expired") is True, lambda r: r.get("order_guard_expired") is False)
    the_a_of_two_runs_one_released_by_its_guard_and_one_by_its_aaaa(tmp_path)


def test_the_aaaa_answers_of_a_run_that_was_left_behind_do_not_release_the_a_of_the_next_run(tmp_path):
    """The lab's DNS lives for many runs and the harness writes the profile before each of them: two AAAA answers of a run (a browser that asked more AAAA than A) are not the AAAA the A of the next run waits for."""
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        for ident in (1, 2):
            assert lab.ask_together(BOTH, ("AAAA",)) == ["AAAA"]
        lab.log()
        raw_profile(lab.profile, None, [BOTH], 30.25, True)      # the profile of the next run
        hold = lab.server._hold_of(dns.parse(query(BOTH, "A", 9)), "127.0.0.1", None)
        assert hold is not None and hold.kind == latency.AFTER_AAAA and not hold.ready(), "the A of the next run goes out before its own AAAA: an AAAA of the run before released it"


def test_the_a_asked_first_in_a_run_after_one_with_more_aaaa_than_a_is_answered_after_its_aaaa(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        for ident in (1, 2):
            assert lab.ask_together(BOTH, ("AAAA",)) == ["AAAA"]
        lab.log()
        raw_profile(lab.profile, None, [BOTH], 30.25, True)
        assert lab.ask_together(BOTH, ("A", "AAAA")) == ["AAAA", "A"], "the A of the next run went out before its AAAA"
        rows = lab.log()
    a = [r for r in rows if r["type"] == "A"][-1]
    assert a.get("order") == "after-aaaa" and a.get("order_guard_expired") is False, a


def test_a_held_answer_is_ready_when_a_connection_of_its_client_over_the_other_family_was_accepted_after_its_question(tmp_path):
    profile = tmp_path / "latency.json"
    raw_profile(profile, "AAAA", [BOTH], 30.0, False)
    server = dns.ZoneServer(["127.0.0.1"], 0, zone(), None, "test", latency.Profile(profile))
    accepts = latency.Profile(profile).accepts
    accepts.record("unknown", 4)      # a connection accepted BEFORE the question: it releases nothing
    held = server._hold_of(dns.parse(query(BOTH, "AAAA", 7)), "127.0.0.1", None)
    assert held is not None and held.kind == latency.ACCEPT and not held.ready(), "the accept that came before the question is not the one waited for"
    accepts.record("unknown", 6)
    assert not held.ready(), "a connection over the family of the held answer is not the one waited for"
    accepts.record("cli46", 4)
    assert not held.ready(), "a connection of another client is not the one waited for"
    accepts.record("unknown", 4)
    assert held.ready(), "the next IPv4 connection of its own client"
    other = server._hold_of(dns.parse(query(BOTH, "A", 8)), "127.0.0.1", None)
    assert other is None, "the type that is not held is sent at once"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the services accept, the lab's DNS and DoH release

class _Lab:
    """The services of the lab on the loopback, the lab's DNS in this process, and the profile both read: the DNS and the site meet only through the profile file, as in the two processes of the lab."""

    def __init__(self, tmp_path: Path) -> None:
        self.profile = tmp_path / "latency.json"
        raw_profile(self.profile, "AAAA", [BOTH], 30.0, False)
        self.records: List[Dict[str, Any]] = []
        self.services = services.Services(services.loopback_plan(), tmp_path / "services", namespace="unit", latency=latency.Profile(self.profile))
        self.ports = self.services.start()
        self.dns = dns.ZoneServer(["127.0.0.1"], 0, zone(), self.records.append, "test", latency.Profile(self.profile))
        self.dns.start()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(DEADLINE)

    def close(self) -> None:
        self.sock.close()
        self.dns.stop()
        leftovers = self.services.stop()
        assert leftovers == [], "threads of the services outlived their close: %s" % leftovers

    def ask(self, kind: str, ident: int) -> None:
        self.sock.sendto(query(BOTH, kind, ident), ("127.0.0.1", self.dns.ports[("127.0.0.1", "udp")]))

    def answered(self) -> int:
        try:
            packet, _source = self.sock.recvfrom(4096)
        except socket.timeout:
            pytest.fail("no answer came: the held AAAA was not released by the accept of the connection of its client over IPv4 (and its guard is 30 s)")
        return struct.unpack(">H", packet[:2])[0]

    def connect(self, family: int) -> None:
        address = "127.0.0.1" if family == 4 else "::1"
        with socket.create_connection((address, self.ports["site"]), timeout=DEADLINE):
            pass


def test_the_site_that_accepts_the_ipv4_connection_of_a_client_releases_its_held_aaaa(tmp_path):
    lab = _Lab(tmp_path)
    try:
        lab.ask("AAAA", 1)
        lab.ask("A", 2)
        assert lab.answered() == 2, "the A is answered at once, the AAAA is held"
        lab.connect(4)      # what Happy Eyeballs does after the A: the site accepts, the lab's DNS (another process in the lab) reads it in the profile's folder
        assert lab.answered() == 1, "the AAAA goes out when the IPv4 connection of its client was accepted"
        lab.dns.flush()
        rows = {r["type"]: r for r in lab.records}
    finally:
        lab.close()
    assert rows["AAAA"].get("released_on") == "accept" and "released_on" not in rows["A"], rows
    assert rows["AAAA"]["held"] == 30.0, "the record keeps the guard it was given"


def test_the_doh_of_the_lab_holds_its_answer_until_the_same_accept(tmp_path):
    import _doh_servers as doh

    lab = _Lab(tmp_path)
    try:
        reply = lab.services.doh._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_AAAA, 1))
        due = 100.0 + reply.delay      # what the h2 loop of the DoH computes when it holds an answer, and compares with the clock
        assert not (due <= 100.0), "the answer is held while nothing was accepted"
        lab.connect(4)
        assert doh.wait_until(lambda: due <= 100.0, DEADLINE), "the IPv4 connection the site accepted does not release it (the accept is read in the worker of the site, after the connect returned)"
        plain = lab.services.doh._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_A, 2))
        assert plain.delay == 0.0, "the other type is sent at once"
    finally:
        lab.close()


def test_the_doh_of_the_lab_counts_the_aaaa_answers_of_the_run_that_asks_and_not_those_of_a_run_left_behind(tmp_path):
    import _doh_servers as doh

    lab = _Lab(tmp_path)
    try:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        for ident in (1, 2):
            lab.services.doh._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_AAAA, ident))
        raw_profile(lab.profile, None, [BOTH], 30.25, True)      # the profile of the next run
        asked = lab.services.doh._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_A, 3))
        due = 100.0 + asked.delay
        assert not (due <= 100.0), "the A of the next run goes out before its own AAAA: an AAAA of the run before released it"
        lab.services.doh._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_AAAA, 4))
        assert due <= 100.0, "the AAAA of its own run releases it"
    finally:
        lab.close()


# ---------------------------------------------------------------------------------------------------------------------------------------------- behind a road the DoH alone sends the AAAA first

def doh_ask(server: Any, name: str, qtype: int, ident: int) -> Any:
    import _doh_servers as doh

    return server._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(name, qtype, ident))


def test_the_doh_of_the_lab_sends_the_a_asked_first_after_the_aaaa_over_h2_and_each_later_pair_as_the_first(tmp_path):
    """Behind a road the browser resolves with the DoH of the lab: the n-th A question of a listed name is answered once n AAAA answers of the name were, so a second context (the second lookup of the name) is ordered as the first."""
    import _doh_servers as doh

    lab = _Lab(tmp_path)
    try:
        latency.write_network(lab.profile, None, [BOTH, HINT], doh_aaaa_first=True)
        lab.ask("A", 9)
        assert lab.answered() == 9, "the lab's DNS answers the A of the same network at once: it is the DoH alone that orders them"
        assert doh_ask(lab.services.doh, BOTH, doh.QTYPE_HTTPS, 1).delay == 0.0, "the negative HTTPS answer is not held"
        for ident in (10, 20):      # the first visit of a context and the one of the second context
            asked = doh_ask(lab.services.doh, BOTH, doh.QTYPE_A, ident)
            due = 100.0 + asked.delay      # what the h2 loop of the DoH computes when it holds an answer, and compares with the clock
            assert not (due <= 100.0), "the A asked before its AAAA is held (question %d)" % ident
            assert doh_ask(lab.services.doh, BOTH, doh.QTYPE_AAAA, ident + 1).delay == 0.0, "the AAAA is answered at once"
            assert due <= 100.0, "the AAAA of its own lookup releases it (question %d)" % ident
        lab.dns.flush()
        assert all("order" not in r for r in lab.records), lab.records
    finally:
        lab.close()


def test_the_doh_of_the_lab_sends_the_a_after_the_aaaa_over_h1_and_the_aaaa_of_another_connection_wakes_it(tmp_path):
    """h1 answers one request of a connection at a time: the A waits in the thread of its connection, and the AAAA, answered by the thread of another one, wakes it."""
    import threading

    import _doh_servers as doh

    profile = tmp_path / "latency.json"
    latency.write_network(profile, None, [BOTH], doh_aaaa_first=True)
    records: List[Dict[str, Any]] = []
    server = services.LabDoh(zone(), records.append, latency.Profile(profile))
    replies: List[Any] = []

    def ask_over_h1(ident: int) -> None:
        server._h1_thread.active = True
        replies.append(doh_ask(server, BOTH, doh.QTYPE_A, ident))

    try:
        for ident in (1, 2):
            thread = threading.Thread(target=ask_over_h1, args=(ident,), daemon=True)
            thread.start()
            assert doh.wait_until(lambda asking=thread: server._waiters or not asking.is_alive(), DEADLINE) and thread.is_alive(), "the A asked first waits for its AAAA (lookup %d)" % ident
            doh_ask(server, BOTH, doh.QTYPE_AAAA, ident + 10)
            thread.join(DEADLINE)
            assert not thread.is_alive() and len(replies) == ident, "the AAAA of the other connection did not wake the A (lookup %d)" % ident
    finally:
        server.close()
    kinds = [(r["type"], r.get("event"), r.get("order"), r.get("order_guard_expired")) for r in records]
    assert kinds == [("A", None, None, None), ("AAAA", None, None, None), ("A", "released", "after-aaaa", False)] * 2, kinds


def test_an_a_the_doh_ordered_that_has_no_aaaa_goes_at_the_guard_and_the_record_says_so(tmp_path):
    import _doh_servers as doh

    profile = tmp_path / "latency.json"
    latency.write_profile(profile, None, [BOTH], 0.05, doh_aaaa_first=True)
    records: List[Dict[str, Any]] = []
    server = services.LabDoh(zone(), records.append, latency.Profile(profile))
    try:
        due = 100.0 + doh_ask(server, BOTH, doh.QTYPE_A, 1).delay
        assert not (due <= 100.0), "held while no AAAA of the name was answered and its guard has not run out"
        assert due <= 1e12, "the guard let it go"
    finally:
        server.close()
    released = [r for r in records if r.get("event") == "released"]
    assert [(r["name"], r["type"], r["order"], r["order_guard_expired"]) for r in released] == [(BOTH, "A", "after-aaaa", True)], records


def test_the_profile_that_has_the_doh_alone_order_the_answers_leaves_the_lab_dns_as_it_is_and_takes_no_other_order(tmp_path):
    profile = tmp_path / "latency.json"
    for held, first in ((he.HELD_AAAA, False), (None, True)):
        with pytest.raises(ValueError):
            latency.write_network(profile, held, [BOTH], aaaa_first=first, doh_aaaa_first=True)
    latency.write_network(profile, None, [BOTH], doh_aaaa_first=True)
    on = latency.Profile(profile)
    assert on.doh_aaaa_first(BOTH) and not on.doh_aaaa_first("v4only.test") and on.doh_guard() > 0
    assert on.release_of(BOTH, "A") is None and on.release_of(BOTH, "HTTPS", False) is None and on.delay_of(BOTH, "A") == 0.0 and not on.aaaa_first(BOTH)
    latency.write_network(profile, None, [BOTH])
    assert not latency.Profile(profile).doh_aaaa_first(BOTH) and json.loads(profile.read_text(encoding="utf-8"))["doh_aaaa_first"] is False


# ---------------------------------------------------------------------------------------------------------------------------------------------- the negative HTTPS answer of a name that sends the AAAA first

#: Happy Eyeballs of Firefox 159 starts its 25 ms resolution delay from the FIRST completed answer of any type, the HTTPS one included (``third_party/rust/happy-eyeballs/src/lib.rs`` ``process_output_inner`` :1227-1252), so on a
#: network that says ``aaaa_first`` the lab holds the NEGATIVE answer to the HTTPS question of a name that has no HTTPS record in its zone until the site has accepted a connection of the same client over EITHER family; a name that has
#: one (``h3hint.test``) is never held. What remains: Windows hands A and AAAA to Happy Eyeballs together (20 of 20 lookups of run 50559852258 within 1 ms), so the lab orders the HTTPS answer and the questions, not which of the two
#: the host completes first.
HINT = "h3hint.test"
PORT_FORM = "_50283._https." + BOTH
RUN_50559852258 = 1_800_000_000.0


def https_query(name: str, ident: int) -> bytes:
    """The HTTPS question (type 65) of ``name``."""
    labels = b"".join(bytes([len(label)]) + label.encode("ascii") for label in name.split("."))
    return struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + labels + b"\x00" + struct.pack(">HH", 65, 1)


def answer_of(sock: socket.socket) -> Dict[str, int]:
    """The next answer on ``sock``: its identifier, its response code and how many records it holds."""
    try:
        packet, _source = sock.recvfrom(4096)
    except socket.timeout:
        pytest.fail("no answer came within the deadline: a held answer was not released by the accept of its client over either family (the guard of the profile is 30 s)")
    ident, flags, _questions, answers = struct.unpack(">HHHH", packet[:8])
    return {"id": ident, "rcode": flags & 0xF, "answers": answers}


def the_negative_https_answers_go_after_the_accept_of_their_client(tmp_path: Path) -> None:
    """The HTTPS question comes first and the AAAA question of the same name right behind it, from one socket, in both forms of the name. The lab's DNS reads and answers in the order it reads: an HTTPS answer that is not held
    is the first on the wire; a held one comes after the AAAA answer, and only when the site has accepted a connection of the client (family 4 for the bare name, family 6 for the port form: either releases it)."""
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 30.0, True)
        accepts = latency.Profile(lab.profile).accepts
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(DEADLINE)
        try:
            for ident, (form, family) in enumerate(((BOTH, 4), (PORT_FORM, 6)), start=1):
                https_id, aaaa_id = ident * 10 + 1, ident * 10 + 2
                sock.sendto(https_query(form, https_id), ("127.0.0.1", lab.port))
                sock.sendto(query(BOTH, "AAAA", aaaa_id), ("127.0.0.1", lab.port))
                first = answer_of(sock)
                assert first["id"] == aaaa_id, "the negative HTTPS answer of %s was the first on the wire, before any accept of its client: the lab did not hold it" % form
                accepts.record("unknown", family)      # what the site does when the browser connects: the lab's DNS reads it in the folder of the profile
                second = answer_of(sock)
                assert second["id"] == https_id and second["answers"] == 0, "after the accept over IPv%d the answer of %s that goes out is the negative HTTPS one, got %s" % (family, form, second)
        finally:
            sock.close()
        rows = sorted((r for r in lab.log() if r["type"] == "HTTPS"), key=lambda r: r["name"])
    assert [r["name"] for r in rows] == sorted([BOTH, PORT_FORM]), "one record for each of the two HTTPS answers (their order on the wire was read from the socket): %s" % rows
    assert all(r.get("released_on") == "accept" and r["held"] == 30.0 for r in rows), "the record of each HTTPS answer says it was held for the accept and what released it: %s" % rows


def test_the_negative_https_answer_of_an_aaaa_first_name_goes_after_the_accept_of_its_client_over_either_family(tmp_path):
    the_negative_https_answers_go_after_the_accept_of_their_client(tmp_path)


def test_the_two_https_answers_are_told_apart_whichever_worker_wrote_its_record_first(tmp_path, monkeypatch):
    the_worker_of_the_first_answer_writes_last(monkeypatch, lambda r: r.get("type") == "HTTPS" and r["name"] == BOTH, lambda r: r.get("type") == "HTTPS" and r["name"] == PORT_FORM)
    the_negative_https_answers_go_after_the_accept_of_their_client(tmp_path)


def test_the_https_hold_counts_the_accepts_of_its_client_over_both_families_from_the_moment_its_question_arrived(tmp_path):
    profile = tmp_path / "latency.json"
    raw_profile(profile, None, [BOTH], 30.0, True)
    server = dns.ZoneServer(["127.0.0.1"], 0, zone(), None, "test", latency.Profile(profile))
    accepts = latency.Profile(profile).accepts
    accepts.record("unknown", 4)      # accepted BEFORE the question: it releases nothing
    holds = [server._hold_of(dns.parse(https_query(form, 7)), "127.0.0.1", None) for form in (BOTH, PORT_FORM)]
    assert all(h is not None and h.kind == latency.ACCEPT for h in holds), "the HTTPS question of an aaaa_first name with no HTTPS record is held for the accept: %s" % holds
    assert not any(h.ready() for h in holds), "the accept that came before the question is not the one waited for"
    accepts.record("cli46", 4)
    assert not any(h.ready() for h in holds), "a connection of another client is not the one waited for"
    accepts.record("unknown", 6)
    assert all(h.ready() for h in holds), "the next connection of its own client, over the other family than the one before, releases it"
    again = server._hold_of(dns.parse(https_query(BOTH, 8)), "127.0.0.1", None)
    accepts.record("unknown", 4)
    assert again is not None and again.ready(), "and so does one over the family of the one before"
    assert server._hold_of(dns.parse(query(BOTH, "AAAA", 9)), "127.0.0.1", None) is None, "the AAAA of an aaaa_first name is sent at once"


def test_the_https_question_of_a_name_that_has_an_https_record_is_answered_at_once_while_the_one_of_a_name_with_none_is_held(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH, HINT], 30.0, True)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(DEADLINE)
        try:
            sock.sendto(https_query(BOTH, 1), ("127.0.0.1", lab.port))
            sock.sendto(https_query(HINT, 2), ("127.0.0.1", lab.port))
            sock.sendto(https_query("_443._https." + HINT, 3), ("127.0.0.1", lab.port))
            first, second = answer_of(sock), answer_of(sock)
            assert sorted((first["id"], second["id"])) == [2, 3], "the HTTPS questions of %s (bare and port form) were answered at once and the one of %s was held: got the answers %s and %s first" % (HINT, BOTH, first, second)
            assert first["id"] == 2 and first["answers"] == 1, "the HTTPS record of %s is answered as the zone has it: %s" % (HINT, first)
            latency.Profile(lab.profile).accepts.record("unknown", 6)
            assert answer_of(sock)["id"] == 1
        finally:
            sock.close()
        rows = {r["name"]: r for r in lab.log() if r["type"] == "HTTPS"}
    assert rows[HINT]["held"] == 0.0 and "released_on" not in rows[HINT] and rows[BOTH]["held"] == 30.0 and rows[BOTH].get("released_on") == "accept", rows


def test_the_doh_of_the_lab_holds_the_negative_https_answer_of_an_aaaa_first_name_until_an_accept_over_either_family(tmp_path):
    import _doh_servers as doh

    profile = tmp_path / "latency.json"
    raw_profile(profile, None, [BOTH, HINT], 30.0, True)
    records: List[Dict[str, Any]] = []
    server = services.LabDoh(zone(), records.append, latency.Profile(profile))
    accepts = latency.Profile(profile).accepts
    try:
        def ask(name: str, ident: int) -> Any:
            return server._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(name, doh.QTYPE_HTTPS, ident))

        bare, port, hinted = ask(BOTH, 1), ask(PORT_FORM, 2), ask(HINT, 3)
        dues = [100.0 + reply.delay for reply in (bare, port)]      # what the h2 loop of the DoH computes when it holds an answer, and compares with the clock
        assert not any(due <= 100.0 for due in dues), "the negative HTTPS answer of an aaaa_first name is held while nothing was accepted"
        assert hinted.delay == 0.0, "the HTTPS record of %s is answered at once" % HINT
        accepts.record("unknown", 6)
        assert all(due <= 100.0 for due in dues), "an IPv6 connection of the site releases both forms: either family does"
    finally:
        server.close()
    released = [r for r in records if r.get("event") == "released"]
    assert [(r["name"], r["released_on"]) for r in released] == [(BOTH, "accept"), (PORT_FORM, "accept")], "the record of the answers says what released them: %s" % records


def test_the_doh_of_the_lab_says_a_held_https_answer_went_at_its_guard(tmp_path):
    import _doh_servers as doh

    profile = tmp_path / "latency.json"
    raw_profile(profile, None, [BOTH], 0.05, True)
    records: List[Dict[str, Any]] = []
    server = services.LabDoh(zone(), records.append, latency.Profile(profile))
    try:
        reply = server._answer("4", "POST", doh.DOH_PATH, "application/dns-message", doh.encode_query(BOTH, doh.QTYPE_HTTPS, 1))
        due = 100.0 + reply.delay
        assert not (due <= 100.0), "held while nothing was accepted and its guard has not run out"
        assert due <= 1e12, "the guard let it go"
        assert due <= 1e12 and [r["released_on"] for r in records if r.get("event") == "released"] == ["guard"], "the record says the answer was released by the guard, once: %s" % records
    finally:
        server.close()


def test_a_held_https_whose_guard_runs_out_is_recorded_as_released_by_the_guard_and_the_judge_says_blocked_with_the_name_and_the_client(tmp_path):
    with Running(tmp_path) as lab:
        raw_profile(lab.profile, None, [BOTH], 0.05, True)      # a guard that is only a bound: nothing accepts here, so the answer goes when it runs out
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(DEADLINE)
        try:
            sock.sendto(https_query(PORT_FORM, 5), ("127.0.0.1", lab.port))
            assert answer_of(sock)["id"] == 5
        finally:
            sock.close()
        https = next(r for r in lab.log() if r["type"] == "HTTPS")
    assert https.get("released_on") == "guard", "the record of an answer the guard let go says so: %s" % https
    rows = [dict(row, order="after-aaaa", order_guard_expired=False) if row["type"] == "A" else row for row in dual_rows()] + [https]
    problems = he.control("ours", None, [DUAL], rows, [REMOTE_CLI46], happy_eyeballs=True, aaaa_first=True)
    blocked = [p for p in problems if "HTTPS" in p]
    assert len(blocked) == 1 and blocked[0].startswith("ours %s: blocked: " % DUAL), problems
    assert PORT_FORM in blocked[0] and "the client %s" % https["client"] in blocked[0], "the red names the name asked and the client: %s" % blocked[0]


def test_the_judge_reports_a_lab_error_for_the_negative_https_answer_run_50559852258_sent_before_any_accept_of_its_client(tmp_path):
    """The lab's records of the retail run of artifact dualstack-windows-3-50559852258-1 (run 50559852258, cli46, standard, first startup): the HTTPS question of ``_50283._https.dual.test`` was answered the instant it arrived
    (58.5629), the AAAA of port 56313 at the same instant, and the A of port 61992 after the AAAA (58.5753), order after-aaaa. The AAAA record of port 56313 states no arrival: it is taken as its send time."""
    def row(kind: str, name: str, port: int, arrived: float, sent: float, **more: Any) -> Dict[str, Any]:
        return {"name": name, "type": kind, "port": port, "client": "cli46", "arrived_wall": RUN_50559852258 + arrived, "sent_wall": RUN_50559852258 + sent, "held": 0.0, **more}

    real = [row("HTTPS", PORT_FORM, 50283, 58.5629, 58.5629), row("AAAA", DUAL, 56313, 58.5629, 58.5629), row("A", DUAL, 61992, 58.5608, 58.5753, order="after-aaaa", order_guard_expired=False),
            row("AAAA", DUAL, 60751, 58.5753, 58.5753)]
    problems = he.control("retail", None, [DUAL], real, [REMOTE_CLI46], happy_eyeballs=True, aaaa_first=True)
    lab_errors = [p for p in problems if "HTTPS" in p]
    assert len(lab_errors) == 1, "the lab sent the negative HTTPS answer of an aaaa_first name before any accept of that client and the judge says nothing of it: %s" % problems
    text = lab_errors[0]
    assert text.startswith("retail %s: lab error: " % DUAL) and PORT_FORM in text and "the client cli46" in text and "before any accept of that client" in text and "released_on None" in text, text
    accepted = [dict(r, released_on="accept", held=30.0) if r["type"] == "HTTPS" else r for r in real]
    assert [p for p in he.control("retail", None, [DUAL], accepted, [REMOTE_CLI46], happy_eyeballs=True, aaaa_first=True) if "HTTPS" in p] == [], "an answer the accept released is the lab keeping its condition"
    started = STARTED
    files = served(tmp_path, started, {"AAAA": 0.003, "A": 0.004}, 24)
    hinted = [dict(r, order="after-aaaa", order_guard_expired=False) if r["type"] == "A" else r for r in unheld_log(started)] + [{"name": HOST, "type": "HTTPS", "client": "cli46", "held": 0.0, "arrived_wall": started, "sent_wall": started}]
    assert he.control("ours", None, [HOST], hinted, files, happy_eyeballs=True, aaaa_first=True) == [], "a name that has an HTTPS record is never held, and its answer is not judged by the hold"
