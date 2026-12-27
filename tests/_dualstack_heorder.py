"""What Happy Eyeballs was given to decide with: the control column of the dual-stack matrix (``he.control``).

With Happy Eyeballs on, the family of the first connection to a name that has both families is decided by WHEN each answer reaches it (``third_party/rust/happy-eyeballs/src/lib.rs`` ``wait_for_preferred_address``:
the HTTPS record fails at once, ``network.http.happy_eyeballs_resolution_delay`` is waited for, then the first address wins). The lab gives every browser the same network (``_dualstack_latency``). The network of every cell holds
nothing: the lab answers both types at once, or (``aaaa_first``) sends the AAAA before the A, and the browser reads the answer of the family it prefers within the wait after the other one (or before it). The twin cell (``held-aaaa-cli46``)
is given the network that holds the AAAA of ``dual.test`` until the site has accepted the IPv4 connection of the client, the A at once: both browsers read the A first and connect over IPv4. Retail and ours then decide on the same facts
whatever the DNS client of the host does, and ``tcp.<dest>`` is a comparison and not a race (run 49732743388: Windows sent retail's questions 42-47 ms after the call and ours 1 ms after, and the family differed). The lab orders by
events and never by a time (``_dualstack_latency``): a time is only its guard, and a guard that ran out is a lab blocked.

The control reads two things of each run that resolved the names itself (a direct run), both of the run's own records:

* the lab's DNS (``dns_log``): on the network that holds nothing, every record of the name says ``held`` 0 (the lab held neither answer, whatever the load of the machine), and, where the network says the AAAA comes first
  (``aaaa_first``), the A answer says it was sent after the AAAA answer (``order`` ``after-aaaa``); on the network that holds a type, the held answer was released by the accept of the connection of the other family
  (``released_on`` ``accept``): the lab orders its answers by events, never by a time (``_dualstack_latency``). A guard that ran out (``released_on`` ``guard``, ``order_guard_expired``) is a lab that was BLOCKED, named so, and no result.
  On a network that says ``aaaa_first`` the NEGATIVE HTTPS answer of a name that has no HTTPS record in the zone says it was released by the accept of the client (``released_on`` ``accept``, ``https_problems``): an HTTPS answer sent before any
  accept is a lab error, and one the guard let go is a lab blocked that names the name asked and the client.
  A name the browser asked for one type only (IPv6 off in the browser, or a host that has none) has no two answers to order: it is not judged here, and the family it chose is the difference ``tcp.<dest>`` reads;
* the Firefox log (``MOZ_LOG`` ``nsHttp``): in the first Happy Eyeballs attempt of the name, on the network that holds nothing, the answer of the family the attempt PREFERS (``CreateHappyEyeballs ipPref``: the AAAA for ``PREFER_V6``, the
  A for ``PREFER_V4``; with an attempt for one family only there is no race) reached Happy Eyeballs before the other one or before the timer Happy Eyeballs had set for its own wait ran out (``timer_deadline``); a preferred answer that
  reached it after both is a lab error (``lab error: <side> was outside the conditions of the lab``): the network gave Happy Eyeballs a race it did not order. An attempt with no ``ipPref`` line is not measured; on the
  network that holds a type, the answer of the OTHER type reached it before the held one (a held answer that never reached it before the attempt ended is the same fact), and when both reached it, the held one after the timer had run out (``timer_deadline``: the timer counts from the first answer to complete, the HTTPS record included). In a run
  that has Happy Eyeballs the first connection to the name is made by it: a ``Creating DnsAndConnectSocket`` of the name before the first attempt (or with none) is a connection set up without it, and red (retail writes none).

An attempt whose first connection started from the address hints of the HTTPS record (no address answer had reached Happy Eyeballs: ``connected_from_hint``) is a third source of the address, next to the A and the AAAA: the
lab's ordering of the two answers decided nothing there, the attempt is not judged by the order, and ``same_source_as_retail`` is red when ours and retail did not take their first address from the same source. On the network that
holds nothing the A and the AAAA are one source (``ADDRESS_ANSWER``): which of them came first is the order the DNS client of the host sent them in.

A run where either does not hold is red and the message prints the inputs: the call (the attempt's start), when each question reached the lab and when it was answered, and when each answer reached Happy Eyeballs. A problem of the browser part adds when the lab's DNS sent each answer and that between that and Happy Eyeballs the answers go through the DNS path of the client machine, which
the caller names (``dns_path``).
A log with no Happy Eyeballs line at all is a browser that does not run it (the part of the browser's log is then not applicable); no log file is a run that was not observed, and red.

The module holds nothing of the matrix: ``read_attempts``, ``read_sockets`` and ``control`` take lines and records.
"""
from __future__ import annotations

