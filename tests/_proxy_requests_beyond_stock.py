"""What our browser sends to a proxy that retail Firefox, behind the same proxy instance, does not send: each such request is declared in ``tests/gates/proxy_requests_beyond_stock.json`` or the cell is red.

A proxy of the dual-stack lab (``_dualstack_proxies``) records every request it receives. Ours and the retail browser go through the same proxy (``Cell.ref_outcome``), so the difference between the two records is what our product asks of the
proxy and the retail browser does not (the exit probes of the core, the DoH tunnel, the UDP associations and the STUN datagrams of the engine). A browser that asks the user's proxy for more than retail does breaks on the proxies that refuse it
(a provider that takes names only refuses an address: the case of 18/12), and no page can read it, so the two sides of the proxy's record are compared and the difference is a list a person decided.

THE REQUEST. One record of the proxy, reduced to what a proxy sees of it: ``command`` (``CONNECT``, a method such as ``GET``, ``UDP_ASSOCIATE``, ``UDP``, ``AUTH``...), ``form`` (``connect``, ``absolute``, ``h2``; None for a SOCKS request),
``target_kind`` (``name``, ``lit4``, ``lit6``), ``target``, ``port`` and ``auth``. What the proxy writes in ``target`` (``_dualstack_proxies.Proxy._record_dial``, ``_literal_refused``, ``_udp_record``): the name as the client sent it, and an IP literal
ONLY when it is inside what the proxy may reach (loopback, the documentation ranges and the addresses the lab holds: ``LAB_NETWORKS``, ``_dualstack_matrix.allowed_networks``, which holds the echo literals and the STUN literals of the core). The
request of a literal the lab does not hold has ``target`` None (outcome ``refused_outside_lab``), and no entry that lists ``targets`` covers it: it is undeclared and the message says ``outside the lab``. A ``UDP_ASSOCIATE`` has no target, and the
proxy writes its ``port`` only for an association it accepted (``Proxy._socks5_associate``), so the entries of an association say no ``ports``. The outcome is not part of the request (a request the proxy refused was sent all the same), and two
records are the same request whatever the family used towards the site, the ATYP and how often it was sent (multiplicity is ignored). A record that is not a request is left out: the datagrams that come back (``direction`` ``in``), the end
of an association (outcome ``closed``) and the ``MARK`` records (THE BIRTH).

``auth`` is how the request reached the proxy that asks for credentials, derived per run from its records (``requests_of``). For an HTTP or HTTPS request (a record with a ``form``) through a proxy that answered at least one ``auth_failed`` in the run (the proxy
asks for credentials): ``challenged`` when that request (the key without ``auth``) has an ``auth_failed`` record in the run, the client sent it without credentials, got the 407 and sent it again; ``preemptive`` when it has records and none is ``auth_failed``, the
client sent the credentials from its first contact. ``auth`` is None when the proxy asked no credentials in the run, and for a SOCKS request (no ``form``). ``auth`` is part of the key (``key_of``): ours and retail are compared per request AND per ``auth``, and
retail's own cache of credentials makes its later requests preemptive too, which is the same key on both sides. The ``auth_failed`` records are not requests of their own: they fold into the ``auth`` of their key (an HTTP/2 one, which the proxy writes with its
``authority`` only, takes its kind, target and port from it), and the limit of the birth does not count them (a client that is challenged repeats the request with its credentials).

THE DECLARED FILE (``load_declared``). ``rule`` (a sentence) and ``entries``: ``id`` (kebab-case, unique), ``what`` (the records it matches), ``source`` (where the product sends it: a line of the core at its branch, ``core src/...``, of the wrapper at its main, ``invisible_playwright src/...``, or of the series at
its main, ``firefox_antidetect_patch ...``, or of Mozilla's tree at the tag of the series, ``firefox ...`` (the codec chain and the remote settings of the browser, read from the binary under test by ``lab_tokens``), and nothing else), ``why`` (one sentence), ``decided_by`` (required, never null or empty: the reference of the decision that allows the request, written where the decision is; a request nobody has decided is
not declared, it is stopped) and ONE of ``cells`` and ``tests``, never neither: what proves that the product still loads where retail loads when a proxy refuses, holds or drops the request. ``cells`` are the ids of matrix cells, each a cell of the catalogue. ``tests`` are the end-to-end tests that prove it where no cell can: ``tests/test_x.py::test_name`` (with ``[case]`` for one case of a parametrize written with literal strings) is checked at the file, the test exists and its file is run by a suite of ``ci/required-suites.json`` that runs against the stock Firefox (``stock_firefox``: true); ``core tests/test_x.py::test_name`` is checked for its form only, and its existence is held by the core: that test has its row in the core's ``ci/regressions.json``, and the core's gate refuses a row whose test is not collected. THE MATCH IS GLOBAL, except for the entries
that say ``only_in_cells``: an entry declares its request in every cell judged on the outcome, not only in the cells it names, and an entry with ``only_in_cells`` declares it ONLY in the check whose ``cell_id`` is one of those cells (a
non-empty list with no cell twice, each a cell of the catalogue of the matrix or a cell of the fake web, ``known_cells``): in every other check the entry is ignored (it is taken out before the tokens are resolved and before the comparison), so
the same request in another cell stays undeclared and red. Optional: ``must_appear`` (only ``true``, and only with ``only_in_cells``: in the check of one of its cells, the entry is satisfied only when EVERY value its ``ports`` stand for (each port of the visit, one for each site) has at least one request of ours beyond the control that the entry matches
with that port: the decision is "for the road, never for the destination", so one site by address and the other by name is a change; an entry that says it must have ``ports`` in its ``what``, and a port with no such request is named in the sentence of the same Difference (with its
site when the cell gave ``visited_sites_by_port``) that says the request the entry declares did not appear, so the product changed: the entry is taken out or the change is understood; it is not judged when the control was not measured. The limit: the addresses and the ports of a visit are two
independent sets, so a request to the address of one site at the port of another would count; if the zone ever gives more than one address to a site, the tokens become pairs (address, port)), ``at_most_at_birth`` (a whole number of at least 1: how many times one request that the entry matches may reach the proxy during the MEASUREMENT OF THE BIRTH of ours, whether or not retail sent it; see THE BIRTH),
and ``feeds`` and ``without`` (one sentence each: the reading of a page or the declaration of the browser the request feeds, and what the product does when the request is not sent or the proxy refuses it).
``what`` has ``command``, ``form``, ``target_kind``, ``targets``, ``ports`` and ``auth``, each a value or a list of values; a field that is ABSENT matches anything, a list matches any of its items, a ``form`` list may hold null (a SOCKS request) and an ``auth`` list
may hold null (the proxy asked no credentials, or SOCKS) next to ``preemptive`` and ``challenged``. An entry that does not say ``auth`` covers any ``auth``. A field that is PRESENT and empty (an empty list, an empty text, a bare null: for ``form`` and ``auth`` the null is written inside a list,
``[null]``) is refused at load naming the entry and the field, because it would match nothing (or be read as anything): take the key out to match anything.

THE TOKENS (``lab_tokens``). Every value a declared target stands for is a formula from its source, never a copy: a target or a port that starts with a dollar sign is a name that ``lab_tokens`` resolves at run time, a value or a list of values. The echoes
of the core (``$ECHO_NAMES_V4``, ``$ECHO_NAMES_V6``, ``$ECHO_LITERALS_V4``, ``$ECHO_LITERALS_V6``: ``_geo._NAME_ECHOES`` and ``_LITERAL_ECHOES`` by their question, through ``_dualstack_services.echo_hosts``), the STUN servers of the core
(``$CORE_STUN4``, ``$CORE_STUN6``, ``$CORE_STUN_PORTS``: ``_udp_exit.DEFAULT_STUN_SERVERS``, through ``_dualstack_services.core_stun``), the host of the tracking server (``$TRACKING_HOST``: ``tracking.DEFAULT_SERVER`` of the core), the servers of the lab (``$DOH_HOST``, ``$DOH_BOOTSTRAP``, ``$STUN4``, ``$STUN6``) and the address of the launch counter
(``$COUNTER_HOST``: the constant of the binary under test, ``_launch_counter_address``) and the hosts of the codec chain and of the remote settings of Mozilla (``$FIREFOX_CODEC_AND_SETTINGS_HOSTS``: the prefs named ``media.gmp-manager.*``, the codec sources and the remote settings server of the binary under test, ``_firefox_background_hosts``), the other background services that a capture of retail shows (``$FIREFOX_MEASURED_BACKGROUND_HOSTS``: the hosts of the named prefs of ``_firefox_background_hosts.MEASURED_PREFS``) and the captive portal detection (``$FIREFOX_PORTAL_DETECTION_HOST``: the host of ``captivedetect.canonicalURL``). ``$STUN_PORT`` is the port the lab picks every run (``LAB_PICKED_PORTS``) and matches any port. A token that a check was not given is a mistake of the
caller and raises, naming the entry and the token; a token the file uses that ``TOKEN_NAMES`` lacks is refused at load. A token the file uses that ``lab_tokens`` resolves to an EMPTY value (an empty list, an empty text, None) raises too, naming the entry and the token (``_unresolved``): an
entry that stands for no host or no port would cover nothing and say nothing; take the token out of the entry (and the entry, when the token is its only target).

THE BIRTH (``at_most_at_birth``). The core measures the exit once at the birth of the launch, and the wrapper checks the exit again at the first new context or page and then every 120 s (``src/invisible_playwright/launcher.py:256-260``,
``:425-429``; ``src/invisible_playwright/_session.py:449-454``: only the probes of the form of the road, no twin, no UDP). Those later probes are declared (the entries match them) but not limited: the limit counts the requests of the
measurement of the birth alone. The boundary comes from the double of the proxies (``tests/_dualstack_proxies.py``, written by another team; this module only reads it). THE CONTRACT:

* every record of a proxy double carries ``seq``, an integer given at the ARRIVAL of the request, increasing within the process of the proxies;
* a command ``MARK <name>`` on the stdin of the process of the proxies makes the double write, in the log of each proxy it serves, the record ``{"proxy": <that proxy's name>, "command": "MARK", "mark": <name>, "seq": <seq>}``, whose ``seq``
  comes from the same counter at the moment the command is read (higher than the ``seq`` of every request that arrived before it, lower than that of every one that arrives after); the cell of ours sends ``MARK birth`` between the return
  of the launch and its first page;
* the records of the birth are the records of ours with ``seq`` lower than the SMALLEST ``seq`` among the ``MARK`` records whose ``mark`` is ``birth`` and whose ``seq`` is whole (the log of a run may join the logs of several proxies, each with its own ``MARK``, and the
  order of the lines says nothing about their ``seq``).

A ``MARK`` record is never a request: ``request_of`` returns None for it, it is never in the comparison with retail and never counted. When an entry limits (``at_most_at_birth``) and the records of ours have no ``MARK birth`` record with a
whole ``seq``, or a request record has no whole ``seq``, the check is a red ``Difference`` of the column (never a pass, and no fallback on the order of the lines): its sentence says what is missing and that the double of
``tests/_dualstack_proxies.py`` must write ``seq`` at the arrival and the ``MARK`` record. With no limiting entry no ``seq`` and no ``MARK`` is needed.

THE CHECK (``check_requests_declared``). Same signature and return convention as ``_dualstack_matrix.check_exit_asked``: the records of the proxy in, one ``Difference`` (or None) out, one sentence for each request that is beyond retail and not declared, and one for
each request that an entry limits (``at_most_at_birth``) and that ours sent more often than that in the measurement of its birth, and one when the birth is not marked. The count reads the records of ours alone: a request that retail sent too is still counted. ``cell_id`` is for the message only.
Today the cell of the fake web behind a double calls it (``tests/test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e.py:353``); ``verify_requests_declared`` is the form of a row of
``_dualstack_matrix.OUTCOME_VERIFICATIONS``, which no cell of the matrix runs yet.
Pure: no clock, no network; the only reads are the declared file and, when the tokens are not given, the installed core.
"""
from __future__ import annotations

