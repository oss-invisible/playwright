"""The names a browser of the dual-stack lab resolved, and which of them the lab never answered (a name that left the lab).

The lab is closed when every name a browser asks for is answered by the lab's DNS (or its trap): the names of the zone, the echoes, the connectivity service, and nothing else (an answer of NXDOMAIN
or REFUSED is still the lab's). A name of the Firefox log that is in none of the lab's records was resolved somewhere else: the system's own resolver, the internet. This module reads the names from a
log and says which are outside; ``_dualstack_matrix.names_control_problems`` makes it a column of the matrix.

WHAT A LOG SAYS ABOUT A NAME (the shapes were read in the logs of run 49732743388, cell windows.1, retail and ours):

* ``nsHostResolver`` (``D/nsHostResolver Resolving host [NAME]<partition> type N.``): the name a lookup was made for. ``type 65`` is the HTTPS record: on Windows ``Native HTTPS records supported=0``,
  so that question never reaches the system's resolver and the lab's DNS never sees it: it is not a name asked, and it is left out. Any other type is.
* ``nsHttp`` ``uri=SCHEME://HOST...``: a channel the browser opened, in every log observed by the control (the lines of the cut log are those of Happy Eyeballs, whose own line
  ``SendDnsQuery id=N hostname=NAME`` names the name asked: id 0 is the HTTPS question, left out for the same reason, ids 1 and 2 are AAAA and A).

NOT NAMES: an IP literal (the browser does not ask a resolver for it), ``localhost`` and ``*.localhost`` (the browser answers them itself, RFC 6761), and the prefix ``_PORT._https.`` that Firefox puts in
front of a name to ask its HTTPS record for a port (it is the name behind it that is asked).
"""
from __future__ import annotations

import gzip
import ipaddress
import re
from pathlib import Path
from typing import Any, Iterable, Iterator, List, Mapping, Optional, Sequence, Set
from urllib.parse import urlsplit

#: ``Resolving host [NAME]<PARTITION> type N.`` of nsHostResolver.
_RESOLVING = re.compile(r"nsHostResolver Resolving host \[([^\]]+)\]<[^>]*> type (\d+)\.")
#: ``uri=SCHEME://AUTHORITY`` of nsHttp (the authority is an IPv6 literal in brackets, or ends at the next ``/``, ``?``, ``]`` or space).
_URI = re.compile(r"nsHttp .*?uri=([A-Za-z][A-Za-z0-9+.-]*://(?:\[[0-9A-Fa-f:.]+\]|[^/?\]\s]+))")
#: ``HappyEyeballsEvent::Tag::SendDnsQuery id=N hostname=NAME``: id 0 is the HTTPS question.
_QUERY = re.compile(r"HappyEyeballsEvent::Tag::SendDnsQuery id=(\d+) hostname=(\S+)")
#: The type number of the HTTPS record, and the id Happy Eyeballs gives that question.
HTTPS_TYPE = "65"
HTTPS_QUERY_ID = "0"
_PORT_PREFIX = re.compile(r"^_\d+\._https\.")


def is_literal(name: str) -> bool:
    """Whether ``name`` is an IP address (an IPv6 one may be in brackets)."""
    try:
        ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        return False
    return True


def normal(name: str) -> str:
    """``name`` as the lab's records write it: lower case, no final dot, no ``_PORT._https.`` prefix."""
    return _PORT_PREFIX.sub("", name.strip().lower().rstrip("."))


def is_the_browsers_own(name: str) -> bool:
    """A name the browser answers without asking anyone: ``localhost`` and the names under it."""
    return name == "localhost" or name.endswith(".localhost")


