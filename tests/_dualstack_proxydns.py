"""What a proxy road asks of the DNS and when, read from the Firefox log of a run (``MOZ_LOG``), and what the page reads of the time of the lookup.

The dual-stack matrix reads the lab's servers for what the browser asked; two facts of a proxy road are not in their records, because they are about the order of events inside the browser:

* ``pre.https_first``: the question for the HTTPS record of the name a ``<link rel="preconnect">`` names (type 65 of ``pre.test``) is put to the resolver BEFORE the fence (the request of the document that
  ends the preconnect, ``?v=<fence visit>``). Retail asks it when it makes the speculative connection (``nsHttpHandler::MaybeSpeculativeConnectWithHTTPSRR``, ``fetchHTTPSRR``), which is before anything the page
  does next; a browser that makes the speculative connection without it asks it only for the real request, after the fence (reading ``after``), or never (``never``).
* ``dns.prefetch.<dest>``: the DNS strategy of the channel that loads the first page of a name (``MaybeStartDNSPrefetch [this=<channel>, strategy=<n>] prefetching``): ``origin`` when the channel's own prefetch
  looks the name up (strategy 1, the origin; the log line comes before the first ``Resolving host [<name>]`` of the run), ``proxy`` when the strategy is the proxy's (2: the proxy resolves the name, and the lookup
  of the name, if any, is not the channel's), ``late`` when the strategy is the origin's and a lookup of the name was made before the prefetch of the channel, ``unresolved`` when it is the origin's and no
  lookup of the name followed, ``none`` when the channel of the name never prefetched. Retail run directly reads ``origin``.

and one reading that is reported and never judged (``timing.<dest>``, the milliseconds of the Navigation and Resource Timing of the first visit of a name, ours and retail in the same run, with no threshold: a threshold on
milliseconds is unstable). What is judged is the order of the events of the log above; the milliseconds are shown beside it.

Everything here is a pure function of lines of a log, or of the record of a run: no browser, no server, no clock. ``_dualstack_matrix`` turns a ``Finding`` into its ``Difference``; this module does not import it.
"""
from __future__ import annotations

import gzip
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import parse_qs, urlsplit

import _dualstack_cells as cells

UNMEASURED = cells.UNMEASURED

PRE_HTTPS_COLUMN = "pre.https_first"
PREFETCH_COLUMN = "dns.prefetch."
TIMING_COLUMN = "timing."

#: The values of ``pre.https_first``.
BEFORE, AFTER, NEVER = "before", "after", "never"
#: The values of ``dns.prefetch.<dest>``.
ORIGIN, PROXY, LATE, UNRESOLVED, NONE = "origin", "proxy", "late", "unresolved", "none"
#: The strategies of ``nsIHttpChannelInternal`` (``PROXY_DNS_STRATEGY_*``) that ``MaybeStartDNSPrefetch`` prints.
STRATEGY_ORIGIN, STRATEGY_PROXY = 1, 2

#: A line of a log written with the options ``timestamp,sync``: ``2026-12-16 09:08:21.632052 UTC - [Parent 8178: Socket Thread]: V/nsHttp text``.
LINE = re.compile(r"^(?P<stamp>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+) UTC - \[(?P<process>[A-Za-z]+) (?P<pid>\d+): (?P<thread>[^\]]*)\]: (?P<level>[A-Z])/(?P<module>\S+) (?P<text>.*)$")
_INIT = re.compile(r"^HttpBaseChannel::Init \[this=(?P<channel>[0-9a-f]+)\]")
_URI = re.compile(r"^uri=(?P<uri>\S+)")
_PREFETCH = re.compile(r"^nsHttpChannel::MaybeStartDNSPrefetch \[this=(?P<channel>[0-9a-f]+), strategy=(?P<strategy>\d+)\] prefetching")
_RESOLVING = re.compile(r"^Resolving host \[(?P<host>[^\]]+)\]<[^>]*> type (?P<type>\d+)\.")
_ASYNC_OPEN = re.compile(r"^HttpChannelParent RecvAsyncOpen \[this=[0-9a-f]+ uri=(?P<uri>\S+?),")
_TYPE_HTTPS = 65


@dataclass(frozen=True)
class Entry:
    """One line of the log: where it is in its file (``number``, from 1), its time, the process (``Parent``, ``Child``), the thread, the module and the text."""
    number: int
    stamp: str
    process: str
    thread: str
    module: str
    text: str


@dataclass(frozen=True)
class Finding:
    """What a column found: the column, the text of its signature (the one ``_dualstack_matrix.Difference`` carries) and whether the reading was not measured."""
    column: str
    signature: str
    unmeasured: bool = False