import datetime
import gzip
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DELAY_PATH = ROOT / "ci" / "firefox-happy-eyeballs-delay.json"
#: The longest time between the DNS prefetch of a channel (``nsHttpChannel::MaybeStartDNSPrefetch``) and the attempt of Happy Eyeballs (the ctor of ``HappyEyeballsConnectionAttempt``) of the first channel of a name that uses Happy Eyeballs
#: (``NS_HTTP_USE_HAPPY_EYEBALLS`` in the log of the channel), in ms: the held answer is sent when the prefetch asks, so it reaches the attempt that much sooner than the hold. Measured in e2e run 49853965544 (dispatch on ba3b05f2,
#: ``dualstack_mozlog`` on): ours and retail, Linux (at most 9.0 ms) and Windows (at most 16 ms, a coarse clock).
G_MAX_MS = 16
#: How many times (the delay of Happy Eyeballs plus ``G_MAX_MS``) ``held_seconds`` is: the length a unit test gives the guard of a hold that nothing releases (a profile it writes by ``_dualstack_latency.write_profile``). The guard of the
#: lab itself is ``_dualstack_latency.RELEASE_GUARD_SECONDS``, and no run is judged by either.
HELD_FACTOR = 4
HELD_A, HELD_AAAA = "A", "AAAA"
#: What the record of an HTTPS answer held for the address questions says in ``held_for`` (``_dualstack_latency.Profile.release_of``), and in ``released_on`` when both arrived.
ADDRESSES = "addresses"
#: The same for the HTTPS answer of a network that holds nothing, that goes out behind the address answers it waits for.
ANSWERS = "answers"
#: What the A and the AAAA answers of a name of an ``https_first`` network wait for: the HTTPS record of the name sent to the same client (the mirror of ``ANSWERS``).
HTTPS_SENT = "https-sent"
HELD_TYPES = (HELD_A, HELD_AAAA)
OTHER = {HELD_A: HELD_AAAA, HELD_AAAA: HELD_A}
#: The preference a Happy Eyeballs attempt was created with (``CreateHappyEyeballs ipPref=N``, the enum of ``third_party/rust/happy-eyeballs/src/lib.rs`` ``IpPreference`` of Firefox 159: DualStackPreferV6, DualStackPreferV4, Ipv6Only,
#: Ipv4Only; ``netwerk/protocol/http/HappyEyeballsConnectionAttempt.cpp`` ``CreateHappyEyeballs``): the type of the answer it waits for first (``preferred_dns_record_type``), and the two that have one family only and so no race.
PREFER_V6, PREFER_V4, ONLY_V6, ONLY_V4 = 0, 1, 2, 3
PREFERRED_TYPE = {PREFER_V6: HELD_AAAA, PREFER_V4: HELD_A}
ONE_FAMILY = (ONLY_V6, ONLY_V4)
#: What the record of a held answer of the lab says released it, and what the record of an A answer that follows the AAAA says (``_dualstack_latency``).
RELEASED_BY_ACCEPT, RELEASED_BY_GUARD, ORDER_AFTER_AAAA = "accept", "guard", "after-aaaa"
#: The record of the site of an IPv4 TLS handshake the network held, and what released it (``_dualstack_latency``).
TLS_HELD, RELEASED_BY_IPV6_HANDSHAKE = "tls-held", "ipv6-handshake"
#: The type of the question the lab holds for a name that sends the AAAA first (``_dualstack_latency``), and the form its name can have: the bare name (``dual.test``) or the port form ``_<port>._https.<name>`` (RFC 9460, seen on Windows:
#: ``_50283._https.dual.test``). Both are about the base name.
HTTPS_TYPE = "HTTPS"
_PORT_FORM = re.compile(r"^_[0-9]+\._https\.")


def https_owner(name: str) -> str:
    """The name an HTTPS question is about: ``dual.test`` for ``dual.test`` and for ``_50283._https.dual.test``. The one place both forms map to the base name (the lab's profile and the zone read it, and so does the control)."""
    return _PORT_FORM.sub("", name.lower().rstrip("."), count=1)


#: The id Happy Eyeballs gives each question of an attempt (``HappyEyeballsEvent::Tag::SendDnsQuery id=N``), and the type of each.
QUERY_IDS = {0: "HTTPS", 1: "AAAA", 2: "A"}
#: The lines of the Firefox log the control reads about Happy Eyeballs all say this, and the line that says a connection to a name was set up WITHOUT it (``nsHttpConnectionMgr``: ``Creating DnsAndConnectSocket [this=.. trans=.. ent=<name> key=..]``)
#: says the other: the log of a run kept for the control is cut to the lines that hold either (``LOG_MARKS``).
LOG_MARK = "HappyEyeballs"
CONNECT_MARK = "Creating DnsAndConnectSocket"
LOG_MARKS = (LOG_MARK, CONNECT_MARK)
#: The modules of the Firefox log of a run observed by the control.
MOZ_LOG = "timestamp,sync,nsHttp:5"


def resolution_delay_ms() -> int:
    """``network.http.happy_eyeballs_resolution_delay`` of Firefox 159 in ms, as ``ci/firefox-happy-eyeballs-delay.json`` holds it (written by ``scripts/extract_happy_eyeballs_delay.py``)."""
    data = json.loads(DELAY_PATH.read_text(encoding="utf-8"))
    value = data["value_ms"]
    if not isinstance(value, int) or value <= 0:
        raise ValueError("%s: value_ms is %r, a whole number of milliseconds above zero was expected" % (DELAY_PATH, value))
    return value


ENABLED_PREF = "network.http.happy_eyeballs_enabled"


def happy_eyeballs_default() -> bool:
    """Whether Happy Eyeballs is on in a release build of Firefox 159 that nobody set the preference on, as ``ci/firefox-happy-eyeballs-delay.json`` holds it (``@IS_NIGHTLY_BUILD@`` of the list is false in a release build)."""
    value = json.loads(DELAY_PATH.read_text(encoding="utf-8"))["enabled_by_default"]["value"]
    if value not in ("true", "false", "@IS_NIGHTLY_BUILD@"):
        raise ValueError("%s: enabled_by_default is %r, which is not a value the list of preferences gives" % (DELAY_PATH, value))
    return value == "true"


def happy_eyeballs_on(prefs: Optional[Iterable[Tuple[str, Any]]]) -> bool:
    """Whether the run has Happy Eyeballs on: the preference its case (or its reference) sets, else the default of the release build."""
    return bool(dict(prefs or ()).get(ENABLED_PREF, happy_eyeballs_default()))


def wait_ms() -> int:
    """What a held answer must outlast to be read after the wait of Happy Eyeballs: the time from the prefetch of the channel to its attempt, at most, and the delay Happy Eyeballs waits for the preferred family."""
    return G_MAX_MS + resolution_delay_ms()


def held_seconds() -> float:
    """The guard a unit test gives a hold that nothing releases: ``HELD_FACTOR`` times ``wait_ms``."""
    return HELD_FACTOR * wait_ms() / 1000.0


