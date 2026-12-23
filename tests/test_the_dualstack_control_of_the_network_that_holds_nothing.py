"""The control column of the dual-stack matrix (``he.control``) on the network of the cells, which holds nothing, and on the twin that holds the AAAA.

Every cell but the twin is given a network that holds nothing: the lab answers the A and the AAAA at once, and the browser reads the answer of the family its attempt prefers (``CreateHappyEyeballs ipPref``) before the other one
or before the timer the attempt had set ran out. Where it reads it after both, the network gave Happy Eyeballs a race the lab did not order: a lab error (the DNS client of Windows sends the two apart by 5 ms in retail, 1 ms in ours).
The control reads what the lab wrote (``held`` 0 in every record of the name) and when each answer reached Happy Eyeballs, and judges nothing by a duration of its own: the wait is the timer the attempt set, from the instant
of its line. The twin holds the AAAA until the site accepted the IPv4 connection of the client (``released_on`` ``accept``): the lab holds by an event, never by a time (``_dualstack_latency``).

And in a run that has Happy Eyeballs the first connection to the name is made by it: a ``Creating DnsAndConnectSocket`` of the name before the first attempt of Happy Eyeballs for the name (or with none) is a connection set up
without it, which retail never writes for the names of the lab (39 logs of 39 of run 49853965544) and ours wrote in ``held-aaaa-cli46`` and ``e1-permission``.
"""
from __future__ import annotations

import gzip
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_heorder as he  # noqa: E402
import _dualstack_latency as latency  # noqa: E402
import _dualstack_matrix as matrix  # noqa: E402
import _dualstack_mozlog as mozlog  # noqa: E402
from test_the_dualstack_control_reads_what_happy_eyeballs_was_given import DATA, HOST, attempt_lines, lab_log, lab_rows, served, unheld_log  # noqa: E402
from test_the_lab_network_holds_one_answer_of_a_name import BOTH, Running  # noqa: E402

pytestmark = pytest.mark.unit

STARTED = 1_800_000_000.0
TIMER_MS = 24
TIMER_S = TIMER_MS / 1000.0
BEFORE = 0.003


def served_in(tmp_path: Path, name: str, answers: Dict[str, float], **hint: float) -> List[Path]:
    """``served`` in a folder of its own (two runs of one test do not write one file)."""
    (tmp_path / name).mkdir()
    return served(tmp_path / name, STARTED, answers, TIMER_MS, **hint)


def run(tmp_path: Path, answers: Dict[str, float], log: Optional[List[Dict[str, Any]]] = None, side: str = "ours", held=None, **hint: float) -> List[str]:
    return he.control(side, held, [HOST], unheld_log(STARTED) if log is None else log, served(tmp_path, STARTED, answers, TIMER_MS, **hint), happy_eyeballs=True)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the network that holds nothing

def test_the_aaaa_before_the_a_or_within_the_wait_after_it_is_the_network_the_cell_is_given(tmp_path):
    assert run(tmp_path, {"AAAA": BEFORE, "A": BEFORE + 0.010}) == [], "the AAAA reached Happy Eyeballs first"
    assert run(tmp_path, {"A": BEFORE, "AAAA": BEFORE + TIMER_S - 0.005}) == [], "the A first, the AAAA inside the wait: the preferred family is waited for and is the one read"
    assert run(tmp_path, {"A": BEFORE, "AAAA": BEFORE}) == [], "both in the same instant"
    assert run(tmp_path, {"AAAA": BEFORE}) == [], "the connection over IPv6 ended the attempt before the A came"


def test_the_runs_of_wrapper_690_are_given_a_network_that_holds_nothing_when_the_lab_says_it_held_nothing_and_the_browser_read_the_preferred_answer_in_time():
    """The log of ours got both answers in the same millisecond, the AAAA the preferred one among them (ipPref=0): it is in the conditions of the lab. The log of retail got its A 37 ms and its AAAA 42 ms after the call, the AAAA
    after the A and after the 24 ms timer that ran out at +24 ms: the machine's DNS client ordered those two answers, not the lab, and the run is a lab error."""
    rows = [dict(row, held=0.0) for row in lab_rows("ours")]
    assert he.control("ours", None, [HOST], rows, [DATA / "ours.moz.log"], happy_eyeballs=True) == []
    rows = [dict(row, held=0.0) for row in lab_rows("retail")]
    problems = he.control("retail", None, [HOST], rows, [DATA / "retail.moz.log"], happy_eyeballs=True)
    assert len(problems) == 1 and "lab error: retail was outside the conditions of the lab" in problems[0], problems