def names_in_lines(lines: Iterable[str]) -> Set[str]:
    """The names the lines of a Firefox log say were resolved (see the module's text), normalized, with the literals, the browser's own names and the HTTPS questions left out."""
    found: Set[str] = set()
    for line in lines:
        name: Optional[str] = None
        match = _RESOLVING.search(line)
        if match:
            name = match.group(1) if match.group(2) != HTTPS_TYPE else None
        else:
            match = _QUERY.search(line)
            if match:
                name = match.group(2) if match.group(1) != HTTPS_QUERY_ID else None
            else:
                match = _URI.search(line)
                if match:
                    name = urlsplit(match.group(1)).hostname
        if name:
            name = normal(name)
            if name and not is_literal(name) and not is_the_browsers_own(name):
                found.add(name)
    return found


def read_lines(path: Path) -> List[str]:
    """The lines of one log file, compressed (``.gz``) or not."""
    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as handle:      # type: ignore[operator]
        return handle.read().splitlines()


def _stream(path: Path) -> Iterator[str]:
    """The lines of one log file, compressed (``.gz``) or not, one at a time (a log of level 5 is read without being held)."""
    opener = gzip.open if Path(path).suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as handle:      # type: ignore[operator]
        for line in handle:
            yield line.rstrip("\r\n")


def names_in_files(paths: Sequence[Path]) -> Set[str]:
    """The names of every file of a run's log (one file for each process of the browser)."""
    found: Set[str] = set()
    for path in paths:
        found |= names_in_lines(_stream(path))
    return found


#: What marks a line of the resolver's module in a Firefox log: a log written with ``nsHostResolver:5`` has them, a log written without the module has none.
RESOLVER_MODULE = "nsHostResolver"


def resolver_lines(paths: Sequence[Path]) -> int:
    """How many lines of the files are written by the module of the resolver (``nsHostResolver``)."""
    return sum(1 for path in paths for line in _stream(path) if RESOLVER_MODULE in line)


def resolver_log_problem(side: str, mozlog: Optional[Sequence[Path]]) -> List[str]:
    """The problem of a diagnostic run that was to log the names it resolves (``nsHostResolver:5``): ``mozlog`` None is a log that was not carried to the verdict; an empty list is judged by ``control`` (no file) and is not
    repeated here; files with no line of the module are a log that was not written as asked, so the names the run resolved are not measured. Empty when the log has lines."""
    if mozlog is None:
        return ["%s: the run was made in a diagnostic run and no Firefox log was carried to the verdict: the names it resolved are not measured" % side]
    if not mozlog or resolver_lines(mozlog):
        return []
    return ["%s: its Firefox log (%d file%s) has no %s line: the names it resolved are not measured" % (side, len(mozlog), "" if len(mozlog) == 1 else "s", RESOLVER_MODULE)]


def outside_the_lab(names: Iterable[str], known: Iterable[str]) -> List[str]:
    """The names, sorted, that are in none of ``known`` (the names the lab answered: its DNS log, its trap's log, its zone), compared normalized."""
    inside = {normal(name) for name in known}
    return sorted({normal(name) for name in names} - inside)


def outside_the_zone(asked: Iterable[str], zone: Iterable[str]) -> List[str]:
    """The names, sorted and normalized, that a client asked of the lab's DNS or its trap and that are not in ``zone`` (the names the lab answers with records): the lab refused them, but a browser asked for them, so
    on a machine without the lab they would have gone to the internet. Literals and the browser's own names are no names asked."""
    inside = {normal(name) for name in zone}
    names = {normal(name) for name in asked}
    return sorted(n for n in names if n and not is_literal(n) and not is_the_browsers_own(n) and n not in inside)


def control(side: str, mozlog: Optional[Sequence[Path]], known: Iterable[str]) -> List[str]:
    """The problems of one run against the closed lab: ``mozlog`` None is a run that was not observed (nothing is judged); an empty list is a run observed that left no file (red: what it resolved is not
    measured); otherwise one problem that lists every name the run resolved that the lab never answered."""
    if mozlog is None:
        return []
    if not mozlog:
        return ["%s: the run was observed and its Firefox log has no file: the names it resolved are not measured" % side]
    outside = outside_the_lab(names_in_files(mozlog), known)
    if not outside:
        return []
    return ["%s: %d name%s resolved that the lab never answered (the lab is not closed): %s" % (side, len(outside), "" if len(outside) == 1 else "s", ", ".join(outside))]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the refusal of the core