@dataclass
class Attempt:
    """One ``HappyEyeballsConnectionAttempt`` of the log: when it started (the call), the name, the preference it was created with (``ip_pref``), the timer it set first (its length and the instant of the line), when each answer
    reached it (type -> (time, ok); ``HTTPS`` is the record whose hints can start a connection), when its first connection result came and the family of that connection."""
    pointer: str
    started: float
    host: Optional[str] = None
    timer_ms: Optional[float] = None
    timer_at: Optional[float] = None
    ip_pref: Optional[int] = None
    answers: Dict[str, Tuple[float, bool]] = field(default_factory=dict)
    family: Optional[int] = None
    connected: Optional[float] = None
    udp: Optional[bool] = None


_TIME = re.compile(r"^(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\.(\d{6}) UTC")
_CTOR = re.compile(r"HappyEyeballsConnectionAttempt ctor (\S+)")
_DTOR = re.compile(r"HappyEyeballsConnectionAttempt dtor (\S+)")
_SEND = re.compile(r"HappyEyeballsEvent::Tag::SendDnsQuery id=(\d+) hostname=(\S+)")
_FLAGS = re.compile(r"HappyEyeballsConnectionAttempt::SetupDnsFlags \[this=(\S+) aType=(\d+)\]")
_ANSWER = re.compile(r"HappyEyeballsConnectionAttempt::On(A|AAAA|HTTPS)Record:? (?:this=)?(\S+) status[ =](\S+) id=(\d+)")
# Firefox 162 writes the timer in microseconds (netwerk/protocol/http/HappyEyeballsConnectionAttempt.cpp:2553 of FIREFOX_162_0_2_RELEASE, crate happy-eyeballs 2.0.0); the logs recorded from Firefox 159
# (tests/data/dualstack_he, line 2319 of the same file at FIREFOX_159_0_RELEASE) write it in milliseconds. The unit is the one the line itself says.
_TIMER = re.compile(r"HappyEyeballsConnectionAttempt::SetupTimer to (\d+)(us|ms) \[this=(\S+)\]")
#: ``CreateHappyEyeballs ipPref=N`` has no pointer: Firefox writes it in the ``Init`` of the attempt, on the line after its ctor and before the ctor of any other.
_IPPREF = re.compile(r"CreateHappyEyeballs ipPref=(\d+)")
_RESULT = re.compile(r"HappyEyeballsConnectionAttempt::HandleConnectionResult (\S+) addr=\S+ family=\[(\d+)\](?:.*?isUDP=(\d))?")
#: The family of a result line as the platform numbers IPv4 and IPv6 (``AF_INET`` 2; ``AF_INET6`` 23 on Windows, 10 on Linux).
_FAMILY = {"2": 4, "10": 6, "23": 6}


def parse_time(line: str) -> Optional[float]:
    """The time of a line of the log (UTC, microseconds) as seconds since the epoch, None for a line with no time."""
    found = _TIME.match(line)
    if found is None:
        return None
    year, month, day, hour, minute, second, micro = (int(g) for g in found.groups())
    return datetime.datetime(year, month, day, hour, minute, second, micro, tzinfo=datetime.timezone.utc).timestamp()


def read_attempts(lines: Iterable[str]) -> List[Attempt]:
    """The attempts of one process's log, in the order they started. A line that is not about Happy Eyeballs is ignored; an answer of an attempt the log did not see start is ignored."""
    attempts: List[Attempt] = []
    live: Dict[str, Attempt] = {}
    last_host: Dict[int, str] = {}
    created: Optional[Attempt] = None
    for line in lines:
        if LOG_MARK not in line:
            continue
        at = parse_time(line)
        if at is None:
            continue
        found = _CTOR.search(line)
        if found:
            attempt = Attempt(found.group(1), at)
            live[attempt.pointer] = attempt
            attempts.append(attempt)
            created = attempt
            continue
        found = _IPPREF.search(line)
        if found:
            if created is not None and created.ip_pref is None:
                created.ip_pref = int(found.group(1))      # the line of the attempt whose ctor was the last one written
            created = None
            continue
        found = _SEND.search(line)
        if found:
            last_host[int(found.group(1))] = https_owner(found.group(2))      # the HTTPS question of a port that is not 443 is about "_<port>._https.<name>" (Firefox 162)
            continue
        found = _FLAGS.search(line)
        if found and found.group(1) in live:
            attempt = live[found.group(1)]
            attempt.host = attempt.host or last_host.get(int(found.group(2)))
            continue
        found = _ANSWER.search(line)
        if found and found.group(2) in live:
            kind, ok = found.group(1), found.group(3) == "0"
            live[found.group(2)].answers.setdefault(kind, (at, ok))
            continue
        found = _TIMER.search(line)
        if found and found.group(3) in live:
            attempt = live[found.group(3)]
            if attempt.timer_ms is None:
                attempt.timer_ms, attempt.timer_at = int(found.group(1)) / (1000.0 if found.group(2) == "us" else 1.0), at
            continue
        found = _RESULT.search(line)
        if found and found.group(1) in live:
            attempt = live[found.group(1)]
            if attempt.connected is None:
                attempt.connected, attempt.family = at, _FAMILY.get(found.group(2))
                attempt.udp = None if found.group(3) is None else found.group(3) == "1"
            continue
        found = _DTOR.search(line)
        if found:
            live.pop(found.group(1), None)
    return attempts


def read_files(paths: Sequence[Path]) -> List[Attempt]:
    """The attempts of every file of a run's Firefox log (one per process, each compressed or not), by start time."""
    out: List[Attempt] = []
    for path in paths:
        opener = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8", errors="replace") as handle:      # type: ignore[operator]
            out += read_attempts(handle)
    return sorted(out, key=lambda a: a.started)


_SOCKET = re.compile(r"Creating DnsAndConnectSocket \[this=\S+ trans=\S+ ent=([^\s\]]+)")