import ast
import ipaddress
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
DECLARED_RELATIVE = "tests/gates/proxy_requests_beyond_stock.json"
DECLARED_PATH = HERE / "gates" / "proxy_requests_beyond_stock.json"

#: The column of the difference the check writes (``Difference.column``).
COLUMN = "requests.beyond_stock"

ENTRY_KEYS = ("id", "what", "source", "why", "decided_by")
#: What proves an entry, one of the two and never neither.
PROOF_KEYS = ("cells", "tests")
OPTIONAL_KEYS = ("at_most_at_birth", "feeds", "without", "only_in_cells", "must_appear")
#: A name in ``tests``: ``tests/test_x.py::test_name[case]`` of this repository (the case is optional), or the same after ``core `` for a test of the core.
TEST_NAME = re.compile(r"^(?P<core>core )?(?P<file>tests/[A-Za-z0-9_/]+\.py)::(?P<test>test_[A-Za-z0-9_]+)(?:\[(?P<case>[^\[\]]+)\])?$")
REQUIRED_SUITES = HERE.parent / "ci" / "required-suites.json"
#: Where a ``source`` points: the core at its branch, the wrapper and the series at their main, Mozilla's tree at the tag of the series (``firefox ``), and nothing else.
SOURCE_PREFIXES = ("core src/", "invisible_playwright src/", "firefox_antidetect_patch ", "firefox ")
#: The command of the record a proxy double writes for ``MARK <name>``, and the name of the mark that ends the birth of ours.
MARK_COMMAND = "MARK"
BIRTH_MARK = "birth"
#: The input the launch of ours in the cells reads (``_dualstack_cells``) and the matrix e2e requires: the binary under test.
BINARY_VARIABLE = "INVPW_BINARY_PATH"
WHAT_KEYS = ("command", "form", "target_kind", "targets", "ports", "auth")
#: The outcome a proxy double writes for an attempt without valid credentials, and the two ways a request reaches a proxy that asks for them (``Request["auth"]``: None otherwise).
AUTH_FAILED = "auth_failed"
PREEMPTIVE, CHALLENGED = "preemptive", "challenged"
AUTH_VALUES = (PREEMPTIVE, CHALLENGED)
TARGET_KINDS = ("name", "lit4", "lit6")
KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
#: The tokens ``lab_tokens`` defines (a target or a port of the declared file that starts with a dollar sign is one of these or of ``LAB_PICKED_PORTS``). ``$COUNTER_HOST``, ``$FIREFOX_CODEC_AND_SETTINGS_HOSTS``, ``$FIREFOX_MEASURED_BACKGROUND_HOSTS`` and ``$FIREFOX_PORTAL_DETECTION_HOST`` need the binary under test. ``$VISITED_SITE_ADDRESSES`` and ``$VISITED_SITE_PORTS`` are given by the CELL (``visit_tokens``), not by ``lab_tokens``.
TOKEN_NAMES = ("$DOH_HOST", "$DOH_BOOTSTRAP", "$STUN4", "$STUN6", "$ECHO_NAMES_V4", "$ECHO_NAMES_V6", "$ECHO_LITERALS_V4", "$ECHO_LITERALS_V6", "$CORE_STUN4", "$CORE_STUN6", "$CORE_STUN_PORTS", "$COUNTER_HOST", "$FIREFOX_CODEC_AND_SETTINGS_HOSTS", "$FIREFOX_MEASURED_BACKGROUND_HOSTS", "$FIREFOX_PORTAL_DETECTION_HOST",
               "$VISITED_SITE_ADDRESSES", "$VISITED_SITE_PORTS", "$TRACKING_HOST")