#: The class of the error the core raises when it refuses a direct launch on an exit that has IPv6 and no IPv4 (``invisible_core._geo.refusal_of``, ``kind="ipv6_only_no_proxy"``).
CORE_REFUSAL_CLASS = "GeoTimezoneError"


def core_refusal_sentence() -> str:
    """The first line of the message of that refusal, as the core writes it (``invisible_core._geo._remedy("ipv6_only_no_proxy", False)``, the table ``_REMEDY``): read from the core under test, never retyped here, so a
    core that changes the sentence turns the cell that declares it red until the cell is read again."""
    from invisible_core import _geo
    return _geo._remedy("ipv6_only_no_proxy", False)


def core_refusal_in(record: Mapping[str, Any]) -> bool:
    """Whether the record of a run says the core refused the launch before any engine was born, exactly: the launch failed, with the class ``CORE_REFUSAL_CLASS`` and the sentence of the core as the first line of the
    message (the lines after it name the IPv4 echoes that failed, which are a measurement of the moment and are judged by ``_dualstack_matrix.check_refusal``), and the run has no session and no visit (nothing
    was read from a browser)."""
    launch = record.get("launch") or {}
    error = launch.get("error") or {}
    first_line = str(error.get("message") or "").split("\n", 1)[0]
    return (launch.get("ok") is False and error.get("class") == CORE_REFUSAL_CLASS and first_line == core_refusal_sentence()
            and record.get("session") is None and not record.get("visits"))


def _seen_in(record: Mapping[str, Any], mozlog: Optional[Sequence[Path]]) -> str:
    """What a run that was to be refused did instead, in a few words."""
    launch = record.get("launch") or {}
    if launch.get("ok"):
        return "the launch succeeded" + (" and its Firefox log has no file" if mozlog is not None and not mozlog else "")
    error = launch.get("error") or {}
    return "the launch failed with %s: %s" % (error.get("class") or "an unknown error", str(error.get("message") or "").split("\n", 1)[0][:160])


def declared_refusal_control(side: str, record: Mapping[str, Any], mozlog: Optional[Sequence[Path]]) -> List[str]:
    """The problems of a run of a cell that DECLARES the refusal of the core (the direct cell on an exit with no IPv4). Its expected outcome is that refusal and no browser: the run has none of the files of a Firefox log, so
    ``control`` does not apply to it. Red when the refusal is not exactly the one the cell declares (another class, another sentence, a launch that succeeded: the declared refusal disappeared), and when a browser was
    born anyway (a Firefox log has files: a refusal is the end of the launch). A run whose log was not carried to the verdict (``mozlog`` None) is judged by its record alone."""
    if not core_refusal_in(record):
        return ["%s: the refusal of the core that this cell declares disappeared (expected %s: %r): %s" % (side, CORE_REFUSAL_CLASS, core_refusal_sentence(), _seen_in(record, mozlog))]
    if mozlog:
        return ["%s: the core refused the launch and a Firefox was born anyway (%d log file%s): a refusal ends the launch before any engine" % (side, len(mozlog), "" if len(mozlog) == 1 else "s")]
    return []


def undeclared_refusal_control(side: str, record: Mapping[str, Any]) -> List[str]:
    """The problems of a run of a cell that does not declare the refusal: red when its record shows it (the core refused a launch the cell expected to start)."""
    if core_refusal_in(record):
        return ["%s: the core refused the launch (%s: %r) and this cell does not declare that refusal" % (side, CORE_REFUSAL_CLASS, core_refusal_sentence())]
    return []