def read_sockets(lines: Iterable[str]) -> List[Tuple[float, str]]:
    """``(time, name)`` of each connection to a name set up without Happy Eyeballs (``Creating DnsAndConnectSocket``) in the lines of one process's log, in the order of the log. A line with no time is ignored."""
    out: List[Tuple[float, str]] = []
    for line in lines:
        if CONNECT_MARK not in line:
            continue
        found = _SOCKET.search(line)
        at = parse_time(line)
        if found and at is not None:
            out.append((at, found.group(1)))
    return out


def read_socket_files(paths: Sequence[Path]) -> List[Tuple[float, str]]:
    """``read_sockets`` of every file of a run's Firefox log (each compressed or not), by time."""
    out: List[Tuple[float, str]] = []
    for path in paths:
        opener = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8", errors="replace") as handle:      # type: ignore[operator]
            out += read_sockets(handle)
    return sorted(out)


def _clock(at: float) -> str:
    return datetime.datetime.fromtimestamp(at, tz=datetime.timezone.utc).strftime("%H:%M:%S.%f")[:-3] + " UTC"


def connected_without_happy_eyeballs(side: str, host: str, attempts: Sequence[Attempt], sockets: Sequence[Tuple[float, str]]) -> List[str]:
    """The problem (empty or one message) of the first connection to ``host`` in a run that HAS Happy Eyeballs (``attempts`` is not empty, whichever name they are for): the connection was set up without it when the log has a
    ``DnsAndConnectSocket`` of the name (``sockets``) before the first attempt of Happy Eyeballs for the name, or has an attempt for no name. Retail never writes one for the names of the lab (39 logs of 39, the diagnostic of run
    49853965544); a run that has no Happy Eyeballs line at all is not judged here (``control`` says whether that is red)."""
    if not attempts:
        return []
    first = next((a for a in sorted(attempts, key=lambda a: a.started) if a.host == host), None)
    made = next((at for at, name in sockets if name == host and (first is None or at < first.started)), None)
    if made is None:
        return []
    return ["%s %s: the first connection to the name was set up without Happy Eyeballs (DnsAndConnectSocket at %s, first Happy Eyeballs attempt %s), while the run has Happy Eyeballs (%d attempt%s in its log)"
            % (side, host, _clock(made), "at " + _clock(first.started) if first is not None else "none", len(attempts), "" if len(attempts) == 1 else "s")]


def _first_record(dns_log: Sequence[Dict[str, Any]], host: str, kind: str) -> Optional[Dict[str, Any]]:
    for record in dns_log:
        if record.get("name") == host and record.get("type") == kind:
            return record
    return None


def _ms(value: Optional[float], origin: float) -> str:
    return "never" if value is None else "%+.0f ms" % ((value - origin) * 1000.0)


def aaaa_sent_first(dns_log: Sequence[Dict[str, Any]], host: str) -> bool:
    """Whether the lab's DNS log of a run says that the A answer of ``host`` was sent after its AAAA answer: the record of the A says so (``order`` ``after-aaaa``, and not by a guard that ran out), both questions were answered, and the AAAA was sent
    no later than the A (``sent_mono``, the same clock in both). It is what a run that was not observed (no Happy Eyeballs log: the plain run of retail) has of the order the network declares (``aaaa_first``): the order of the answers the lab wrote, never
    the condition the run was given."""
    a, aaaa = _first_record(dns_log, host, HELD_A), _first_record(dns_log, host, HELD_AAAA)
    if a is None or aaaa is None or a.get("order") != ORDER_AFTER_AAAA or a.get("order_guard_expired"):
        return False
    sent_a, sent_aaaa = a.get("sent_mono"), aaaa.get("sent_mono")
    return isinstance(sent_a, (int, float)) and isinstance(sent_aaaa, (int, float)) and sent_aaaa <= sent_a


def answered_after(record: Optional[Dict[str, Any]]) -> Optional[float]:
    """How long the lab's DNS took to answer a question, from its record: ``answered_after`` (the clock of fine grain) when the server wrote it, else the wall times of the arrival and of the answer."""
    if record is None:
        return None
    if isinstance(record.get("answered_after"), (int, float)):
        return float(record["answered_after"])
    if record.get("sent_wall") is None or record.get("arrived_wall") is None:
        return None
    return float(record["sent_wall"]) - float(record["arrived_wall"])


def _lab_input(record: Optional[Dict[str, Any]], origin: float) -> str:
    """How the lab's DNS saw one question: when it arrived (from the start of the attempt) and how long it held the answer."""
    if record is None:
        return "not asked"
    took = answered_after(record)
    if record.get("held_for") == ANSWERS:
        held = ", held until the address answers were sent, released on %s" % record["released_on"]
    elif record.get("held_for") == ADDRESSES:
        held = ", held until the A and the AAAA questions arrived, released on %s" % record["released_on"]
    elif "released_on" in record:
        held = ", held until the accept of the other family%s, released on %s" % ("" if "held" not in record else " (guard %.0f ms)" % (float(record["held"]) * 1000.0), record["released_on"])
    else:
        held = "" if "held" not in record else ", held %.0f ms" % (float(record["held"]) * 1000.0)
    return "asked %s, %s%s%s" % (_ms(record.get("arrived_wall"), origin), "never answered" if took is None else "answered after %.0f ms" % (took * 1000.0), held,
                                 "" if "order" not in record else ", order %s%s" % (record["order"], " (guard ran out)" if record.get("order_guard_expired") else ""))


def inputs_of(host: str, held: Optional[str], lab: Dict[str, Optional[Dict[str, Any]]], attempt: Optional[Attempt]) -> str:
    """The inputs of one name in a run, as the messages print them: the call (the start of the attempt, 0), each question at the lab (when it arrived, how long it was held) and each answer at Happy Eyeballs. ``held`` None
    (the network holds nothing): the A then the AAAA."""
    kinds = (OTHER[held], held) if held is not None else (HELD_A, HELD_AAAA)
    origin = attempt.started if attempt is not None else ((lab[kinds[0]] or {}).get("arrived_wall") or 0.0)
    parts = ["%s %s" % (kind, _lab_input(lab[kind], origin)) for kind in kinds]
    if attempt is None:
        parts.append("no attempt of Happy Eyeballs")
    else:
        got = ["%s %s%s" % (kind, _ms(attempt.answers[kind][0], origin), "" if attempt.answers[kind][1] else " (failed)") for kind in kinds if kind in attempt.answers]
        parts.append("Happy Eyeballs from the call (+0 ms): " + (", ".join(got) if got else "no address answer"))
    return "; ".join(parts)