def test_the_aaaa_after_the_a_and_beyond_the_timer_is_a_lab_error_and_the_message_says_what_was_seen(tmp_path):
    problems = run(tmp_path, {"A": BEFORE, "AAAA": BEFORE + TIMER_S + 0.005})
    assert len(problems) == 1, problems
    assert "lab error: ours was outside the conditions of the lab" in problems[0], problems[0]
    assert "the AAAA answer, the one the attempt prefers (ipPref=0), reached Happy Eyeballs 29 ms after the A answer and 8 ms after the timer it had set ran out (the timer was set at +0 ms for %d ms)" % TIMER_MS in problems[0], problems[0]
    assert "A +3 ms" in problems[0] and "AAAA +32 ms" in problems[0], "the inputs are printed: when each answer reached Happy Eyeballs"


def test_an_aaaa_that_never_came_or_failed_is_red_where_the_lab_answered_it(tmp_path):
    never = run(tmp_path, {"A": BEFORE})
    assert len(never) == 1 and "the AAAA answer never reached Happy Eyeballs" in never[0] and "A +3 ms" in never[0], never
    path = served(tmp_path, STARTED, {"A": BEFORE, "AAAA": BEFORE + 0.001}, TIMER_MS)[0]
    path.write_text(path.read_text(encoding="utf-8").replace("OnAAAARecord: this=20abc status 0", "OnAAAARecord: this=20abc status 1"), encoding="utf-8")
    failed = he.control("ours", None, [HOST], unheld_log(STARTED), [path], happy_eyeballs=True)
    assert len(failed) == 1 and "the AAAA answer reached Happy Eyeballs failed" in failed[0] and "AAAA +4 ms (failed)" in failed[0], failed


def test_a_lab_that_held_an_answer_or_does_not_say_it_held_none_is_red_whatever_the_browser_read(tmp_path):
    held = run(tmp_path, {"AAAA": BEFORE}, unheld_log(STARTED, A=0.100))
    assert len(held) == 1 and "the network held the A answer 100 ms, and it was to hold nothing" in held[0] and "held 100 ms" in held[0], held
    silent = run(tmp_path, {"AAAA": BEFORE}, lab_log(STARTED, "A", 0.0))
    assert len(silent) == 2 and all("does not say what the lab held" in p for p in silent), "a server with no profile writes no ``held``: it did not say it held nothing"


def test_a_run_of_the_network_that_holds_nothing_with_the_a_alone_has_no_two_answers_to_control(tmp_path):
    only_a = [row for row in unheld_log(STARTED) if row["type"] == "A"]
    assert run(tmp_path, {"A": BEFORE}, only_a) == [], "IPv6 off in the browser: the A alone was asked, the family is read by the column"


def test_the_default_network_of_a_cell_and_of_a_reference_holds_nothing_and_only_the_twin_holds_the_aaaa(tmp_path):
    """Two cells hold the AAAA: the twin, and the late one, whose network also holds the TLS of the IPv4 connection."""
    cells = matrix.cells_catalogue()
    twin = next(c for c in cells if c.id == "held-aaaa-cli46")
    late = next(c for c in cells if c.id == "late-aaaa-cli46")
    others = [c for c in cells if c.id not in (twin.id, late.id)]
    assert late.held == he.HELD_AAAA and late.ref_family.id.endswith("/held=AAAA/tls-after-ipv6") and late.tls_after_ipv6 and not twin.tls_after_ipv6
    #: the cells behind a road whose two literals race through the gateway: nothing held, the TLS of the IPv4 connection held (``_proxy_class_udp_associate``)
    through_a_road = ["connect-port-80-http", "e1e-permission-no-udp", "proxy-http-v4first", "proxy-http-v6first", "proxy-https-v4first", "proxy-https-v6first", "proxy-socks5-both-v4first", "proxy-socks5-both-v6first",
                      "proxy-socks5-none-v4first", "proxy-socks5-none-v6first", "proxy-socks5-v4-v4first", "proxy-socks5-v4-v6first", "udp-443-socks5-webrtc", "udp-associate-refused", "udp-associate-silent"]
    assert sorted(c.id for c in others + [twin] if c.tls_after_ipv6 or any(r.tls_after_ipv6 for r in c.references)) == through_a_road
    assert all(c.tls_after_ipv6 and c.held is None and c.road is not None and (c.ref_outcome is None or c.ref_outcome.tls_after_ipv6) for c in others if c.id in through_a_road)
    assert [c.id for c in others if c.id in through_a_road and c.ref_outcome is None] == ["e1e-permission-no-udp"]
    assert twin.held == he.HELD_AAAA and twin.ref_family.held == he.HELD_AAAA and twin.ref_family.id.endswith("/held=AAAA")
    assert all(c.held is None and all(r.held is None for r in c.references) for c in others)
    assert not any("held=" in c.id or any("held=" in r.id for r in c.references) for c in others), "the ids of the other cells and of their references are what they were"
    assert matrix.Reference("cli46", "dual-only").id == "cli46/dual-only"