def parse_log(lines: Iterable[str]) -> List[Entry]:
    """The lines of a log that have the format of a line (a continuation line of a message that holds a line break has none and is dropped), in the order of the file."""
    out: List[Entry] = []
    for number, line in enumerate(lines, 1):
        found = LINE.match(line.rstrip("\r\n"))
        if found:
            out.append(Entry(number, found["stamp"], found["process"], found["thread"], found["module"], found["text"]))
    return out


def load_log(path: Path) -> List[Entry]:
    """The entries of a log file, compressed (``.gz``, how the matrix keeps them) or not; an unreadable file has none."""
    try:
        opener: Callable[..., Any] = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8", errors="replace") as handle:
            return parse_log(handle)
    except OSError:
        return []


def main_logs(paths: Sequence[Path]) -> List[List[Entry]]:
    """The logs of the processes that hold the network: the parent process writes the log of ``nsHttp`` and ``nsHostResolver`` for a page (its children are the content processes: their files hold none of it), so
    the files of the run whose name says ``-main.`` (``%PID`` is expanded to ``-main.<pid>`` or ``-child.<pid>``)."""
    return [load_log(p) for p in sorted(paths, key=str) if "-main." in Path(p).name]


def _host_of(uri: str) -> str:
    try:
        return urlsplit(uri).hostname or ""
    except ValueError:
        return ""


# ---------------------------------------------------------------------------------------------------------------------------------------------- the type 65 of the preconnect against the fence

def _is_visit(uri: str, visit: int) -> bool:
    try:
        return parse_qs(urlsplit(uri).query).get("v") == [str(visit)]
    except ValueError:
        return False


def pre_https_order(entries: Sequence[Entry], host: str, fence_visit: int) -> str:
    """``before``, ``after`` or ``never``: where the first question of type 65 for ``host`` stands against the request of the fence (``RecvAsyncOpen`` of ``?v=<fence_visit>``) in the log of one process. ``never``: the
    fence is in the log and no question of type 65 for ``host`` is. Unmeasured when the fence is not in the log (no reading of the order is possible)."""
    fence: Optional[int] = None
    asked: Optional[int] = None
    for place, entry in enumerate(entries):
        if fence is None and entry.module == "nsHttp":
            found = _ASYNC_OPEN.match(entry.text)
            if found and _is_visit(found["uri"], fence_visit):
                fence = place
        if asked is None and entry.module == "nsHostResolver":
            found = _RESOLVING.match(entry.text)
            if found and found["host"] == host and int(found["type"]) == _TYPE_HTTPS:
                asked = place
    if fence is None:
        return UNMEASURED
    if asked is None:
        return NEVER
    return BEFORE if asked < fence else AFTER


# ---------------------------------------------------------------------------------------------------------------------------------------------- the strategy of the channel and its prefetch

def _first_channel_of(entries: Sequence[Entry], host: str) -> Optional[Tuple[str, int]]:
    """``(channel, place of its Init)`` for the first channel whose ``uri=`` line (the one that follows its ``HttpBaseChannel::Init``) is at ``host``."""
    waiting: Optional[Tuple[str, int]] = None
    for place, entry in enumerate(entries):
        if entry.module != "nsHttp":
            continue
        init = _INIT.match(entry.text)
        if init:
            waiting = (init["channel"], place)
            continue
        uri = _URI.match(entry.text)
        if uri and waiting is not None:
            if _host_of(uri["uri"]) == host:
                return waiting
            waiting = None
    return None


def prefetch_reading(entries: Sequence[Entry], host: str) -> str:
    """``origin``, ``proxy``, ``late``, ``unresolved`` or ``none`` for the first channel of ``host`` in the log of one process (see the docstring of the module); unmeasured when no channel of ``host`` was created in it.

    The channel is told from its address: ``HttpBaseChannel::Init [this=<channel>]`` is followed by its ``uri=`` line, and the prefetch line names the same address. A lookup of ``host`` is a line
    ``Resolving host [host]<...> type <n>.`` of ``nsHostResolver``; the first one after the channel was created is the one its prefetch makes when the strategy is the origin's."""
    channel = _first_channel_of(entries, host)
    if channel is None:
        return UNMEASURED
    address, created = channel
    prefetch: Optional[Tuple[int, int]] = None
    lookup: Optional[int] = None
    for place in range(created, len(entries)):
        entry = entries[place]
        if prefetch is None and entry.module == "nsHttp":
            found = _PREFETCH.match(entry.text)
            if found and found["channel"] == address:
                prefetch = (int(found["strategy"]), place)
        if lookup is None and entry.module == "nsHostResolver":
            found = _RESOLVING.match(entry.text)
            if found and found["host"] == host:
                lookup = place
    if prefetch is None:
        return NONE
    strategy, place = prefetch
    if strategy == STRATEGY_PROXY:
        return PROXY
    if strategy != STRATEGY_ORIGIN:
        return "strategy=%d" % strategy
    if lookup is None:
        return UNRESOLVED
    return LATE if lookup < place else ORIGIN