HINT = "HTTPS hint"


def connected_from_hint(attempt: Optional[Attempt]) -> bool:
    """Whether the first connection of the attempt was started from the address hints of the HTTPS record (``ipv4hint``, ``ipv6hint``): the record answered ok, and no address answer (A, AAAA) had reached Happy Eyeballs
    when the first connection result came. Firefox does the same in the retail build (run 49763501227, Linux pair 2, ``mozlog-retail-cli46_hint_network.http.happy_eyeballs_enabled_True.-main.7092``: ``OnHTTPSRecord status=0`` at
    +0.1 ms, ``HandleConnectionResult addr=[2001:db8:651::65] isUDP=1`` at +32 ms, no ``OnARecord`` or ``OnAAAARecord`` before it)."""
    if attempt is None or attempt.connected is None:
        return False
    https = attempt.answers.get("HTTPS")
    if https is None or not https[1] or https[0] > attempt.connected:
        return False
    return not any(at <= attempt.connected for kind, (at, _ok) in attempt.answers.items() if kind in HELD_TYPES)


ADDRESS_ANSWER = "address answer"


def source_of(attempt: Optional[Attempt], held: Optional[str] = HELD_A) -> Optional[str]:
    """Where the address of the first connection of the attempt came from, as far as the log says: ``HINT`` (``connected_from_hint``), else the type of the first address answer that reached Happy Eyeballs (``A`` or
    ``AAAA``), else None (no attempt, or no answer reached it). On a network that holds nothing (``held`` None) the two answers reach Happy Eyeballs within the same few milliseconds, in the order of the DNS client of the
    host, and the type of the first one is not what the lab ordered: the source is then ``ADDRESS_ANSWER`` for either (the family the browser chose is read by ``tcp.<dest>``)."""
    if attempt is None:
        return None
    if connected_from_hint(attempt):
        return HINT
    answered = sorted((at, kind) for kind, (at, ok) in attempt.answers.items() if kind in HELD_TYPES and ok)
    if not answered:
        return None
    return answered[0][1] if held is not None else ADDRESS_ANSWER


def sources(hosts: Sequence[str], dns_log: Sequence[Dict[str, Any]], mozlog: Optional[Sequence[Path]], attempts: Optional[Sequence[Attempt]] = None, held: Optional[str] = HELD_A) -> Dict[str, Optional[str]]:
    """``source_of`` the first attempt of each name of ``hosts`` in the log of a run (the attempts already read from the files, or read here), on the network that holds ``held``. A name the browser asked the lab for one type only (IPv6 off
    in the browser) has no two answers to take an address from: it has no source, the same as in ``control``, and the family it chose is the difference ``tcp.<dest>`` reads."""
    found = list(attempts) if attempts is not None else read_files(mozlog or ())
    both = {host: all(_first_record(dns_log, host, kind) is not None for kind in HELD_TYPES) for host in hosts}
    return {host: source_of(next((a for a in found if a.host == host), None), held) if both[host] else None for host in hosts}


def same_source_as_retail(hosts: Sequence[str], ours: Dict[str, Optional[str]], retail: Dict[str, Optional[str]]) -> List[str]:
    """The names for which Happy Eyeballs of ours took its first address from another source than retail's did (the hint of the HTTPS record against an answer, or the A against the AAAA): the two browsers were not
    given the same facts, whatever each of them is judged to have been given. A name for which either side has no source is not compared here (``control`` says why)."""
    out: List[str] = []
    for host in hosts:
        mine, theirs = ours.get(host), retail.get(host)
        if mine is not None and theirs is not None and mine != theirs:
            out.append("%s: Happy Eyeballs of ours took its first address from the %s and retail's from the %s: ours is not the same as retail" % (host, mine, theirs))
    return out


def first_choice(attempt: Attempt) -> str:
    """The preference of an attempt and its first connection, in words: ``ipPref=N, IPv6 over UDP``."""
    family = "IPv%s" % attempt.family if attempt.family is not None else "no family"
    transport = "UDP" if attempt.udp else "TCP" if attempt.udp is not None else "an unknown transport"
    return "ipPref=%s, %s over %s" % (attempt.ip_pref, family, transport)


def same_choice_as_retail(hosts: Sequence[str], ours: Sequence[Attempt], retail: Sequence[Attempt]) -> List[str]:
    """The names for which the preference (``ipPref``) or the first connection (family and transport of the first result) of the first attempt of ours is not retail's. For a network whose order alone does not say
    what the browser must choose (``https_first``). A side with no attempt, no preference or no result for a name is not measured, and is a problem."""
    out: List[str] = []
    for host in hosts:
        sides = [next((a for a in found if a.host == host), None) for found in (ours, retail)]
        unread = [name for name, a in zip(("ours", "retail"), sides) if a is None or a.ip_pref is None or a.family is None or a.udp is None]
        if unread:
            out.append("%s: not measured: the log of %s has no preference and first connection result of Happy Eyeballs for the name" % (host, " and ".join(unread)))
            continue
        mine, theirs = first_choice(sides[0]), first_choice(sides[1])
        if mine != theirs:
            out.append("%s: the first connection of ours is %s and retail's is %s: ours is not the same as retail" % (host, mine, theirs))
    return out


#: What the problems of the browser part of ``control`` say of the DNS path between the lab's DNS and Happy Eyeballs when the caller names none.
NO_DNS_PATH = "the DNS path of the client machine (the caller did not name it)"