def ordered_log(started: float) -> List[Dict[str, Any]]:
    """The lab's records on a network that says the AAAA is first: the A answer says it was sent after the AAAA answer."""
    return [dict(row, order="after-aaaa", order_guard_expired=False) if row["type"] == "A" else row for row in unheld_log(started)]


def test_a_direct_cell_given_the_network_that_holds_nothing_is_green_through_the_column_for_both_browsers(tmp_path):
    cell = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    ours = matrix.RunData({}, dns_log=ordered_log(STARTED), mozlog=served_in(tmp_path, "o", {"AAAA": BEFORE}))
    retail = matrix.RunData({}, dns_log=ordered_log(STARTED), mozlog=served_in(tmp_path, "r", {"A": BEFORE, "AAAA": BEFORE + 0.005}))
    problems, mine, theirs = matrix.he_control(cell, ours, retail)
    assert problems == [] and mine["he.control"] == "ok" and theirs["he.control"] == "ok", problems


def test_the_control_of_a_cell_asks_the_lab_for_the_order_its_network_declares_for_each_browser(tmp_path):
    """direct-cli46 declares the AAAA first for ours and for retail: a lab that did not say it sent the A after the AAAA is red on each side. e4-v6off has IPv6 off in ours and its retail is the IPv4 home: no order is declared, and the A alone is judged by the column."""
    direct = next(c for c in matrix.cells_catalogue() if c.id == "direct-cli46")
    ours = matrix.RunData({}, dns_log=unheld_log(STARTED), mozlog=served_in(tmp_path, "o", {"AAAA": BEFORE}))
    retail = matrix.RunData({}, dns_log=unheld_log(STARTED), mozlog=served_in(tmp_path, "r", {"A": BEFORE, "AAAA": BEFORE + 0.005}))
    problems, mine, theirs = matrix.he_control(direct, ours, retail)
    assert mine["he.control"] == "red (1)" and theirs["he.control"] == "red (1)", (mine, theirs)
    assert len(problems) == 2 and all("was to send the AAAA answer first" in p for p in problems), problems
    assert problems[0].startswith("he.control ours ") and problems[1].startswith("he.control retail "), problems
    only_a = [row for row in unheld_log(STARTED) if row["type"] == "A"]
    off = next(c for c in matrix.cells_catalogue() if c.id == "e4-v6off")
    ours = matrix.RunData({}, dns_log=only_a, mozlog=served_in(tmp_path, "o4", {"A": BEFORE}))
    retail = matrix.RunData({}, dns_log=only_a, mozlog=served_in(tmp_path, "r4", {"A": BEFORE}))
    problems, mine, theirs = matrix.he_control(off, ours, retail)
    assert problems == [] and mine["he.control"] == "ok" and theirs["he.control"] == "ok", problems


def test_the_a_and_the_aaaa_are_one_source_on_the_network_that_holds_nothing_and_the_hint_is_another(tmp_path):
    a_first = served_in(tmp_path, "a", {"A": BEFORE, "AAAA": BEFORE + 0.005})
    aaaa_first = served_in(tmp_path, "b", {"AAAA": BEFORE, "A": BEFORE + 0.005})
    hint = served_in(tmp_path, "c", {}, https=0.0001, connected=0.032)
    rows = unheld_log(STARTED)
    ours, retail = he.sources([HOST], rows, a_first, held=None), he.sources([HOST], rows, aaaa_first, held=None)
    assert ours == retail == {HOST: he.ADDRESS_ANSWER} and he.same_source_as_retail([HOST], ours, retail) == [], "which answer came first is the order the DNS client sent them in"
    from_hint = he.sources([HOST], rows, hint, held=None)
    assert from_hint == {HOST: he.HINT} and len(he.same_source_as_retail([HOST], from_hint, retail)) == 1
    assert he.sources([HOST], lab_log(STARTED, "A", 0.1), aaaa_first) == {HOST: "AAAA"}, "on a network that holds a type the type of the first answer is still the source"