# ---------------------------------------------------------------------------------------------------------------------------------------------- the readings of a run, and the columns

def run_reading(logs: Optional[Sequence[Sequence[Entry]]], read: Callable[[Sequence[Entry]], str]) -> str:
    """The reading of a run from the logs of its processes: the first process that has one (a launch makes several parent processes, one of them holds the page). Unmeasured when the run was not logged (``logs`` is None)
    or no process has it."""
    if logs is None:
        return UNMEASURED
    for entries in logs:
        found = read(entries)
        if found != UNMEASURED:
            return found
    return UNMEASURED


def same_as_retail(column: str, mine: str, theirs: str) -> Tuple[Optional[Finding], bool]:
    """``(the finding, whether retail's reading is broken)``: ours not measured is a finding that cannot be declared, retail's not measured is a broken control (no finding about ours), a difference is a finding."""
    if mine == UNMEASURED:
        return Finding(column, "%s ours=%s retail=%s" % (column, UNMEASURED, theirs), unmeasured=True), False
    if theirs == UNMEASURED:
        return None, True
    return (None if mine == theirs else Finding(column, "%s ours=%s retail=%s" % (column, mine, theirs))), False


def check_pre_https_first(ours: Optional[Sequence[Sequence[Entry]]], retail: Optional[Sequence[Sequence[Entry]]], host: str, fence_visit: int) -> Tuple[List[Finding], List[str]]:
    """The column ``pre.https_first`` of a preconnect cell, ours against retail run directly: ``(findings, broken controls)``."""
    reading = lambda logs: run_reading(logs, lambda entries: pre_https_order(entries, host, fence_visit))      # noqa: E731
    finding, broken = same_as_retail(PRE_HTTPS_COLUMN, reading(ours), reading(retail))
    return ([finding] if finding is not None else []), ([PRE_HTTPS_COLUMN] if broken else [])


def check_prefetch(ours: Optional[Sequence[Sequence[Entry]]], retail: Optional[Sequence[Sequence[Entry]]], hosts: Dict[str, str]) -> Tuple[List[Finding], List[str]]:
    """The columns ``dns.prefetch.<dest>`` of a cell behind a proxy, ours against retail run directly; ``hosts`` maps a destination to its name (a literal has no lookup and is not read)."""
    findings: List[Finding] = []
    broken: List[str] = []
    for dest, host in sorted(hosts.items()):
        column = PREFETCH_COLUMN + dest
        reading = lambda logs, name=host: run_reading(logs, lambda entries: prefetch_reading(entries, name))      # noqa: E731
        finding, bad = same_as_retail(column, reading(ours), reading(retail))
        if finding is not None:
            findings.append(finding)
        if bad:
            broken.append(column)
    return findings, broken


# ---------------------------------------------------------------------------------------------------------------------------------------------- the time of the lookup the page reads (reported, never judged)

def _ms(value: Any) -> Optional[float]:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _lookup_text(entry: Any) -> Optional[str]:
    """``<n> ms after fetchStart, <m> ms long`` from the fields of a timing entry, None when one is not a number."""
    if not isinstance(entry, dict):
        return None
    fetch, start, end = (_ms(entry.get(key)) for key in ("fetchStart", "domainLookupStart", "domainLookupEnd"))
    if fetch is None or start is None or end is None:
        return None
    return "domainLookupStart %.1f ms after fetchStart, domainLookup %.1f ms long" % (start - fetch, end - start)


def timing_reading(row: Dict[str, Any]) -> str:
    """The lookup time of the document of a visit (Navigation Timing: ``domainLookupStart`` and ``domainLookupEnd`` against ``fetchStart``), and of the first subresource when the page loaded one (Resource
    Timing), as text; unmeasured when the visit did not read its timing. Milliseconds, reported with no threshold."""
    timing = row.get("timing")
    navigation = _lookup_text(timing.get("navigation")) if isinstance(timing, dict) else None
    if navigation is None:
        return UNMEASURED
    resources = [r for r in (timing.get("resources") or []) if isinstance(r, dict)]
    first = _lookup_text(resources[0]) if resources else None
    return navigation + ("; first resource: " + first if first else "; no resource")


def timing_readings(record: Dict[str, Any], dests: Sequence[str], context: str = cells.DEFAULT_CONTEXT) -> Dict[str, str]:
    """``timing.<dest>`` for each destination of ``dests`` that has a visit in ``record``: the reading of its first visit. A destination with no visit has no reading (it is not asked for)."""
    out: Dict[str, str] = {}
    for dest in dests:
        rows = sorted((r for r in record.get("visits") or [] if r.get("context") == context and r.get("dest") == dest), key=lambda r: r.get("n", 0))
        if rows:
            out[TIMING_COLUMN + dest] = timing_reading(rows[0])
    return out