def answers_by_path(lab: Dict[str, Optional[Dict[str, Any]]], attempt: Attempt, dns_path: Optional[str]) -> str:
    """For each of the A and the AAAA answer, when the lab's DNS sent it (the arrival of the question plus the time it took to answer) and when it reached Happy Eyeballs, both from the call (the start of the attempt, +0 ms), and
    the sentence that the answers go between the two through ``dns_path`` (the DNS path of the client machine, named by the lab that built it). The lab's side is what the lab recorded and the browser's side is what its log
    says: a gap between them is the time that path took."""
    parts = []
    for kind in HELD_TYPES:
        record = lab.get(kind)
        took = answered_after(record)
        sent = float(record["arrived_wall"]) + took if record is not None and took is not None and record.get("arrived_wall") is not None else None
        reached = attempt.answers[kind][0] if kind in attempt.answers else None
        parts.append("%s: the lab's DNS sent it %s and it reached Happy Eyeballs %s" % (kind, "never" if sent is None else _ms(sent, attempt.started), "never" if reached is None else _ms(reached, attempt.started)))
    return "%s; between the lab's DNS and Happy Eyeballs the answers go through %s" % ("; ".join(parts), dns_path or NO_DNS_PATH)


def timer_deadline(attempt: Attempt) -> float:
    """The instant the wait Happy Eyeballs set for its preferred answer runs out, as the log says it. ``third_party/rust/happy-eyeballs/src/lib.rs`` ``delay`` gives the timer the time that is LEFT of ``resolution_delay`` since the first
    query of the attempt completed (HTTPS included), so the line ``SetupTimer to N us`` (``N ms`` in Firefox 159; the first of the attempt) written at an instant ends at that instant plus N, whenever the first answer came. An attempt with no such line
    (nothing was left to wait for) has the first answer it got plus the length of its timer, or ``resolution_delay_ms()`` when it set none: the same fact from the other side."""
    if attempt.timer_at is not None and attempt.timer_ms is not None:
        return attempt.timer_at + attempt.timer_ms / 1000.0
    first = min((at for at, _ok in attempt.answers.values()), default=attempt.started)
    return first + (attempt.timer_ms if attempt.timer_ms is not None else resolution_delay_ms()) / 1000.0


def release_problems(side: str, host: str, held: str, lab: Dict[str, Optional[Dict[str, Any]]], inputs: str) -> List[str]:
    """The problems of the lab's part of a network that holds ``held``: the held answer was released by the accept of the connection of the other family (``released_on`` ``accept``). A guard that ran out is a lab BLOCKED and says so,
    and a record that says nothing of what released the answer is not an accord: the lab did not say it held the answer for the connection."""
    record = lab[held] or {}
    released = record.get("released_on")
    if released == RELEASED_BY_ACCEPT:
        return []
    if released == RELEASED_BY_GUARD:
        return ["%s %s: blocked: the guard of the lab ran out and the held %s answer was sent all the same: no connection of the other family was accepted for the client %s (%s)" % (side, host, held, record.get("client", "unknown"), inputs)]
    return ["%s %s: the network held the %s answer and the accept of the connection of the other family did not release it: the lab's record says released_on %r (%s)" % (side, host, held, released, inputs)]


def blocked_problems(side: str, host: str, lab: Dict[str, Optional[Dict[str, Any]]], inputs: str) -> List[str]:
    """The problems that say the lab was BLOCKED, for a name of which it may have been asked one type only (IPv6 off in the browser): an A answer whose guard ran out (``order_guard_expired``) was sent without the AAAA answer of the name
    having been sent first, and a held answer whose guard ran out (``released_on`` ``guard``) was sent without the connection it waited for."""
    out: List[str] = []
    for kind in HELD_TYPES:
        record = lab.get(kind) or {}
        if record.get("order_guard_expired"):
            out.append("%s %s: blocked: the guard of the lab ran out and the %s answer was sent without the AAAA answer of %s having been sent first to the client %s (%s)" % (side, host, kind, host, record.get("client", "unknown"), inputs))
        if record.get("released_on") == RELEASED_BY_GUARD and record.get("held_for") == HTTPS_SENT:
            out.append("%s %s: blocked: the guard of the lab ran out and the %s answer was sent before the HTTPS record of %s had been sent to the client %s (%s)" % (side, host, kind, host, record.get("client", "unknown"), inputs))
        elif record.get("released_on") == RELEASED_BY_GUARD:
            out.append("%s %s: blocked: the guard of the lab ran out and the held %s answer was sent without the accept of the connection of the other family for the client %s (%s)" % (side, host, kind, record.get("client", "unknown"), inputs))
    return out


def https_problems(side: str, host: str, dns_log: Sequence[Dict[str, Any]], aaaa_first: bool, inputs: str) -> List[str]:
    """The problems of the lab's own promise about the HTTPS question of ``host`` (either form of its name, ``https_owner``): on a network that sends the AAAA first (``aaaa_first``) the negative answer of a name that has no HTTPS
    record in the zone is held until the site has accepted a connection of the same client over either family, so its record says ``released_on`` ``accept``. A record that says the guard ran out is a lab BLOCKED (named with the name asked and
    the client, whatever the network), and one that says anything else, or nothing, is a lab that did not keep its condition: the answer was sent before any accept of that client, and Happy Eyeballs of the browser could start its resolution
    delay from it (``_dualstack_latency``). A name that has an HTTPS record in the zone is held only until the A and the AAAA questions arrived
    (``Profile.release_of``), and of it only a guard that ran out is a problem."""
    from _dualstack_services import https_record_hosts      # lazy: the services import this module

    out: List[str] = []
    for record in dns_log:
        if record.get("type") != HTTPS_TYPE or https_owner(str(record.get("name", ""))) != host:
            continue
        released, client = record.get("released_on"), record.get("client", "unknown")
        if released == RELEASED_BY_GUARD and record.get("held_for") == ANSWERS:
            out.append("%s %s: blocked: the guard of the lab ran out and the HTTPS record of %s was sent before the address answers of the client %s that it waits for had been sent (%s)" % (side, host, record.get("name"), client, inputs))
        elif released == RELEASED_BY_GUARD and record.get("held_for") == ADDRESSES:
            out.append("%s %s: blocked: the guard of the lab ran out and the HTTPS record of %s was sent without the A and the AAAA questions of the client %s having both arrived (%s)" % (side, host, record.get("name"), client, inputs))
        elif released == RELEASED_BY_GUARD:
            out.append("%s %s: blocked: the guard of the lab ran out and the negative HTTPS answer for %s was sent without the accept of a connection of the client %s over either family (%s)" % (side, host, record.get("name"), client, inputs))
        elif aaaa_first and released != RELEASED_BY_ACCEPT and host not in https_record_hosts():
            out.append("%s %s: lab error: the network sends the AAAA first and the lab was to hold the negative HTTPS answer for %s until the site accepted a connection of the client %s over either family, but the record of the lab says "
                       "it was sent (released_on %r) before any accept of that client: the lab did not keep its condition (%s)" % (side, host, record.get("name"), client, released, inputs))
    return out