def test_a_profile_that_holds_nothing_is_written_and_the_lab_that_reads_it_answers_at_once_and_says_it_held_nothing(tmp_path):
    profile = tmp_path / "latency.json"
    with pytest.raises(ValueError):
        latency.write_profile(profile, None, [BOTH], 0.0)
    with pytest.raises(ValueError):
        latency.write_profile(profile, None, [], 0.164)
    latency.write_network(profile, None, [BOTH])
    assert latency.Profile(profile).delay_of(BOTH, "A") == 0.0 and latency.Profile(profile).delay_of(BOTH, "AAAA") == 0.0
    with Running(tmp_path, held=None, seconds=0.0, names=()) as lab:
        assert len(lab.ask_together(BOTH)) == 2
        rows = lab.log()
    assert [r["held"] for r in rows if r["name"] == BOTH] == [0.0, 0.0] and all(r["answered_after"] < he.held_seconds() / 2 for r in rows if r["name"] == BOTH)
    latency.write_network(profile, he.HELD_AAAA, [BOTH])
    assert latency.Profile(profile).delay_of(BOTH, "AAAA") == latency.RELEASE_GUARD_SECONDS and latency.Profile(profile).delay_of(BOTH, "A") == 0.0, "what is written is the guard: the answer waits for an event"
    assert latency.Profile(profile).release_of(BOTH, "AAAA") == latency.ACCEPT and latency.Profile(profile).release_of(BOTH, "A") is None


# ---------------------------------------------------------------------------------------------------------------------------------------------- the twin: the held answer is released by an event

def test_an_aaaa_held_until_the_ipv4_connection_reaches_happy_eyeballs_beyond_the_wait_after_the_a(tmp_path):
    """The held AAAA is sent when the site accepted the IPv4 connection, which Happy Eyeballs makes after its wait for the preferred family: it reaches the attempt after the A, beyond the timer of the attempt."""
    started = STARTED
    late = 0.080
    path = served(tmp_path, started, {"A": BEFORE, "AAAA": late}, TIMER_MS)
    assert he.control("ours", "AAAA", [HOST], lab_log(started, "AAAA", late), path, happy_eyeballs=True) == []
    short = served_in(tmp_path, "s", {"A": BEFORE, "AAAA": TIMER_S})
    assert he.control("ours", "AAAA", [HOST], lab_log(started, "AAAA", late), short, happy_eyeballs=True), "an AAAA no later than the timer is red on the twin"


def test_a_held_answer_is_beyond_the_wait_when_it_comes_after_the_timer_that_counts_from_the_first_answer_of_the_attempt(tmp_path):
    """The times of e2e run 51181972353 (cell late-aaaa-cli46), from the HTTPS record, which completed first and set the timer of 24 ms: the A at +4.594 ms, the held AAAA at +28.115 ms. The AAAA came 23.5 ms after the A, less than
    the length of the timer, and 4.1 ms after the timer ran out (``happy-eyeballs`` ``delay``: the time left of ``resolution_delay`` since the first query completed), so Happy Eyeballs went on without it."""
    measured = served_in(tmp_path, "m", {"A": 0.004594, "AAAA": 0.028115}, https=0.0)
    assert he.control("retail", "AAAA", [HOST], lab_log(STARTED, "AAAA", 0.028), measured, happy_eyeballs=True) == []
    for name, late in (("exact", TIMER_S), ("before", 0.020)):
        inside = he.control("retail", "AAAA", [HOST], lab_log(STARTED, "AAAA", late), served_in(tmp_path, name, {"A": 0.004594, "AAAA": late}, https=0.0), happy_eyeballs=True)
        assert len(inside) == 1 and "reached Happy Eyeballs at %+.0f ms" % (late * 1000.0) in inside[0], (name, inside)
        assert "from the first answer of the attempt (+0 ms): the timer ran out at +24 ms" in inside[0], (name, inside)