#: The ports the lab picks at run time: a declared port of this name matches any port.
LAB_PICKED_PORTS = ("$STUN_PORT",)
#: The questions the echoes of the core are asked as (``_geo._NAME_ECHOES`` and ``_LITERAL_ECHOES`` are keyed by them: ``v4`` is asked of the echoes that answer over IPv4 only, ``v6`` over IPv6 only).
QUESTIONS = ("v4", "v6")
#: What every failure of the declared file says at its end: which rule it is.
FILE_RULE = "rule: every request ours sends a proxy beyond retail is declared in tests/gates/proxy_requests_beyond_stock.json with the decision that allows it, as the 'rule' of that file says"

Request = Dict[str, Any]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the declared file

#: The cells of the fake web behind a double, ``fakeweb-<profile>-<double>``: the profiles and the doubles of ``test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e.py`` (a unit test holds that they are the ones it is parametrized with).
FAKE_WEB_PROFILES = ("p2", "p4")
FAKE_WEB_DOUBLES = ("socks5-names-only", "http-names-only", "socks5")
_KNOWN_CELLS: Optional[Set[str]] = None


def fake_web_cells() -> Tuple[str, ...]:
    return tuple("fakeweb-%s-%s" % (profile, double) for profile in FAKE_WEB_PROFILES for double in FAKE_WEB_DOUBLES)


def known_cells() -> Set[str]:
    """The ids a cell of a check can have: the cells of the catalogue of the matrix and the cells of the fake web behind a double."""
    global _KNOWN_CELLS
    if _KNOWN_CELLS is None:
        from _dualstack_matrix import cells_catalogue

        _KNOWN_CELLS = {c.id for c in cells_catalogue()} | set(fake_web_cells())
    return _KNOWN_CELLS


def applicable(entries: Sequence[Mapping[str, Any]], cell_id: Optional[str]) -> List[Mapping[str, Any]]:
    """The entries that hold in the check of ``cell_id``: the ones with no ``only_in_cells``, and the ones whose ``only_in_cells`` has the cell. A check with no cell takes only the first."""
    return [e for e in entries if "only_in_cells" not in e or (cell_id is not None and cell_id in e["only_in_cells"])]


def visit_tokens(origins: Iterable[str], address_of: Callable[[str], Optional[str]]) -> Dict[str, Any]:
    """The two tokens of the visit of a cell of the fake web, a formula from the sites the lab served and not a copy: ``$VISITED_SITE_ADDRESSES`` (the address the lab's zone gives the name of each ``origin``, ``address_of`` being the zone the DoH of the
    session answers from, ``FakeDoh.address_of``) and ``$VISITED_SITE_PORTS`` (the port of each origin); the third key, ``visited_sites_by_port``, is no token: it names the site of each port in the sentence of ``must_appear``. A name the zone does not have, or an origin with no name or no port, is an error."""
    addresses: Set[str] = set()
    ports: Set[int] = set()
    sites: Dict[int, str] = {}
    for origin in origins:
        parts = urlsplit(origin)
        if not parts.hostname or parts.port is None:
            raise ValueError("the origin %r of the visit has no host or no port: the sites of the visit are origins as http://<name>:<port>" % (origin,))
        address = address_of(parts.hostname)
        if address is None:
            raise ValueError("the lab's zone has no address for %s, a site of the visit: the lab did not serve it" % parts.hostname)
        addresses.add(_host(address) or address)
        ports.add(parts.port)
        sites[parts.port] = parts.hostname
    return {"$VISITED_SITE_ADDRESSES": sorted(addresses), "$VISITED_SITE_PORTS": sorted(ports), "visited_sites_by_port": sites}