def tls_hold_problems(side: str, host: str, site_log: Sequence[Dict[str, Any]]) -> List[str]:
    """The problems of the lab's part of a network that holds the TLS of the IPv4 connection until the IPv6 one completed (``_dualstack_latency.Profile.tls_after_ipv6``): the site's record says it held a handshake of ``host``, and every
    one it held was released by that event. A guard that ran out is a lab BLOCKED; no record at all is a lab that did not keep its condition."""
    held = [r for r in site_log if r.get("event") == TLS_HELD and r.get("host") == host]
    if not held:
        return ["%s %s: lab error: the network was to hold the TLS of the IPv4 connection until IPv6 completed its own, and the site's records of the run say it held no handshake for the name" % (side, host)]
    return ["%s %s: blocked: the guard of the lab ran out and the IPv4 handshake of the connection %s of the client %s went on: no IPv6 handshake of that client for the name completed" % (side, host, r.get("conn"), r.get("client", "unknown"))
            for r in held if r.get("released_on") != RELEASED_BY_IPV6_HANDSHAKE]


def order_problems(side: str, host: str, lab: Dict[str, Optional[Dict[str, Any]]], aaaa_first: bool, inputs: str) -> List[str]:
    """The problems of the lab's part of a network that holds nothing, about the ORDER of its answers: a guard that ran out is a lab BLOCKED (``blocked_problems``), whether the network said ``aaaa_first`` or not; on a network
    that says it (``aaaa_first``) the A answer says it was sent after the AAAA answer (``order`` ``after-aaaa``)."""
    out = blocked_problems(side, host, lab, inputs)
    if aaaa_first and (lab[HELD_A] or {}).get("order") != ORDER_AFTER_AAAA:
        out.append("%s %s: the network was to send the AAAA answer first and the lab's record of the A question does not say that the A answer was sent after it (order %r) (%s)" % (side, host, (lab[HELD_A] or {}).get("order"), inputs))
    return out