def test_the_lab_that_released_the_held_answer_by_the_accept_is_not_red_and_one_that_did_not_say_so_or_ran_out_of_its_guard_is(tmp_path):
    started = STARTED
    answers = {"A": BEFORE, "AAAA": 0.080}
    files = served(tmp_path, started, answers, TIMER_MS)
    assert he.control("retail", "AAAA", [HOST], lab_log(started, "AAAA", 0.080, released_on="accept"), files, happy_eyeballs=True) == []
    silent = he.control("retail", "AAAA", [HOST], lab_log(started, "AAAA", 0.080, released_on=None), files, happy_eyeballs=True)
    assert len(silent) == 1 and "held the AAAA answer" in silent[0] and "did not release it" in silent[0], silent
    guard = he.control("retail", "AAAA", [HOST], lab_log(started, "AAAA", 10.0, released_on="guard"), files, happy_eyeballs=True)
    assert len(guard) == 1 and guard[0].startswith("retail %s: blocked: " % HOST) and "guard of the lab ran out" in guard[0] and "released on guard" in guard[0], guard


# ---------------------------------------------------------------------------------------------------------------------------------------------- a connection set up without Happy Eyeballs

def socket_line(at_offset: float, host: str) -> str:
    import datetime
    stamp = datetime.datetime.fromtimestamp(STARTED + at_offset, tz=datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f") + " UTC"
    return ("%s - [Parent 1: Socket Thread]: V/nsHttp Creating DnsAndConnectSocket [this=7fd55ab74e20 trans=7fd521fe4b80 ent=%s key=.S.........[tlsflags0x00000000]%s:38281^userContextId=6&partitionKey=%%28https%%2C%s%%29]\n"
            % (stamp, host, host, host))


def with_sockets(tmp_path: Path, lines: List[str], answers: Dict[str, float]) -> List[Path]:
    """The log of one run: the lines of the connections set up without Happy Eyeballs, then the attempt (which starts at ``STARTED``)."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "run.moz.log"
    path.write_text("".join(lines) + attempt_lines(STARTED, answers, TIMER_MS), encoding="utf-8")
    return [path]


@pytest.mark.parametrize("held", [None, he.HELD_A])
def test_a_connection_set_up_before_the_first_attempt_of_happy_eyeballs_is_red_and_the_message_says_both_times(tmp_path, held):
    log = unheld_log(STARTED) if held is None else lab_log(STARTED, "A", he.held_seconds())
    files = with_sockets(tmp_path, [socket_line(-0.150, HOST)], {"AAAA": BEFORE, "A": BEFORE + (0.010 if held is None else he.held_seconds())})
    problems = he.control("ours", held, [HOST], log, files, happy_eyeballs=True)
    assert len(problems) == 1, problems
    assert "the first connection to the name was set up without Happy Eyeballs" in problems[0] and "DnsAndConnectSocket at 07:59:59.850 UTC" in problems[0] and "first Happy Eyeballs attempt at 08:00:00.000 UTC" in problems[0], problems[0]
    assert problems[0].startswith("ours %s: " % HOST)


def test_a_connection_set_up_for_a_name_that_has_no_attempt_of_happy_eyeballs_is_red_where_the_run_has_others(tmp_path):
    other = attempt_lines(STARTED, {"AAAA": BEFORE}, TIMER_MS).replace("hostname=%s" % HOST, "hostname=other.test")
    path = tmp_path / "run.moz.log"
    path.write_text(socket_line(-0.150, HOST) + other, encoding="utf-8")
    problems = he.control("retail", None, [HOST], unheld_log(STARTED), [path], happy_eyeballs=True)
    assert any("set up without Happy Eyeballs" in p and "first Happy Eyeballs attempt none" in p and "while the run has Happy Eyeballs (1 attempt in its log)" in p for p in problems), problems


def test_a_connection_that_is_not_the_first_of_the_name_or_is_for_another_name_is_no_problem(tmp_path):
    after = with_sockets(tmp_path / "after", [socket_line(+0.500, HOST)], {"AAAA": BEFORE})
    assert he.control("ours", None, [HOST], unheld_log(STARTED), after, happy_eyeballs=True) == [], "set up after the attempt: not the first connection"
    another = with_sockets(tmp_path / "another", [socket_line(-0.150, "github.com")], {"AAAA": BEFORE})
    assert he.control("ours", None, [HOST], unheld_log(STARTED), another, happy_eyeballs=True) == [], "the names the cell does not control are not judged"


def test_a_run_that_has_no_happy_eyeballs_at_all_is_not_judged_for_a_connection_it_made_without_it(tmp_path):
    path = tmp_path / "run.moz.log"
    path.write_text(socket_line(0.0, HOST), encoding="utf-8")
    assert he.control("ours", None, [HOST], unheld_log(STARTED), [path], happy_eyeballs=False) == [], "Happy Eyeballs is off in the run: it connects the way a browser does without it"
    on = he.control("ours", None, [HOST], unheld_log(STARTED), [path], happy_eyeballs=True)
    assert len(on) == 1 and "has no Happy Eyeballs line" in on[0], "and where it is on, the run is red for having none"


def test_the_sockets_of_a_log_are_read_with_their_name_and_time_and_the_cut_keeps_them_with_the_attempts(tmp_path):
    lines = [socket_line(1.0, HOST), "2026-12-16 10:00:00.000000 UTC - [Parent 1: Main Thread]: D/nsHttp nsHttpChannel::MaybeStartDNSPrefetch [this=1]\n", socket_line(2.0, "github.com")]
    assert he.read_sockets(lines) == [(STARTED + 1.0, HOST), (STARTED + 2.0, "github.com")]
    assert mozlog.observed_cut("ours-direct-cli46", {}) == he.LOG_MARKS == (he.LOG_MARK, he.CONNECT_MARK)
    attempt = attempt_lines(STARTED, {"AAAA": BEFORE}, TIMER_MS)
    (tmp_path / "mozlog-ours-direct-cli46.5.moz.log").write_text("".join(lines) + attempt, encoding="utf-8")
    (made,) = mozlog.compress("ours-direct-cli46", tmp_path, only=mozlog.observed_cut("ours-direct-cli46", {}))
    kept = gzip.open(made, "rt", encoding="utf-8").read()
    assert kept == lines[0] + lines[2] + attempt, "the cut keeps the lines of the sockets and of Happy Eyeballs, and no other"
    assert he.read_socket_files([made]) == he.read_sockets(lines)


def test_a_network_that_holds_nothing_holds_the_tls_of_ipv4_for_the_names_it_is_told_and_no_other(tmp_path):
    """The network of the cells behind a road whose two literals race: the DoH orders the answers of every destination, the site holds the TLS of the dual-stack name alone."""
    path = tmp_path / "network.json"
    latency.write_network(path, None, ["dual.test", "hint.test"], doh_aaaa_first=True, tls_after_ipv6=True, tls_names=["dual.test"])
    profile = latency.Profile(path)
    assert profile.tls_after_ipv6("dual.test") and not profile.tls_after_ipv6("hint.test") and profile.doh_aaaa_first("hint.test") and profile.guard() > 0
    with pytest.raises(ValueError, match="names the names"):
        latency.write_network(path, None, ["dual.test"], tls_after_ipv6=True)


def test_behind_a_road_a_handshake_of_ipv4_that_no_ipv6_one_released_is_named_by_the_control():
    """The held ClientHello never hangs in silence: the guard releases it, its record says so and the control of the cell reports it; a run with no IPv4 connection at all is no problem."""
    cell = next(c for c in matrix.cells_catalogue() if c.id == "udp-associate-refused")
    host = matrix.destination_host("dual")
    released = {"event": he.TLS_HELD, "host": host, "conn": 3, "client": "clipx", "released_on": he.RELEASED_BY_IPV6_HANDSHAKE}
    for site_log in ([], [released]):
        assert matrix.he_control(cell, matrix.RunData(record={}, site_log=site_log), None)[0] == []
    problems = matrix.he_control(cell, matrix.RunData(record={}, site_log=[dict(released, released_on=he.RELEASED_BY_GUARD)]), None)[0]
    assert len(problems) == 1 and problems[0].startswith("he.control ours %s: blocked:" % host) and "connection 3" in problems[0], problems


def test_a_held_handshake_of_retail_through_the_proxy_and_of_ours_with_a_red_outcome_is_named():
    """The control of a cell reads the direct home line; retail through the proxy, and ours when the cell ends at its outcome, are read here."""
    cell = next(c for c in matrix.cells_catalogue() if c.id == "udp-associate-refused")
    host = matrix.destination_host("dual")
    blocked = matrix.RunData(record={}, site_log=[{"event": he.TLS_HELD, "host": host, "conn": 3, "client": "clipx", "released_on": he.RELEASED_BY_GUARD}])
    fine = matrix.RunData(record={}, site_log=[])
    assert matrix.outcome_hold_problems(cell, fine, fine, True) == [] and matrix.outcome_hold_problems(cell, blocked, fine, False) == []
    for ours, retail, red, side in ((fine, blocked, False, "retail"), (blocked, fine, True, "ours")):
        problems = matrix.outcome_hold_problems(cell, ours, retail, red)
        assert len(problems) == 1 and problems[0].startswith("he.control %s %s: blocked:" % (side, host)), problems
    assert matrix.outcome_hold_problems(cell, fine, None, False) == []