def load_declared(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """The entries of the declared file (``path``, or ``tests/gates/proxy_requests_beyond_stock.json``). Raises ``ValueError`` naming the file, the entry (its id, or its place in the list), what is wrong with it and the rule."""
    source = Path(path) if path is not None else DECLARED_PATH
    document = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or not isinstance(document.get("rule"), str) or not document["rule"].strip():
        raise ValueError("%s: the file is an object with a sentence in 'rule' and the list 'entries' (%s)" % (source.name, FILE_RULE))
    entries = document.get("entries")
    if not isinstance(entries, list):
        raise ValueError("%s: 'entries' is not a list (%s)" % (source.name, FILE_RULE))
    seen: List[str] = []
    for number, entry in enumerate(entries):
        name = entry.get("id") if isinstance(entry, dict) and isinstance(entry.get("id"), str) else "#%d" % number
        try:
            _validate(name, entry)
            if entry["id"] in seen:
                raise ValueError("entry %s: the id is used twice: give each entry an id of its own" % name)
        except ValueError as failure:
            raise ValueError("%s: %s (%s)" % (source.name, failure, FILE_RULE)) from None
        seen.append(entry["id"])
    return entries


def _validate(name: str, entry: Any) -> None:
    if not isinstance(entry, dict):
        raise ValueError("entry %s: is not an object: write it as an object with the keys %s" % (name, list(ENTRY_KEYS)))
    missing = [key for key in ENTRY_KEYS if key not in entry]
    if missing:
        raise ValueError("entry %s: lacks the keys %s: add them (decided_by is required)" % (name, missing))
    extra = sorted(set(entry) - set(ENTRY_KEYS) - set(PROOF_KEYS) - set(OPTIONAL_KEYS))
    if extra:
        raise ValueError("entry %s: has the keys %s that the check does not read" % (name, extra))
    if not isinstance(entry["id"], str) or not KEBAB.match(entry["id"]):
        raise ValueError("entry %s: the id is not kebab-case" % name)
    for key in ("source", "why"):
        if not isinstance(entry[key], str) or not entry[key].strip():
            raise ValueError("entry %s: '%s' is not a sentence" % (name, key))
    if not entry["source"].startswith(SOURCE_PREFIXES):
        raise ValueError("entry %s: 'source' does not start with %s: it points at the core (its branch), at the wrapper or at the series (their main), or at Mozilla's tree at the tag of the series (``firefox ``) and nowhere else" % (name, list(SOURCE_PREFIXES)))
    if not isinstance(entry["decided_by"], str) or not entry["decided_by"].strip():
        raise ValueError("entry %s: 'decided_by' is null or empty: it is the reference of the decision that allows the request, written where the decision is; a request nobody has decided is not declared: get the decision, or stop sending the request" % name)
    for key in ("feeds", "without"):
        if key in entry and (not isinstance(entry[key], str) or not entry[key].strip()):
            raise ValueError("entry %s: '%s' is a sentence when it is there: write it or take the key out" % (name, key))
    limit = entry.get("at_most_at_birth")
    if "at_most_at_birth" in entry and (isinstance(limit, bool) or not isinstance(limit, int) or limit < 1):
        raise ValueError("entry %s: 'at_most_at_birth' is a whole number of at least 1" % name)
    if ("cells" in entry) == ("tests" in entry):
        raise ValueError("entry %s: has %s: what proves that the product still loads where retail loads when a proxy refuses, holds or drops the request is 'cells' (cells of the matrix) or 'tests' (end-to-end tests), one of the two and never neither"
                         % (name, "both 'cells' and 'tests'" if "cells" in entry else "neither 'cells' nor 'tests'"))
    if "cells" in entry:
        cells = entry["cells"]
        if not isinstance(cells, list) or not cells or not all(isinstance(c, str) and c for c in cells):
            raise ValueError("entry %s: 'cells' is a non-empty list of cell ids" % name)
    else:
        _validate_tests(name, entry["tests"])
    if "only_in_cells" in entry:
        only = entry["only_in_cells"]
        if not isinstance(only, list) or not only or not all(isinstance(c, str) and c for c in only):
            raise ValueError("entry %s: 'only_in_cells' is a non-empty list of cell ids" % name)
        if len(set(only)) != len(only):
            raise ValueError("entry %s: 'only_in_cells' names a cell twice: %s" % (name, only))
        unknown_cells = [c for c in only if c not in known_cells()]
        if unknown_cells:
            raise ValueError("entry %s: 'only_in_cells' names the cells %s, which are neither cells of the catalogue of the matrix nor cells of the fake web behind a double" % (name, unknown_cells))
    if "must_appear" in entry:
        if entry["must_appear"] is not True:
            raise ValueError("entry %s: 'must_appear' is true when it is there (%r): write true or take the key out" % (name, entry["must_appear"]))
        if "only_in_cells" not in entry:
            raise ValueError("entry %s: 'must_appear' needs 'only_in_cells': a request that must appear is declared in the cells that say it, and nowhere else" % name)
        if not (isinstance(entry.get("what"), dict) and "ports" in entry["what"]):
            raise ValueError("entry %s: 'must_appear' needs 'ports' in 'what': the request must appear for every port the entry stands for (one for each site of the visit)" % name)
    what = entry["what"]
    if not isinstance(what, dict) or not what:
        raise ValueError("entry %s: 'what' is an object with at least one of %s" % (name, list(WHAT_KEYS)))
    unknown = sorted(set(what) - set(WHAT_KEYS))
    if unknown:
        raise ValueError("entry %s: 'what' has the keys %s that the check does not read (it reads %s)" % (name, unknown, list(WHAT_KEYS)))
    for key in WHAT_KEYS:
        if key in what and _empty(what[key]):
            raise ValueError("entry %s: 'what' has the field '%s' present and empty (%r): a field that is there holds at least one value and one that is absent matches anything: give it a value or take the key out%s"
                             % (name, key, what[key], "; to match a request with no %s write [null]" % key if key in ("form", "auth") else ""))
    bad_kind = [k for k in _as_list(what.get("target_kind")) if k not in TARGET_KINDS]
    if bad_kind:
        raise ValueError("entry %s: 'target_kind' has %s, which is none of %s" % (name, bad_kind, list(TARGET_KINDS)))
    bad_auth = [a for a in _as_list(what.get("auth")) if a is not None and a not in AUTH_VALUES]
    if bad_auth:
        raise ValueError("entry %s: 'auth' has %s, which is none of %s or null" % (name, bad_auth, list(AUTH_VALUES)))
    bad_port = [p for p in _as_list(what.get("ports")) if not (isinstance(p, int) and not isinstance(p, bool)) and not (isinstance(p, str) and p.startswith("$"))]
    if bad_port:
        raise ValueError("entry %s: 'ports' has %s: a port is a number or a name of the lab that starts with a dollar sign" % (name, bad_port))
    bad_target = [t for t in _as_list(what.get("targets")) if not isinstance(t, str) or not t.strip()]
    if bad_target:
        raise ValueError("entry %s: 'targets' has %s: a target is a host text or a token that starts with a dollar sign" % (name, bad_target))
    unknown_tokens = [t for t in _as_list(what.get("targets")) if t.startswith("$") and t not in TOKEN_NAMES] + [p for p in _as_list(what.get("ports")) if isinstance(p, str) and p not in TOKEN_NAMES and p not in LAB_PICKED_PORTS]
    if unknown_tokens:
        raise ValueError("entry %s: 'what' uses the tokens %s, which lab_tokens does not define (it defines %s, and %s for a port): use one of them or define the token there" % (name, unknown_tokens, list(TOKEN_NAMES), list(LAB_PICKED_PORTS)))


def _validate_tests(name: str, tests: Any) -> None:
    """``tests`` of an entry: each a test of this repository that exists and that a suite runs against the stock Firefox, or a test of the core, checked for its form only."""
    if not isinstance(tests, list) or not tests or not all(isinstance(t, str) and t for t in tests):
        raise ValueError("entry %s: 'tests' is a non-empty list of test names" % name)
    for test in tests:
        parts = TEST_NAME.match(test)
        if not parts:
            raise ValueError("entry %s: 'tests' has %r, which is neither tests/test_x.py::test_name[case] nor core tests/test_x.py::test_name[case]" % (name, test))
        if parts.group("core"):
            continue  # the core holds it: its row in the core's ci/regressions.json
        _test_is_there(name, test, parts.group("file"), parts.group("test"), parts.group("case"))
        rows = json.loads(REQUIRED_SUITES.read_text(encoding="utf-8"))
        against_stock = {listed for row in rows if row.get("stock_firefox") is True for listed in row.get("tests", [])}
        if parts.group("file") not in against_stock and "%s::%s" % (parts.group("file"), parts.group("test")) not in against_stock:
            raise ValueError("entry %s: 'tests' has %r, and no suite of ci/required-suites.json that runs against the stock Firefox (stock_firefox: true) runs it" % (name, test))


def _test_is_there(name: str, test: str, file: str, function: str, case: Optional[str]) -> None:
    """The file of this repository defines the function at its top level and, when a case is named, its one parametrize written with literal strings has it."""
    path = HERE.parent / file
    source = ast.parse(path.read_text(encoding="utf-8")) if path.is_file() else None
    found = [node for node in (source.body if source else []) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function]
    if not found:
        raise ValueError("entry %s: 'tests' has %r, a test that does not exist" % (name, test))
    if case is None:
        return
    marks = [d for d in found[0].decorator_list if isinstance(d, ast.Call) and getattr(d.func, "attr", None) == "parametrize" and len(d.args) >= 2]
    cases: List[Any] = []
    if len(marks) == 1:
        values = next((k.value for k in marks[0].keywords if k.arg == "ids"), marks[0].args[1])
        cases = [getattr(value, "value", None) for value in getattr(values, "elts", [])]
    if case not in cases:
        raise ValueError("entry %s: 'tests' has %r, a case that does not exist (the cases of a test are read from its one parametrize, written with literal strings)" % (name, test))


def _empty(value: Any) -> bool:
    """Whether a field of ``what`` or the value of a token is empty: None, a blank text, a list with no item, or a list with a blank text in it."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple, set, frozenset)):
        return not value or any(isinstance(item, str) and not item.strip() for item in value)
    return False


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple, set, frozenset)) else [value]


def lab_tokens(firefox_binary: Optional[Any] = None, core: Any = None) -> Dict[str, Any]:
    """The values the tokens of the declared file stand for (``TOKEN_NAMES``), each a formula from its source and none typed here: ``$DOH_HOST`` and ``$DOH_BOOTSTRAP`` (the DoH server of the tests), ``$STUN4`` and ``$STUN6`` (the lab's STUN),
    ``$ECHO_NAMES_V4``, ``$ECHO_NAMES_V6``, ``$ECHO_LITERALS_V4`` and ``$ECHO_LITERALS_V6`` (the hosts of ``_NAME_ECHOES`` and ``_LITERAL_ECHOES`` of the core, by the question that keys them), ``$CORE_STUN4``, ``$CORE_STUN6`` and
    ``$CORE_STUN_PORTS`` (the literals and the ports of ``_udp_exit.DEFAULT_STUN_SERVERS``), ``$TRACKING_HOST`` (the host of ``tracking.DEFAULT_SERVER``) and, when ``firefox_binary`` is given, ``$COUNTER_HOST`` (the host of the one address ``_launch_counter_address.counter_address`` reads from the binary) ``$FIREFOX_CODEC_AND_SETTINGS_HOSTS`` (the hosts ``_firefox_background_hosts.codec_and_settings_hosts`` reads from the binary), ``$FIREFOX_MEASURED_BACKGROUND_HOSTS`` (``measured_background_hosts``) and ``$FIREFOX_PORTAL_DETECTION_HOST`` (the host of ``portal_detection_hosts``).
    ``core`` is the object whose ``_NAME_ECHOES``, ``_LITERAL_ECHOES``, ``DEFAULT_STUN_SERVERS`` and ``DEFAULT_SERVER`` are read (None: the installed core). The lab refuses an echo host it has no family for (``UnknownEchoHost``), as it does when it starts."""
    import _dualstack_services as services
    from _doh_servers import DOH_BOOTSTRAP, DOH_HOST

    echoes = core if core is not None else services._core_module()
    for attribute in ("_NAME_ECHOES", "_LITERAL_ECHOES"):
        if not hasattr(echoes, attribute):
            raise AttributeError("the core has no %s: the questions of its echoes cannot be told apart (the core changed; update lab_tokens in tests/_proxy_requests_beyond_stock.py)" % attribute)
    services.echo_hosts(echoes)
    tokens: Dict[str, Any] = {"$DOH_HOST": DOH_HOST, "$DOH_BOOTSTRAP": DOH_BOOTSTRAP, "$STUN4": services.STUN4, "$STUN6": services.STUN6}
    for question in QUESTIONS:
        tokens["$ECHO_NAMES_" + question.upper()] = [services._endpoint_host(url) for url in echoes._NAME_ECHOES.get(question, ())]
        tokens["$ECHO_LITERALS_" + question.upper()] = [services._endpoint_host(url) for url in echoes._LITERAL_ECHOES.get(question, ())]
    _names, literals = services.core_stun(core)
    tokens["$CORE_STUN4"] = [address for family, address, _port in literals if family == 4]
    tokens["$CORE_STUN6"] = [address for family, address, _port in literals if family == 6]
    tokens["$CORE_STUN_PORTS"] = sorted({port for _family, _address, port in literals})
    tracking = core
    if tracking is None:
        from invisible_core import tracking
    if not hasattr(tracking, "DEFAULT_SERVER"):
        raise AttributeError("the core has no DEFAULT_SERVER of the tracking: the host of the tracking server cannot be read (the core changed; update lab_tokens in tests/_proxy_requests_beyond_stock.py)")
    tokens["$TRACKING_HOST"] = urlsplit(tracking.DEFAULT_SERVER).hostname
    if firefox_binary is not None:
        import _launch_counter_address as counter

        host = urlsplit(counter.counter_address(firefox_binary)).hostname
        if not host:
            raise ValueError("the launch counter address read from %s has no host: the counter module of the binary changed (update tests/_launch_counter_address.py)" % firefox_binary)
        tokens["$COUNTER_HOST"] = host
        import _firefox_background_hosts as background

        tokens["$FIREFOX_CODEC_AND_SETTINGS_HOSTS"] = background.codec_and_settings_hosts(firefox_binary)
        tokens["$FIREFOX_MEASURED_BACKGROUND_HOSTS"] = background.measured_background_hosts(firefox_binary)
        portal = background.portal_detection_hosts(firefox_binary)
        if len(portal) != 1:
            raise ValueError("the captive portal detection address of %s has %d hosts, not one: the build changed (update tests/_firefox_background_hosts.py)" % (firefox_binary, len(portal)))
        tokens["$FIREFOX_PORTAL_DETECTION_HOST"] = portal[0]
    return tokens


def _unresolved(entries: Sequence[Mapping[str, Any]], tokens: Mapping[str, Any]) -> None:
    """Raises ``ValueError`` naming the entry and the token when an entry uses a token that ``tokens`` lacks (a mistake of the caller: ``lab_tokens(firefox_binary)`` gives them all) or that ``tokens`` resolves to an empty value (an empty list, an empty text, None: the
    entry would stand for no host or no port and cover nothing), not a verdict on a request."""
    for declared in entries:
        what = declared["what"]
        for token in _as_list(what.get("targets")) + _as_list(what.get("ports")):
            if isinstance(token, str) and token.startswith("$") and token not in tokens and token not in LAB_PICKED_PORTS:
                raise ValueError("entry %s: the token %s has no value in the tokens given: pass lab_tokens(firefox_binary) (the address of the launch counter and the hosts of Mozilla's background services need the binary under test) and, for a cell of the fake web, visit_tokens (the addresses and the ports of the sites of its visit) or the tokens of the case (%s)" % (declared["id"], token, FILE_RULE))
            if isinstance(token, str) and token in tokens and _empty(tokens[token]):
                raise ValueError("entry %s: the token %s resolves to an empty value (%r) in the tokens given: its source gives nothing for it, so the entry would cover nothing for it; take the token %s out of the entry (and take the entry out of the file when %s is its only target) or fix the source of the token (%s)"
                                 % (declared["id"], token, tokens[token], token, token, FILE_RULE))


# ---------------------------------------------------------------------------------------------------------------------------------------------- the requests of a record

def _host(value: Any) -> Optional[str]:
    """A host as one text: an IP literal in its compressed form (no brackets, no zone), a name in lower case; None stays None."""
    if value is None:
        return None
    text = str(value).strip().strip("[]").split("%", 1)[0]
    try:
        return ipaddress.ip_address(text).compressed
    except ValueError:
        return text.lower()


def _word(command: Any) -> str:
    return str(command).strip().upper().replace(" ", "_")


def _authority(value: Any) -> Optional[Tuple[str, Optional[str], int]]:
    """``(target_kind, target, port)`` of an authority text ``host:port`` (an HTTP/2 ``auth_failed`` record has only this); None when it is not one."""
    if not isinstance(value, str):
        return None
    host, separator, port = value.strip().rpartition(":")
    if not separator or not port.isdigit() or not host:
        return None
    host = host.strip("[]").split("%", 1)[0]
    try:
        kind = "lit4" if ipaddress.ip_address(host).version == 4 else "lit6"
    except ValueError:
        kind = "name"
    return kind, _host(host), int(port)


def _failed(record: Mapping[str, Any]) -> bool:
    """Whether a record is an attempt the proxy answered with its demand for credentials (outcome ``auth_failed``)."""
    return record.get("outcome") == AUTH_FAILED


def request_of(record: Mapping[str, Any]) -> Optional[Request]:
    """The request a record of the proxy is, or None for a record that is not one (a datagram that came back, the end of an association, a ``MARK`` record). ``auth`` is None here: it comes from the whole run (``requests_of``)."""
    if record.get("direction") == "in" or record.get("outcome") == "closed" or _word(record.get("command")) == MARK_COMMAND:
        return None
    port = record.get("port")
    request = {"command": _word(record.get("command")), "form": record.get("form"), "target_kind": record.get("target_kind"), "target": _host(record.get("target")),
               "port": int(port) if isinstance(port, int) and not isinstance(port, bool) else None, "auth": None}
    named = _authority(record.get("authority")) if _failed(record) and request["target_kind"] is None and request["port"] is None else None
    if named is not None:
        request["target_kind"], request["target"], request["port"] = named
    return request


def base_key_of(request: Request) -> Tuple[Any, ...]:
    """What makes two requests the same one without ``auth``: command, form, kind of target, target and port."""
    return (request["command"], request["form"], request["target_kind"], request["target"], request["port"])


def key_of(request: Request) -> Tuple[Any, ...]:
    """What makes two requests the same one: command, form, kind of target, target, port and ``auth``."""
    return base_key_of(request) + (request.get("auth"),)


def annotated(records: Iterable[Mapping[str, Any]]) -> List[Tuple[Mapping[str, Any], Optional[Request]]]:
    """Each record with its request (None for a record that is not one) and its ``auth``, derived from the whole of ``records``, the record of one run (see THE REQUEST): for a request with a ``form`` through a proxy (the ``proxy`` of the record) that has an
    ``auth_failed`` record in the run, ``challenged`` when that proxy answered ``auth_failed`` to that request, else ``preemptive``; None otherwise."""
    records = list(records)
    pairs = [(record, request_of(record)) for record in records]
    asking = {record.get("proxy") for record in records if _failed(record)}
    challenged = {(record.get("proxy"), base_key_of(request)) for record, request in pairs if request is not None and _failed(record)}
    for record, request in pairs:
        if request is not None and request["form"] is not None and record.get("proxy") in asking:
            request["auth"] = CHALLENGED if (record.get("proxy"), base_key_of(request)) in challenged else PREEMPTIVE
    return pairs


def requests_of(records: Iterable[Mapping[str, Any]]) -> List[Request]:
    """The distinct requests of ``records``, in the order they were first sent (multiplicity ignored, and the ``auth_failed`` records folded into the ``auth`` of their request)."""
    out: List[Request] = []
    seen = set()
    for _record, request in annotated(records):
        if request is not None and key_of(request) not in seen:
            seen.add(key_of(request))
            out.append(request)
    return out


def beyond_stock(ours_records: Iterable[Mapping[str, Any]], retail_records: Iterable[Mapping[str, Any]]) -> List[Request]:
    """The requests of ours whose key is not among the keys of retail's: what ours sent the proxy and retail, through the same proxy, did not. Multiplicity is ignored (one request sent twice is one)."""
    retail = {key_of(r) for r in requests_of(retail_records)}
    return [r for r in requests_of(ours_records) if key_of(r) not in retail]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the declaration

def _declared_targets(targets: Sequence[Any], tokens: Mapping[str, Any]) -> Set[Optional[str]]:
    """The hosts a ``targets`` list stands for, in the form ``request_of`` writes them (a token stands for its value, or for each of its values when it is a list); a token that ``tokens`` lacks stands for no host."""
    hosts: Set[Optional[str]] = set()
    for target in targets:
        if isinstance(target, str) and target.startswith("$"):
            if target in tokens:
                hosts.update(_host(value) for value in _as_list(tokens[target]))
            continue
        hosts.add(_host(target))
    return hosts


def _declared_ports(ports: Sequence[Any], tokens: Mapping[str, Any]) -> Tuple[bool, Set[int]]:
    """``(any port, the ports)`` a ``ports`` list stands for: a port the lab picks (``LAB_PICKED_PORTS``) stands for any port, another token for its value or values, a number for itself; a token that ``tokens`` lacks stands for no port."""
    numbers: Set[int] = set()
    anything = False
    for port in ports:
        if isinstance(port, str):
            if port in LAB_PICKED_PORTS:
                anything = True
            elif port in tokens:
                numbers.update(int(value) for value in _as_list(tokens[port]))
            continue
        numbers.add(port)
    return anything, numbers


def matches(what: Mapping[str, Any], request: Request, tokens: Mapping[str, Any]) -> bool:
    """Whether the declaration ``what`` covers ``request``: every field it has holds for the request, and a field it lacks holds for any. A field that is there must hold one of its items: one that is present and empty covers nothing (``load_declared`` refuses it)."""
    if "command" in what and request["command"] not in [_word(c) for c in _as_list(what["command"])]:
        return False
    if "form" in what and request["form"] not in _as_list(what["form"]):
        return False
    if "target_kind" in what and request["target_kind"] not in _as_list(what["target_kind"]):
        return False
    if "auth" in what and request.get("auth") not in _as_list(what["auth"]):
        return False
    if "targets" in what and request["target"] not in _declared_targets(_as_list(what["targets"]), tokens):
        return False
    if "ports" in what:
        anything, numbers = _declared_ports(_as_list(what["ports"]), tokens)
        if not anything and request["port"] not in numbers:
            return False
    return True


def undeclared(requests: Iterable[Request], entries: Sequence[Mapping[str, Any]], tokens: Optional[Mapping[str, Any]] = None, cell_id: Optional[str] = None) -> List[Request]:
    """The requests that no entry covers. The match is global: every entry covers its request in every cell, whatever ``cells`` it names, except an entry with ``only_in_cells``, which counts only in the check of one of those cells and is taken out
    BEFORE its tokens are resolved (``applicable``); ``tokens`` is ``lab_tokens()`` (without the counter's host, which needs the binary) unless given. Raises ``ValueError`` for an entry that holds in the cell and uses a token ``tokens`` lacks."""
    names = lab_tokens() if tokens is None else tokens
    held = applicable(entries, cell_id)
    _unresolved(held, names)
    return [r for r in requests if not any(matches(e["what"], r, names) for e in held)]


def not_appeared(ours_records: Iterable[Mapping[str, Any]], retail_records: Iterable[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]], cell_id: Optional[str], tokens: Optional[Mapping[str, Any]] = None,
                 run: str = "ours") -> List[str]:
    """One sentence for each entry that says ``must_appear`` and holds in ``cell_id`` when some port the entry stands for has no request of ours beyond the control that the entry matches with that port (one port for each site of the visit): the request the entry declares is gone for
    that site, so the product changed. The sentence names the ports, and their sites when ``tokens`` has ``visited_sites_by_port`` (``visit_tokens`` gives it). A ``ports`` that stands for any port (``LAB_PICKED_PORTS``) cannot be listed: one request that matches is enough."""
    wanted = [e for e in applicable(entries, cell_id) if e.get("must_appear")]
    if not wanted:
        return []
    names = lab_tokens() if tokens is None else tokens
    _unresolved(wanted, names)
    sent = beyond_stock(ours_records, retail_records)
    sites = names.get("visited_sites_by_port") or {}
    found: List[str] = []
    for e in wanted:
        anything, ports = _declared_ports(_as_list(e["what"].get("ports")), names)
        missing = ([None] if not any(matches(e["what"], r, names) for r in sent) else []) if anything and not ports else \
            [port for port in sorted(ports) if not any(r["port"] == port and matches(e["what"], r, names) for r in sent)]
        if missing:
            where = "" if missing == [None] else " for the port%s %s" % ("s" if len(missing) > 1 else "", ", ".join("%d%s" % (port, " (the site %s)" % sites[port] if port in sites else "") for port in missing))
            found.append("the request the entry %s declares did not appear in the cell %s%s (the run %s sent no request beyond the control that %s declares for it), so the product changed: take the entry out of the file or find out why "
                         "(rule: an entry that says must_appear is a difference the product must show in its cell, for every site of the visit)" % (e["id"], cell_id, where, run, DECLARED_RELATIVE))
    return found


def _whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def is_mark(record: Mapping[str, Any]) -> bool:
    """Whether a record is the record of a ``MARK <name>`` command (never a request)."""
    return _word(record.get("command")) == MARK_COMMAND


def birth_boundary(records: Iterable[Mapping[str, Any]]) -> Optional[int]:
    """The smallest ``seq`` among the ``MARK`` records whose ``mark`` is ``birth`` and that have a whole ``seq`` (the log of a run may join the logs of several proxies, each with its own ``MARK birth``; the order of the lines says nothing); None when there is none."""
    seqs = [record["seq"] for record in records if is_mark(record) and record.get("mark") == BIRTH_MARK and _whole(record.get("seq"))]
    return min(seqs) if seqs else None


def limits(entries: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """The entries that limit the requests of the birth (``at_most_at_birth``)."""
    return [e for e in entries if "at_most_at_birth" in e]


def birth_problem(records: Iterable[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]], run: str = "ours", cell_id: Optional[str] = None) -> Optional[str]:
    """One sentence when an entry limits the requests of the birth and ``records``, the record of ours, cannot tell the birth from what comes after: no ``MARK birth`` record with a whole ``seq``, or a request record with no whole ``seq``. None
    when no entry limits or the birth is marked. This is a failure of the check and never a pass: there is no fallback on the order of the lines."""
    if not limits(entries):
        return None
    records = list(records)
    missing = []
    if birth_boundary(records) is None:
        missing.append("a record {\"command\": \"MARK\", \"mark\": \"birth\", \"seq\": <whole number>}")
    unnumbered = sum(1 for r in records if request_of(r) is not None and not _whole(r.get("seq")))
    if unnumbered:
        missing.append("a whole number in 'seq' on %d request record%s" % (unnumbered, "" if unnumbered == 1 else "s"))
    if not missing:
        return None
    where = " (cell %s)" % cell_id if cell_id else ""
    return ("the run %s cannot tell the measurement of its birth from what comes after it, and %s limits the requests of the birth (at_most_at_birth): the record of its proxy lacks %s; the double of tests/_dualstack_proxies.py must write 'seq' at the "
            "arrival of every request and the 'MARK' record that the cell of ours sends as 'MARK birth' between the return of the launch and its first page (rule: at_most_at_birth of that file)%s" % (run, DECLARED_RELATIVE, " and ".join(missing), where))


def birth_seq(records: Iterable[Mapping[str, Any]]) -> int:
    """The ``seq`` that ends the birth: the smallest ``seq`` of a ``MARK birth`` record. Raises ``ValueError`` when the birth is not marked (``birth_problem`` says how)."""
    records = list(records)
    boundary = birth_boundary(records)
    if boundary is None or any(request_of(r) is not None and not _whole(r.get("seq")) for r in records):
        raise ValueError("the birth is not marked: the records of the proxy have no 'MARK birth' record with a whole 'seq', or a request record has none")
    return boundary


def at_birth(records: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """The records of ``records`` that came before the earliest ``MARK birth`` record (its smallest ``seq``), by ``seq``. Raises ``ValueError`` when the birth is not marked (``birth_problem`` says how)."""
    records = list(records)
    boundary = birth_seq(records)
    return [r for r in records if _whole(r.get("seq")) and r["seq"] < boundary]


def repeated(records: Iterable[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]], tokens: Optional[Mapping[str, Any]] = None) -> List[Tuple[Request, int, int, List[str]]]:
    """The requests that an entry limits (``at_most_at_birth``) and that the BIRTH of ``records``, the record of ONE run of ours (the records with ``seq`` lower than the smallest ``seq`` of a ``MARK birth``), holds more often than that: ``(request, how many times,
    the limit, the ids of the entries that limit it)``, in the order the requests were first sent. Here the multiplicity counts (``requests_of`` ignores it), the requests after the mark are not counted, and retail is not asked: the limit holds whether or not
    retail sent the request. A request that several entries limit has the smallest of their limits. Raises ``ValueError`` when an entry limits and the birth is not marked (``birth_problem``)."""
    names = lab_tokens() if tokens is None else tokens
    _unresolved(entries, names)
    limiting = limits(entries)
    if not limiting:
        return []
    counts: Dict[Tuple[Any, ...], int] = {}
    first: Dict[Tuple[Any, ...], Request] = {}
    records = list(records)
    boundary = birth_seq(records)
    for record, request in annotated(records):
        if request is not None and _whole(record.get("seq")) and record["seq"] < boundary and not _failed(record):
            key = key_of(request)
            counts[key] = counts.get(key, 0) + 1
            first.setdefault(key, request)
    out: List[Tuple[Request, int, int, List[str]]] = []
    for key, request in first.items():
        bound = [e for e in limiting if matches(e["what"], request, names)]
        if bound:
            limit = min(e["at_most_at_birth"] for e in bound)
            if counts[key] > limit:
                out.append((request, counts[key], limit, [e["id"] for e in bound]))
    return out


def describe(request: Request) -> str:
    """The request as the message says it: ``CONNECT (form connect, kind name, target api.example, port 443)``, with ``, auth preemptive`` or ``, auth challenged`` at its end when the request has an ``auth``."""
    target = request["target"] if request["target"] is not None else "outside the lab"
    auth = ", auth %s" % request["auth"] if request.get("auth") else ""
    return "%s (form %s, kind %s, target %s, port %s%s)" % (request["command"], request["form"] or "none", request["target_kind"] or "none", target, request["port"] if request["port"] is not None else "none", auth)


def problems(ours_records: Iterable[Mapping[str, Any]], retail_records: Iterable[Mapping[str, Any]], entries: Optional[Sequence[Mapping[str, Any]]] = None, run: str = "ours",
             retail_run: str = "retail", cell_id: Optional[str] = None, tokens: Optional[Mapping[str, Any]] = None) -> List[str]:
    """One sentence for each request of ours that retail through the same proxy did not send and no entry declares (the entries of the declared file unless given)."""
    declared = load_declared() if entries is None else entries
    where = " (cell %s)" % cell_id if cell_id else ""
    return ["the run %s sent the request %s to the proxy; the run %s, through the same proxy, did not send it, and %s does not declare it: declare it there with the decision that allows it (decided_by) or stop sending it (rule: every request ours sends a proxy beyond retail is declared with its decision)%s"
            % (run, describe(r), retail_run, DECLARED_RELATIVE, where) for r in undeclared(beyond_stock(ours_records, retail_records), declared, tokens, cell_id)]


def repeats(ours_records: Iterable[Mapping[str, Any]], entries: Optional[Sequence[Mapping[str, Any]]] = None, run: str = "ours", cell_id: Optional[str] = None, tokens: Optional[Mapping[str, Any]] = None) -> List[str]:
    """One sentence for each request that an entry of the declared file limits (``at_most_at_birth``) and that the run of ours sent more often than that during the measurement of its birth, whether or not retail sent it. The birth must be marked
    (``birth_problem``): ``ValueError`` otherwise."""
    declared = applicable(load_declared() if entries is None else entries, cell_id)
    where = " (cell %s)" % cell_id if cell_id else ""
    return ["the run %s sent the destination %s to the proxy %d times during the measurement of its birth (before the mark 'birth'), and %s allows at most %d (entry %s), whether or not retail sent it: the core measures the exit once at the birth of the "
            "launch and tries a second address of the proxy's host name only when the TCP connect to the first one fails, as Firefox does; the check of the exit at a new context comes after the mark and is not counted: send it once (rule: at_most_at_birth of that file)%s"
            % (run, describe(r), count, DECLARED_RELATIVE, limit, ", ".join(ids), where) for r, count, limit, ids in repeated(ours_records, declared, tokens)]


def check_requests_declared(proxy_log: Sequence[Dict[str, Any]], retail_proxy_log: Optional[Sequence[Dict[str, Any]]], entries: Optional[Sequence[Mapping[str, Any]]] = None, run: str = "ours",
                            retail_run: str = "retail", cell_id: Optional[str] = None, tokens: Optional[Mapping[str, Any]] = None) -> Optional[Any]:
    """Everything ours sent the proxy that retail, through the same proxy instance, did not send is declared in ``tests/gates/proxy_requests_beyond_stock.json``, and no request an entry limits reached the proxy more often than it allows during the birth
    of ours. ``proxy_log`` is the record of the proxy during the run of ours (as in ``check_exit_asked``, with ``seq`` and the ``MARK birth`` record: see THE BIRTH), ``retail_proxy_log`` the one of the retail run through the same proxy (None: it was
    not measured, which is an unmeasured difference and not a pass, unless the run of ours already repeats a limited request or its birth is not marked: those need no retail). Returns a ``Difference`` of the column ``requests.beyond_stock`` whose signature
    holds one sentence for each undeclared request, one for each request sent more often than its entry allows at birth and one when the birth is not marked while an entry limits, or None. ``cell_id`` goes into the sentences and takes out the entries that say ``only_in_cells`` of other cells: every other entry declares in
    every cell. An entry that says ``must_appear`` and holds in the cell adds a sentence when no request of ours beyond the control matches it."""
    from _dualstack_matrix import UNMEASURED, Difference

    declared = applicable(load_declared() if entries is None else entries, cell_id)
    unmarked = birth_problem(proxy_log, declared, run, cell_id)
    again = [] if unmarked else repeats(proxy_log, declared, run, cell_id, tokens)
    if retail_proxy_log is None:
        if again or unmarked:
            return Difference(COLUMN, "%s ours=%d %s expected=0: %s" % (COLUMN, len(again) or 1, "repeated" if again else "birth_unmarked", " ".join(again) or unmarked))
        return Difference(COLUMN, "%s ours=%s expected=the proxy record of the retail run through the same proxy" % (COLUMN, UNMEASURED), unmeasured=True)
    beyond = problems(proxy_log, retail_proxy_log, declared, run, retail_run, cell_id, tokens)
    gone = not_appeared(proxy_log, retail_proxy_log, declared, cell_id, tokens, run)
    if not beyond and not again and not unmarked and not gone:
        return None
    heads = (["ours=%d undeclared expected=0" % len(beyond)] if beyond else []) + (["ours=%d repeated expected=0" % len(again)] if again else []) + (["ours=1 birth_unmarked expected=0"] if unmarked else []) \
        + (["ours=%d not_appeared expected=present" % len(gone)] if gone else [])
    return Difference(COLUMN, "%s %s: %s" % (COLUMN, " ".join(heads), " ".join(beyond + again + ([unmarked] if unmarked else []) + gone)))


def verify_requests_declared(cell: Any, ours: Any, outcome_run: Any, ports: Any, result: Any) -> None:
    """The row of ``_dualstack_matrix.OUTCOME_VERIFICATIONS`` (``function(cell, ours, outcome_run, ports, result)``) that judges what ours sent the proxy of the cell against what retail, through the same proxy, sent (``outcome_run`` is the retail
    run of ``cell.ref_outcome``): ``check_requests_declared`` on the two proxy logs, and its ``Difference`` is appended to ``result.differences``. The tokens of the declared file are read with the binary of ours, ``INVPW_BINARY_PATH``: the same input the
    launch of ours in the cells reads (``_dualstack_cells``) and that the matrix e2e requires (``test_dualstack_matrix_e2e``); when it is not set this raises, naming it (a missing input is a red, never a skip)."""
    binary = os.environ.get(BINARY_VARIABLE)
    if not binary:
        raise RuntimeError("%s is not set: it is the binary of ours that the launch of the cells reads, and the host of the launch counter in the declared requests is read from it (lab_tokens)" % BINARY_VARIABLE)
    found = check_requests_declared(ours.proxy_log, outcome_run.proxy_log, run="ours-" + cell.id, retail_run="retail-" + cell.ref_outcome.id, cell_id=cell.id, tokens=lab_tokens(binary))
    if found is not None:
        result.differences.append(found)