def control(side: str, held: Optional[str], hosts: Sequence[str], dns_log: Sequence[Dict[str, Any]], mozlog: Optional[Sequence[Path]],
            attempts: Optional[Sequence[Attempt]] = None, *, happy_eyeballs: bool, sockets: Optional[Sequence[Tuple[float, str]]] = None, dns_path: Optional[str] = None, aaaa_first: bool = False,
            holds_https: bool = True, https_first: bool = False) -> List[str]:
    """The problems of one run against the control of this module (empty: the run was given the network the lab says), for each name of ``hosts`` it visited. ``side`` names the run in the messages
    (``ours``, ``retail``), ``held`` is the type its network holds (``A`` or ``AAAA``), or None when it holds nothing, ``dns_log`` the questions the lab's DNS answered during the run, ``mozlog`` the files of its Firefox log (None: the run
    was not observed, nothing is judged; an empty list: observed and no file was written, red), ``attempts`` and ``sockets`` what is already read from those files (read here when None), ``happy_eyeballs`` whether the run has Happy Eyeballs on
    (``happy_eyeballs_on``): an observed run that has it on and wrote no Happy Eyeballs line is not measured and is red; one that has it off has nothing of it to judge.

    A network that holds nothing is judged by what the lab wrote (every record of the name says ``held`` 0: the lab held neither answer, whatever the load of the machine; with ``aaaa_first``, that the A answer was sent after the AAAA
    answer) and by the browser: the answer of the type the attempt prefers (``Attempt.ip_pref``) reached Happy Eyeballs before the other one or before the timer it had set ran out (``timer_deadline``); else the lab gave it a race it
    did not order, and the run is a lab error, not a finding. A network that holds a type is judged by the lab (the held answer was released by the accept of the other family) and by the order of the two answers in the browser,
    as in the module's docstring. A guard of the lab that ran out is a problem that starts ``blocked:``, whatever the browser read. An attempt with no ``ipPref`` line is not measured, and is a problem.

    ``dns_path`` names the DNS path of the client machine (``_dualstack_lab.dns_path_of``): a problem of the browser part says, besides the inputs, when the lab's DNS sent each answer, when each reached Happy Eyeballs and
    that between the two the answers go through that path (nothing of which changes what is judged)."""
    if mozlog is None:
        return []
    if held is not None and held not in HELD_TYPES:
        return ["%s: the network of the run holds %r, None or one of %s was expected" % (side, held, ", ".join(HELD_TYPES))]
    if not mozlog:
        return ["%s: the run was observed and its Firefox log has no file: what Happy Eyeballs was given is not measured" % side]
    found = list(attempts) if attempts is not None else read_files(mozlog)
    kinds = (HELD_A, HELD_AAAA) if held is None else (held, OTHER[held])
    connections = (list(sockets) if sockets is not None else read_socket_files(mozlog)) if found else []
    problems: List[str] = []
    for host in hosts:
        lab = {kind: _first_record(dns_log, host, kind) for kind in kinds}
        attempt = next((a for a in found if a.host == host), None)
        inputs = inputs_of(host, held, lab, attempt)
        problems += https_problems(side, host, dns_log, aaaa_first and holds_https, inputs)
        # the lab's input
        if lab[kinds[0]] is None or lab[kinds[1]] is None:
            problems += blocked_problems(side, host, lab, inputs)      # a guard that ran out waiting for the other type that never came is a lab blocked, whatever the browser asked
            continue      # the browser asked for one type of this name only (IPv6 off, or a host with no IPv6): there is no race between two answers to control, and what it chose is read by ``tcp.<dest>``
        elif held is None:
            for kind in HELD_TYPES:
                record_held = lab[kind].get("held") if lab[kind] is not None else None
                if not isinstance(record_held, (int, float)):
                    problems.append("%s %s: the lab's record of the %s question does not say what the lab held, and the network was to hold nothing (%s)" % (side, host, kind, inputs))
                elif record_held != 0:
                    problems.append("%s %s: the network held the %s answer %.0f ms, and it was to hold nothing (%s)" % (side, host, kind, record_held * 1000.0, inputs))
            problems += order_problems(side, host, lab, aaaa_first, inputs)
            if https_first:      # the order of this network is the lab's own: each address answer says it went out after the HTTPS record
                problems += ["%s %s: lab error: the network was to send the HTTPS record first and the lab's record of the %s question does not say that its answer was sent after it (released_on %r) (%s)"
                             % (side, host, kind, lab[kind].get("released_on"), inputs) for kind in HELD_TYPES if lab[kind].get("released_on") not in (HTTPS_SENT, RELEASED_BY_GUARD)]
        else:
            problems += release_problems(side, host, held, lab, inputs)
        # the browser
        if not found:
            if happy_eyeballs:
                problems.append("%s %s: Happy Eyeballs is on in this run (%s) and its Firefox log has no Happy Eyeballs line: what it was given is not measured (%s)" % (side, host, ENABLED_PREF, inputs))
            continue      # Happy Eyeballs is off in this run (the default of a release build, ci/firefox-happy-eyeballs-delay.json, or the preference of the case): nothing of it to judge
        problems += connected_without_happy_eyeballs(side, host, found, connections)
        if attempt is None:
            problems.append("%s %s: Happy Eyeballs made no attempt for the name (%s)" % (side, host, inputs))
            continue
        if attempt.ip_pref is None:
            problems.append("%s %s: not measured: the log of the attempt of Happy Eyeballs for the name has no CreateHappyEyeballs ipPref line, so the family it prefers is not known (%s)" % (side, host, inputs))
            continue
        if attempt.ip_pref in ONE_FAMILY:
            continue      # an attempt that has one family only has no race between two answers to judge
        if attempt.ip_pref not in PREFERRED_TYPE:
            problems.append("%s %s: the attempt of Happy Eyeballs was created with ipPref=%d, which is none of 0 to 3 of the enum of Firefox 159 (%s)" % (side, host, attempt.ip_pref, inputs))
            continue
        if connected_from_hint(attempt):
            continue      # the first connection came from the hints of the HTTPS record, before any address answer: no answer was ordered by the lab, and ``same_source_as_retail`` reads that retail did the same
        timer = (attempt.timer_ms if attempt.timer_ms is not None else resolution_delay_ms()) / 1000.0
        with_path = lambda inputs=inputs, lab=lab, attempt=attempt: "%s; %s" % (inputs, answers_by_path(lab, attempt, dns_path))      # noqa: E731  made only for a problem that is appended
        if held is None:
            preferred = PREFERRED_TYPE[attempt.ip_pref]
            first, behind = attempt.answers.get(preferred), attempt.answers.get(OTHER[preferred])
            if first is None:
                problems.append("%s %s: the %s answer never reached Happy Eyeballs (%s)" % (side, host, preferred, with_path()))
            elif not first[1]:
                problems.append("%s %s: the %s answer reached Happy Eyeballs failed (%s)" % (side, host, preferred, with_path()))
            elif behind is not None and first[0] > behind[0] and first[0] > timer_deadline(attempt):
                problems.append("%s %s: lab error: %s was outside the conditions of the lab: the %s answer, the one the attempt prefers (ipPref=%d), reached Happy Eyeballs %.0f ms after the %s answer and %.0f ms after the timer "
                                "it had set ran out (the timer was set at %s for %d ms), so Happy Eyeballs was given a race the lab did not order (%s)"
                                % (side, host, side, preferred, attempt.ip_pref, (first[0] - behind[0]) * 1000.0, OTHER[preferred], (first[0] - timer_deadline(attempt)) * 1000.0,
                                   _ms(attempt.timer_at, attempt.started) if attempt.timer_at is not None else "no line", round(timer * 1000.0), with_path()))
            continue
        first, behind = attempt.answers.get(OTHER[held]), attempt.answers.get(held)
        if behind is not None and (first is None or behind[0] <= first[0]):
            problems.append("%s %s: the %s answer reached Happy Eyeballs before the %s answer (%s)" % (side, host, held, OTHER[held], with_path()))
        elif behind is not None and first is not None and behind[0] <= timer_deadline(attempt):
            completed = min(at for at, _ok in attempt.answers.values())      # the answer the timer of Happy Eyeballs counts from, the HTTPS record included
            problems.append("%s %s: the %s answer reached Happy Eyeballs at %s, within the %.0f ms Happy Eyeballs waits from the first answer of the attempt (%s): the timer ran out at %s (%s)"
                            % (side, host, held, _ms(behind[0], attempt.started), timer * 1000.0, _ms(completed, attempt.started), _ms(timer_deadline(attempt), attempt.started), with_path()))
        elif first is None and behind is None:
            problems.append("%s %s: neither address answer reached Happy Eyeballs (%s)" % (side, host, with_path()))
    return problems
