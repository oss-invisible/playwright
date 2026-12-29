#!/usr/bin/env python3
"""Network A/B oracle: the same deterministic journey on the local lab with two engines, and every leaf of what the lab saw compared.

What the A/B oracle of the page (scripts/ci_ab_oracle.py) cannot see: what the browser PUTS ON THE WIRE. The same journey is walked on the lab with the engine
published as firefox-68 and with a candidate binary, with the same seeds, the same core and the same wrapper; what each side of the lab saw is written as a
transcript, normalised, and compared leaf by leaf. A leaf that differs is red, with its path and both values.

The lab (127.0.0.1 and the address of this host, nothing else; no internet): a SOCKS5 gateway in coherent mode that carries TCP and UDP (the CONNECT log and the
datagram log are the transcript's hosts and UDP path), the fake DoH behind it (every question: name, type, order), a witness and the watcher of direct connections
(and the resolver trap where it can run: Linux, root), and servers that write down what they were sent:

  * the P4 journey (tests/fakeweb: 17 steps a person makes, driven by events, never by a timer) on two origins, behind a tee that keeps every HTTP/1.1 request line
    and header in the order they were written;
  * one HTTPS site with two servers (HTTP/1.1 and HTTP/2 by the ALPN they offer): the ClientHello, the HTTP/2 SETTINGS, WINDOW_UPDATE, PRIORITY frames and the
    pseudo-header order, the header order of each request (tests/_wire_capture.py);
  * one HTTP/3 site (QUIC through the relay): the transport parameters, the SETTINGS frame and the header order;
  * one WebRTC page (STUN and TURN by address through the relay): the candidates, normalised, the SDP, the datagrams the relay carried;
  * IDLE launches (no action): the destinations of a browser that does nothing, each up to an event the lab drives (see IDLE below).

THE NORMALISATION. A port of the lab becomes the role of its server (``A``, ``O``, ``page``, ``h1``, ``h2``, ``h3``, ``witness``), written plainly (``:41039``) or inside a URL
parameter (``%3A41039``); the random token of a page of the journey (``tok=``, the ids ``lp``, ``park``, ``kapark`` and ``sf``, which the page draws at every load) and the values of a
cookie are dropped. ci/ab-network-volatile.json lists the leaves that differ between two runs of ONE engine: each entry has the pattern of the leaf
path, the reason, and the A/A run that proved it. The list is born from the A/A (``ab --a-a``, ``compare --a-a``), never written ahead of it, and it may only shrink: an
entry that matches no leaf of a run is red as stale. An entry that is ``optional`` names a thing that may or may not have happened in a run (a resumption): when one of the two runs
has nothing under it, what the other has is excused; when both have something, it is compared; and a run that never has it on any seed while the other has it on some is red.

DECLARED DIFFERENCES. ci/ab-network-expected.json (format ab-network-expected/1) lists the differences between the published set and a candidate that a release is known to make, each
with its reason and its source, and each as narrow as the thing it explains. An entry says: on these os and these journey steps, a request whose published headers are the candidate's headers
plus EXACTLY these trailing headers (in this order), and whose published header order is the candidate's plus those names, is explained. Only those leaves (the extra headers and the
extra names of the order) leave the red; they are counted and reported as ``declared``, by id. Everything else stays red: a header value, another header, another order, the same pair on
a step or an os the entry does not name. The entries apply to the A/B only, never to the A/A (the engine against itself has no intended difference). An entry that explains nothing in an A/B
that walked its os and one of its steps is STALE and red, "remove it": when the published set carries the change the two sides agree and the entry goes.
A second kind of entry has ``candidate_https_questions`` (names) in the place of ``steps`` and ``published_trailing_headers``. It explains, in ``seeds/*/journey/dns/types`` and on its os, exactly
this: for each of its names the candidate asks the type 65 (HTTPS) that the published set does not ask, the types of that name being otherwise the same, and the name ``_<role>._https.<name>``
(the prefetch of the channel asks the HTTPS record there; the port of the lab in it is its role, as every port is) is asked with the type 65 alone and is not in the published set. Another type,
another name, a 65 that the candidate does not ask, a role name whose own name has no 65 and any other phase stay red, and the entry is stale when it explains nothing.
A third kind of entry has ``phases`` and ``candidate_channel_https_questions`` (each an exact question ``_<role>._https.<name>``, the port written as its role) in the place of ``steps`` and
``published_trailing_headers``. It explains, in ``seeds/*/<phase>/dns/types`` of its phases and on its os, exactly a question that the published set does not ask, that the candidate asks with the
type 65 alone, and whose ``<name>`` has the same types on both sides (both without it, or the same list): the HTTPS record that the channel of a page asks for its origin. Another type, another
question, a question the published set asks, a name whose types differ and any phase the entry does not name stay red, and the entry is stale when it explains nothing in a phase it was judged in.

A fourth kind of entry has ``published`` (the label of side A), ``candidate_added_type`` (28, the AAAA) and ``stock_test`` (``<path>::<name>`` of the test that compares this behaviour with stock). It
explains, on its os and ONLY when side A's label is ``published``: (a) in every ``dns/types`` of a seed, at any depth under ``seeds/<s>/`` (journey, webrtc, https/h1/v1, h3/v1, ...), a name whose published
types have the A (1) and not the AAAA (28) and whose candidate types are exactly the published ones and the 28 (a lookup asks the family Mozilla gives it, A and AAAA, as retail does); (b) in every
``connectivity`` list of a seed (``lab/connectivity``, ``idle/<c>/connectivity``), the published list plus exactly one ``[name, 28]`` for each ``[name, 1]`` that had none. Red, each line with where, what
and how to fix: side A is not the ``published`` set (the entry is about that set, and it goes when the published set asks the AAAA); a candidate lookup with the A and without the 28 (the declaration
does not cover the 28 missing); an entry that explains nothing in a run it was judged in (stale). Any other change (another type, a 28 on a name the published set did not ask the A of, a name or a pair that
appears or vanishes otherwise) is not explained and stays a difference.

THE DNS QUESTIONS. ``types`` keeps every question of a name, ``_<role>._https.<name>`` included. ``order`` is the order of the names by their first ADDRESS question (A or AAAA): the HTTPS
question of a lookup leaves together with the address one and which of the two arrives first is a race of the resolver.

THE POOL. What a connection and a request SAY is the engine's and is compared; how many connections there are, which one a request rode, its stream, the frames after the first
request, a connection opened and never used, how many datagrams QUIC sent, and where in the journey a connection landed are the pool's and the timers', and are not compared as such
(``fold_wire``, ``journey_data``, the h3 ``udp``): one summary per role over the whole walk, the distinct fingerprints of the connections that carried a request, and every request
with how many times it was made.

THE CONTROL. ``--a-a`` runs the published engine twice and compares: a difference there is a BROKEN CONTROL (exit 2), not a finding about the candidate. With a candidate,
the A/A comes first; if it is broken the A/B is not run (exit 2) unless ``--measure``, which runs everything and still exits 2.

IDLE. The engine fires the observer ``browser-idle-startup-tasks-finished`` when its startup tasks are done. The only channel that could read it in this product is
Marionette in chrome scope (tests/webfont_probe.py, ``-marionette -remote-allow-system-access`` and MOZ_REMOTE_ALLOW_SYSTEM_ACCESS=1), which changes the launch of the browser
that is measured (an extra remote agent, extra arguments and environment); it is not used. The window of an idle launch ends instead at an EVENT THE LAB DRIVES, with no
clock: ``c1`` ends at the first completed round trip of a sentinel request the lab asked of the browser (everything the lab saw before it is the idle traffic); ``c2``
repeats the round trip until two consecutive rounds leave the lab's count of what is not the sentinel unchanged (at most MAX_ROUNDS rounds; ``converged`` says
whether it stopped by itself). What is the sentinel's is not idle traffic: its CONNECTs to the page server, its name, and the HTTPS record of its origin
(``_<port of the page server>._https.page.lab.test``, type 65), which the engine asks for the channel of the sentinel (netwerk/protocol/http/nsHttpChannel.cpp:8564-8574 and :1133-1152);
the same name under another port stays counted. Both record the destinations they saw; the A/A says which one is stable.

THE CONNECTIVITY CHECK. The engine checks the connectivity of the network in its parent process (``NetworkConnectivityService``, user context 0): the HTTPS record of ``cloudflare-dns.com`` and the
A and the AAAA of ``example.org``, looked up through the DoH of the lab. (1) Why it is in the lab's hands: the DoH certificate was self-signed and only a context with ``ignore_https_errors`` accepted it, so
the lookups of the parent failed at the TLS (status 804b001e), ``DNS_HTTPS`` became NOT_AVAILABLE, and a channel opened after the end of the check no longer asked the HTTPS record of its origin
(netwerk/protocol/http/nsHttpChannel.cpp:1025-1066 and :8564-8574) while one opened before it did: ``_O._https.journey-o.test`` was in one launch of the A/A run 49664633436 (Windows) and not in the other,
and on a real network the check succeeds. (2) The lab CA (``LabTrust``) is in the NSS database of the profile the wrapper writes, before the engine starts (``launch``); the DoH serves a leaf that CA signs, and
the contexts keep ``ignore_https_errors`` for the self-signed HTTPS servers of the lab. (3) The DoH answers ``CONNECTIVITY_ANSWERS`` as a real network does (``FakeDoh.records``), so ``DNS_HTTPS`` is OK and every
channel may ask the record. (4) The questions of the check are the lab's, not the page's: those that travel on the browser's own road (THE BROWSER'S OWN ROAD) are left out of the DNS of every stage, of the journey and of
the idle destinations, and are compared as a set per launch, ``lab/connectivity`` and ``idle/<c>/connectivity`` (``connectivity_summary``). (5) Only those (name, type) pairs leave (``CONNECTIVITY_QUESTIONS``): the same name
with another type, and every other name, stay counted unless they travel on the browser's road; and a pair of the check that travels on the road of a page stays counted in its stage.

THE BROWSER'S OWN ROAD. The DoH questions are told apart by the ROAD they travelled, never by their name. (1) The road of a question is the DoH connection that carried it: the third field of
``FakeDoh.question_connections`` (name, type, connection), the index of the control connection of the gateway that carried the CONNECT to the DoH (tests/_doh_servers.py:261-264 and :440). (2) Why a road
belongs to one context only (engine 74): netwerk/dns/TRR.cpp:309 takes the context of the DoH channel from the origin suffix of the lookup; netwerk/ipc/StealthTRRContext.cpp:21-38 leaves user context 0,
the default context, as upstream has it; netwerk/protocol/http/TRRServiceChannel.cpp:413 and :453 give the connection info of the DoH those attributes; netwerk/protocol/http/nsHttpConnectionInfo.cpp:292-294
puts the attributes into the key of the connection; netwerk/dns/TRR.cpp:359 shares the asynchronous connection info only for the default context. (3) A name of the lab is a key of ``lab.doh.names``
(the zone), or ``_<digits>._https.<key>``. (4) The road of a PAGE is a road that carried at least one question for a name of the lab; every question of it stays counted in its stage, in the journey
and in the idle destinations, an outside name that a page asked (an ``<img>``, a fetch) included: that is the negative control. A question whose connection is None stays counted too: what cannot be
attributed is never hidden. (5) The BROWSER's road is every other road, the default context, unless the lab knows that another process opened it (the opener of the connection, where the gateway looked: ``core``, ``other:<name>`` or ``unknown``; ``browser:<kind>`` is the browser's): a road of the core or of another process is no page's and no browser's, and its questions stay counted. The questions of the browser's road leave ``phase_data``'s DNS (with its openers aligned), ``journey_data`` and
``sentinel_signature``, so they leave the convergence of c2 too. They are not compared: no page can read what the services of the browser (telemetry, safe browsing, the media plug-ins, the OHTTP
gateway) ask its resolver; only the resolver sees them, never the server of a site. They are RECORDED, not judged, as the distinct, sorted [name, type] pairs minus the pairs of the check, in
``transcript["evidence"]["browser_dns"][<seed>] = {"lab": [...], "idle": {"c1": [...], "c2": [...]}}`` (``BROWSER_DNS``: outside the leaves, the comparison reads ``seeds`` and nothing else). (6) The check of
connectivity is by road: a question is the check's when its pair is in ``CONNECTIVITY_QUESTIONS`` AND it travels on the browser's road; ``lab/connectivity`` and ``idle/<c>/connectivity`` (compared) are
the pairs of the check on the browser's roads. (7) First guard: the pages of this oracle never run in the default context. A road that carried a pair of the check AND a name of the lab says that a
page asked on the browser's road; the lab questions of such a road, as sorted [name, type] pairs, are the leaf ``seeds/<s>/lab/page_on_browser_road`` (the main launch) and
``seeds/<s>/idle/<c>/page_on_browser_road`` (an idle launch), computed at the END of the launch over all of it (``road_report``); ``road_problems`` wants them empty on every side and the verdict is
red otherwise. (8) Second guard: no persistent launch. ``launch`` refuses a session with a profile folder of its own (``launch_persistent_context``: its pages would run in the default context) with a
``RuntimeError``, and closes it.

    python ci_ab_network.py run --binary B --label L --out transcript.json [--seeds 11,12]
    python ci_ab_network.py compare A.json B.json [--floor N] [--out diff.json] [--a-a] [--declared FILE]
    python ci_ab_network.py ab --out DIR [--candidate BIN --candidate-seal SEAL] [--published-binary B] [--a-a] [--floor N] [--declared FILE]

HOW EACH LAUNCH ENDS. Every browser a run launches (the main launch of each seed and the idle and exit-ping launches of the first) is seen by a probe
(scripts/ci_crash_evidence.py: the exit code of the browser's parent after the close the launch already makes, and a watcher on the crash folders): the transcript carries them
under ``exits``, outside the leaves that are compared, and a parent that did not end with 0, or whose code was not seen, or a run that recorded no launch, is a RED line that names
the side, the seed, the launch and the code. What a launch that died left is kept beside the transcript (``transcript-68.json`` -> ``transcript-68.crash/``): the core through gdb with
the build ids, the ``.extra`` and the minidump names, ``said.txt`` for what the collectors did not find. This oracle runs no strace (a trace would change the outcome it observes).

THE WEBRTC EVIDENCE AND THE HUNT. The WebRTC walk keeps, under ``transcript["evidence"]["seeds"][<seed>]["webrtc"]`` (never compared: the comparison reads ``seeds`` and nothing else), every datagram the gateway
routed in it (when, target, message, STUN transaction id), the moments of its stages and of the page's call, and the page's own ``performance.now()`` at each step of the gather. With
``AB_NETWORK_HUNT=webrtc:<seed>:<n>`` the command ``ab`` runs ONLY that walk of that seed, ``n`` times for each engine of the A/A, and writes ``<out>/hunt/<engine>-<i>.json`` and ``<out>/hunt/summary.json``;
it decides nothing and exits 0 (e2e-hunt.yml: the input ``ab_network_webrtc_seed``).

Exit codes: 0 green, 1 red (a finding), 2 broken control (the A/A is red) or a run that could not run.
"""
from __future__ import annotations

import argparse
import atexit
import collections
import fnmatch
import hashlib
import itertools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tests"))
import ci_crash_evidence as crash  # noqa: E402  (how each launch's parent ended: a code other than 0 is red, and what it left is saved)
from _doh_servers import CONNECTIVITY_ANSWERS  # noqa: E402  (what a real network answers to the connectivity check of the engine)

FORMAT = "ab-network/1"
DIFF_FORMAT = "ab-network-diff/1"
EVIDENCE_FORMAT = "ab-network-evidence/1"
HUNT_FORMAT = "ab-network-hunt/1"
HUNT_SUMMARY_FORMAT = "ab-network-hunt-summary/1"
#: The environment variable that makes ``ab`` repeat one walk of one seed and nothing else (``cmd_hunt``): ``webrtc:<seed>:<n>``.
HUNT_ENV = "AB_NETWORK_HUNT"
#: The engine's own log in a hunt (the launch's environment, in hunt mode only): nICEr's reasons for accepting or rejecting an answer or ending a transaction, and the signaling.
#: ``sync`` makes each line reach the file as it is written, so a process that ends (or is killed) loses none.
HUNT_MOZ_LOG = "sync,timestamp,nicer:5,signaling:5"
VOLATILE_FORMAT = "ab-network-volatile/1"
VOLATILE_FILE = ROOT / "ci" / "ab-network-volatile.json"
DECLARED_FORMAT = "ab-network-expected/1"
DECLARED_FILE = ROOT / "ci" / "ab-network-expected.json"
#: What an entry of the declared file has, and nothing else.
DECLARED_KEYS = ("id", "os", "steps", "published_trailing_headers", "reason", "source")
#: What an entry of the declared file that explains the HTTPS questions of the candidate has, and nothing else.
DECLARED_HTTPS_KEYS = ("id", "os", "candidate_https_questions", "reason", "source")
#: What an entry of the declared file that explains the HTTPS question of the channel of a phase has, and nothing else.
DECLARED_CHANNEL_KEYS = ("id", "os", "phases", "candidate_channel_https_questions", "reason", "source")
#: What an entry of the declared file that explains the AAAA the candidate asks as well as the A has, and nothing else.
DECLARED_ADDED_KEYS = ("id", "os", "published", "candidate_added_type", "reason", "source", "stock_test")
#: The only type such an entry declares: the AAAA.
ADDED_TYPE = 28
#: Three kinds for what a newer Firefox of side B changes. The User-Agent of each side carries the major version of its own engine (read from the run, never written in the file),
#: the Priority header of the fetch()es named, and the process that opens the ICE servers.
DECLARED_AGENT_KEYS = ("id", "os", "user_agent_engine_version", "reason", "source")
DECLARED_PRIORITY_KEYS = ("id", "os", "published", "requests", "published_priority", "candidate_priority", "reason", "source")
DECLARED_ICE_KEYS = ("id", "os", "published", "published_ice_opener", "candidate_ice_opener", "reason", "source")
#: The headers Firefox writes after Priority; every other one comes before it (read in the requests of both sides).
_AFTER_PRIORITY = ("te", "pragma", "cache-control")
#: ``<path>::<name>``: the test of an entry that compares its behaviour with stock; the path is a file of this repo and the name a ``def`` in it.
_STOCK_TEST = re.compile(r"^(?P<path>[^\s:]+)::(?P<name>[A-Za-z_][A-Za-z0-9_]*)$")
#: The phases of a seed that have one ``dns/types`` each (``seeds/<seed>/<phase>/dns/types``): the phases an entry of the channel kind may name.
DECLARED_PHASES = ("journey", "webrtc")
#: The DNS type of the HTTPS record, and the two of an address.
HTTPS_TYPE = 65
ADDRESS_TYPES = (1, 28)
#: The type of the A record.
A_TYPE = 1
#: The os an entry names, and the ``platform`` of a transcript (``sys.platform`` of the run) that is each.
DECLARED_OS = ("linux", "windows")
SEEDS_FILE = ROOT / "ci" / "persona-seeds.json"
#: The seeds the A/B oracle of the page uses today (scripts/ci_host_gate.py: SEEDS), when ci/persona-seeds.json has no "candidate" key.
FALLBACK_SEEDS = (11, 12, 13)
CANDIDATE = "candidate"
#: The manifest a part of a split ``ab`` writes beside its transcripts, and the file it is in (see PARTS below).
PART_FORMAT = "ab-network-part/1"
PART_FILE = "part.json"
#: The most times the engine sends one STUN request (a transmit and its retransmissions) before it gives the transaction up: the pref
#: ``media.peerconnection.ice.stun_client_maximum_transmits`` (modules/libpref/init/all.js), 7. The first RTO is 100 ms and doubles, so how
#: MANY transactions a walk has is the engine's and is compared, and how many datagrams each took is the network's timing and is not: a
#: transaction over this number is a problem of the run (``udp_summary``'s ``over_limit``, ``_udp_overruns``), never a compared leaf.
STUN_MAX_TRANSMITS = 7
#: What a leaf that one side does not have reads as.
MISSING = "<missing>"
#: A value longer than this in diff.json is replaced by its length and its sha256.
CLIP = 400
PRINT_LIMIT = 200
#: The rounds of a sentinel the converging idle condition (c2) asks for at most. A count, not a time.
MAX_ROUNDS = 8
#: The most visits of the HTTP/3 page: it stops at the first visit read over h3, as a person who visits again does.
H3_VISITS = 5
#: The safety nets of a run, in seconds: a launch that does not come back, a run that does not end. Never a verdict.
RUN_TIMEOUT_S = 40 * 60
#: The fewest leaves a comparison holds, per system. A minimal but complete run of ONE seed (one request on each road, tests/test_ab_network.py) holds about 670; a real one holds several
#: times that. A floor of 500 says "the run saw something on every road" and nothing more: it is raised to a fraction of the measured count once the A/A has measured it.
FLOOR = {"linux": 500, "win32": 500}
WAIT_S = 30
#: The guard of the two waits that end a visit of the HTTPS and HTTP/3 walks (``settle_visit``): the deadline of a HANG, as ``profile_p4.HANG_GUARD_MS`` is for the journey
#: (a test holds the two equal). A healthy browser reaches both far inside it; one that reaches it has stopped, and the visit says so as an error of the transcript.
LEAVE_GUARD_MS = 120000
#: The favicon of an origin: the one request the browser makes on its own, once per origin of a launch, that the pages of the walk do not ask for.
FAVICON = "/favicon.ico"
#: How many times a lab is made again when two of its servers share a port number.
MAX_LAB_TRIES = 50
#: Whose categories a transcript holds under each seed.
CATEGORIES = ("journey", "https", "h3", "webrtc", "idle", "lab")
#: The DoH questions of the connectivity check of the engine (THE CONNECTIVITY CHECK in the docstring of this file) as exactly the (name, type) pairs the lab answers (``CONNECTIVITY_ANSWERS``): the
#: same name with another type is not the check's.
CONNECTIVITY_QUESTIONS = frozenset(CONNECTIVITY_ANSWERS)


# ---------------------------------------------------------------------------------------------------------------------------------
#  The comparison: two transcripts, leaf by leaf (no browser in this part)
# ---------------------------------------------------------------------------------------------------------------------------------
def _key(k: Any) -> str:
    """A key as a segment of a path: the path is matched with fnmatch, where [ and ] mean something."""
    return str(k).replace("[", "(").replace("]", ")")


def flatten(value: Any, prefix: str = "seeds") -> Dict[str, Any]:
    """Every scalar of ``value`` as a leaf with a path ``a/b/3/c`` (a list index is a segment). An empty dict or list is one leaf: that it is empty is a fact."""
    out: Dict[str, Any] = {}

    def walk(path: str, v: Any) -> None:
        if isinstance(v, dict) and v:
            for k, item in v.items():
                walk("%s/%s" % (path, _key(k)), item)
        elif isinstance(v, (list, tuple)) and v:
            for i, item in enumerate(v):
                walk("%s/%d" % (path, i), item)
        else:
            out[path] = v if not isinstance(v, tuple) else list(v)

    walk(prefix, value)
    return out


def category_of(path: str) -> str:
    """``seeds/<seed>/<category>/...`` -> the category."""
    parts = path.split("/")
    return parts[2] if len(parts) > 2 else parts[-1]


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _clip(value: Any) -> Any:
    text = json.dumps(value, sort_keys=True)
    if len(text) <= CLIP:
        return value
    return {"clipped": text[:CLIP // 2], "len": len(text), "sha256": hashlib.sha256(text.encode()).hexdigest()}


def load_volatile(path: Path = VOLATILE_FILE) -> List[Dict[str, str]]:
    """The entries of the volatile list: each ``{"pattern", "reason", "aa_run"}``. A malformed list is an error, not an empty one."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("format") != VOLATILE_FORMAT:
        raise SystemExit("%s: format %r, not %r" % (path, document.get("format"), VOLATILE_FORMAT))
    entries = document.get("entries")
    if not isinstance(entries, list):
        raise SystemExit("%s: `entries` is not a list" % path)
    seen = set()
    for entry in entries:
        for field in ("pattern", "reason", "aa_run"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise SystemExit("%s: every entry needs a non-empty %s (%r)" % (path, field, entry))
        if not isinstance(entry.get("optional", False), bool):
            raise SystemExit("%s: optional is true or false (%r)" % (path, entry))
        if entry["pattern"] in seen:
            raise SystemExit("%s: the pattern %r is listed twice" % (path, entry["pattern"]))
        seen.add(entry["pattern"])
    return entries


def _stock_test_problem(reference: Any) -> Optional[str]:
    """Why ``reference`` is not a ``stock_test`` (``<path>::<name>``: a file of this repo and a ``def <name>`` in it); None when it is one."""
    found = _STOCK_TEST.match(reference) if isinstance(reference, str) else None
    if not found:
        return "it is not written <path>::<name> (a path of this repo, then the name of the test)"
    target = (ROOT / found.group("path")).resolve()
    if ROOT.resolve() not in target.parents or not target.is_file():
        return "%s is not a file of this repo" % found.group("path")
    if not re.search(r"^[ \t]*(?:async[ \t]+)?def[ \t]+%s\b" % re.escape(found.group("name")), target.read_text(encoding="utf-8", errors="replace"), re.MULTILINE):
        return "%s has no def %s" % (found.group("path"), found.group("name"))
    return None


def load_declared(path: Path = DECLARED_FILE) -> List[Dict[str, Any]]:
    """The entries of ci/ab-network-expected.json (DECLARED_FILE when no path is given). Refused, with the file and the entry: another format or other keys in the file, an entry that
    does not have exactly the keys of one kind (DECLARED_KEYS, _HTTPS_, _CHANNEL_, _ADDED_, _AGENT_, _PRIORITY_ or _ICE_KEYS; two kinds mixed included), a user_agent_engine_version that
    is not true, a priority that is neither null nor a non-empty string or the same on both sides, requests that are not a non-empty list of regular expressions, an ICE opener that is not a
    ``browser:<kind>`` or the same on both sides, an empty id, reason or source, an os that is not linux or
    windows, steps that are not two-digit journey steps, trailing headers that are not a non-empty list of [name, value] pairs, candidate_https_questions that are not a non-empty list of names
    (each once, none of them a ``_<role>._https.`` name), phases that are not a non-empty list of DECLARED_PHASES (each once), candidate_channel_https_questions that are not a non-empty list of
    exact questions ``_<role>._https.<name>`` (each once, the port written as its role, never a plain name or a port in digits), a ``published`` that is not a non-empty label, a
    ``candidate_added_type`` that is not 28, a ``stock_test`` that is not ``<path>::<name>`` of a file of this repo with a ``def <name>`` in it, two entries with one id."""
    path = Path(path)
    document = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("format") != DECLARED_FORMAT:
        raise SystemExit("%s is not an %s file" % (path, DECLARED_FORMAT))
    if sorted(document) != ["declared", "format"] or not isinstance(document["declared"], list):
        raise SystemExit("%s: the file has the keys %s, it must have exactly format and declared (a list)" % (path, sorted(document)))
    ids = set()
    for entry in document["declared"]:
        name = entry.get("id") if isinstance(entry, dict) else entry
        kinds = (DECLARED_KEYS, DECLARED_HTTPS_KEYS, DECLARED_CHANNEL_KEYS, DECLARED_ADDED_KEYS, DECLARED_AGENT_KEYS, DECLARED_PRIORITY_KEYS, DECLARED_ICE_KEYS)
        if not isinstance(entry, dict) or sorted(entry) not in [sorted(k) for k in kinds]:
            raise SystemExit("%s: the entry %r has the keys %s, it must have exactly %s"
                             % (path, name, sorted(entry) if isinstance(entry, dict) else "none", ", or exactly ".join(str(sorted(k)) for k in kinds)))
        for field in ("id", "reason", "source"):
            if not isinstance(entry[field], str) or not entry[field].strip():
                raise SystemExit("%s: the entry %r has no %s" % (path, name, field))
        if entry["id"] in ids:
            raise SystemExit("%s: the entry %r is declared twice (one id)" % (path, name))
        ids.add(entry["id"])
        systems = entry["os"]
        if not isinstance(systems, list) or not systems or len(set(systems)) != len(systems) or any(o not in DECLARED_OS for o in systems):
            raise SystemExit("%s: the entry %r names the os %r, it is a list of linux and windows, each once" % (path, name, systems))
        if "published" in entry:
            label = entry["published"]
            if not isinstance(label, str) or not label.strip() or label != label.strip():
                raise SystemExit("%s: the entry %r has published %r, it is the non-empty label of side A the entry is valid against (\"firefox-74\")" % (path, name, label))
        if "user_agent_engine_version" in entry:
            if entry["user_agent_engine_version"] is not True:
                raise SystemExit("%s: the entry %r has user_agent_engine_version %r, it is true and the version is read from the run, never written here" % (path, name, entry["user_agent_engine_version"]))
            continue
        if "candidate_priority" in entry:
            before, after, patterns = entry["published_priority"], entry["candidate_priority"], entry["requests"]
            if before == after or any(x is not None and (not isinstance(x, str) or not x.strip()) for x in (before, after)):
                raise SystemExit("%s: the entry %r has the priorities %r and %r, each is null (no header) or the header value, and they differ" % (path, name, before, after))
            if not isinstance(patterns, list) or not patterns or len(set(map(str, patterns))) != len(patterns) or not all(isinstance(x, str) and x for x in patterns):
                raise SystemExit("%s: the entry %r names the requests %r, they are a non-empty list of regular expressions on \"METHOD /target\", each once" % (path, name, patterns))
            for pattern in patterns:
                try:
                    re.compile(pattern)
                except re.error as error:
                    raise SystemExit("%s: the entry %r has the request %r, not a regular expression: %s" % (path, name, pattern, error))
            continue
        if "candidate_ice_opener" in entry:
            before, after = entry["published_ice_opener"], entry["candidate_ice_opener"]
            if before == after or not all(isinstance(x, str) and re.fullmatch(r"browser:[a-z]+", x) for x in (before, after)):
                raise SystemExit("%s: the entry %r has the ICE openers %r and %r, each is browser:<kind of process> and they differ" % (path, name, before, after))
            continue
        if "candidate_added_type" in entry:
            added = entry["candidate_added_type"]
            if type(added) is not int or added != ADDED_TYPE:
                raise SystemExit("%s: the entry %r has candidate_added_type %r, it is %d (the AAAA that a lookup with the family of Mozilla adds to the A) and nothing else" % (path, name, added, ADDED_TYPE))
            wrong = _stock_test_problem(entry["stock_test"])
            if wrong:
                raise SystemExit("%s: the entry %r has the stock_test %r: %s" % (path, name, entry["stock_test"], wrong))
            continue
        if "candidate_https_questions" in entry:
            names = entry["candidate_https_questions"]
            if (not isinstance(names, list) or not names or len(set(map(str, names))) != len(names)
                    or any(not isinstance(x, str) or not x.strip() or x != x.strip() or _HTTPS_ROLE_NAME.match(x) for x in names)):
                raise SystemExit("%s: the entry %r names the candidate_https_questions %r, they are a non-empty list of names, each once, none of them a _<role>._https. name" % (path, name, names))
            continue
        if "candidate_channel_https_questions" in entry:
            phases, questions = entry["phases"], entry["candidate_channel_https_questions"]
            if (not isinstance(phases, list) or not phases or any(not isinstance(x, str) for x in phases) or len(set(phases)) != len(phases)
                    or any(x not in DECLARED_PHASES for x in phases)):
                raise SystemExit("%s: the entry %r names the phases %r, they are a non-empty list of %s, each once" % (path, name, phases, " and ".join(DECLARED_PHASES)))
            if (not isinstance(questions, list) or not questions or any(not isinstance(x, str) for x in questions) or len(set(questions)) != len(questions)
                    or any(not _HTTPS_ROLE_NAME.match(x) for x in questions)):
                raise SystemExit("%s: the entry %r names the candidate_channel_https_questions %r, they are a non-empty list of exact questions _<role>._https.<name>, each once, "
                                 "the port written as its role as the Normalizer writes it (_page._https.page.lab.test), never a plain name or a port in digits" % (path, name, questions))
            continue
        steps = entry["steps"]
        if not isinstance(steps, list) or not steps or len(set(steps)) != len(steps) or any(not isinstance(x, str) or not re.fullmatch(r"\d\d", x) for x in steps):
            raise SystemExit("%s: the entry %r names the steps %r, they are a list of journey steps as the transcript writes them (\"10\"), each once" % (path, name, steps))
        trailing = entry["published_trailing_headers"]
        if (not isinstance(trailing, list) or not trailing
                or any(not isinstance(h, list) or len(h) != 2 or not all(isinstance(x, str) and x for x in h[:1]) or not isinstance(h[1], str) for h in trailing)):
            raise SystemExit("%s: the entry %r has published_trailing_headers %r, they are a non-empty list of [name, value] pairs" % (path, name, trailing))
    return document["declared"]


def os_of_transcript(transcript: Dict[str, Any]) -> Optional[str]:
    """``linux`` or ``windows`` from the ``platform`` a run wrote (``sys.platform``); None when it says neither (the declared entries are then not applied)."""
    platform = str(transcript.get("platform") or "")
    return "windows" if platform == "win32" else "linux" if platform.startswith("linux") else None


def _requests_of(transcript: Dict[str, Any], seed: str, step: str) -> Optional[Dict[str, Any]]:
    steps = ((((transcript.get("seeds") or {}).get(seed) or {}).get("journey") or {}).get("steps")) or {}
    found = (steps.get(step) or {}).get("requests") if step in steps else None
    return found if isinstance(found, dict) else None


def _explains(entry: Dict[str, Any], published: Dict[str, Any], candidate: Dict[str, Any]) -> Optional[str]:
    """None when ``entry`` explains the difference between the two records of one request: the published headers are the candidate's plus exactly the entry's trailing headers, and
    each published header order is the candidate's plus the names of those headers, and the request is otherwise the same where it is judged here. Else why not."""
    trailing = [list(h) for h in entry["published_trailing_headers"]]
    suffix = "".join("," + h[0] for h in trailing)
    ha, hb = published.get("headers"), candidate.get("headers")
    oa, ob = published.get("name_orders"), candidate.get("name_orders")
    if not all(isinstance(x, list) for x in (ha, hb, oa, ob)):
        return "a request without its headers or its header orders"
    if len(ha) != len(hb) + len(trailing) or not _same(ha[:len(hb)], hb):
        return "the published headers are not the candidate's headers followed by %s" % ", ".join("%s: %s" % tuple(h) for h in trailing)
    if not _same(ha[len(hb):], trailing):
        return "the published request ends with %s, not with %s" % (", ".join("%s: %s" % tuple(h) for h in ha[len(hb):]), ", ".join("%s: %s" % tuple(h) for h in trailing))
    if len(oa) != len(ob) or any(x != y + suffix for x, y in zip(oa, ob)):
        return "the published header order is not the candidate's followed by %s" % suffix[1:]
    return None


#: ``_<role>._https.<name>``: the name the HTTPS record of a prefetch is asked under, the port of the lab written as its role (``Normalizer.text``).
_HTTPS_ROLE_NAME = re.compile(r"^_(?P<role>[A-Za-z][A-Za-z0-9]*)\._https\.(?P<name>.+)$")


def _dns_types(transcript: Dict[str, Any], seed: str, phase: str) -> Optional[Dict[str, Any]]:
    """``seeds/<seed>/<phase>/dns/types`` of a transcript, None when the run did not write it."""
    types = ((((transcript.get("seeds") or {}).get(seed) or {}).get(phase) or {}).get("dns") or {}).get("types")
    return types if isinstance(types, dict) else None


def _https_keys(entry: Dict[str, Any], published: Dict[str, Any], candidate: Dict[str, Any]) -> set:
    """The names of ``types`` that ``entry`` explains in one seed. A name of the entry is explained when the published set does not ask the type 65 of it and the candidate asks exactly the
    published types and the 65. A name ``_<role>._https.<name>`` is explained when ``<name>`` is, the published set has no such name and the candidate asks the 65 of it and nothing else."""
    explained = set()
    for name in entry["candidate_https_questions"]:
        before, after = published.get(name), candidate.get(name)
        if isinstance(before, list) and isinstance(after, list) and HTTPS_TYPE not in before and after == sorted(set(before) | {HTTPS_TYPE}):
            explained.add(name)
    keys = set(explained)
    for key, value in candidate.items():
        found = _HTTPS_ROLE_NAME.match(key)
        if found and found.group("name") in explained and key not in published and value == [HTTPS_TYPE]:
            keys.add(key)
    return keys


def _channel_keys(entry: Dict[str, Any], published: Dict[str, Any], candidate: Dict[str, Any]) -> set:
    """The questions of ``types`` that ``entry`` explains in one phase of one seed. A question of the entry is explained when the published set does not ask it, the candidate asks it with the
    type 65 alone, and its ``<name>`` has the same types on both sides (absent on both, or the same list)."""
    explained = set()
    for question in entry["candidate_channel_https_questions"]:
        found = _HTTPS_ROLE_NAME.match(question)
        if not found:
            continue
        name = found.group("name")
        if question not in published and candidate.get(question) == [HTTPS_TYPE] and published.get(name) == candidate.get(name):
            explained.add(question)
    return explained


def _address_lookups(body: Any) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[Any]]]:
    """Where one seed holds the lookups the AAAA entry judges, at any depth: ``({"<where>/dns/types": types}, {"<where>/connectivity": pairs})``, the path as ``flatten`` writes it
    below ``seeds/<seed>/`` (``journey/dns/types``, ``https/h1/v1/dns/types``, ``lab/connectivity``, ``idle/c1/connectivity``)."""
    types: Dict[str, Dict[str, Any]] = {}
    connectivity: Dict[str, List[Any]] = {}

    def walk(path: str, node: Any) -> None:
        if not isinstance(node, dict):
            return
        for k, v in node.items():
            here = "%s/%s" % (path, _key(k)) if path else _key(k)
            if k == "dns" and isinstance(v, dict) and isinstance(v.get("types"), dict):
                types[here + "/types"] = v["types"]
            elif k == "connectivity" and isinstance(v, list):
                connectivity[here] = v
            else:
                walk(here, v)

    walk("", body)
    return types, connectivity


def _is_pair(x: Any) -> bool:
    return isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and type(x[1]) is int


def _aaaa_scan(entry: Dict[str, Any], a: Dict[str, Any], b: Dict[str, Any], seed: str) -> Tuple[bool, List[Tuple[str, int]], List[str]]:
    """What the AAAA entry says of one seed: (whether both transcripts hold lookups it judges, the leaves it explains as ``(path prefix, lookups)``, the lookups of the candidate that have the A and not the 28,
    each as a line). A name is explained when its published types have the 1 and not the 28 and the candidate's are exactly ``sorted(published + [28])``; a connectivity list when it is the published
    one plus a ``[name, 28]`` for each ``[name, 1]`` that had none, in the order the transcript writes (sorted)."""
    types_a, conn_a = _address_lookups((a.get("seeds") or {}).get(seed))
    types_b, conn_b = _address_lookups((b.get("seeds") or {}).get(seed))
    explained: List[Tuple[str, int]] = []
    missing: List[str] = []
    for where, after in sorted(types_b.items()):
        before = types_a.get(where) or {}
        for name, candidate in sorted(after.items()):
            if isinstance(candidate, list) and A_TYPE in candidate and ADDED_TYPE not in candidate:
                missing.append("seed %s, seeds/%s/%s/%s: the candidate asks the types %s, the A without the AAAA" % (seed, seed, where, _key(name), json.dumps(candidate)))
            published = before.get(name)
            if (isinstance(published, list) and isinstance(candidate, list) and all(type(x) is int for x in published) and A_TYPE in published and ADDED_TYPE not in published
                    and candidate == sorted(published + [ADDED_TYPE])):
                explained.append(("seeds/%s/%s/%s/" % (seed, where, _key(name)), 1))
    for where, after in sorted(conn_b.items()):
        if all(_is_pair(x) for x in after):
            have = {tuple(x) for x in after}
            for name, qtype in sorted(have):
                if qtype == A_TYPE and (name, ADDED_TYPE) not in have:
                    missing.append("seed %s, seeds/%s/%s: the candidate list has [%s, %d] and no [%s, %d]" % (seed, seed, where, json.dumps(name), A_TYPE, json.dumps(name), ADDED_TYPE))
        before = conn_a.get(where)
        if isinstance(before, list) and before and all(_is_pair(x) for x in before) and isinstance(after, list) and all(_is_pair(x) for x in after):
            have = {tuple(x) for x in before}
            added = [[name, ADDED_TYPE] for name, qtype in sorted(have) if qtype == A_TYPE and (name, ADDED_TYPE) not in have]
            if added and after == sorted(before + added):
                explained.append(("seeds/%s/%s/" % (seed, where), len(added)))
    return bool(set(types_a) & set(types_b) or set(conn_a) & set(conn_b)), explained, missing


def _engine_major(transcript: Dict[str, Any]) -> Optional[int]:
    """The major version of the engine of one side, from the identity the run recorded."""
    major = str((transcript.get("identity") or {}).get("version") or "").split(".")[0]
    return int(major) if major.isdigit() else None


def _priority_of(headers: List[List[str]]) -> Optional[str]:
    return next((value for name, value in headers if name.lower() == "priority"), None)


def _with_priority(headers: List[List[str]], value: Optional[str]) -> List[List[str]]:
    """``headers`` with the Priority ``value``: None takes the header off, a value replaces the one there or goes where Firefox writes it (before the trailing _AFTER_PRIORITY)."""
    out = [list(h) for h in headers]
    at = next((i for i, h in enumerate(out) if h[0].lower() == "priority"), None)
    if value is None:
        if at is not None:
            del out[at]
    elif at is not None:
        out[at][1] = value
    else:
        place = len(out)
        while place and out[place - 1][0].lower() in _AFTER_PRIORITY:
            place -= 1
        out.insert(place, ["Priority" if any(h[0][:1].isupper() for h in out) else "priority", value])
    return out


def _asked(record: Dict[str, Any]) -> str:
    """``METHOD /target`` of a request of the wire (HTTP/1 request line, or the pseudo headers of HTTP/2 and 3)."""
    line = record.get("request_line")
    if line:
        return " ".join(line.split(" ")[:2])
    pseudo = record.get("pseudo") or {}
    return "%s %s" % (pseudo.get(":method"), pseudo.get(":path"))


def _asked_by_journey(name: str) -> str:
    """``METHOD /target`` of a request of the journey, whose name is ``<METHOD> <role><target>``."""
    method, _, rest = name.partition(" ")
    return "%s %s" % (method, rest[rest.find("/"):])


def _is_about(rule: Dict[str, Any], asked: str) -> bool:
    return any(re.fullmatch(pattern, asked) for pattern in rule["requests"])


def _as_the_candidate_writes_it(record: Dict[str, Any], asked: str, agent: Optional[Tuple[str, int, int]], rules: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """``record`` (a request of side A) as the declared differences say side B writes it: the User-Agent with the version of B's engine (``agent`` is (id, major of A, major of B)) and
    the Priority of the first rule about it, when the request has the published one and, where it says what it is for, it is for no destination (a fetch()). And the ids that changed it."""
    out, fired = dict(record), []
    headers = [list(h) for h in record.get("headers") or []]
    if agent:
        for h in headers:
            if h[0].lower() == "user-agent":
                newer = h[1].replace("rv:%d.0)" % agent[1], "rv:%d.0)" % agent[2]).replace("Firefox/%d.0" % agent[1], "Firefox/%d.0" % agent[2])
                if newer != h[1]:
                    h[1] = newer
                    fired.append(agent[0])
    if next((value for name, value in headers if name.lower() == "sec-fetch-dest"), "empty") == "empty":
        for rule in rules:
            if _is_about(rule, asked) and _priority_of(headers) == rule["published_priority"]:
                headers = _with_priority(headers, rule["candidate_priority"])
                if "name_orders" in out:
                    out["name_orders"] = sorted({",".join(name for name, _ in _with_priority([[n, ""] for n in order.split(",")], rule["candidate_priority"])) for order in out["name_orders"]})
                fired.append(rule["id"])
                break
    out["headers"] = headers
    return out, fired


def _carried_scan(rules: List[Dict[str, Any]], a: Dict[str, Any], b: Dict[str, Any], differing: set, label_a: str, label_b: str) -> Tuple[Dict[str, Dict[str, Any]], set, List[str]]:
    """The requests of the journey and of the HTTPS wire, each as ``_as_the_candidate_writes_it`` says: the whole record must be what B wrote, and only then its differing leaves are
    explained. (for each rule id ``{"judged", "requests", "leaves"}``, the paths explained, the problems: a request a rule is about that B did not write as the rule says)."""
    found = {rule["id"]: {"judged": False, "requests": 0, "leaves": 0} for rule in rules}
    old, new = _engine_major(a), _engine_major(b)
    agent = next(((rule["id"], old, new) for rule in rules if "user_agent_engine_version" in rule and old and new), None)  # equal majors rewrite nothing, so the entry is stale: red
    about = [rule for rule in rules if "candidate_priority" in rule]
    active = [rule for rule in about if rule["published"] == label_a]
    gone: set = set()
    broken: Dict[Tuple[str, Tuple[str, ...]], List[str]] = {}

    def judge(asked: str, record: Dict[str, Any]) -> None:
        if agent and any(h[0].lower() == "user-agent" and ("rv:%d.0)" % agent[1] in h[1] or "Firefox/%d.0" % agent[1] in h[1]) for h in record.get("headers") or []):
            found[agent[0]]["judged"] = True  # a request whose User-Agent names the engine of its side
        for rule in about:
            if _is_about(rule, asked):
                found[rule["id"]]["judged"] = True

    def credit(fired: List[str], mine: set, agent_paths: set) -> None:
        for one in fired:
            found[one]["requests"] += 1
        other = next((one for one in fired if not agent or one != agent[0]), None)
        if agent:
            found[agent[0]]["leaves"] += len(mine & agent_paths) if other else len(mine)
        if other:
            found[other]["leaves"] += len(mine - agent_paths)

    def agent_paths(where: str, record: Dict[str, Any]) -> set:
        return {"%s/headers/%d/1" % (where, i) for i, h in enumerate(record.get("headers") or []) if h[0].lower() == "user-agent"}

    seeds = sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {}))
    for seed in seeds:
        steps_a, steps_b = (((t["seeds"][seed].get("journey") or {}).get("steps")) or {} for t in (a, b))
        for step in sorted(set(steps_a) & set(steps_b)):
            ra, rb = _requests_of(a, seed, step), _requests_of(b, seed, step)
            if ra is None or rb is None:
                continue
            for name in sorted(set(ra) & set(rb)):
                asked = _asked_by_journey(name)
                judge(asked, ra[name])
                expected, fired = _as_the_candidate_writes_it(ra[name], asked, agent, active)
                if not fired:
                    continue
                where = "seeds/%s/journey/steps/%s/requests/%s" % (seed, step, _key(name))
                if _same(expected, rb[name]):
                    mine = differing & (set(flatten(ra[name], where)) | set(flatten(rb[name], where)))  # the leaves of this record, not of a request whose name starts with this one
                    gone |= mine
                    credit(fired, mine, agent_paths(where, ra[name]))
                else:
                    broken.setdefault(("the journey", tuple(fired)), []).append("seed %s, step %s, %s: %s %s | %s %s" % (
                        seed, step, name, label_a, json.dumps(ra[name].get("headers"))[:200], label_b, json.dumps(rb[name].get("headers"))[:200]))
        for road in ("https/h1/wire", "https/h2/wire", "h3/wire"):
            wires = []
            for t in (a, b):
                node: Any = t["seeds"][seed]
                for part in road.split("/"):
                    node = (node or {}).get(part)
                wires.append((node or {}).get("requests"))
            if not all(isinstance(x, list) for x in wires):
                continue
            written, fired_of = [], []
            for record in wires[0]:
                judge(_asked(record), record)
                expected, fired = _as_the_candidate_writes_it(record, _asked(record), agent, active)
                written.append(expected)
                fired_of.append(fired)
            every = [one for fired in fired_of for one in fired]
            if not every:
                continue
            rest, missing = list(wires[1]), []
            for i, expected in enumerate(written):
                match = next((j for j, other in enumerate(rest) if _same(expected, other)), None)
                if match is None:
                    missing.append(_asked(wires[0][i]))
                else:
                    del rest[match]
            where = "seeds/%s/%s/requests" % (seed, road)
            if missing or rest:
                broken.setdefault((road, tuple(sorted(set(every)))), []).append("seed %s: %s writes no %s as declared; its own requests %s match nothing" % (
                    seed, label_b, missing or "request", [_asked(r) for r in rest] or "none"))
                continue
            mine = {p for p in differing if p.startswith(where + "/")}
            gone |= mine
            paths_of_agent = set()
            for i, record in enumerate(wires[0]):
                paths_of_agent |= agent_paths("%s/%d" % (where, i), record)
            for one in every:
                found[one]["requests"] += 1
            others = [one for one in every if not agent or one != agent[0]]
            for path in mine:  # a leaf counts for the rule of the record of A at its place (the records are sorted by content, so a changed one moves)
                at = int(path[len(where) + 1:].split("/")[0])
                there = [one for one in (fired_of[at] if at < len(fired_of) else []) if not agent or one != agent[0]]
                if agent and (path in paths_of_agent or not others):
                    found[agent[0]]["leaves"] += 1
                else:
                    found[(there or others)[0]]["leaves"] += 1
    near = ["the declared differences %s say what %s writes, and %d requests of %s are not written so; the first: %s. Fix what else changed, or it is a new difference to declare on its own"
            % (", ".join(repr(one) for one in ids), label_b, len(lines), road, lines[0]) for (road, ids), lines in broken.items()]
    return found, gone, near


def _ice_scan(entry: Dict[str, Any], a: Dict[str, Any], b: Dict[str, Any], differing: set, label_b: str) -> Tuple[bool, int, set, List[str]]:
    """The openers of the STUN and TURN servers of the WebRTC walk: (judged, servers whose opener moved as the entry says, the paths explained, the problems of one that did not move)."""
    judged, moved, gone, near = False, 0, set(), []
    for seed in sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {})):
        openers_a, openers_b = ((((t["seeds"][seed].get("webrtc") or {}).get("udp") or {}).get("openers")) or {} for t in (a, b))
        for target in (STUN_URL.split(":", 1)[1], TURN_TARGET):
            if target not in openers_a or target not in openers_b:
                continue
            judged = True
            if openers_a[target] != [entry["published_ice_opener"]]:
                continue
            if openers_b[target] != [entry["candidate_ice_opener"]]:
                near.append("seed %s, %s: the declared difference %r says %s opens the ICE server from %s, and it opens it from %s" % (seed, target, entry["id"], label_b, entry["candidate_ice_opener"], openers_b[target]))
                continue
            path = "seeds/%s/webrtc/udp/openers/%s" % (seed, target)
            if path in differing:
                gone.add(path)
                moved += 1
    return judged, moved, gone, near


def _other_published(entry: Dict[str, Any], label_a: str) -> str:
    return ("the declared difference %r (%s) is about the published set %s and side A is %s: the published set changed, so it is not applied and the leaves it explained stay differences. "
            "Remove it from ci/ab-network-expected.json, or declare the difference of this pair on its own" % (entry["id"], entry["reason"][:120], entry["published"], label_a))


def apply_declared(differences: List[Dict[str, Any]], a: Dict[str, Any], b: Dict[str, Any], declared: Optional[List[Dict[str, Any]]],
                   label_a: str = "A", label_b: str = "B") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """(the differences no entry explains, what the entries explain as ``{"id", "requests", "leaves"}``, the stale entries, the problems of a request an entry nearly explains).

    ``a`` is the published set's transcript and ``b`` the candidate's. An entry is judged only when it names the os of the run (``platform`` of ``b``) and one of its steps is in
    both transcripts; it explains a request of those steps only as ``_explains`` says, and then only the leaves of the extra headers and of the header order leave ``differences``
    (the count and the body length of that request stay compared). An entry with ``candidate_https_questions`` is judged when one seed has the DNS types of its journey in both
    transcripts and explains only the leaves of ``_https_keys`` (reported as ``{"id", "questions", "leaves"}``). An entry with ``candidate_channel_https_questions`` is judged in each of its
    phases that has the DNS types in both transcripts of a seed, and explains only the leaves of ``_channel_keys`` in ``seeds/<seed>/<phase>/dns/types`` (reported as ``{"id", "questions",
    "leaves"}``). An entry with ``candidate_added_type`` is judged when one seed has a ``dns/types`` or a ``connectivity`` in both transcripts and, when side A is its ``published`` label, explains
    only the leaves of ``_aaaa_scan`` (reported as ``{"id", "lookups", "leaves"}``); side A with another label, and a candidate lookup with the A and without the 28, are problems in the fourth value,
    the leaves staying differences. The entries of the User-Agent, of the Priority and of the ICE openers are judged as ``_carried_scan`` and ``_ice_scan`` say (``{"id", "requests" |
    "servers", "leaves"}``); those with ``published`` are a problem when side A has another label. An entry that explains nothing in a run it was judged in is stale."""
    left = list(differences)
    os_name = os_of_transcript(b)
    if not declared or os_name is None:
        return left, [], [], []
    differing = {d["path"] for d in differences}
    covered: List[Dict[str, Any]] = []
    stale: List[Dict[str, Any]] = []
    near: List[str] = []
    gone: set = set()
    rules = [e for e in declared if os_name in e["os"] and ("user_agent_engine_version" in e or "candidate_priority" in e)]
    carried, carried_gone, carried_near = _carried_scan(rules, a, b, differing, label_a, label_b) if rules else ({}, set(), [])
    gone |= carried_gone
    near += carried_near
    for entry in declared:
        if os_name not in entry["os"]:
            continue
        if "user_agent_engine_version" in entry or "candidate_priority" in entry or "candidate_ice_opener" in entry:
            if "candidate_ice_opener" in entry:
                judged, count, paths, lines = _ice_scan(entry, a, b, differing, label_b)
                unit, leaves = "servers", len(paths)
            else:
                judged, count, leaves = carried[entry["id"]]["judged"], carried[entry["id"]]["requests"], carried[entry["id"]]["leaves"]
                unit, paths, lines = "requests", set(), []
            if not judged:
                continue
            if "published" in entry and label_a != entry["published"]:
                near.append(_other_published(entry, label_a))
                continue
            gone |= paths
            near += lines
            if not count:
                stale.append(entry)
            else:
                covered.append({"id": entry["id"], unit: count, "leaves": leaves})
            continue
        if "candidate_https_questions" in entry:
            judged, questions, leaves = False, 0, 0
            for seed in sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {})):
                published, candidate = _dns_types(a, seed, "journey"), _dns_types(b, seed, "journey")
                if published is None or candidate is None:
                    continue
                judged = True
                for key in sorted(_https_keys(entry, published, candidate)):
                    paths = {p for p in differing if p.startswith("seeds/%s/journey/dns/types/%s/" % (seed, _key(key)))}
                    gone |= paths
                    questions, leaves = questions + 1, leaves + len(paths)
            if judged and not leaves:
                stale.append(entry)
            elif leaves:
                covered.append({"id": entry["id"], "questions": questions, "leaves": leaves})
            continue
        if "candidate_added_type" in entry:
            judged, lookups, leaves, missing = False, 0, 0, []
            for seed in sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {})):
                seen, explained, lines = _aaaa_scan(entry, a, b, seed)
                judged = judged or seen
                if label_a != entry["published"]:
                    continue
                missing += lines
                for prefix, count in explained:
                    paths = {p for p in differing if p.startswith(prefix)}
                    gone |= paths
                    lookups, leaves = lookups + count, leaves + len(paths)
            if not judged:
                continue
            if label_a != entry["published"]:
                near.append("the declared difference %r (%s) is about the published set %s and side A is %s: the published set changed, so it is not applied and the leaves it explained stay differences. "
                            "Remove it from ci/ab-network-expected.json if %s asks the AAAA as the candidate does; if not, declare the difference of this pair on its own"
                            % (entry["id"], entry["reason"][:120], entry["published"], label_a, label_a))
                continue
            near += ["%s: the declared difference %r says a lookup of the candidate asks the AAAA with the A, as retail does, and this one does not (%s). Fix the engine so that the candidate asks the 28; "
                     "the entry covers the AAAA that is added, never one that is missing" % (line, entry["id"], label_b) for line in missing]
            if not leaves:
                stale.append(entry)
            else:
                covered.append({"id": entry["id"], "lookups": lookups, "leaves": leaves})
            continue
        if "candidate_channel_https_questions" in entry:
            judged, questions, leaves = False, 0, 0
            for seed in sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {})):
                for phase in entry["phases"]:
                    published, candidate = _dns_types(a, seed, phase), _dns_types(b, seed, phase)
                    if published is None or candidate is None:
                        continue
                    judged = True
                    for key in sorted(_channel_keys(entry, published, candidate)):
                        paths = {p for p in differing if p.startswith("seeds/%s/%s/dns/types/%s/" % (seed, phase, _key(key)))}
                        gone |= paths
                        questions, leaves = questions + 1, leaves + len(paths)
            if judged and not leaves:
                stale.append(entry)
            elif leaves:
                covered.append({"id": entry["id"], "questions": questions, "leaves": leaves})
            continue
        judged, requests, leaves = False, 0, 0
        names = {h[0] for h in entry["published_trailing_headers"]}
        for seed in sorted(set(a.get("seeds") or {}) & set(b.get("seeds") or {})):
            for step in entry["steps"]:
                ra, rb = _requests_of(a, seed, step), _requests_of(b, seed, step)
                if ra is None or rb is None:
                    continue
                judged = True
                for name in sorted(set(ra) & set(rb)):
                    published, candidate = ra[name], rb[name]
                    where = "seeds/%s/journey/steps/%s/requests/%s" % (seed, step, _key(name))
                    mine = {p for p in differing if p.startswith(where + "/headers/") or p.startswith(where + "/name_orders/")}
                    if not mine:
                        continue
                    why = _explains(entry, published, candidate)
                    if why is None:
                        paths = {where + "/headers/%d/%d" % (i, j) for i in range(len(candidate["headers"]), len(published["headers"])) for j in (0, 1)}
                        paths |= {where + "/name_orders/%d" % k for k in range(len(published["name_orders"]))}
                        paths &= mine
                        gone |= paths
                        requests, leaves = requests + 1, leaves + len(paths)
                    elif names & {h[0] for h in published.get("headers") or [] if isinstance(h, list) and h}:
                        near.append("seed %s, journey step %s, %s: the declared difference %r (%s) explains a published request that carries exactly %s more than the candidate's, and nothing else; "
                                    "this one is not that: %s (%s %s | %s %s). Fix what else changed in the request, or it is a new difference to declare on its own"
                                    % (seed, step, name, entry["id"], entry["reason"][:120], ", ".join("%s: %s" % tuple(h) for h in entry["published_trailing_headers"]), why,
                                       label_a, json.dumps(published.get("headers"), sort_keys=True)[:200], label_b, json.dumps(candidate.get("headers"), sort_keys=True)[:200]))
        if judged and not leaves:
            stale.append(entry)
        elif leaves:
            covered.append({"id": entry["id"], "requests": requests, "leaves": leaves})
    left = [d for d in left if d["path"] not in gone]
    return left, covered, stale, near


def direct_problems(transcript: Dict[str, Any], side: str) -> List[str]:
    """What a transcript says reached the lab, or the network, around the proxy: ``seeds/<seed>/lab/direct/*`` must be empty lists on every side, and so must ``seeds/<seed>/idle/exit_pings/direct/*``."""
    out = []
    for seed, body in sorted((transcript.get("seeds") or {}).items()):
        where = (("", (body.get("lab") or {}).get("direct")), (" (the exit pings)", (((body.get("idle") or {}).get("exit_pings")) or {}).get("direct")))
        for label, lists in where:
            for name, found in sorted((lists or {}).items()):
                if found:
                    out.append("%s, seed %s: %d direct %s%s: %s" % (side, seed, len(found), name, label, json.dumps(found, sort_keys=True)[:300]))
    return out


def road_problems(transcript: Dict[str, Any], side: str) -> List[str]:
    """What a transcript says about a page that asked on the browser's road: ``seeds/<seed>/lab/page_on_browser_road`` and ``seeds/<seed>/idle/<c>/page_on_browser_road`` must be empty on every side.
    A road that carried a pair of the connectivity check and a name of the lab means the page ran in the default context (THE BROWSER'S OWN ROAD in the docstring of this file)."""
    out = []
    for seed, body in sorted((transcript.get("seeds") or {}).items()):
        idle = body.get("idle") or {}
        where = [("", (body.get("lab") or {}).get("page_on_browser_road"))] + [(" (idle %s)" % c, (idle[c] or {}).get("page_on_browser_road")) for c in sorted(idle) if isinstance(idle[c], dict)]
        for label, found in where:
            if found:
                out.append("%s, seed %s: %d lab DoH questions travelled on the road of the connectivity check%s: %s. A page of the oracle must never run in the default context of the browser (it "
                           "shares that road with the services of the browser): make the pages in a context of their own (``new_context``), never a persistent launch" % (
                               side, seed, len(found), label, json.dumps(found, sort_keys=True)[:300]))
    return out


def _owner(path: str, pattern: str) -> Optional[str]:
    """The shortest prefix of ``path`` (by segments) that ``pattern`` matches: the thing an optional entry is about (``seeds/2/https/h1/wire/resumed_connections``)."""
    parts = path.split("/")
    for i in range(1, len(parts) + 1):
        if fnmatch.fnmatchcase("/".join(parts[:i]), pattern):
            return "/".join(parts[:i])
    return None


def _optional_leaves(patterns: List[str], la: Dict[str, Any], lb: Dict[str, Any]) -> Dict[str, List[Tuple[str, bool]]]:
    """For the entries of the volatile list that are ``optional``: ``{leaf path: [(pattern, one_sided)]}`` for every leaf under an owner of the pattern. An owner is one thing
    that may or may not have happened in a run (a resumed connection of an origin: whether a resumption happens at all follows the ticket and the pool). ``one_sided`` is True when
    one of the two transcripts has nothing under the owner, and then all its leaves are excused; when both have something under it, it is compared like any other leaf."""
    out: Dict[str, List[Tuple[str, bool]]] = {}
    for pattern in patterns:
        owners: Dict[str, Dict[str, bool]] = {}
        for side, leaves in (("a", la), ("b", lb)):
            for path in leaves:
                owner = _owner(path, pattern)
                if owner is not None:
                    owners.setdefault(owner, {"a": False, "b": False})
                    if path != owner:
                        owners[owner][side] = True
        for path in set(la) | set(lb):
            owner = _owner(path, pattern)
            if owner is not None:
                out.setdefault(path, []).append((pattern, not (owners[owner]["a"] and owners[owner]["b"])))
    return out


def _optional_invariants(patterns: List[str], la: Dict[str, Any], lb: Dict[str, Any], label_a: str, label_b: str) -> List[str]:
    """What may not vanish in an optional owner: for each owner generalised over the seed (``https/h1/wire/resumed_connections`` of every seed), a run in which the thing
    never happened on any seed, while the other run has it on some, is a problem: ticket timing decides WHICH launch of an origin resumes a connection, never whether the engine
    resumes at all. An engine that stops resuming (or starts to) is red."""
    problems: List[str] = []
    for pattern in patterns:
        seen: Dict[str, Dict[str, int]] = {}
        for side, leaves in (("a", la), ("b", lb)):
            for path in leaves:
                owner = _owner(path, pattern)
                if owner is None:
                    continue
                parts = owner.split("/")
                general = "/".join(parts[:1] + ["*"] + parts[2:]) if len(parts) > 2 else owner
                row = seen.setdefault(general, {"a": 0, "b": 0})
                if path != owner:
                    row[side] += 1
        for general, row in sorted(seen.items()):
            if (row["a"] > 0) != (row["b"] > 0):
                has, lacks = (label_a, label_b) if row["a"] else (label_b, label_a)
                problems.append("%s has something under %s on %d leaves and %s never has: a thing that may come and go with the timing must still happen in every run"
                                % (has, general, max(row["a"], row["b"]), lacks))
    return problems


_UDP_OPENERS = re.compile(r"^(?P<where>.*/udp)/openers/(?P<target>[^/]+)/\d+$")


def _udp_attribution(la: Dict[str, Any], lb: Dict[str, Any]) -> Tuple[set, List[Dict[str, Any]], int]:
    """The attribution of the datagrams, which loses a race with the life of the socket (A/A run 44993377458: ``browser:parent`` on one side of a destination and nothing on the
    other, on both systems). It is compared as the SET of kinds found per destination over the whole transcript (``seeds/<seed>/.../udp``): a side that found none says nothing,
    two sides that found kinds must have found the same, and two different kinds (``browser:parent`` against ``core``) are a difference. Returns the paths that take part (they
    are not compared leaf by leaf), the differences, and how many datagrams were unattributed (counted, printed, not in the verdict)."""
    groups: Dict[Tuple[str, str], Dict[str, set]] = {}
    paths: set = set()
    unattributed = 0
    for side, leaves in (("a", la), ("b", lb)):
        for path, value in leaves.items():
            m = _UDP_OPENERS.match(path)
            if m:
                paths.add(path)
                groups.setdefault((m.group("where"), m.group("target")), {"a": set(), "b": set()})[side].add(value)
            elif path.endswith("/udp/unattributed") and isinstance(value, int):
                paths.add(path)
                unattributed += value
    differences = []
    for (where, target), kinds in sorted(groups.items()):
        if kinds["a"] and kinds["b"] and kinds["a"] != kinds["b"]:
            differences.append({"path": "%s/openers/%s" % (where, target), "a": sorted(kinds["a"]), "b": sorted(kinds["b"])})
    return paths, differences, unattributed


_UDP_OVER_LIMIT = re.compile(r"^(?P<where>.*/udp)/over_limit/(?P<target>[^/]+)/\d+$")


def _udp_overruns(la: Dict[str, Any], lb: Dict[str, Any], label_a: str, label_b: str) -> Tuple[set, List[str]]:
    """The STUN transactions that were sent more times than the engine's maximum (``udp_summary``'s ``over_limit``: per destination, the number of transmits of each such
    transaction). They are not compared leaf by leaf: how many datagrams a transaction took is the network's timing, but more than the engine's own maximum is not
    timing, it is a client that does not stop. Returns the paths that take part and one problem line for each."""
    paths: set = set()
    problems: List[str] = []
    for label, leaves in ((label_a, la), (label_b, lb)):
        for path, value in sorted(leaves.items()):
            m = _UDP_OVER_LIMIT.match(path)
            if m:
                paths.add(path)
                problems.append("%s: a STUN transaction to %s was sent %s times, more than the engine's maximum of %d transmits (%s)"
                                % (label, m.group("target"), value, STUN_MAX_TRANSMITS, m.group("where")))
    return paths, problems


def turn_path_problems(transcript: Dict[str, Any], label: str) -> List[str]:
    """Whether the TURN path of the lab WORKED in each WebRTC walk of a transcript: a relay candidate was made, no error names the lab's TURN server (701 is what a browser reports when
    every answer it got was thrown away as invalid, as with a wrong credential), and the server refused no request (``webrtc/turn/refused``, written by ``walk_webrtc``). An A/A that
    compared two runs in which the TURN path failed the same way would pass; this is the line that says it did not work. A transcript with no WebRTC walk says nothing."""
    out: List[str] = []
    for seed, body in sorted((transcript.get("seeds") or {}).items()):
        walk = body.get("webrtc")
        if not isinstance(walk, dict):
            continue
        errors = [e for e in walk.get("errors") or [] if TURN_TARGET in str(e)]
        refused = (walk.get("turn") or {}).get("refused") or 0
        if "relay" in (walk.get("candidate_types") or []) and not errors and not refused:
            continue
        seen = (errors + ["the lab TURN refused %d request(s)" % refused] * bool(refused)) or ["no error"]
        out.append("seeds/%s/webrtc: %s made no relay candidate through the lab TURN (%s). Fix: the probe's credential must be the lab TURN's (tests/_turn_chain.py PASSWORD) "
                   "and the lab's answers must reach the browser. Rule: the A/A proves the TURN path it compares" % (seed, label, "; ".join(seen)))
    return out


def turn_deallocation_problems(transcript: Dict[str, Any], label: str) -> List[str]:
    """What the lab's TURN server heard of deallocations (``webrtc/turn/deallocation``, written by ``walk_webrtc`` with :func:`deallocation_facts`) that a walk must not have: an allocation ended
    by more than one deallocation, a deallocation from an address that has no allocation. One deallocation, or none, is the engine's best effort at teardown and is evidence, not a leaf; so is
    ``early`` (see the comment below)."""
    out: List[str] = []
    for seed, body in sorted((transcript.get("seeds") or {}).items()):
        walk = body.get("webrtc")
        facts = ((walk or {}).get("turn") or {}).get("deallocation") if isinstance(walk, dict) else None
        if not isinstance(facts, dict):
            continue
        for key, what, fix in (("repeated", "%d allocation(s) of the lab TURN were ended by more than one deallocation (a Refresh with LIFETIME 0)",
                                "find what sends the teardown twice; the engine sends it once"),
                               ("unallocated", "the lab TURN heard %d deallocation(s) (a Refresh with LIFETIME 0) from an address that has no allocation",
                                "find what deallocates an allocation it never made; the lab's record is TurnServer.deallocations in tests/_turn_chain.py")):
            # ``early`` (a deallocation before the page began closing) is evidence, never a problem: the bound maps the page's performance.now() onto the recorder's clock,
            # and the page's clock is the engine's reduced-precision timer, not the recorder's. On Windows the published engine against itself was "early" on seeds 63 and 6
            # (wrapper #612's round, e2e (network, windows)), so the two events cannot be ordered on that mapping. Ordering them on one clock would take a marker the page
            # sends through the gateway before pc.close(), and that request would itself become a compared leaf of the walk.
            if facts.get(key):
                out.append("seeds/%s/webrtc: %s: %s. Fix: %s. Rule: the TURN deallocation is one best-effort send at teardown (nICEr nr_turn_client_deallocate)"
                           % (seed, label, what % facts[key], fix))
    return out


def measurements_of(transcript: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """`(True, [])` when the run that wrote ``transcript`` has all its measurements, else `(False, [what is missing])`: a seed walked, and no phase, step or connection that raised
    (``transcript_errors``). This is where a run learns that a crash did not cost it a leaf: the A/A's verdict on a known Mozilla defect depends on it (a crash that cost a
    measurement stays red), as the page oracle's does (``ci_ab_oracle.visits_complete``)."""
    missing = [] if transcript.get("seeds") else ["the run walked no seed"]
    missing += ["the run recorded an error at %s: its leaves are not all there" % path for path in transcript_errors(transcript.get("seeds") or {})]
    return not missing, missing


def exit_lines(transcript: Dict[str, Any], label: str, side: str, notes: Optional[List[str]] = None) -> List[str]:
    """The red lines of the launches of one side that did not end with 0 (``exits``, which ``run`` writes: scripts/ci_crash_evidence.py). A transcript that has no ``exits``
    was not made by ``run`` and says nothing about it; one that has it and no launch in it is a run whose probe saw no browser, which is red.

    In the A/A and the A/B alike, on either side, a core a browser left while its parent ended with 0 is judged against the known Mozilla defects (ci/mozilla-defects.json)
    with the core's matcher, the page oracle's rule (``ci_ab_oracle.dump_with_exits``), with the run's measurements complete only as ``measurements_of`` says; a crash that
    matches is a line of ``notes`` and not a red line (the engine whose version the list holds for is the ``binary`` the run recorded). Every other core is red."""
    exits = transcript.get("exits")
    if exits is None:
        return []
    if not exits.get("launches"):
        return ["the run %s recorded no launch (side %s): the probe did not see a browser, so how its browsers ended is not known" % (label, side)]
    complete, missing = measurements_of(transcript)
    return crash.exit_problems(exits["launches"], label, transcript.get("platform") == "win32", side=side, notes=notes, measurements_complete=complete, missing=missing,
                               binary=transcript.get("binary"))


def _walked(entry: Dict[str, Any]) -> str:
    """What a declared entry says the run walked, for the problem of a stale entry."""
    if "user_agent_engine_version" in entry:
        return "the User-Agent of its requests"
    if "candidate_priority" in entry:
        return "the requests of its journey and of its HTTPS wire that match %s" % " ".join(entry["requests"])
    if "candidate_ice_opener" in entry:
        return "the openers of its ICE servers"
    if "candidate_added_type" in entry:
        return "the DNS types and the connectivity lists of its seeds"
    if "candidate_channel_https_questions" in entry:
        return "the DNS questions of its phases " + "/".join(entry["phases"])
    return "the DNS questions of its journey" if "candidate_https_questions" in entry else "its steps " + "/".join(entry["steps"])


def compare_transcripts(a: Dict[str, Any], b: Dict[str, Any], volatile: List[Dict[str, str]], floor: int = 0,
                        label_a: str = "A", label_b: str = "B", declared: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The verdict on two transcripts (the ``seeds`` of each, as ``run`` writes them).

    Red when a compared leaf differs (``differences``: path and both values), when a side reached the network around the proxy, when a page of a side asked on the browser's own road (``road_problems``), when the two sides did not
    run the same seeds, when fewer than ``floor`` leaves were compared, or when an entry of the volatile list matches no leaf of either transcript (``stale``).

    ``declared`` is the entries of ci/ab-network-expected.json and is the A/B's: ``a`` is the published set and ``b`` the candidate, the A/A passes none. The leaves an entry explains
    are not differences and are in ``report["declared"]`` by id (the leaves still count in ``leaves``: they were compared); an entry that explains nothing in a run it applies to is
    red and its id is in ``report["stale_declared"]``. The kinds of entry are the headers of a request (``steps``), the HTTPS questions of the journey (``candidate_https_questions``),
    the HTTPS question of the channel of a page in the phases it names (``candidate_channel_https_questions``), the AAAA that the candidate asks with the A (``candidate_added_type``), and
    what a newer Firefox changes: the version in the User-Agent (``user_agent_engine_version``), the Priority of the fetch()es (``candidate_priority``) and the process that opens the ICE
    servers (``candidate_ice_opener``).

    The cores the two runs left are judged against the known Mozilla defects (``exit_lines``), and a crash that matches one is in ``report["known_defects"]``, said and not red."""
    la, lb = flatten(a.get("seeds") or {}), flatten(b.get("seeds") or {})
    attribution, attribution_differences, unattributed = _udp_attribution(la, lb)
    overrun_paths, overruns = _udp_overruns(la, lb, label_a, label_b)
    turn_problems = (turn_path_problems(a, label_a) + turn_path_problems(b, label_b) +
                     turn_deallocation_problems(a, label_a) + turn_deallocation_problems(b, label_b))
    refused_paths = {p for p in set(la) | set(lb) if re.match(r"^seeds/[^/]+/webrtc/turn/(refused|deallocation/(repeated|unallocated|early))$", p)}
    paths = sorted((set(la) | set(lb)) - attribution - overrun_paths - refused_paths)
    problems: List[str] = []
    if set(a.get("seeds") or {}) != set(b.get("seeds") or {}):
        problems.append("the sides ran different seeds: %s and %s" % (sorted(a.get("seeds") or {}), sorted(b.get("seeds") or {})))
    matched: Dict[str, List[str]] = {e["pattern"]: [] for e in volatile}
    volatile_by_pattern = {e["pattern"]: e for e in volatile}
    excused = 0
    compared: List[str] = []
    invariants = _optional_invariants([e["pattern"] for e in volatile if e.get("optional")], la, lb, label_a, label_b)
    optional = _optional_leaves([e["pattern"] for e in volatile if e.get("optional")], la, lb)
    for path in paths:
        hit = [e["pattern"] for e in volatile if not e.get("optional") and fnmatch.fnmatchcase(path, e["pattern"])]
        for pattern, one_sided in optional.get(path, []):
            matched[pattern].append(path)
            if one_sided:
                hit.append(pattern)
        for pattern in hit:
            if not volatile_by_pattern[pattern].get("optional"):
                matched[pattern].append(path)
        if hit:
            excused += 1
        else:
            compared.append(path)
    differences = list(attribution_differences)
    for path in compared:
        va, vb = la.get(path, MISSING), lb.get(path, MISSING)
        if not _same(va, vb):
            differences.append({"path": path, "a": _clip(va), "b": _clip(vb)})
    differences, explained, stale_declared, nearly = apply_declared(differences, a, b, declared, label_a, label_b)
    stale = [e["pattern"] for e in volatile if not matched[e["pattern"]]]
    used = [{"pattern": e["pattern"], "leaves": len(matched[e["pattern"]]),
             "differing": sum(1 for p in matched[e["pattern"]] if not _same(la.get(p, MISSING), lb.get(p, MISSING)))} for e in volatile]
    direct = direct_problems(a, label_a) + direct_problems(b, label_b)
    road = road_problems(a, label_a) + road_problems(b, label_b)
    by_category = collections.Counter(category_of(p) for p in compared)
    if len(compared) < floor:
        problems.append("only %d leaves were compared, fewer than the floor of %d: a run that saw less than it should passes anything" % (len(compared), floor))
    problems += ["a direct connection: " + d for d in direct]
    problems += ["a page on the browser's road: " + r for r in road]
    notes: List[str] = []
    problems += exit_lines(a, label_a, "A", notes) + exit_lines(b, label_b, "B", notes)
    problems += invariants
    problems += overruns
    problems += turn_problems
    problems += ["the volatile entry %r matches no leaf of either transcript: it is stale, drop it" % p for p in stale]
    problems += ["the declared difference %r (%s) does not show in this run, which walked its os and %s: it is stale, remove it from ci/ab-network-expected.json (the published set carries the change now)"
                 % (e["id"], e["reason"][:160], _walked(e)) for e in stale_declared]
    problems += nearly
    problems += ["%s: %s %s | %s %s" % (d["path"], label_a, json.dumps(d["a"], sort_keys=True)[:160], label_b, json.dumps(d["b"], sort_keys=True)[:160])
                 for d in differences]
    problems += ["an error of the lab's attribution, not a difference of the network: side %s, seed %s: the lab did not find who opened a CONNECT to %s (%s, %d)"
                 % (side, seed, TELEMETRY_TARGET, key[:-len(UNKNOWN_OPENER)], count)
                 for side, t in ((label_a, a), (label_b, b)) for seed, launches in sorted(((t.get("evidence") or {}).get("telemetry_connects") or {}).items())
                 for key, count in sorted(launches.items()) if key.endswith(UNKNOWN_OPENER)]
    return {"format": DIFF_FORMAT, "verdict": "red" if problems else "green", "problems": problems, "differences": differences, "leaves": len(compared),
            "by_category": dict(sorted(by_category.items())), "excused": excused, "volatile": used, "stale": stale, "declared": explained, "stale_declared": [e["id"] for e in stale_declared], "direct": direct, "invariants": invariants, "unattributed_datagrams": unattributed, "floor": floor,
            "a": label_a, "b": label_b, "known_defects": notes,
            "telemetry_connects": {side: (t.get("evidence") or {}).get("telemetry_connects") or {} for side, t in ((label_a, a), (label_b, b))}}


def propose_volatile(report: Dict[str, Any]) -> List[str]:
    """The leaf paths an A/A found different, generalised over the seed and over the step (``seeds/*/journey/steps/*/...``): what the list would need, to be reviewed."""
    out = set()
    for d in report["differences"]:
        parts = d["path"].split("/")
        if len(parts) > 2:
            parts[1] = "*"
        if len(parts) > 4 and parts[2] == "journey" and parts[3] == "steps":
            parts[4] = "*"
        out.add("/".join(parts))
    return sorted(out)


def print_report(report: Dict[str, Any], control: bool) -> None:
    n = len(report["differences"])
    print("compared %d leaves (%s); %d leaves excused as volatile" % (report["leaves"], ", ".join("%s %d" % kv for kv in report["by_category"].items()) or "none",
                                                                       report["excused"]))
    for e in report.get("declared") or []:
        unit = next((u for u in ("lookups", "servers", "requests") if u in e), "questions")
        count, unit = e[unit], "names" if unit == "questions" else unit
        print("DECLARED %s: %d leaves of %d %s, each as ci/ab-network-expected.json says (the A/B only)" % (e["id"], e["leaves"], count, unit))
    for d in report["differences"][:PRINT_LIMIT]:
        print("DIFF %s: %s %s | %s %s" % (d["path"], report["a"], json.dumps(d["a"], sort_keys=True)[:160], report["b"], json.dumps(d["b"], sort_keys=True)[:160]))
    if n > PRINT_LIMIT:
        print("... and %d more differences in the diff file" % (n - PRINT_LIMIT))
    if report.get("unattributed_datagrams"):
        print("%d datagrams were not attributed to a process (the association was made in a stage that was not looked at, or the socket was gone): counted, not compared" % report["unattributed_datagrams"])
    for problem in report["problems"]:
        if not any(problem.startswith(d["path"] + ":") for d in report["differences"]):
            print("FAIL " + problem)
    for note in report.get("known_defects") or []:
        print("NOTE " + note)
    for side, seeds in sorted((report.get("telemetry_connects") or {}).items()):
        total = sum(n for launches in seeds.values() for key, n in launches.items() if not key.endswith(UNKNOWN_OPENER))
        if total:
            print("NOTE %s: %d CONNECTs to %s by the browser's parent, counted and not compared" % (side, total, TELEMETRY_TARGET))
    print("AB NETWORK %s %s: %d differences, %d problems" % ("A/A" if control else "A/B", "OK" if report["verdict"] == "green" else "FAILED", n, len(report["problems"])))


# ---------------------------------------------------------------------------------------------------------------------------------
#  The normalisation (no browser)
# ---------------------------------------------------------------------------------------------------------------------------------
_PORT = re.compile(r":(\d{2,5})(?!\d)")
_TOKEN = re.compile(r"(?P<p>[?&]tok=)[A-Za-z0-9]+")
_PAGE_ID = re.compile(r"(?P<p>[?&]id=(?:lp|park|kapark))[a-z0-9]{4,8}")
#: The id of the held requests of the slow frame is ``sf`` + the page's random token + the index of the request (tests/fakeweb/journey_site.py, JFRAME_JS "slow"): the token goes, the index stays.
_FRAME_ID = re.compile(r"(?P<p>[?&]id=sf)[a-z0-9]{1,10}(?P<i>\d)(?![a-z0-9])")
#: A port written inside a value that is itself a URL parameter: ``a=http%3A%2F%2Fjourney-a.test%3A41039`` (encodeURIComponent of the origin the ad frame is told to open).
_ENCODED_PORT = re.compile(r"%3[Aa](\d{2,5})(?!\d)")
#: The port of the lab in the name the HTTPS record of a prefetch is asked under: ``_41039._https.journey-a.test``. It is drawn at every run and becomes the role like any other port.
_HTTPS_NAME_PORT = re.compile(r"(?<![A-Za-z0-9._-])_(\d{2,5})\._https\.")


class Normalizer:
    """Turns what changes from one run of the lab to the next into what does not: the port of a server of the lab into its role (written after a colon, after an encoded colon or in the
    name ``_<port>._https.<name>``; a port that has no role stays as it is), the random token of a page of the
    journey, the value of a cookie. ``roles`` maps a port number to the role of the server that holds it."""

    def __init__(self, roles: Optional[Dict[int, str]] = None) -> None:
        self.roles = roles if roles is not None else {}

    def text(self, value: str) -> str:
        def port(m: "re.Match[str]") -> str:
            role = self.roles.get(int(m.group(1)))
            return ":" + role if role else m.group(0)

        def encoded_port(m: "re.Match[str]") -> str:
            role = self.roles.get(int(m.group(1)))
            return "%3A" + role if role else m.group(0)

        def https_name_port(m: "re.Match[str]") -> str:
            role = self.roles.get(int(m.group(1)))
            return "_%s._https." % role if role else m.group(0)

        value = _PORT.sub(port, value)
        value = _ENCODED_PORT.sub(encoded_port, value)
        value = _HTTPS_NAME_PORT.sub(https_name_port, value)
        value = _TOKEN.sub(lambda m: m.group("p") + "<TOK>", value)
        value = _FRAME_ID.sub(lambda m: m.group("p") + "<TOK>" + m.group("i"), value)
        return _PAGE_ID.sub(lambda m: m.group("p") + "<TOK>", value)

    def header(self, name: str, value: str) -> str:
        if name.lower() == "cookie":
            return "; ".join(part.split("=", 1)[0].strip() + "=<v>" for part in value.split(";") if part.strip())
        return self.text(value)

    def headers(self, headers: List[List[str]]) -> List[List[str]]:
        return [[n, self.header(n, v)] for n, v in headers]

    def walk(self, value: Any) -> Any:
        """Every string of a structure (keys too), normalised."""
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {self.text(k) if isinstance(k, str) else k: self.walk(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.walk(v) for v in value]
        return value


def request_summary(requests: List[Dict[str, Any]], norm: Normalizer) -> Dict[str, Any]:
    """The HTTP requests of one phase as ``{"<METHOD> <role><target>": {"count", "headers", "name_orders", "body_length"}}``: what was asked, the headers of the first
    ask in the order they were written, and every distinct ORDER of the names that was seen. Which of two parallel requests came first is not kept (a race of
    the page, not a property of the client)."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in requests:
        sig = "%s %s%s" % (r["method"], r.get("role", ""), norm.text(r["target"]))
        names = ",".join(n for n, _v in r["headers"])
        entry = out.setdefault(sig, {"count": 0, "headers": norm.headers(r["headers"]), "name_orders": [], "body_length": r.get("body_length", 0)})
        entry["count"] += 1
        if names not in entry["name_orders"]:
            entry["name_orders"].append(names)
    for entry in out.values():
        entry["name_orders"].sort()
    return dict(sorted(out.items()))


def _openers(targets: List[str], openers: Optional[List[Optional[str]]]) -> Dict[str, List[str]]:
    """``{target: the distinct openers, sorted}`` for the entries whose opener is known (``openers[i]`` is who opened ``targets[i]``, None when it was not looked for)."""
    found: Dict[str, set] = collections.defaultdict(set)
    for target, opener in zip(targets, openers or []):
        if opener is not None:
            found[target].add(opener)
    return {t: sorted(found[t]) for t in sorted(found)}


def connect_summary(targets: List[str], norm: Normalizer, openers: Optional[List[Optional[str]]] = None) -> Dict[str, Any]:
    """The CONNECTs of one phase: the targets in the order they first appeared, and how many of each; and, in the stages where the lab looked, who opened them (``openers``)."""
    ordered = [norm.text(t) for t in targets]
    counts = collections.Counter(ordered)
    out: Dict[str, Any] = {"order": list(dict.fromkeys(ordered)), "counts": dict(sorted(counts.items()))}
    who = _openers(ordered, openers)
    if who:
        out["openers"] = who
    return out


def dns_summary(queries: List[Tuple[str, int, str]], openers: Optional[List[Optional[str]]] = None, norm: Optional[Normalizer] = None) -> Dict[str, Any]:
    """The DoH questions of one phase: ``types``, the types asked of each name (the order of A, AAAA and HTTPS of one lookup is a race of the resolver, so they are sorted), and ``order``,
    the names in the order of their first ADDRESS question (A or AAAA). The HTTPS question of a lookup leaves together with the address one and which of the two arrives first is a race
    too, so a name that was asked only for HTTPS (``_<role>._https.<name>``, the prefetch of the channel) is in ``types`` and not in ``order``: no question leaves the comparison.
    With ``norm`` the port of the lab in such a name is written as its role."""
    types: Dict[str, set] = collections.defaultdict(set)
    order: List[str] = []
    names = [norm.text(q[0]) if norm is not None else q[0] for q in queries]
    for name, (_asked, qtype, _via) in zip(names, queries):
        types[name].add(qtype)
        if qtype in ADDRESS_TYPES and name not in order:
            order.append(name)
    out: Dict[str, Any] = {"order": order, "types": {n: sorted(types[n]) for n in sorted(types)}}
    who = _openers(names, openers)
    if who:
        out["openers"] = who
    return out


def udp_summary(events: List[Dict[str, Any]], norm: Normalizer) -> Dict[str, Any]:
    """The datagrams the relay carried in one phase: per destination, the kinds of message and how many.

    ``counts`` is the number of STUN TRANSACTIONS (distinct transaction ids) per destination, plus one for each datagram that is not STUN: a retransmission carries the
    transaction id of the request it repeats, and how many times a request is repeated is the timing of the network (the first RTO is 100 ms and doubles; a late answer
    on a loaded host adds one), so it is not what the engine decides. ``over_limit`` (only when there is one) lists, per destination, the transmits of each transaction
    that has more than ``STUN_MAX_TRANSMITS``: ``compare_transcripts`` reports it as a problem and never compares it."""
    kinds: Dict[str, set] = collections.defaultdict(set)
    transmits: Dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    plain: collections.Counter = collections.Counter()
    order: List[str] = []
    for e in events:
        target = norm.text(e["target"])
        if target not in kinds:
            order.append(target)
        kinds[target].add(e["message"])
        if e.get("tid") is None:
            plain[target] += 1
        else:
            transmits[target][e["tid"]] += 1
    counts = {t: plain[t] + len(transmits[t]) for t in sorted(kinds)}
    out: Dict[str, Any] = {"order": order, "messages": {t: sorted(kinds[t]) for t in sorted(kinds)}, "counts": counts}
    over = {t: sorted((n for n in transmits[t].values() if n > STUN_MAX_TRANSMITS), reverse=True) for t in sorted(kinds)}
    over = {t: v for t, v in over.items() if v}
    if over:
        out["over_limit"] = over
    who = _openers([norm.text(e["target"]) for e in events], [e.get("opener") for e in events])
    if who:
        out["openers"] = who
        # A datagram is attributed by the association it rode, looked up when the association was made; one on an association made in a stage that was not looked at is
        # unattributed. They are counted for the report (``unattributed_datagrams``), never compared.
        out["unattributed"] = sum(1 for e in events if e.get("opener") is None)
    return out


_CANDIDATE = re.compile(r"^(?:a=)?candidate:\S+ (\d+) (\w+) (\d+) (\S+) (\d+) typ (\w+)(.*)$")


def candidate_summary(line: str, exit_ip: str) -> str:
    """One ICE candidate line as what a client decides, not what it draws at random: the foundation, the address (``<exit>``, ``<mdns>`` or ``<other>``) and the
    port go; the component, protocol, priority and type stay, and the related address with the same rules."""
    m = _CANDIDATE.match(line.strip())
    if not m:
        return "unparsed:" + re.sub(r"\d+", "N", line)[:80]
    component, protocol, priority, address, _port, typ, rest = m.groups()
    kind = "<mdns>" if address.endswith(".local") else "<exit>" if address == exit_ip else "<other>"
    extra = re.sub(r"raddr (\S+)", lambda r: "raddr <exit>" if r.group(1) == exit_ip else "raddr <other>" if r.group(1) not in ("0.0.0.0", "::") else r.group(0), rest)
    extra = re.sub(r"rport \d+", lambda r: "rport 0" if r.group(0) == "rport 0" else "rport <port>", extra)
    return "%s comp%s prio%s %s %s%s" % (protocol.lower(), component, priority, typ, kind, extra)


_SDP_RANDOM = re.compile(r"^(a=(?:ice-ufrag|ice-pwd|fingerprint|msid|ssrc|ssrc-group|identity)[: ]).*$")


def sdp_summary(sdp: str, exit_ip: str) -> List[str]:
    """The lines of an SDP with what is random in each written ``<v>`` and the candidates left to :func:`candidate_summary`."""
    out = []
    for line in sdp.replace("\r", "").split("\n"):
        if not line or line.startswith("a=candidate:"):
            continue
        if line.startswith("o="):
            parts = line.split(" ")
            line = " ".join(parts[:1] + ["<id>", "<ver>"] + parts[3:])
        m = _SDP_RANDOM.match(line)
        if m:
            line = m.group(1) + "<v>"
        line = re.sub(r"c=IN IP4 (\S+)", lambda r: "c=IN IP4 <exit>" if r.group(1) == exit_ip else "c=IN IP4 " + r.group(1), line)
        line = re.sub(r"(m=\w+) \d+", r"\1 <port>", line)
        out.append(line)
    return out


def webrtc_summary(result: Dict[str, Any], exit_ip: str) -> Dict[str, Any]:
    """What the page's probe returned (``candidates``, ``errors``, ``sdp``, the states), without a time and without anything random."""
    cands = sorted(candidate_summary(c, exit_ip) for c in result.get("candidates") or [])
    return {"candidates": cands, "candidate_types": sorted({c.split(" ")[3] for c in cands if len(c.split(" ")) > 3}),
            "errors": sorted("%s %s" % (e.get("code"), e.get("url")) for e in result.get("errors") or []),
            "sdp": sdp_summary(result.get("sdp") or "", exit_ip), "gathering": result.get("gathering")}


def message_kind(payload: bytes) -> str:
    """What a datagram carries, as a word: a STUN or TURN message by its type, QUIC by its first bits, anything else by its length class."""
    if len(payload) >= 20 and payload[4:8] == b"\x21\x12\xa4\x42":
        return "stun-0x%04x" % int.from_bytes(payload[:2], "big")
    if payload and payload[0] & 0x80:
        return "quic-long"
    if payload and payload[0] & 0x40:
        return "quic-short"
    return "other"


def stun_tid(payload: bytes) -> Optional[str]:
    """The transaction id of a STUN message (bytes 8 to 20 of the datagram) in hex: what ties a retransmission to the request it repeats. None when the datagram is not STUN
    (the same test as :func:`message_kind`: the magic cookie at bytes 4 to 8). Written in the evidence of the WebRTC walk, never compared."""
    if len(payload) >= 20 and payload[4:8] == b"\x21\x12\xa4\x42":
        return payload[8:20].hex()
    return None


def stun_attributes(data: bytes) -> Dict[int, bytes]:
    """The attributes of a STUN message by type (RFC 8489: type, length, value padded to 4 bytes); what a truncated tail says is left out."""
    out: Dict[int, bytes] = {}
    i = 20
    while i + 4 <= len(data):
        kind, length = int.from_bytes(data[i:i + 2], "big"), int.from_bytes(data[i + 2:i + 4], "big")
        if i + 4 + length > len(data):
            break
        out[kind] = data[i + 4:i + 4 + length]
        i += 4 + ((length + 3) & ~3)
    return out


def xor_address(value: Optional[bytes]) -> Optional[str]:
    """An XOR-MAPPED-ADDRESS or XOR-RELAYED-ADDRESS value (IPv4) as ``ip:port``; None for a missing value or another family."""
    if value is None or len(value) < 8 or value[1] != 1:
        return None
    cookie = b"\x21\x12\xa4\x42"
    port = int.from_bytes(value[2:4], "big") ^ int.from_bytes(cookie[:2], "big")
    return "%s:%d" % (socket.inet_ntoa(bytes(a ^ b for a, b in zip(value[4:8], cookie))), port)


def turn_request_record(data: bytes, source: Tuple[str, int], t: float) -> Optional[Dict[str, Any]]:
    """What the lab's TURN server writes down of a datagram it receives (None when it is not STUN): when, from where, the transaction id, the message type, whether it carried
    USERNAME and MESSAGE-INTEGRITY, and (``responses``, filled by :func:`turn_response_record`) what the server answered."""
    if stun_tid(data) is None:
        return None
    attrs = stun_attributes(data)
    return {"t": t, "src": "%s:%d" % (source[0], source[1]), "tid": stun_tid(data), "type": "0x%04x" % int.from_bytes(data[:2], "big"),
            "username": 0x0006 in attrs, "integrity": 0x0008 in attrs, "responses": []}


def turn_response_record(data: bytes, destination: Tuple[str, int], t: float) -> Optional[Dict[str, Any]]:
    """What the lab's TURN server sends: when, the type (0x0113 an Allocate error, 0x0103 its success), the address it is sent to and, of a success, the XOR-RELAYED-ADDRESS and the
    XOR-MAPPED-ADDRESS it carries (of an error, its code)."""
    if stun_tid(data) is None:
        return None
    attrs = stun_attributes(data)
    error = attrs.get(0x0009)
    return {"t": t, "tid": stun_tid(data), "type": "0x%04x" % int.from_bytes(data[:2], "big"), "to": "%s:%d" % (destination[0], destination[1]),
            "relayed": xor_address(attrs.get(0x0016)), "mapped": xor_address(attrs.get(0x0020)),
            "error": (error[2] * 100 + error[3]) if error is not None and len(error) >= 4 else None}


class ExchangeSocket:
    """The UDP socket of the lab's TURN server with a record of what it receives and sends (``owner.exchanges``): the server's own code runs on it unchanged, and a failure of the record
    is never a failure of the server. ``owner.clock`` is the moment (the recorder's)."""

    def __init__(self, sock: socket.socket, owner: Any) -> None:
        self._sock, self._owner = sock, owner

    def recvfrom(self, size: int) -> Tuple[bytes, Any]:
        data, source = self._sock.recvfrom(size)
        try:
            record = turn_request_record(data, source, self._owner.clock())
            if record is not None:
                self._owner.exchanges.append(record)
        except Exception:  # noqa: BLE001 - evidence, never the road
            pass
        return data, source

    def sendto(self, data: bytes, address: Any) -> int:
        try:
            record = turn_response_record(data, address, self._owner.clock())
            if record is not None:
                for exchange in reversed(self._owner.exchanges):
                    if exchange.get("tid") == record["tid"]:
                        exchange["responses"].append(record)
                        break
                else:
                    self._owner.exchanges.append({"t": record["t"], "src": None, "tid": record["tid"], "type": None, "username": None, "integrity": None, "responses": [record]})
        except Exception:  # noqa: BLE001 - evidence, never the road
            pass
        return self._sock.sendto(data, address)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._sock, name)


# ---------------------------------------------------------------------------------------------------------------------------------
#  The seeds, the transcript and its files
# ---------------------------------------------------------------------------------------------------------------------------------
def default_seeds() -> Tuple[int, ...]:
    """The seeds of the run: ci/persona-seeds.json key "candidate" when the file exists, else those of the A/B oracle of the page."""
    if SEEDS_FILE.is_file():
        data = json.loads(SEEDS_FILE.read_text(encoding="utf-8"))
        if "candidate" in data:
            return tuple(int(s) for s in data["candidate"])
    return FALLBACK_SEEDS


def parse_seeds(text: Optional[str]) -> Tuple[int, ...]:
    return tuple(int(s) for s in text.split(",") if s.strip()) if text else default_seeds()


def transcript_errors(seeds: Dict[str, Any]) -> List[str]:
    """The paths where the run itself failed: a phase that raised (``guarded``), a journey step that did not complete, a connection that broke. The ``extra`` of a journey step is
    what the PAGE answered (the sign-in step has an ``error`` field that holds the text "Wrong user or password.", on purpose): it is content, not a failure of the run."""
    return sorted(p for p in flatten(seeds) if p.endswith("/error") and "/extra/" not in p)


def write_json(path: Path, document: Any) -> None:
    Path(path).write_text(json.dumps(document, sort_keys=True, indent=1), encoding="utf-8", newline="\n")


def read_transcript(path: Path) -> Dict[str, Any]:
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if document.get("format") != FORMAT:
        raise SystemExit("%s is not an %s transcript: format %r" % (path, FORMAT, document.get("format")))
    return document


# ---------------------------------------------------------------------------------------------------------------------------------
#  The lab (needs the engine, the core and the servers of tests/: imported when a run starts, never by the comparison above)
# ---------------------------------------------------------------------------------------------------------------------------------
class Recorder:
    """The stage of the run, the events the lab's own servers write down (a CONNECT, a datagram, an HTTP request head), and the cut of the lists that other servers keep
    (the DoH's questions): each item belongs to the stage that was current when it arrived."""

    def __init__(self) -> None:
        self.phase = "launch"
        self.events: List[Dict[str, Any]] = []
        self._lock = threading.Lock()
        self._t0 = time.monotonic()
        self._sources: Dict[str, list] = {}
        self._marks: List[Tuple[str, Dict[str, int]]] = []
        #: The moment (``t``, as an event's) at which each stage began: the evidence of the WebRTC walk says where its stages sit among the datagrams.
        self.phase_t: Dict[str, float] = {}

    def now(self) -> float:
        """The recorder's clock, the ``t`` of an event: seconds since the recorder started."""
        return round(time.monotonic() - self._t0, 3)

    def attach(self, name: str, items: list) -> None:
        self._sources[name] = items
        self._marks = [(p, dict(m, **{name: 0})) for p, m in self._marks] or [(self.phase, {name: 0})]

    def set_phase(self, name: str) -> None:
        with self._lock:
            self._marks.append((name, {k: len(v) for k, v in self._sources.items()}))
            self.phase = name
            self.phase_t[name] = self.now()

    def event(self, kind: str, **fields: Any) -> None:
        with self._lock:
            self.events.append(dict(fields, kind=kind, phase=self.phase, t=round(time.monotonic() - self._t0, 3)))

    def of(self, phase_prefix: str, kind: str) -> List[Dict[str, Any]]:
        with self._lock:
            return [e for e in self.events if e["kind"] == kind and (e["phase"] == phase_prefix or e["phase"].startswith(phase_prefix + "."))]

    def slice(self, source: str, phase_prefix: str) -> list:
        """The items of an attached list that arrived in the stages named ``phase_prefix`` or under it."""
        with self._lock:
            marks = self._marks + [("<end>", {k: len(v) for k, v in self._sources.items()})]
            items = self._sources[source]
            out: list = []
            for (phase, start), (_next, end) in zip(marks, marks[1:]):
                if phase == phase_prefix or phase.startswith(phase_prefix + "."):
                    out += items[start.get(source, 0):end.get(source, len(items))]
            return out


class RawTee:
    """A TCP server in front of another: it hands every byte on, and writes down the HTTP/1.1 requests the client sends (the head as it was written)."""

    def __init__(self, rec: Recorder, upstream_port: int, role: str) -> None:
        from _wire_capture import Http1Parser

        self.rec, self.upstream, self.role, self._parser = rec, upstream_port, role, Http1Parser
        self._connections = itertools.count()
        self._listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(64)
        self.port: int = self._listener.getsockname()[1]
        self._closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while not self._closed:
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client, next(self._connections)), daemon=True).start()

    def _serve(self, client: socket.socket, connection: int) -> None:
        try:
            upstream = socket.create_connection(("127.0.0.1", self.upstream), timeout=WAIT_S)
        except OSError:
            client.close()
            return
        parser = self._parser()

        def pump(source: socket.socket, sink: socket.socket, tap: Optional[Any]) -> None:
            try:
                while True:
                    data = source.recv(65536)
                    if not data:
                        break
                    if tap is not None:
                        for request in tap.feed(data):
                            self.rec.event("http", role=self.role, method=request["method"], target=request["target"], headers=request["headers"],
                                           body_length=request["body_length"], connection=connection)
                    sink.sendall(data)
            except (OSError, ValueError):
                pass
            finally:
                for s in (source, sink):
                    try:
                        s.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass

        client.settimeout(None)
        upstream.settimeout(None)
        back = threading.Thread(target=pump, args=(upstream, client, None), daemon=True)
        back.start()
        pump(client, upstream, parser)
        back.join(WAIT_S)
        for s in (client, upstream):
            s.close()

    def close(self) -> None:
        self._closed = True
        try:
            self._listener.close()
        except OSError:
            pass


def host_address() -> str:
    """The address of this host that a relay and a server bind to (tests/_host_address.py), or an error that says why there is none."""
    import _host_address

    try:
        return _host_address.this_host_address()
    except BaseException as exc:  # noqa: BLE001 - pytest's skip is a BaseException; here a host with no route cannot run the lab
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise RuntimeError("this host has no default route: the lab needs the address of its relay (%s)" % exc) from None


def make_lab_classes() -> Tuple[type, type, type]:
    """The gateway of the lab, its TURN server and its page site, built on the servers of tests/ (the classes are made here so that importing this file loads none of them)."""
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import _doh_servers as ds
    from _socks_servers import MEASURE_NUMBER, STUN_NAME, STUN_NUMBER, STUN_PORT, WHOAMI4, WHOAMI6, WEB_NAME
    from _turn_chain import TURN_IP, TURN_PORT, TurnServer, is_deallocation

    class LabGateway(ds.DohGateway):
        """A coherent SOCKS5 gateway with the DoH road. Past loopback it carries only what the lab names: the CONNECTs to the servers of the lab that stand at the
        address of this host (``allowed_tcp``), the datagrams to the HTTP/3 server (``udp_allowed``), the STUN of the lab and its TURN. Every CONNECT and every
        datagram, carried or not, is written down with the stage it belongs to. A CONNECT to the port of a server that has a tee goes to the tee."""

        def __init__(self, rec: Recorder, doh: Any, turn: Any, host: str, exit_ip: str) -> None:
            self.rec, self.turn = rec, turn
            self.reroute: Dict[int, int] = {}
            self.allowed_tcp: set = set()
            self.udp_allowed: set = set()
            #: The stages in which the lab looks who opened a connection (``Lab(attribute_in=...)``), and what it found: by the index of the control connection (what the DoH
            #: says carried a question), and by the index of the association (what a datagram came on).
            self.attribute_in: Tuple[str, ...] = ()
            self._openers: Dict[int, str] = {}
            self._association_openers: Dict[int, str] = {}
            self.opener_lookup: Callable[..., str] = self._look_up_opener
            super().__init__("lab", doh, udp="relay", tcp_exit=exit_ip, udp_exit=exit_ip, relay_host=host, exit_host=host)

        def _deliver(self, relay: socket.socket, to: Any, host: str, port: int, payload: bytes) -> None:
            """Every datagram the relay sends BACK to the browser is written down (``udp_back``: the address it claims in the SOCKS UDP header, where it is sent, from which relay
            socket, the STUN type and transaction id), then sent as it always was."""
            try:
                local = relay.getsockname()
                self.rec.event("udp_back", claimed="%s:%d" % (host, port), to="%s:%d" % (to[0], to[1]), relay="%s:%d" % (local[0], local[1]),
                               message=message_kind(payload), tid=stun_tid(payload))
            except Exception:  # noqa: BLE001 - evidence, never the road
                pass
            super()._deliver(relay, to, host, port, payload)

        def _attributing(self) -> bool:
            phase = self.rec.phase
            return any(phase == p or phase.startswith(p + ".") for p in self.attribute_in)

        def _look_up_opener(self, c: socket.socket) -> str:
            try:
                pid = pid_of_client(c.getpeername()[1], self.port)
            except OSError as exc:
                print("opener unknown: the client socket is already gone (%s)" % type(exc).__name__, flush=True)
                return "unknown"
            opener = classify_pid(pid)
            if opener == "unknown":
                print("opener unknown: %s" % ("no process owns the client end in the TCP table" if pid is None else "process %d could not be read" % pid), flush=True)
            return opener

        def opener_of_connection(self, index: Optional[int]) -> Optional[str]:
            """Who opened the control connection ``index`` (None when the lab did not look at it)."""
            return self._openers.get(index) if index is not None else None

        def _handle(self, c: socket.socket) -> None:
            """Who opened the connection is read here, before the first byte of the greeting is answered: the client waits for that answer, so its end of the connection is
            still owned by its process. Read later, a client that has already closed (a telemetry ping of a browser that is leaving) is a row of the TCP table with no pid."""
            self._local.opened_by = self.opener_lookup(c) if self.attribute_in else None
            super()._handle(c)

        def _note_opener(self, c: socket.socket) -> Optional[str]:
            if not self._attributing():
                return None
            opener = self._local.opened_by
            index = getattr(self._local, "index", None)
            if index is not None:
                self._openers[index] = opener
            return opener

        def _associate(self, c: socket.socket) -> None:
            self._local.opener = self._note_opener(c)
            super()._associate(c)

        def _request(self, kind: str, detail: str) -> None:
            super()._request(kind, detail)
            if kind == "associate" and detail.startswith("association #") and getattr(self._local, "opener", None) is not None:
                self._association_openers[int(detail.split("#")[1])] = self._local.opener

        def _connect(self, c: socket.socket, host: str, port: int) -> None:
            self.rec.event("connect", target="%s:%d" % (host, port), opener=self._note_opener(c))
            special = (host, port) in ds.DOH_TARGETS or (host, port) in (WHOAMI4, WHOAMI6, (WEB_NAME, 80)) or host.lower() in self.whoami_names
            if special or not (ds.is_loopback(host) or (host, port) in self.allowed_tcp):
                super()._connect(c, host, port)
                return
            destination = ("127.0.0.1", self.reroute[port]) if port in self.reroute and ds.is_loopback(host) else (host, port)
            self.connects.append((host, port))
            try:
                upstream = socket.create_connection(destination, timeout=WAIT_S)
            except OSError:
                self._send(c, self._reply(5))
                return
            with self._live_lock:
                self._live.append(upstream)
            self._send(c, self._reply(0))
            try:
                ds.relay(c, upstream, 0.0)
            finally:
                upstream.close()

        def _route(self, host: str, dport: int, atyp: int, payload: bytes, out_port: int, answer: Any) -> Any:
            association = getattr(self._dgram, "index", None)
            # ``deallocation``: the datagram is a TURN deallocation by what it means (``_turn_chain.is_deallocation``, the reading the lab's TURN server uses): marked here, where the payload is.
            self.rec.event("udp", target="%s:%d" % (host, dport), message=message_kind(payload), tid=stun_tid(payload), deallocation=is_deallocation(payload),
                           opener=self._association_openers.get(association) if association is not None else None)
            if atyp == 1 and (host, dport) == (TURN_IP, TURN_PORT):
                return self.turn.address, (host, dport)
            if (host, dport) in ((STUN_NAME, STUN_PORT), (STUN_NUMBER, STUN_PORT), (MEASURE_NUMBER, STUN_PORT)):
                return super()._route(host, dport, atyp, payload, out_port, answer)
            if atyp == 1 and (host, dport) in self.udp_allowed:
                return (host, dport), None
            return None

    class HostTurn(TurnServer):
        """The TURN server of ``tests/_turn_chain.py``, standing at the address of this host: the relay of the gateway sends from that address, and Windows does not send
        from an address of the host to loopback."""

        def __init__(self, address: str) -> None:
            raw = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            raw.bind((address, 0))
            self.address = raw.getsockname()
            #: Every STUN datagram it received with the answers it sent (``turn_request_record``), by the clock the lab sets (``Lab``): evidence of the WebRTC walk, never compared.
            self.exchanges: list = []
            self.clock: Callable[[], float] = time.monotonic
            self.sock = ExchangeSocket(raw, self)
            self.seen: list = []
            self.allocations: list = []
            self.requests: list = []
            self.deallocations: list = []
            self.refused: list = []
            self._closed = False
            threading.Thread(target=self._serve, daemon=True).start()

    class PageSite:
        """The page of the WebRTC probe (with a canary image at the witness), the blank page, and the sentinel the idle conditions ask for."""

        def __init__(self, canary: str) -> None:
            outer = self
            self.canary = canary
            self.sentinels: List[str] = []

            class Handler(BaseHTTPRequestHandler):
                timeout = 30

                def log_message(self, *args: Any) -> None:
                    pass

                def do_GET(self) -> None:  # noqa: N802
                    path = self.path.split("?")[0]
                    if path.startswith("/s/"):
                        outer.sentinels.append(path)
                    if path.startswith("/s/"):
                        body, kind = b"ok", "text/plain"
                    elif path == "/rtc":
                        body, kind = ("<!doctype html><meta charset=utf-8><title>rtc</title><img src='%s' alt=''>" % outer.canary).encode(), "text/html; charset=utf-8"
                    else:
                        body, kind = b"<!doctype html><title>blank</title>", "text/html; charset=utf-8"
                    self.send_response(200)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(body)

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            self._server.daemon_threads = True
            self.port: int = self._server.server_address[1]
            threading.Thread(target=self._server.serve_forever, daemon=True).start()

        def close(self) -> None:
            self._server.shutdown()
            self._server.server_close()

    return LabGateway, HostTurn, PageSite


JOURNEY_A, JOURNEY_O = "journey-a.test", "journey-o.test"
PAGE_NAME, H1_NAME, H2_NAME, H3_NAME = "page.lab.test", "h1.lab.test", "h2.lab.test", "h3.lab.test"
STUN_URL = "stun:198.51.100.5:19302"
TURN_URL = "turn:198.51.100.7:3478?transport=udp"
#: The TURN server of ``TURN_URL`` as the gateway names the target of a datagram (a test holds it equal to ``tests/_turn_chain.py``).
TURN_TARGET = "198.51.100.7:3478"
#: The user name the probe gives the TURN server (the lab's server takes any: the key is made from it and the password of ``tests/_turn_chain.py``, which the walk passes as the credential).
TURN_USERNAME = "lab"
#: The probe of the WebRTC page: one STUN and one TURN server by address (the relay answers both; the TURN's user name and credential are its arguments, never written here), a data channel, and the page waits for the end of the gather (the
#: timer is the safety net of a gather that never ends, not a measure of it).
RTC_JS = r"""async (args) => {
  const [stunUrl, turnUrl, username, credential] = args;
  const T = {start: performance.now(), offer: null, local: null, candidates: [], errors: [], gathered: null, closing: null, closed: null};
  const pc = new RTCPeerConnection({iceServers: [{urls: [stunUrl]}, {urls: [turnUrl], username, credential}]});
  pc.createDataChannel('');
  const cands = [], errors = [];
  pc.addEventListener('icecandidate', e => {
    if (e.candidate && e.candidate.candidate) cands.push(e.candidate.candidate);
    T.candidates.push({t: performance.now(), type: e.candidate ? (e.candidate.type || null) : 'end'});
  });
  pc.addEventListener('icecandidateerror', e => {
    errors.push({code: e.errorCode, url: e.url});
    T.errors.push({t: performance.now(), code: e.errorCode, url: e.url});
  });
  const offer = await pc.createOffer();
  T.offer = performance.now();
  await pc.setLocalDescription(offer);
  T.local = performance.now();
  await new Promise(resolve => {
    const timer = setTimeout(resolve, 30000);
    const done = () => { clearTimeout(timer); if (T.gathered === null) T.gathered = performance.now(); resolve(); };
    if (pc.iceGatheringState === 'complete') done();
    pc.addEventListener('icegatheringstatechange', () => { if (pc.iceGatheringState === 'complete') done(); });
  });
  const sdp = (pc.localDescription && pc.localDescription.sdp) || '';
  const gathering = pc.iceGatheringState;
  T.closing = performance.now();
  try { pc.close(); } catch (e) {}
  T.closed = performance.now();
  return {candidates: cands, errors, sdp, gathering, times: T};
}"""
FETCH_JS = r"""async () => {
  await (await fetch('/api?x=1', {cache: 'no-store'})).text();
  await (await fetch('/api', {method: 'POST', headers: {'content-type': 'application/json', 'x-lab': '1'}, body: JSON.stringify({a: 1})})).text();
  await (await fetch('/api?high=1', {cache: 'no-store', priority: 'high'})).text();
  await (await fetch('/api?low=1', {cache: 'no-store', priority: 'low'})).text();
  return 1;
}"""
NAV_JS = "() => performance.getEntriesByType('navigation')[0].nextHopProtocol"


def lab_prefs() -> Dict[str, Any]:
    """The lab's prefs on top of the core's declaration (the same as the DoH suite and the HTTP/3 suite declare): loopback goes through the proxy, the DoH is the fake
    one, the answers of the lab are addresses of this host (RFC 1918 on a runner), and a self-signed server may be spoken HTTP/3 to."""
    from _doh_servers import DOH_PROVIDER_PREFS

    return {"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "", **DOH_PROVIDER_PREFS,
            "media.peerconnection.ice.obfuscate_host_addresses": True, "network.trr.allow-rfc1918": True,
            "network.http.http3.disable_when_third_party_roots_found": False}


# ---------------------------------------------------------------------------------------------------------------------------------
#  Who opens a connection of the lab: the Python of the core and the wrapper (this process), or a process of the engine
# ---------------------------------------------------------------------------------------------------------------------------------
def browser_kind(cmd: List[str]) -> str:
    """What an engine process is, from its command line: ``parent``, the kind of a ``-contentproc`` (the last argument: ``socket``, ``tab``, ``rdd``, ``utility``...), or
    ``backgroundtask:<name>`` (the pingsender of the shutdown). A child of the fork server on Linux has its command line as one string, the rewritten title of the
    process, with the rest of the old area as empty entries."""
    cmd = [a for a in cmd if a]
    if len(cmd) == 1 and " -" in cmd[0]:
        cmd = cmd[0].split()
    if "--backgroundtask" in cmd or "-backgroundtask" in cmd:
        flag = "--backgroundtask" if "--backgroundtask" in cmd else "-backgroundtask"
        i = cmd.index(flag)
        return "backgroundtask:" + (cmd[i + 1] if i + 1 < len(cmd) else "?")
    if "-contentproc" in cmd:
        return cmd[-1].strip('"').lower() if cmd else "?"
    return "parent"


def classify_pid(pid: Optional[int], python_pid: Optional[int] = None, process: Optional[Callable[[int], Any]] = None) -> str:
    """``core`` for the Python process that runs the lab (it is the one that imports the core and the wrapper, and makes the core's own requests at launch), ``browser:<kind>`` for
    a process of the engine, ``other:<name>`` for anything else, ``unknown`` when the process was not found. The engine is told by its EXECUTABLE: on Linux ``name()`` of a
    child of the fork server is the name of its thread ("Socket Process"), and only when the executable cannot be read does the name decide."""
    if pid is None:
        return "unknown"
    if pid == (os.getpid() if python_pid is None else python_pid):
        return "core"
    try:
        if process is None:
            import psutil

            process = psutil.Process
        proc = process(pid)
        name = os.path.splitext(proc.name().lower())[0]
        try:
            program = os.path.splitext(proc.exe().replace("\\", "/").rsplit("/", 1)[-1].lower())[0]
        except Exception:  # noqa: BLE001 - the executable may not be readable
            program = ""
        if (program or name).startswith(("firefox", "invisible")):
            return "browser:" + browser_kind([str(a) for a in proc.cmdline()])
        return "other:" + name
    except Exception:  # noqa: BLE001 - a process that is gone, or one that may not be read
        return "unknown"


def pid_of_client(source_port: int, gateway_port: int, connections: Optional[Callable[[], list]] = None) -> Optional[int]:
    """The pid that owns the client end of a connection to the gateway: the TCP connection whose local port is ``source_port`` (what the gateway sees as the port of its client)
    and whose remote port is the gateway's. Linux and Windows both give it with ``psutil.net_connections``; the pid is there while the client holds its end (a closed end stays in the table with no pid), so the gateway looks
    before it answers the greeting."""
    if connections is None:
        import psutil

        connections = lambda: psutil.net_connections("tcp")  # noqa: E731
    try:
        for c in connections():
            if c.laddr and c.raddr and c.laddr.port == source_port and c.raddr.port == gateway_port:
                return c.pid
    except Exception:  # noqa: BLE001 - a table that cannot be read says nothing
        return None
    return None


class PortCollision(RuntimeError):
    """Two servers of one lab got the same port number (on different addresses, which the system allows)."""


def open_lab(**options: Any) -> "Lab":
    """A :class:`Lab` none of whose servers shares a port number with another: a lab where two do is closed and made again (a port is normalised into the ROLE of its server, and a
    number two roles share would read as the one that registered last, in some runs and not in others: A/A run 44982522362, seed 4 on Linux, where the port of the origin O and
    that of the HTTP/3 server were the same number and 667 leaves read ``journey-o.test:h3`` in one run)."""
    for _ in range(MAX_LAB_TRIES):
        try:
            return Lab(**options)
        except PortCollision:
            continue
    raise RuntimeError("%d labs in a row had two servers on the same port number" % MAX_LAB_TRIES)


class LabTrust:
    """What makes the engine trust the lab's DoH, ONE per process (``lab_trust``): a lab CA, the leaf of the DoH it signs, and, for each engine binary, the profile model whose NSS database
    has the root of that CA (made once, by the engine's own xpcshell: ``_lab_pki.add_ca_to_profile``). A launch gets its profile's database from that model (``launch``); a lab gets the leaf."""

    def __init__(self) -> None:
        import _lab_pki
        from _doh_servers import DOH_HOST

        self.directory = Path(tempfile.mkdtemp(prefix="ab-network-trust-"))
        atexit.register(shutil.rmtree, str(self.directory), True)
        self.ca = _lab_pki.LabCa(self.directory, "ab network lab CA")
        #: (certificate, key) of the DoH: the name the engine's TRR uri carries and the address of the server, no OCSP.
        self.doh_leaf = self.ca.leaf("doh", [DOH_HOST], ["127.0.0.1"], None)
        self._models: Dict[str, Path] = {}
        self._lock = threading.Lock()

    def model_for(self, binary: str) -> Path:
        """The profile model of ``binary`` (its resolved path): the directory ``add_ca_to_profile`` made once, with the NSS database that trusts the CA. A model with no ``cert9.db`` is a
        ``RuntimeError`` with the evidence the xpcshell gave; those lines are printed once per binary."""
        import _lab_pki

        key = str(Path(binary).resolve())
        with self._lock:
            if key not in self._models:
                model, work = (self.directory / ("%s-%d" % (kind, len(self._models))) for kind in ("model", "work"))
                evidence = _lab_pki.add_ca_to_profile(key, model, self.ca.ca_b64, work)
                if not (model / "cert9.db").is_file():
                    raise RuntimeError("the engine's xpcshell wrote no cert9.db in the model profile of %s:\n  %s" % (key, "\n  ".join(evidence)))
                print("the lab CA is in the profile model of %s:\n  %s" % (Path(key).name, "\n  ".join(evidence)))
                sys.stdout.flush()
                self._models[key] = model
            return self._models[key]


_LAB_TRUST: Optional[LabTrust] = None
_LAB_TRUST_LOCK = threading.Lock()


def lab_trust() -> LabTrust:
    """The one :class:`LabTrust` of this process, made when it is first needed."""
    global _LAB_TRUST
    with _LAB_TRUST_LOCK:
        if _LAB_TRUST is None:
            _LAB_TRUST = LabTrust()
        return _LAB_TRUST


class Lab:
    """Everything the lab is, for ONE launch of the browser: the fake DoH, the gateway, the witness, the servers that write down what they are sent, and the
    recorder that says which stage of the run each thing belongs to. ``journey`` adds the P4 site behind its tees, ``wire`` the HTTPS and HTTP/3 servers.

    The DoH serves the leaf of ``lab_trust()`` and answers the questions of the connectivity check (``CONNECTIVITY_ANSWERS``) as a real network does. ``trusted_profiles`` are the profiles
    of the launches that got the CA (``launch``)."""

    def __init__(self, *, journey: bool = False, wire: bool = False, host: Optional[str] = None, attribute_in: Tuple[str, ...] = ("launch",)) -> None:
        from _doh_servers import FakeDoh
        from _lab_egress import LAB_EGRESS_IP
        from _witness import Witness

        gateway_class, turn_class, page_class = make_lab_classes()
        self.host = host or host_address()
        self.exit_ip = LAB_EGRESS_IP
        self.rec = Recorder()
        self.roles: Dict[int, str] = {}
        self.collisions: List[Tuple[int, str, str]] = []
        self.norm = Normalizer(self.roles)
        #: What the WebRTC walk measured about itself (``walk_webrtc``), for ``webrtc_evidence``: never a leaf.
        self.webrtc: Dict[str, Any] = {}
        self._closers: List[Callable[[], None]] = []
        self.h1 = self.h2 = self.h3 = None
        self.origin_a = self.origin_o = ""
        zone = {PAGE_NAME: "127.0.0.1"}
        if journey:
            zone.update({JOURNEY_A: "127.0.0.1", JOURNEY_O: "127.0.0.1"})
        if wire:
            zone.update({H1_NAME: self.host, H2_NAME: self.host, H3_NAME: self.host})
        doh_leaf = lab_trust().doh_leaf
        self.doh = FakeDoh(zone)
        self.doh.use_certificate(*doh_leaf)
        self.doh.records.update(CONNECTIVITY_ANSWERS)
        self.trusted_profiles: List[Path] = []
        self._closers.append(self.doh.close)
        self.rec.attach("doh", self.doh.queries)
        self.rec.attach("doh_connections", self.doh.question_connections)
        self.witness = Witness(self.host)
        self._closers.append(self.witness.close)
        self._claim(self.witness.port, "witness")
        self.turn = turn_class(self.host)
        self.turn.clock = self.rec.now
        self._closers.append(self.turn.close)
        self.gateway = gateway_class(self.rec, self.doh, self.turn, self.host, self.exit_ip)
        self.gateway.attribute_in = attribute_in
        self._closers.append(self.gateway.close)
        self.site = page_class("http://%s:%d/c.png" % (self.host, self.witness.port))
        self._closers.append(self.site.close)
        self._tee(self.site.port, "page")
        if journey:
            self._start_journey()
        if wire:
            self._start_wire()
        if self.collisions:
            self.close()
            raise PortCollision(", ".join("%d: %s and %s" % c for c in self.collisions))

    def _claim(self, port: int, role: str) -> None:
        """Gives ``port`` the role of the server that holds it, and remembers a number that already belongs to another role."""
        if port in self.roles and self.roles[port] != role:
            self.collisions.append((port, self.roles[port], role))
        self.roles[port] = role

    def _tee(self, port: int, role: str) -> None:
        tee = RawTee(self.rec, port, role)
        self._closers.append(tee.close)
        self._claim(port, role)
        self.gateway.reroute[port] = tee.port

    def _start_journey(self) -> None:
        from fakeweb import journey_site

        self.origin_a, self.origin_o, stop = journey_site.start((0, 0), public_host=JOURNEY_A, other_host=JOURNEY_O)
        self._closers.append(stop)
        self._tee(int(self.origin_a.rsplit(":", 1)[1]), "A")
        self._tee(int(self.origin_o.rsplit(":", 1)[1]), "O")
        state = journey_site.STATE
        original = state.set_step

        def set_step(n: int) -> None:      # the walk reaches step n: everything that arrives from now on belongs to it
            self.rec.set_phase("journey.%02d" % n)
            original(n)

        state.set_step = set_step
        self._closers.append(lambda: setattr(state, "set_step", original))      # a lab that is gone leaves the walk's step counter as it found it

    def _start_wire(self) -> None:
        from _wire_capture import WireServer

        phase = lambda: self.rec.phase  # noqa: E731
        # The HTTP/1.1 server ends each connection after its answer (``Connection: close``), so every request after the first rides a connection the browser opens when it already has the session
        # ticket the first answer carried: whether a resumed connection happens no longer follows how fast the pool opened a second connection while the first was still busy (A/A run
        # 45025164169, Linux: a resumed h1 connection on one seed of one run and on none of the five seeds of the other).
        self.h1 = WireServer(self.host, alpn=("http/1.1",), phase=phase, dns_names=(H1_NAME,), close_after_response=True)
        self.h2 = WireServer(self.host, alpn=("h2", "http/1.1"), phase=phase, dns_names=(H2_NAME,))
        self.h3 = WireServer(self.host, alpn=("h2", "http/1.1"), h3=True, phase=phase, dns_names=(H3_NAME,))
        for server, role in ((self.h1, "h1"), (self.h2, "h2"), (self.h3, "h3")):
            self._closers.append(server.close)
            self._claim(server.port, role)
            self.gateway.allowed_tcp.add((self.host, server.port))
        self.gateway.udp_allowed.add((self.host, self.h3.port))

    def close(self) -> None:
        for closer in reversed(self._closers):
            try:
                closer()
            except Exception:  # noqa: BLE001 - a server that is already closed is not a finding
                pass

    def __enter__(self) -> "Lab":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _first_line(exc: BaseException) -> str:
    text = str(exc).strip()
    return re.sub(r"\d+", "N", "%s: %s" % (type(exc).__name__, text.splitlines()[0] if text else ""))[:200]


def guarded(fn: Callable[[], Any]) -> Any:
    """What a phase returns; a phase that raises is ``{"error": ...}`` in the transcript (the A/A and the A/B say whether both sides raise), and the run goes on."""
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001
        return {"error": _first_line(exc)}


def asked_by_the_check(name: str, qtype: int) -> bool:
    """True of the DoH questions of the connectivity check of the engine (``CONNECTIVITY_QUESTIONS``: those (name, type) pairs and no other), which are the lab's and not the page's."""
    return (name, qtype) in CONNECTIVITY_QUESTIONS


#: The HTTPS question of the origin of a name of the lab: ``_<port>._https.<name>`` (the port of the lab in it is a number, FakeDoh lowercases the names).
HTTPS_ORIGIN = re.compile(r"^_\d+\._https\.(.+)$")


class Roads:
    """The roads of the DoH questions of ONE launch (THE BROWSER'S OWN ROAD in the docstring of this file), told from every question of it: ``page`` is the roads that carried at least one
    question for a name of the lab, ``check`` the roads that carried a pair of ``CONNECTIVITY_QUESTIONS``. A road is the browser's when no page asked on it AND the lab does not know that another
    process opened it (``opener``: the gateway's ``opener_of_connection``, which says who opened a connection in the stages it looked at: ``core``, ``other:<name>`` and ``unknown`` are not the
    browser's, ``browser:<kind>`` is, and None, a stage it did not look at, counts as before); a question with no road (``None``) is nobody's and stays counted."""

    def __init__(self, questions: List[Tuple[str, int, Optional[int]]], zone: Any, opener: Optional[Callable[[Optional[int]], Optional[str]]] = None) -> None:
        self.opener = opener or (lambda connection: None)
        self.zone = frozenset(zone)
        self.page = frozenset(c for name, _qtype, c in questions if c is not None and self.is_lab_name(name))
        self.check = frozenset(c for name, qtype, c in questions if c is not None and asked_by_the_check(name, qtype))

    def is_lab_name(self, name: str) -> bool:
        """True of a key of the zone of the lab's DoH, and of ``_<digits>._https.<key>``."""
        origin = HTTPS_ORIGIN.match(name)
        return name in self.zone or (origin is not None and origin.group(1) in self.zone)

    def of_the_browser(self, connection: Optional[int]) -> bool:
        """True of a question that travelled on the browser's road: it has a road, no page asked on it, and no other process is known to have opened it."""
        if connection is None or connection in self.page:
            return False
        opener = self.opener(connection)
        return opener is None or opener.startswith("browser:")

    def of_the_check(self, name: str, qtype: int, connection: Optional[int]) -> bool:
        """True of a question of the connectivity check: its pair is the check's and it travelled on the browser's road."""
        return asked_by_the_check(name, qtype) and self.of_the_browser(connection)

    def page_on_the_browser_road(self) -> frozenset:
        """The roads that carried a pair of the check and a name of the lab: a page asked on the road of the check."""
        return self.page & self.check


def launch_questions(lab: Lab) -> List[Tuple[Any, Optional[int]]]:
    """Every DoH question of the whole launch with the road that carried it: ``(question, connection)``, in the order they arrived. ``question_connections`` grows with ``queries`` under the
    lock of the DoH, so the road of a question is read at the position the question has in ``lab.doh.queries``; a question that has no entry there has no road."""
    queries = list(lab.doh.queries)
    connections = list(getattr(lab.doh, "question_connections", []))
    return [(q, connections[i][2] if i < len(connections) else None) for i, q in enumerate(queries)]


def roads_of(lab: Lab) -> Roads:
    """The roads of the whole launch, from ``lab.doh.question_connections``, the zone ``lab.doh.names`` and the openers the gateway found: ONE classification, used by every summary of the launch."""
    gateway = getattr(lab, "gateway", None)
    return Roads(list(getattr(lab.doh, "question_connections", [])), getattr(lab.doh, "names", {}), gateway.opener_of_connection if gateway is not None else None)


def stage_questions(lab: Lab, phase: str) -> List[Tuple[Any, Optional[int]]]:
    """The DoH questions of a stage and the stages under it, each with the road that carried it. The stage is cut from ``queries`` alone; the road is read from the GLOBAL position of the question in
    ``lab.doh.queries`` (by identity), never by cutting ``question_connections`` with the same marks: a change of stage that falls between the two appends of the DoH would put every later road of the
    stage one position off. A question outside the lists has no road and stays counted."""
    position = {id(q): i for i, q in enumerate(list(lab.doh.queries))}
    connections = list(getattr(lab.doh, "question_connections", []))
    out: List[Tuple[Any, Optional[int]]] = []
    for q in lab.rec.slice("doh", phase):
        i = position.get(id(q))
        out.append((q, connections[i][2] if i is not None and i < len(connections) else None))
    return out


def counted_questions(lab: Lab, phase: str) -> List[Tuple[Any, Optional[int]]]:
    """The questions of a stage that are counted in it: all but those of the browser's road."""
    roads = roads_of(lab)
    return [(q, c) for q, c in stage_questions(lab, phase) if not roads.of_the_browser(c)]


def connectivity_summary(lab: Lab) -> List[List[Any]]:
    """The questions of the connectivity check the lab's DoH saw in the whole launch on the browser's roads, as the sorted, distinct [name, type] pairs: the check is the engine's own traffic, so it is compared
    as a set per launch (``lab/connectivity``, ``idle/<c>/connectivity``) and is not counted in the stage where it happened to land. A pair of the check on the road of a page is that page's and stays counted."""
    roads = roads_of(lab)
    return [[name, qtype] for name, qtype in sorted({(q.name, q.qtype) for q, c in launch_questions(lab) if roads.of_the_check(q.name, q.qtype, c)})]


#: What each seed of this run saw of the DoH on the browser's own road, outside the leaves that are compared (``transcript["evidence"]["browser_dns"]``): ``{<seed>: {"lab": [...], "idle": {"c1": [...], "c2": [...]}}}``.
#: Recorded, never judged (THE BROWSER'S OWN ROAD in the docstring of this file).
BROWSER_DNS: Dict[str, Any] = {}


def road_report(lab: Lab) -> Dict[str, Any]:
    """What the roads of the WHOLE launch say, for the end of a launch: ``browser_dns``, the distinct [name, type] pairs (sorted, the pairs of the check left out) of the browser's roads, which are
    recorded and not compared; ``page_on_browser_road``, the questions for names of the lab on a road that also carried a pair of the check (a page asked on the browser's road), which must be empty."""
    roads = roads_of(lab)
    questions = launch_questions(lab)
    both = roads.page_on_the_browser_road()
    browser = {(lab.norm.text(q.name), q.qtype) for q, c in questions if roads.of_the_browser(c) and not asked_by_the_check(q.name, q.qtype)}
    page = {(lab.norm.text(q.name), q.qtype) for q, c in questions if c in both and roads.is_lab_name(q.name)}
    return {"browser_dns": [list(pair) for pair in sorted(browser)], "page_on_browser_road": [list(pair) for pair in sorted(page)]}


def phase_data(lab: Lab, phase: str, skip_connects: Callable[[str], bool] = lambda target: False,
               skip_udp: Callable[[Dict[str, Any]], bool] = lambda event: False) -> Dict[str, Any]:
    """What the lab saw in a stage and the stages under it: the CONNECTs, the DoH questions, the datagrams, the HTTP requests of the tees. Where the lab looked who opened an entry
    (``Lab(attribute_in=...)``), each summary says so: ``openers``. ``skip_connects`` leaves out the CONNECTs it is true of, ``skip_udp`` the datagrams (events) it is true of. The DoH questions of the browser's
    own road (the connectivity check among them: ``connectivity_summary``) are left out of ``dns``, and the openers stay aligned with the questions that remain."""
    counted = counted_questions(lab, phase)
    queries = [(q.name, q.qtype, q.via) for q, _c in counted]
    gateway = getattr(lab, "gateway", None)
    attributing = bool(gateway is not None and gateway.attribute_in)
    connects = [e for e in lab.rec.of(phase, "connect") if not skip_connects(e["target"])]
    return {"connects": connect_summary([e["target"] for e in connects], lab.norm, [e.get("opener") for e in connects]),
            "dns": dns_summary(queries, [gateway.opener_of_connection(c) for _q, c in counted] if attributing else None, lab.norm),
            "udp": udp_summary([e for e in lab.rec.of(phase, "udp") if not skip_udp(e)], lab.norm), "requests": request_summary(lab.rec.of(phase, "http"), lab.norm)}


def launch_data(lab: Lab) -> Dict[str, Any]:
    """The launch stage (everything before the first page of the walk): the CONNECTs and the DNS questions with the process that opened each, the datagrams and the requests.
    The CONNECTs to the DoH road are not in it: the engine opens one at start-up, and it lands in this stage or in the first step of the journey (A/A run 44960767715, Windows);
    they are counted with the journey's (:func:`journey_data`)."""
    import _doh_servers as ds

    doh = {"%s:%d" % target for target in ds.DOH_TARGETS}
    return phase_data(lab, "launch", skip_connects=lambda target: target in doh)


def step_data(lab: Lab, phase: str) -> Dict[str, Any]:
    """What the lab saw in ONE step of the journey: the HTTP requests of the tees and the datagrams. Not the CONNECTs and not the DNS questions: the lab cuts the journey into
    steps at the moment the driver moves on, and what the browser does on its own (a connection it opens or closes, a name it asks again when the 30 s of an answer are over)
    lands in the step that happens to be current, a different one in each run (A/A run 44946411675: the same CONNECT to ``journey-o.test`` in step 09 of one run and step 12
    of the other). Those two are summarised over the whole journey instead (:func:`journey_data`). A request is the page's own act, driven by an event, and stays in its step."""
    data = phase_data(lab, phase)
    return {"requests": data["requests"], "udp": data["udp"]}


def journey_data(lab: Lab) -> Dict[str, Any]:
    """The CONNECTs and the DNS questions of the whole journey (every stage ``journey.*``): the destinations in the order they were first reached and the names in the order they
    were first asked, which the engine orders (a name is resolved before its first connection), and how many connections each destination got (a count is the pool's, see
    ci/ab-network-volatile.json). The questions of the browser's own road are not among the names (``connectivity_summary``, ``road_report``)."""
    queries = [(q.name, q.qtype, q.via) for q, _c in counted_questions(lab, "journey")]
    # The CONNECTs of the launch stage too: the connection to the DoH that the engine opens at start-up lands before the journey or in its first step (A/A run 44960767715,
    # Windows: one CONNECT in the launch stage of one run and none in the other).
    targets = [e["target"] for e in lab.rec.of("launch", "connect") + lab.rec.of("journey", "connect")]
    return {"connects": connect_summary(targets, lab.norm), "dns": dns_summary(queries, None, lab.norm)}


def wire_summary(server: Any, phase: str, norm: Normalizer) -> Dict[str, Any]:
    """The connections one capture server saw in a stage: the ClientHello, the HTTP/2 frames or the HTTP/1.1 heads, the QUIC parameters and HTTP/3 settings."""
    snapshot = server.snapshot()
    inside = lambda p: p == phase or p.startswith(phase + ".")  # noqa: E731
    connections = []
    for c in snapshot["connections"]:
        if not inside(c["phase"]):
            continue
        item: Dict[str, Any] = {"alpn": c["alpn"], "tls": c["tls"]}
        if "h2" in c:
            h2 = dict(c["h2"])
            h2["requests"] = [{k: v for k, v in r.items() if k not in ("answered", "written_t")} for r in h2["requests"]]
            item["h2"] = h2
        if "http1" in c:
            item["http1"] = [{"request_line": r["request_line"], "headers": r["headers"], "body_length": r["body_length"]} for r in c["http1"]]
        if "error" in c:
            item["error"] = re.sub(r"\d+", "N", c["error"])[:120]
        connections.append(item)
    quic = [{"alpn": q["alpn"], "transport_parameters": q["transport_parameters"], "h3_settings": q["h3_settings"],
             "requests": [{"pseudo_order": r["pseudo_order"], "header_names": r["header_names"], "headers": r["headers"]} for r in q["requests"]]}
            for q in snapshot["quic"] if inside(q["phase"])]
    return norm.walk({"connections": connections, "quic": quic})


#: What HTTP/2 and HTTP/3 each add to a request on their own (Firefox: ``te: trailers`` over HTTP/2, ``alt-used: <origin>`` over HTTP/3, before the referer).
TRANSPORT_HEADERS = ("te", "alt-used")


def _pseudo(headers: List[List[str]]) -> Tuple[Dict[str, str], List[List[str]]]:
    """The pseudo-headers of a request as a dict (their ORDER is the connection's, see :func:`fold_wire`) and the regular headers in the order they were written."""
    return ({n: v for n, v in headers if n.startswith(":")}, [[n, v] for n, v in headers if not n.startswith(":")])


def _without(value: Any, *names: str) -> Any:
    """``value`` (a JSON structure) without the keys ``names``, at any depth."""
    if isinstance(value, dict):
        return {k: _without(v, *names) for k, v in value.items() if k not in names}
    if isinstance(value, list):
        return [_without(v, *names) for v in value]
    return value


def _resumed(tls: Dict[str, Any]) -> bool:
    return "pre_shared_key" in (tls.get("extensions") or {})


def _frames_of_its_own(h2: Dict[str, Any]) -> List[str]:
    """The types of the frames a client sends before its first request, in order, without a SETTINGS(ACK) that is the LAST of them. The ACK answers the SETTINGS of the server, so it goes
    just before or just after the first HEADERS by when the request arrives, not by what the engine is: in study run 51466714894 (a page that preconnects and starts its request on an event
    of the server; Firefox retail direct, the engine behind SOCKS5) a request that starts on the preface with the server's SETTINGS not held, or on the ACK of the client, sends the ACK first in
    60 connections of 60 on every arm; with the SETTINGS held 5 ms in 0 of 60 (3 of 60 on the arm that gives the proxy the name) and held 50 ms in 0 of 60. No connection sent the ACK anywhere
    else before the request: an ACK in another place stays in the list. The ACK is also compared apart, by how many the client sends on the whole connection."""
    types = h2["frame_types_before_the_first_request"]
    if types and types[-1] == "SETTINGS" and "ACK" in h2["frame_flags_before_the_first_request"][-1]:
        return types[:-1]
    return types


def fold_wire(summary: Dict[str, Any], transport_race: bool = False) -> Dict[str, Any]:
    """What a capture server saw over a whole walk, as what the ENGINE decides and not as what the connection pool did.

    The engine decides what a connection says (the ClientHello, the ALPN, the HTTP/2 SETTINGS and the first WINDOW_UPDATE and PRIORITY frames, the QUIC transport parameters and
    HTTP/3 SETTINGS, the order of the pseudo-headers) and what a request says (its pseudo-headers, its headers in their order and with their values, its HTTP/2 priority, whether it
    ended the stream). The pool decides how many connections there are, which connection a request rides, which stream it gets, how many frames follow the first request, whether a
    connection is opened and never used (a pre-connect), and whether a resumed connection is opened beside the fresh one. A/A run 44960767715 (Linux: a second connection with no
    request, in the stage of the first visit in one run and of the second in the other, 212 leaves; Windows: the page's requests split 4 and 1 between HTTP/2 over TCP and HTTP/3 over
    QUIC in one run, 1 and 4 in the other, with the stream numbers, priorities and frame counts that follow, 280 leaves).

    So the summary of a role is: ``protocols``, the set of protocols that carried a request (h1, h2, h3), not how many requests each carried: an engine that stops using h3 where the
    published one did, or starts h1 where it did not, differs; ``connections``, the distinct fingerprints of the connections that carried at least one request, sorted;
    ``resumed_connections``, the same for the connections whose ClientHello resumes a session (a ``pre_shared_key``), with the number of tickets it offers left out; ``requests``,
    every request with how many times it was made, wherever it was made; ``errors``. Not kept: the number of connections, a connection that carried no request, the stream numbers,
    the frames after the first request. A connection whose ClientHello differs, or a request whose headers differ, is still a difference.

    ``transport_race`` is for the role whose page may be served over HTTP/2 or HTTP/3 (the Alt-Svc of the first answer makes the browser open QUIC, and which of the next requests
    are already on it is a race): the end of the stream and the priority of an HTTP/2 request are then kept for the requests of the page itself (``/?...``, which always opens the
    first connection) and not for the resources, which ride either transport; and the headers a transport adds on its own (``TRANSPORT_HEADERS``) are written once in the fingerprint of
    its connections (``transport_headers``) and not in each request, which is the same request over either (A/A run 44960767715, Windows: ``/wire.css`` with ``te: trailers`` over
    HTTP/2 in one run and with ``alt-used`` before the referer over HTTP/3 in the other)."""
    connections: Dict[str, Dict[str, Any]] = {}
    resumptions: Dict[str, Dict[str, Any]] = {}
    protocols: set = set()
    requests: collections.Counter = collections.Counter()
    shapes: Dict[str, Any] = {}
    errors = set()

    def keep(fingerprint: Dict[str, Any], pseudo_orders: set, carried: int, resumed: bool, protocol: str, marks: set = frozenset()) -> None:
        if not carried:
            return
        protocols.add(protocol)
        fingerprint = dict(fingerprint, pseudo_orders=sorted(list(o) for o in pseudo_orders))
        if transport_race:
            fingerprint["transport_headers"] = sorted(marks)
        if resumed:
            # the number of tickets a resumption offers is the pool's (which ticket was ready); what the ClientHello says around it is the engine's
            fingerprint["tls"] = _without(fingerprint["tls"], "identities")
        # the ECH GREASE AEAD is random per connection, fresh or resumed (ci/ab-network-volatile.json): it does not tell two fingerprints apart
        (resumptions if resumed else connections)[json.dumps(_without(fingerprint, "aead"), sort_keys=True)] = fingerprint

    def regular_headers(headers: List[List[str]], marks: set) -> List[List[str]]:
        """The regular headers of a request; in a race the ones a transport adds on its own (``te: trailers`` on HTTP/2, ``alt-used`` on HTTP/3) are the connection's, not the request's."""
        pseudo, regular = _pseudo(headers)
        if transport_race:
            marks.update("%s: %s" % (n, v) for n, v in regular if n in TRANSPORT_HEADERS)
            regular = [[n, v] for n, v in regular if n not in TRANSPORT_HEADERS]
        return regular

    def count(shape: Dict[str, Any]) -> None:
        key = json.dumps(shape, sort_keys=True)
        shapes[key] = shape
        requests[key] += 1

    for c in summary.get("connections") or []:
        if "error" in c:
            errors.add(c["error"])
        if "h2" in c:
            h2 = c["h2"]
            orders, marks = set(), set()
            priority = {p.get("stream"): {k: v for k, v in p.items() if k != "stream"} for p in h2.get("headers_priority") or []}
            for r in h2.get("requests") or []:
                pseudo, _regular = _pseudo(r["headers"])
                regular = regular_headers(r["headers"], marks)
                orders.add(tuple(r["pseudo_order"]))
                shape = dict(pseudo=dict(sorted(pseudo.items())), headers=regular)
                if not transport_race or pseudo.get(":path", "").startswith("/?"):
                    shape.update(end_stream=r.get("end_stream"), priority=priority.get(r.get("stream")))
                count(shape)
            frames = (h2.get("priority") or []) + (h2.get("priority_update") or [])
            fingerprint = {"transport": "tcp", "alpn": c["alpn"], "tls": c["tls"],
                           "h2": {"settings": h2.get("settings"), "frame_types_before_the_first_request": _frames_of_its_own(h2),
                                  "window_updates_before_the_first_request": h2.get("window_updates_before_the_first_request"),
                                  "settings_acks_sent_by_client": h2.get("settings_acks_sent_by_client"),
                                  "priority_frames": sorted(json.dumps(_without(f, "stream"), sort_keys=True) for f in frames)}}
            keep(fingerprint, orders, len(h2.get("requests") or []), _resumed(c["tls"]), "h2", marks)
        else:
            for r in c.get("http1") or []:
                count({"request_line": r["request_line"], "headers": r["headers"], "body_length": r["body_length"]})
            keep({"transport": "tcp", "alpn": c["alpn"], "tls": c["tls"]}, set(), len(c.get("http1") or []), _resumed(c["tls"]), "h1")
    for q in summary.get("quic") or []:
        orders, marks = set(), set()
        for r in q["requests"]:
            pseudo, _regular = _pseudo(r["headers"])
            regular = regular_headers(r["headers"], marks)
            orders.add(tuple(r["pseudo_order"]))
            count(dict(pseudo=dict(sorted(pseudo.items())), headers=regular))
        keep({"transport": "quic", "alpn": q["alpn"], "transport_parameters": q["transport_parameters"], "h3_settings": q["h3_settings"]}, orders, len(q["requests"]), False, "h3", marks)
    return {"protocols": sorted(protocols), "connections": [connections[k] for k in sorted(connections)],
            "resumed_connections": [resumptions[k] for k in sorted(resumptions)], "requests": [dict(shapes[k], count=requests[k]) for k in sorted(requests)], "errors": sorted(errors)}


class Trusting:
    """A browser whose every new context accepts the certificates of the lab's own HTTPS servers (``ignore_https_errors``), which are self-signed. The certificate of the lab's DoH is not
    one of those: the lab CA signs it and the profile of the launch trusts that CA (``launch``), so the lookups of the parent process and of every context reach the DoH with or without the
    exception (THE CONNECTIVITY CHECK in the docstring of this file). The journey makes its contexts with ``new_context()``."""

    def __init__(self, browser: Any) -> None:
        self._browser = browser

    def new_context(self, **options: Any) -> Any:
        return self._browser.new_context(**dict(options, ignore_https_errors=True))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._browser, name)


class TrustedSession:
    """The session of a launch, which says at its entry whether the lab CA reached the profile: the writer of the wrapper (``write_user_js``) is called once per launch, and a session that
    never called it has a profile that does not trust the DoH, which is a failure of the lab and not a finding about the engine. Everything else is the session's."""

    def __init__(self, session: Any, lab: Lab) -> None:
        self._session = session
        self._lab = lab

    def __enter__(self) -> Any:
        entered = self._session.__enter__()
        if not self._lab.trusted_profiles:
            self._session.__exit__(None, None, None)
            raise RuntimeError("the launch wrote no profile through write_user_js of the wrapper: the lab CA is not in its profile, and the engine would not trust the DoH of the lab")
        return entered

    def __exit__(self, *exc: Any) -> Any:
        return self._session.__exit__(*exc)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


def launch(binary: str, seed: int, lab: Lab, patch: Any) -> Any:
    """The browser of a launch behind the gateway of ``lab``, as the realness suite launches it (the exit is declared, nothing asks the internet). The caller names the launch
    for the probe that sees how its parent ends (``crash.mark``: ``main``, ``idle-c1``, ``exit-pings``).

    The profile trusts the lab CA before the engine starts: the wrapper writes it in ``write_user_js`` (``invisible_playwright._juggler.server``, once per launch, with the engine's binary), and
    the one this launch puts in its place calls the wrapper's own and then copies ``cert9.db`` (and ``key4.db``, when the model has it; never ``pkcs11.txt``) from the profile model of the
    binary (``LabTrust.model_for``). The profile is in ``lab.trusted_profiles``; the session that never writes one is a ``RuntimeError`` at its entry (``TrustedSession``). Nothing of the
    engine, the core or the wrapper is changed: the launch is the same, and the profile is the one a person who installed a root would have."""
    from invisible_core import _geo
    from invisible_playwright._juggler import server
    from _lab_pki import TRUST_DATABASE_FILES
    from _lab_egress import LAB_EGRESS_IP
    from _session_end import EndingPlaywright
    from _udp_line import egress_by_proxy, measure_servers

    model = lab_trust().model_for(binary)
    # The wrapper's own writer, never the one an earlier launch of this run put in its place (that one carries ``_lab_original``).
    real = getattr(server.write_user_js, "_lab_original", server.write_user_js)

    def write_user_js(profile: Any, prefs: Dict[str, Any], **options: Any) -> Any:
        written = real(profile, prefs, **options)
        for name in TRUST_DATABASE_FILES:
            if (model / name).is_file():
                shutil.copyfile(model / name, Path(profile) / name)
            elif name == "cert9.db":
                raise RuntimeError("the profile model %s has no cert9.db" % model)
        lab.trusted_profiles.append(Path(profile))
        return written

    write_user_js._lab_original = real  # type: ignore[attr-defined]
    patch.setattr(server, "write_user_js", write_user_js)
    patch.setattr(_geo, "_http_get", egress_by_proxy(lab.gateway, direct=LAB_EGRESS_IP))
    session = EndingPlaywright(seed=seed, headless=True, binary_path=binary, proxy=lab.gateway.proxy, udp_stun_servers=measure_servers(lab.gateway), extra_prefs=lab_prefs())
    if getattr(session, "_profile_dir", None) is not None:
        session.__exit__(None, None, None)
        raise RuntimeError("the session has a profile folder of its own (launch_persistent_context, src/invisible_playwright/launcher.py): its pages would run in the default context, which is the browser's own "
                           "road of the DoH (THE BROWSER'S OWN ROAD in the docstring of this file), and the oracle would count the services of the browser as the page's. Launch without profile_dir")
    return TrustedSession(session, lab)


# --- the phases of the main launch -----------------------------------------------------------------------------------------------
def walk_journey(browser: Any, lab: Lab) -> Dict[str, Any]:
    from fakeweb import profile_p4

    lab.rec.set_phase("journey.00")
    records = profile_p4.drive(Trusting(browser), lab.origin_a, lab.origin_o, 1)
    lab.rec.set_phase("journey.end")
    steps: Dict[str, Any] = {}
    stage = {"%02d" % r["n"]: r for r in records}
    for key in ["00"] + sorted(stage) + ["end"]:
        step: Dict[str, Any] = step_data(lab, "journey.%s" % key)
        record = stage.get(key)
        if record is not None:
            step.update(name=record["name"], ok=record["ok"], idle=record["idle"], url=record["url"], title=record.get("title"), marker=record.get("marker"),
                        cookies=record.get("cookies"), history_length=record.get("history_length"), pages=record.get("pages"),
                        extra=lab.norm.walk(record.get("extra") or {}))
            hung = record.get("hung")      # a hung step has ok=True and idle=None: its message (many lines) is the error, in the form of ``guarded``: first line, digits as N
            if hung:
                step["error"] = re.sub(r"\d+", "N", str(hung).splitlines()[0])[:200]
            elif not record["ok"]:
                step["error"] = re.sub(r"\d+", "N", record["error"] or "")[:200]
        steps[key] = step
    return dict(journey_data(lab), steps=steps)


#: How a visit and a walk are named in the error of a visit that cannot be left. In words, because ``guarded`` writes the first line of an error with every digit as ``N`` (a run's own numbers
#: must not tell two runs apart): "v1" and "v2", "h1" and "h2" would come out the same.
ORDINALS = ("first", "second", "third", "fourth", "fifth")
WALK_NAMES = {"h1": "HTTP one", "h2": "HTTP two", "h3": "HTTP three"}


def visit_name(which: str, visit: int) -> str:
    return "the %s visit of the %s walk" % (ORDINALS[visit - 1], WALK_NAMES[which])


class VisitNotSettled(Exception):
    """A visit of the HTTPS or HTTP/3 walk reached its guard before it could be left (``settle_visit``). The first line names the visit and the wait that did not end, and nothing
    that changes from run to run, so that two runs that stop at the same place say the same words."""


class QuicNotOpened(Exception):
    """The HTTP/3 walk cannot go on because QUIC does not open (``await_quic``): the gateway dropped the datagrams the browser sent to the HTTP/3 site (a destination the lab does not carry over
    UDP), or the guard ran out with no connection at the lab's QUIC server. The first line says which, in words with no digit (``guarded`` keeps that line, every digit as ``N``)."""


def _datagrams_to_the_site(lab: Lab) -> List[Dict[str, Any]]:
    """The datagrams of the HTTP/3 stages whose destination is the port of the HTTP/3 site: what the gateway was asked to carry to it."""
    return [e for e in lab.rec.of("h3", "udp") if str(e.get("target", "")).rpartition(":")[2] == str(lab.h3.port)]


def _dropped_on_the_way_to_the_site(lab: Lab) -> List[Dict[str, Any]]:
    """The datagrams to the HTTP/3 site that the gateway dropped: ``_route`` carries only what is in ``udp_allowed`` and drops the rest in silence."""
    gateway = getattr(lab, "gateway", None)
    if gateway is None:
        return []
    allowed = gateway.udp_allowed
    return [e for e in _datagrams_to_the_site(lab) if (e["target"].rpartition(":")[0], lab.h3.port) not in allowed]


def await_quic(lab: Lab, protocols: List[str], pump: Callable[[], Any], guard_ms: int) -> None:
    """Returns when the QUIC server of the lab has seen a connection. ``protocols`` are the visits of the walk so far with the one being waited for last (the ``nextHopProtocol`` of each).

    The end of the wait is decided by events: (a) a connection at the QUIC server, the walk goes on; (b) a datagram of the HTTP/3 stages that the gateway dropped on its way to the HTTP/3 site,
    :class:`QuicNotOpened` at once (waiting longer cannot change what the gateway does). The guard (``guard_ms``) is only the net under a hang: when it runs out the walk is red as blocked,
    and the message says whether the browser sent nothing or the gateway carried datagrams the server did not take. The whole message is written to stderr before it is raised, so the log of the job keeps the lines
    ``guarded`` leaves out."""
    from _waits import wait_until

    guard_s = guard_ms / 1000
    wait_until(lambda: bool(lab.h3.quic) or bool(_dropped_on_the_way_to_the_site(lab)), guard_s, pump)
    if lab.h3.quic:
        return
    sent: Dict[str, int] = collections.Counter(e["target"] for e in lab.rec.of("h3", "udp"))
    detail = "visits done (nextHopProtocol): %s\ndatagrams of the gateway in the HTTP/3 stages, by target: %s\nTLS connections at the HTTP/3 server: %d; QUIC connections: %d" % (
        ", ".join("%d %s" % (i, p) for i, p in enumerate(protocols, 1)), dict(sorted(sent.items())) or "none",
        len(getattr(lab.h3, "connections", [])), len(lab.h3.quic))
    if _dropped_on_the_way_to_the_site(lab):
        head = "%s: the gateway dropped its datagrams to the HTTP three site, which is not a destination the lab carries over UDP" % visit_name("h3", len(protocols))
    elif not _datagrams_to_the_site(lab):
        head = "the HTTP three walk is blocked: the browser sent no datagram to the HTTP three site and the lab saw no QUIC connection within %g s (guard)" % guard_s
    else:
        head = "the HTTP three walk is blocked: the gateway carried datagrams to the HTTP three site and its QUIC server saw no connection within %g s (guard)" % guard_s
    message = "%s\n%s" % (head, detail)
    print("QuicNotOpened: " + message, file=sys.stderr)
    raise QuicNotOpened(message)


def settle_visit(page: Any, server: Any, visit: str, pump: Callable[[], Any], guard_ms: int = LEAVE_GUARD_MS) -> None:
    """The one point from which a visit of the HTTPS and HTTP/3 walks is left: before the next ``goto``, the snapshot of the wire and the close of the context.

    (1) The favicon of the page's ORIGIN (``server``: one server is one origin) has been asked for AND served in full by the lab in this launch (``server.answered_at``: the request
    arrived and its answer was written to the last byte). A second visit of the same origin finds that already true and waits for nothing: the browser asks once per origin of a launch.
    (2) THEN the page reaches ``networkidle``: no request for 500 ms after the last answer, so after the favicon's too.
    Each wait has the guard; one that reaches it raises :class:`VisitNotSettled`, which says the visit (``visit_name``) and which of the two is missing (the walk's ``guarded`` makes it an ``error`` leaf
    of the transcript, red), and the walk does not go on in silence.

    Why. A/A run 45189518824 (e2e, Linux): ``seeds/0/h3/wire/requests/*`` red, the second visit (``?v=2``) of the HTTP/3 page asked for ``/favicon.ico`` in the first run and not in the
    second. 14 transcripts of the day (runs 45118341246, 45121964904 Linux and Windows, 45153612447 Linux and Windows, 45176061220, 45189518824): Firefox asks for the favicon of an
    origin once per launch; in the journey only on the FIRST page of each origin (steps 01 and 10: 140 launches of 140 asked at both), on no page of the other steps (0 of 980) and on
    the last page of the walk (0 of 70). In ``walk_h3`` and ``walk_https`` (h1, h2) ``?v=1`` always asks; ``?v=2``, same origin, did not in 59 launches of 60 over HTTP/3 and in 60 of 60 over h1
    and h2. The one that did ask was the second one: NOT PROVED, the hypothesis is a race: the ``goto`` of ``?v=2`` leaves before the browser has recorded the result of the favicon
    of ``?v=1``, and a favicon that is still in flight is asked for again. If a red falls again with this wait in place the measure to make is, from ``wire_evidence`` (``h3`` and
    ``https``: ``t`` the arrival and ``written`` the end of the answer, seconds from the start of each server), the moment the answer to the favicon of ``?v=1`` was written against the
    moment the ``goto`` of ``?v=2`` began (the ``t`` of its first request): written before it = the hypothesis is wrong and the cause is elsewhere."""
    from _waits import wait_until

    guard_s = guard_ms / 1000
    if server.answered_at(FAVICON) is None and not wait_until(lambda: server.answered_at(FAVICON) is not None, guard_s, pump):
        raise VisitNotSettled("%s: the favicon of its origin was not served in full by the lab within %g s (guard)" % (visit, guard_s))
    try:
        page.wait_for_load_state("networkidle", timeout=guard_ms)
    except Exception as exc:  # noqa: BLE001 - the client's own timeout, or a page that is gone: both mean the visit cannot be left
        raise VisitNotSettled("%s: networkidle was not reached within %g s (guard): %s" % (visit, guard_s, _first_line(exc))) from exc


def walk_https(browser: Any, lab: Lab, which: str, server: Any, name: str, guard_ms: int = LEAVE_GUARD_MS) -> Dict[str, Any]:
    context = browser.new_context(ignore_https_errors=True)
    try:
        page = context.new_page()
        pump = lambda: page.wait_for_timeout(100)  # noqa: E731
        out: Dict[str, Any] = {}
        for visit in (1, 2):
            phase = "https.%s.v%d" % (which, visit)
            lab.rec.set_phase(phase)
            page.goto("https://%s:%d/?v=%d" % (name, server.port, visit), wait_until="load", timeout=60000)
            page.evaluate(FETCH_JS)
            settle_visit(page, server, visit_name(which, visit), pump, guard_ms)      # before the next visit enters its stage: the favicon of this one is this stage's
            out["v%d" % visit] = {"dns": phase_data(lab, phase)["dns"]}
        out["wire"] = fold_wire(wire_summary(server, "https.%s" % which, lab.norm))     # the whole walk, read once it is over: see fold_wire
        return out
    finally:
        context.close()


def walk_h3(browser: Any, lab: Lab, guard_ms: int = LEAVE_GUARD_MS) -> Dict[str, Any]:
    """The HTTP/3 walk: visits of the HTTP/3 page until one is read over HTTP/3 (or ``H3_VISITS`` are done). Each visit waits for the QUIC server of the lab to see a connection (``await_quic``): the
    Alt-Svc of the answer makes the browser open it. How the wait ends is decided by events, never by a clock: a connection lets the walk go on, a datagram the gateway dropped on the way to
    the site is an ``error`` at once, and the guard (``guard_ms``) gives only a red "blocked", declared as such: never a walk that ends shorter because QUIC did not come, and never "no QUIC"
    as an outcome of the transcript."""
    context = browser.new_context(ignore_https_errors=True)
    try:
        page = context.new_page()
        pump = lambda: page.wait_for_timeout(100)  # noqa: E731
        out: Dict[str, Any] = {"visits": [], "quic_seen": False}
        for visit in range(1, H3_VISITS + 1):
            phase = "h3.v%d" % visit
            lab.rec.set_phase(phase)
            page.goto("https://%s:%d/?v=%d" % (H3_NAME, lab.h3.port, visit), wait_until="load", timeout=60000)
            protocol = page.evaluate(NAV_JS)
            await_quic(lab, out["visits"] + [protocol], pump, guard_ms)
            out["quic_seen"] = True
            settle_visit(page, lab.h3, visit_name("h3", visit), pump, guard_ms)      # the favicon rides h2 or QUIC: the server reads it on both
            out["visits"].append(protocol)
            out["v%d" % visit] = {"dns": phase_data(lab, phase)["dns"]}
            if protocol == "h3":
                break
        out["wire"] = fold_wire(wire_summary(lab.h3, "h3", lab.norm), transport_race=True)
        # The datagrams of the whole walk, not of each visit (the packets a visit leaves in flight arrive in the next visit's stage), and not their NUMBER: how many datagrams
        # QUIC sends follows its acknowledgements and timers. A/A run 44946411675, Linux: 12+8 and 13+7; run 44960767715: 23 and 22 on Linux, 16 and 25 on Windows.
        udp = phase_data(lab, "h3")["udp"]
        udp.pop("counts")
        out["udp"] = udp
        return out
    finally:
        context.close()


def walk_webrtc(browser: Any, lab: Lab) -> Dict[str, Any]:
    from _turn_chain import PASSWORD as TURN_PASSWORD      # the one the lab's TURN server signs its answers with: a browser with another finds every success invalid and makes no relay

    lab.rec.set_phase("webrtc")
    context = browser.new_context(ignore_https_errors=True)
    try:
        page = context.new_page()
        page.goto("http://%s:%d/rtc" % (PAGE_NAME, lab.site.port), wait_until="load", timeout=60000)
        lab.webrtc["evaluate"] = {"called": lab.rec.now()}
        result = page.evaluate(RTC_JS, [STUN_URL, TURN_URL, TURN_USERNAME, TURN_PASSWORD])
        lab.webrtc["evaluate"]["returned"] = lab.rec.now()
    finally:
        context.close()
    lab.rec.set_phase("webrtc.end")
    # What the page measured of itself goes to the evidence and to nothing that is compared: ``webrtc_summary`` reads the fields it always read.
    lab.webrtc["page"] = result.pop("times", None)
    # The TURN deallocation (a Refresh with LIFETIME 0) is one best-effort send at teardown, so it is evidence (``webrtc_evidence``) and no leaf. Source: dom/media/webrtc/transport/third_party/
    # nICEr/src/stun/turn_client_ctx.cpp:693-730, ``nr_turn_client_deallocate``: ONE request, no retransmission, sent while the TURN context is destroyed. It reaches the lab in some walks and
    # not in others for the same engine, so it is out of the datagrams counted for the TURN address (told by the mark the gateway wrote on it from its payload, not by when it came) and out
    # of the messages (told by the transaction id the lab's TURN server wrote for it, recorded before the request itself).
    ended = {tid.hex() for tid in lab.turn.deallocation_tids()}
    data = phase_data(lab, "webrtc", skip_udp=lambda event: event["target"] == TURN_TARGET and bool(event.get("deallocation")))
    lab.webrtc["counted"] = len(lab.rec.of("webrtc", "udp"))
    out = webrtc_summary(result, lab.exit_ip)
    marked = [e for e in lab.rec.of("webrtc", "udp") if e["target"] == TURN_TARGET and e.get("deallocation")]
    out.update(connects=data["connects"], dns=data["dns"], udp=data["udp"],
               turn={"messages": sorted({"0x%04x" % t for _when, tid, t, _credentials in lab.turn.requests if tid.hex() not in ended}), "allocated": bool(lab.turn.allocations),
                     "refused": len(lab.turn.refused), "deallocation": deallocation_facts(lab.turn, marked, closing_began(lab.webrtc["evaluate"]["called"], lab.webrtc["page"]))})
    return lab.norm.walk(out)


def closing_began(called: float, page: Optional[Dict[str, Any]]) -> Optional[float]:
    """The moment, on the recorder's clock, from which the page was closing its connection: the recorder's time at which the walk called the page (``evaluate.called``) plus the time the page
    measured from its start to its ``closing`` (``performance.now()`` in milliseconds, of the page's own clock: ``start`` and ``closing`` are both read there, so their difference is a length
    of time and needs no common origin). The script starts at or after the call, so this is never later than the real moment: a deallocation before it was surely sent before the close.
    None when the page did not return its times."""
    if not isinstance(page, dict) or page.get("start") is None or page.get("closing") is None:
        return None
    return called + (page["closing"] - page["start"]) / 1000.0


def deallocation_facts(turn: Any, marked: List[Dict[str, Any]], began_closing: Optional[float]) -> Dict[str, int]:
    """What the lab heard of deallocations that a walk must not have: ``repeated`` allocations that were ended by more than one transaction, ``unallocated`` deallocations from an address
    that has no allocation (both from the lab's TURN server), and ``early`` deallocation transactions that the gateway carried (``marked``, its events of them) before the page began closing
    (``began_closing``, :func:`closing_began`; unknown: none is early). ``repeated`` and ``unallocated`` are 0 in a healthy walk and ``turn_deallocation_problems`` says it when they are not;
    ``early`` is evidence only (the page's clock cannot order it, see ``turn_deallocation_problems``). None of them is compared."""
    ends: collections.Counter = collections.Counter()
    unallocated = 0
    for _ip, _port, _tid, _t, allocation in turn.deallocation_transactions():
        if allocation is None:
            unallocated += 1
        else:
            ends[allocation] += 1
    first: Dict[Any, float] = {}
    for event in marked:
        first.setdefault(event.get("tid"), event["t"])
    early = sum(1 for t in first.values() if began_closing is not None and t < began_closing)
    return {"repeated": sum(1 for n in ends.values() if n > 1), "unallocated": unallocated, "early": early}


def webrtc_evidence(lab: Lab) -> Dict[str, Any]:
    """The WebRTC walk of a seed as it happened, outside the leaves that are compared: every datagram the gateway routed in its stages (when, to whom, the message, the STUN transaction id,
    its stage, and whether it was already there when the summary of the walk was taken: ``counted``), the moments of the stages and of the page's call on the recorder's clock, and the
    page's own ``performance.now()`` at each step of the gather (``page``: the offer, each candidate with its type, each error with its code and url, the end of the gather, the close).
    It exists to tell two readings of a run that differs from itself apart: a close that cuts the retransmissions of the TURN server short at a variable point, and a retransmission of the
    first request whose answer came late."""
    info = getattr(lab, "webrtc", None) or {}
    began = lab.rec.phase_t.get("webrtc")
    counted = info.get("counted")
    datagrams = [{"t": e["t"], "phase": e["phase"], "target": e["target"], "message": e["message"], "tid": e.get("tid"), "counted": counted is None or i < counted}
                 for i, e in enumerate(lab.rec.of("webrtc", "udp"))]
    # The lab's TURN server: each request with what it carried and what it answered; the relay's datagrams back to the browser: the address each claims and the 5-tuple it goes to.
    exchanges = [e for e in getattr(getattr(lab, "turn", None), "exchanges", None) or [] if began is None or e["t"] >= began]
    returned = [{"t": e["t"], "phase": e["phase"], "claimed": e["claimed"], "to": e["to"], "relay": e["relay"], "message": e["message"], "tid": e.get("tid")} for e in lab.rec.of("webrtc", "udp_back")]
    # The deallocation (a Refresh with LIFETIME 0, sent once at teardown): whether the lab's TURN server heard it, and for each transaction when (the recorder's clock, from the exchange of
    # the same transaction id) and which. It is no leaf: the walk leaves it out of what it compares.
    heard = getattr(getattr(lab, "turn", None), "deallocation_transactions", None)
    when = {e["tid"]: e["t"] for e in reversed(exchanges)}
    records = [{"t": when.get(tid.hex()), "tid": tid.hex(), "src": "%s:%d" % (ip, port), "allocation": allocation} for ip, port, tid, _t, allocation in (heard() if heard else [])]
    return {"phase_t": {name: lab.rec.phase_t.get(name) for name in ("webrtc", "webrtc.end")}, "evaluate": info.get("evaluate"), "page": info.get("page"), "datagrams": datagrams,
            "turn": exchanges, "returned": returned, "send_errors": list(getattr(getattr(lab, "gateway", None), "send_errors", None) or []),
            "deallocation": {"seen": bool(records), "records": records}}


def direct_report(lab: Lab, watcher: Any, trap: Any) -> Dict[str, Any]:
    """Everything that reached the lab or the network around the proxy. Each list is empty on a browser that keeps its word; a watcher that never saw the
    browser is a list with that fact in it (a sink that sees nothing proves nothing)."""
    heard = lab.witness.heard()
    ports_kept = {lab.h3.port if lab.h3 else None, lab.witness.port}
    seen = []
    for c in watcher.direct:
        host, _sep, port = c.remote.rpartition(":")
        if c.protocol == "udp" and host == lab.host and int(port) not in ports_kept:
            continue          # the datagrams to the relay of the gateway are the road, not a leak
        seen.append(lab.norm.text("%s %s -> %s" % (c.protocol, os.path.splitext(c.process)[0].lower(), c.remote)))
    return {
        "witness_tcp": sorted({"tcp from " + ip for ip, _p in heard["tcp"]}), "witness_udp": sorted({"udp from " + ip for ip, _p, _n in heard["udp"]}),
        "watcher": sorted(set(seen)), "doh_direct": sorted({q.name for q in lab.doh.queries if q.via == "direct"}),
        "resolver_trap": sorted(trap.names()) if trap is not None else [],
        "blind": [] if watcher.watched_pids else ["the watcher never saw a browser process: it saw %s" % watcher.process_names],
    }


def start_trap() -> Any:
    """The resolver trap where it can run (Linux, root); None elsewhere, which the transcript says (``lab/resolver_trap_ran``)."""
    from _leaks import ResolverTrap

    if os.environ.get("AB_NETWORK_TRAP", "1") == "0" or not ResolverTrap.available:
        return None
    trap = ResolverTrap()
    try:
        trap.__enter__()
    except OSError:
        return None
    return trap


def run_main(binary: str, seed: int, patch: Any) -> Dict[str, Any]:
    """The journey, the HTTPS pages, the HTTP/3 page and the WebRTC page of one seed, in one browser behind one lab."""
    from _leaks import Watcher

    out: Dict[str, Any] = {}
    with open_lab(journey=True, wire=True) as lab:
        trap = start_trap()
        watcher = Watcher(match=("firefox", Path(binary).stem.lower())).start()
        try:
            begin_launch(seed, "main")
            session = launch(binary, seed, lab, patch)
            with session as browser:
                out["journey"] = guarded(lambda: walk_journey(browser, lab))
                out.update(glean_ready(session, seed, "main"))     # the journey opened its own pages: Glean is born; the rest of the work follows, then the close
                out["https"] = {"h2": guarded(lambda: walk_https(browser, lab, "h2", lab.h2, H2_NAME)),
                                "h1": guarded(lambda: walk_https(browser, lab, "h1", lab.h1, H1_NAME))}
                out["h3"] = guarded(lambda: walk_h3(browser, lab))
                out["webrtc"] = guarded(lambda: walk_webrtc(browser, lab))
                save_datareporting(session, seed, "main")
        finally:
            watcher.stop()
            if trap is not None:
                trap.__exit__(None, None, None)
        out["lab"] = {"direct": direct_report(lab, watcher, trap), "resolver_trap_ran": trap is not None,
                      "launch": lab.norm.walk(launch_data(lab)), "connectivity": connectivity_summary(lab)}
        roads = road_report(lab)
        out["lab"]["page_on_browser_road"] = roads["page_on_browser_road"]
        BROWSER_DNS.setdefault(str(seed), {})["lab"] = roads["browser_dns"]
        EVIDENCE[str(seed)] = guarded(lambda: wire_evidence(lab))
    return out


#: What each seed of this run saw, request by request, kept OUTSIDE the leaves that are compared (``transcript["evidence"]``, like ``exits``): the transcript folds a request into a count
#: and drops the connection it rode and the moment it arrived, which is what a run that differs from itself needs to be explained (A/A run 45025164169, Windows: a request of step 15
#: counted twice in one run and once in the other, and nothing in the transcript said which page sent it or when).
EVIDENCE: Dict[str, Any] = {}


def wire_evidence(lab: Lab) -> Dict[str, Any]:
    """The requests the tees of the journey saw (when, on which connection of the tee, in which stage, the line and the referer) and the connections of the HTTPS servers (when, in which
    stage, whether the ClientHello resumes a session, and for HTTP/1.1 the requests it carried with their moments). Times are seconds since the lab started."""
    journey = []
    for e in lab.rec.of("journey", "http"):
        referer = next((v for n, v in e["headers"] if n.lower() == "referer"), None)
        journey.append({"t": e["t"], "connection": e["connection"], "phase": e["phase"], "request": "%s %s%s" % (e["method"], e["role"], lab.norm.text(e["target"])),
                        "referer": lab.norm.text(referer) if referer else None})
    https: Dict[str, Any] = {}
    for role, server in (("h1", lab.h1), ("h2", lab.h2)):
        if server is None:
            continue
        connections = []
        for c in server.snapshot()["connections"]:
            item = {"id": c["id"], "t": c.get("t"), "phase": c["phase"], "alpn": c["alpn"], "resumed": _resumed(c["tls"] or {})}
            if "http1" in c:
                item["requests"] = [{"t": r.get("t"), "written": r.get("written_t"), "request": r["request_line"]} for r in c["http1"]]
            if "h2" in c:
                item["requests"] = len(c["h2"].get("requests") or [])
            connections.append(item)
        https[role] = connections
    # The requests of the HTTP/3 site over QUIC, with the moment each arrived and the moment its answer was written to the last datagram (``written``: ``settle_visit`` says what it
    # is for); both seconds since the HTTP/3 server started, as the ``t`` of an HTTP/1.1 request is since its own.
    h3 = []
    if lab.h3 is not None:
        for q in lab.h3.snapshot()["quic"]:
            h3.append({"phase": q["phase"], "requests": [{"t": r.get("t"), "written": r.get("written_t"),
                                                         "request": "%s %s" % (dict(r["headers"]).get(":method"), lab.norm.text(dict(r["headers"]).get(":path", "")))} for r in q["requests"]]})
    return {"journey": journey, "https": https, "h3": h3, "webrtc": webrtc_evidence(lab)}


def sentinel_questions(lab: Lab) -> frozenset:
    """The DoH questions that are the sentinel's own, by the raw names the DoH server saw (the port is a number, FakeDoh lowercases the names; the role ``page`` replaces the port
    only later, in ``lab.norm.walk``): its name ``PAGE_NAME`` and the HTTPS record (type 65) of its origin, ``_<port of the page server>._https.<PAGE_NAME>``, which the engine asks for
    the channel of the sentinel when it may use the HTTPS record of the network: netwerk/protocol/http/nsHttpChannel.cpp:8564-8574 (MaybeStartDNSPrefetch -> FetchHTTPSSVC) and
    :1133-1152 (MaybeUseHTTPSRRForUpgrade). That question is the traffic of the sentinel, not idle traffic. The same name under another port, and any other name, is not the sentinel's
    and stays counted."""
    return frozenset({PAGE_NAME, "_%d._https.%s" % (lab.site.port, PAGE_NAME)})


#: The one CONNECT that is not a leaf: the telemetry of the browser's parent through the proxy, sent by its main process outside every context
#: (``toolkit/components/telemetry/app/TelemetrySend.sys.mjs`` and Glean's uploader, to ``toolkit.telemetry.server``), in a number that depends on the moment. The 77 and the 78 both ask the A and the AAAA of that name and the CONNECT leaves after the answer, inside or outside a window of a few seconds (77: 0 of 24
#: launches, 78: 3 of 12; runs 51558327726, 51581698206, 51585262718): no site can see it. The pingsender, another process, another name and a connection around the proxy (``direct``)
#: stay compared. Counted per launch in ``transcript["evidence"]["telemetry_connects"]``.
TELEMETRY_TARGET = "incoming.telemetry.mozilla.org:443"
TELEMETRY_CONNECTS: Dict[str, Any] = {}
#: The suffix of the key of ``TELEMETRY_CONNECTS`` for the CONNECTs to the telemetry whose opener the lab looked for and did not find: ``compare_transcripts`` is red on each.
UNKNOWN_OPENER = " opener unknown"


def telemetry_connect(event: Dict[str, Any]) -> bool:
    return event.get("kind") == "connect" and event.get("target") == TELEMETRY_TARGET and event.get("opener") == "browser:parent"


def note_telemetry(lab: Lab, seed: int, launch_name: str) -> None:
    count = sum(1 for e in lab.rec.events if telemetry_connect(e))
    TELEMETRY_CONNECTS.setdefault(str(seed), {})[launch_name] = count
    # Who opened every CONNECT to the telemetry, counted as the parent's or kept as a leaf: without it a leaf cannot be told from an attribution that found no process.
    openers = [str(e.get("opener")) for e in lab.rec.events if e.get("kind") == "connect" and e.get("target") == TELEMETRY_TARGET]
    if openers:
        print("telemetry CONNECT openers, seed %d %s: %s" % (seed, launch_name, ", ".join(openers)), flush=True)
    if "unknown" in openers:     # recorded, not raised: an exception here would become the same {"error": ...} leaf on both sides, and the phase would not be compared
        TELEMETRY_CONNECTS[str(seed)][launch_name + UNKNOWN_OPENER] = openers.count("unknown")


def sentinel_signature(lab: Lab) -> Dict[str, Any]:
    """What the lab has seen that is not the sentinel: the destinations, the names, the datagram targets. Left out as the sentinel's: the CONNECTs to the page server (role ``page``)
    and the DoH questions of ``sentinel_questions``; left out as the lab's: the questions of the browser's own road (``connectivity_summary``, ``road_report``); everything else the lab saw is counted."""
    sentinel = lambda t: lab.norm.text(t).endswith(":page")  # noqa: E731
    own = sentinel_questions(lab)
    roads = roads_of(lab)
    return {"connects": sorted({lab.norm.text(e["target"]) for e in lab.rec.events if e["kind"] == "connect" and not sentinel(e["target"]) and not telemetry_connect(e)}),
            "dns": sorted({q.name for q, c in launch_questions(lab) if q.name not in own and not roads.of_the_browser(c)}),
            "udp": sorted({lab.norm.text(e["target"]) for e in lab.rec.events if e["kind"] == "udp"})}


def run_idle(binary: str, seed: int, condition: str, patch: Any) -> Dict[str, Any]:
    """A launch with no action, ended at an event the lab drives (see IDLE in the docstring of this file): ``c1`` at the first round trip of a sentinel, ``c2`` when two
    rounds in a row leave what is not the sentinel unchanged."""
    out: Dict[str, Any] = {}
    with open_lab(attribute_in=("launch", "idle", "sentinel")) as lab:
        begin_launch(seed, "idle-" + condition)
        session = launch(binary, seed, lab, patch)
        with session as browser:
            out["launch"] = lab.norm.walk(launch_data(lab))      # who asks what while the browser starts: the STUN Binding at launch is the core's measurement, not the browser's
            lab.rec.set_phase("idle")
            page = browser.new_context(ignore_https_errors=True).new_page()
            out.update(glean_ready(session, seed, "idle-" + condition))     # Glean is born when a window opens: from here to the close there is the work of the launch
            lab.rec.set_phase("sentinel.0")
            page.goto("http://%s:%d/s/0" % (PAGE_NAME, lab.site.port), wait_until="load", timeout=60000)
            rounds, converged, previous = 0, False, sentinel_signature(lab)
            if condition == "c2":
                for k in range(1, MAX_ROUNDS + 1):
                    lab.rec.set_phase("sentinel.%d" % k)
                    page.evaluate("(u) => fetch(u, {mode: 'no-cors', cache: 'no-store'}).then((r) => r.type)", "http://%s:%d/s/%d" % (PAGE_NAME, lab.site.port, k))
                    rounds = k
                    now = sentinel_signature(lab)
                    if now == previous:
                        converged = True
                        break
                    previous = now
            save_datareporting(session, seed, "idle-" + condition)
        note_telemetry(lab, seed, "idle-" + condition)
        roads = road_report(lab)
        out.update(destinations=lab.norm.walk(sentinel_signature(lab)), connectivity=connectivity_summary(lab), page_on_browser_road=roads["page_on_browser_road"])
        BROWSER_DNS.setdefault(str(seed), {}).setdefault("idle", {})[condition] = roads["browser_dns"]
        if condition == "c2":
            out.update(rounds=rounds, converged=converged)
    return out


def profile_of(token: Any, find: Optional[Callable[[Any], list]] = None) -> Optional[Path]:
    """The profile folder of a running session: the ``-profile`` argument of its parent process (the one that is not a ``-contentproc``)."""
    if find is None:
        from invisible_core.process import find_processes as find
    for proc in find(token):
        try:
            cmd = [str(a) for a in proc.cmdline()]
        except Exception:  # noqa: BLE001 - a process that is gone
            continue
        if "-contentproc" not in cmd and "-profile" in cmd and cmd.index("-profile") + 1 < len(cmd):
            return Path(cmd[cmd.index("-profile") + 1])
    return None


#: The label of the run in progress (``run``): the line that names a launch says which engine run it belongs to.
RUN_LABEL = ""


def begin_launch(seed: int, launch_name: str) -> None:
    """Names the launch about to be made for the probe (``crash.mark``) and writes the line that says which launch is alive, and since when: the test that runs this oracle reads the
    last one of these lines when the oracle does not end in time, and names the launch it was waiting for (run 45121964904, Windows: a firefox that did not exit held the pipe)."""
    crash.mark(seed=seed, launch=launch_name)
    print(crash.launch_line(seed, launch_name, RUN_LABEL))
    sys.stdout.flush()


def glean_ready(session: Any, seed: int, launch_name: str) -> Dict[str, Any]:
    """Waits (inside the ``with`` of the launch, after a page is open and before the work of the launch) until Glean has initialised, so the close that follows is the one of a
    browser that has finished starting: a close before that makes Glean start inside the shutdown, where its ``glean.init`` thread can die with the panic "No database found"
    and the parent exits with -11 (Mozilla's race, the same in the retail browser: run 45121964904, the engine 68, Linux, launch ``exit-pings``). Glean is born when a window opens,
    so without a page the condition never comes. The condition is read from the host, the engine and its prefs are untouched (``crash.wait_for_glean``). ``{}`` when it is ready;
    ``{"glean": {"error": ...}}`` when it is not, which ``transcript_errors`` sees and which is red: the launch goes on and is closed all the same (the exit of the ``with``), and what
    it saw is kept."""
    try:
        waited = crash.wait_for_glean(profile_of(session._end_token))
    except crash.GleanNotReady as exc:
        return {"glean": {"error": "GleanNotReady: %s" % exc}}
    print("glean ready after %.1f s (seed %d, launch %s)" % (waited, seed, launch_name))
    sys.stdout.flush()
    return {}


def save_datareporting(session: Any, seed: int, launch_name: str) -> None:
    """The last thing a launch does before its close: the list of ``<profile>/datareporting/`` goes to the evidence folder of the run (``crash.save_datareporting``), for the next time
    a launch of the run dies. It changes nothing about the launch and nothing of what is compared, and a failure of it is not one of the launch."""
    try:
        crash.save_datareporting(profile_of(session._end_token))
    except Exception:  # noqa: BLE001 - evidence, never a verdict
        pass


def outside_the_lab(lab: Lab, target: str) -> bool:
    """A CONNECT target that is neither the lab's own (loopback, the DoH, a server it runs, the egress endpoints) nor anything it serves: where an exit ping goes."""
    import _doh_servers as ds
    from _socks_servers import WEB_NAME, WHOAMI4, WHOAMI6

    host, _sep, port = target.rpartition(":")
    known = ((host, int(port)) in ds.DOH_TARGETS or (host, int(port)) in (WHOAMI4, WHOAMI6, (WEB_NAME, 80)) or (host, int(port)) in lab.gateway.allowed_tcp
             or host.lower() in lab.gateway.whoami_names)
    return not (ds.is_loopback(host) or known)


def exit_pings_summary(targets: List[str], norm: Normalizer, openers: Optional[List[Optional[str]]] = None) -> Dict[str, Any]:
    """What the shutdown of a launch with a page sent out of the lab: the CONNECTs towards names outside the lab, in the form the proxy was asked them (a name, or an address), how
    many of each, and in the order they were first asked."""
    return connect_summary(targets, norm, openers)


def run_exit_pings(binary: str, seed: int, patch: Any) -> Dict[str, Any]:
    """A launch behind the lab's proxy with no pref changed: it opens a context and a page, waits until Glean has initialised, navigates to the sentinel page of the idle launches
    until its ``load``, closes, and records until the tree has exited, the pingsender of the shutdown included (``EndingPlaywright`` returns when the reaper has). What went to the proxy towards a name outside the lab is the exit pings; the proxy
    refuses those CONNECTs itself (a SOCKS reply 4, host unreachable: nothing leaves the lab), and a connection from the browser or from its pingsender that did not go to the proxy
    is in ``direct``, which is red on either side.

    The navigation sits between the condition and the close on purpose: the condition says that the database has been written (its file exists), not that the init thread of Glean
    has finished, and that thread can still be half-way when the file appears: that is the window of the race. The page's load is real work of the launch after the condition, and
    the stage ``exit`` begins after it.

    It measures the exit pings of the close of a normal session (one page, Glean initialised). It does not measure the shutdown of a session with no window or one closed in its
    first seconds, where Glean is born inside the shutdown: that is the road of Mozilla's race (run 45121964904, the engine 68, Linux), and it is on the list for after the 69, with
    the sessions closed in the first seconds."""
    from _leaks import Watcher

    with open_lab(attribute_in=("launch", "sentinel", "exit")) as lab:   # every stage: a second telemetry CONNECT must be counted
        trap = start_trap()
        watcher = Watcher(match=("firefox", Path(binary).stem.lower())).start()
        try:
            begin_launch(seed, "exit-pings")
            session = launch(binary, seed, lab, patch)
            with session as browser:
                lab.rec.set_phase("exit.wait")
                page = browser.new_context(ignore_https_errors=True).new_page()
                glean = glean_ready(session, seed, "exit-pings")
                lab.rec.set_phase("sentinel.0")        # not under ``exit``: what the navigation asks of the proxy is not an exit ping
                page.goto("http://%s:%d/s/0" % (PAGE_NAME, lab.site.port), wait_until="load", timeout=60000)
                save_datareporting(session, seed, "exit-pings")
                lab.rec.set_phase("exit")
            lab.rec.set_phase("exit.end")
        finally:
            watcher.stop()
            if trap is not None:
                trap.__exit__(None, None, None)
        note_telemetry(lab, seed, "exit-pings")
        pings = [e for e in lab.rec.of("exit", "connect") if outside_the_lab(lab, e["target"]) and not telemetry_connect(e)]
        out = exit_pings_summary([e["target"] for e in pings], lab.norm, [e.get("opener") for e in pings])
        out.update(glean)
        out["direct"] = direct_report(lab, watcher, trap)
        return out


def walk_seed(binary: str, seed: int, with_idle: bool, patch: Any) -> Dict[str, Any]:
    body: Dict[str, Any] = {}
    if with_idle:
        body["idle"] = {c: guarded(lambda c=c: run_idle(binary, seed, c, patch)) for c in ("c1", "c2")}
        body["idle"]["exit_pings"] = guarded(lambda: run_exit_pings(binary, seed, patch))
    body.update(guarded(lambda: run_main(binary, seed, patch)))
    return body


def engine_identity(binary: str, seal: Optional[str]) -> Dict[str, Optional[str]]:
    """What the parts of a split run must agree on: the ``BuildID=`` and ``Version=`` of the ``application.ini`` beside the browser, and the sha256 of the seal it ran under."""
    identity: Dict[str, Optional[str]] = {"build": None, "version": None, "seal": None}
    try:
        text = (Path(binary).parent / "application.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for key, name in (("build", "BuildID"), ("version", "Version")):
        found = re.search(r"^%s=(\S+)\s*$" % name, text, re.M)
        identity[key] = found.group(1) if found else None
    if seal and Path(seal).is_file():
        identity["seal"] = hashlib.sha256(Path(seal).read_bytes()).hexdigest()
    return identity


def run(binary: str, label: str, seeds: Tuple[int, ...], out: Path, with_idle: bool = True) -> int:
    """One engine, every seed: the transcript JSON. The idle launches run on the first seed only (what an idle browser asks is the engine's, not the persona's); a part of a split run
    that does not hold the first seed of the whole list runs none (``with_idle``).

    A probe sees how every launch's parent ends (scripts/ci_crash_evidence.py): ``exits`` of the transcript, outside the leaves that are compared; a code other than 0 is red in
    ``compare_transcripts``, and what the launch left (the core through gdb, the build ids, the ``.extra`` and the minidump names; this oracle runs no strace) is saved in the folder
    ``AB_CRASH_DIR`` names (``run_engine`` gives it one beside the transcript)."""
    import pytest

    probe = crash.start_probe(binary, os.environ.get(crash.CRASH_DIR_ENV))
    patch = pytest.MonkeyPatch()
    work = Path(tempfile.mkdtemp(prefix="ab-network-run-"))
    try:
        import _lab_egress

        _lab_egress.install(patch, work)
        transcript: Dict[str, Any] = {"format": FORMAT, "label": label, "platform": sys.platform, "binary": binary, "seeds": {}}
        transcript["identity"] = engine_identity(binary, os.environ.get("INVISIBLE_SEAL_FILE"))
        EVIDENCE.clear()
        BROWSER_DNS.clear()
        TELEMETRY_CONNECTS.clear()
        global RUN_LABEL
        RUN_LABEL = label
        for index, seed in enumerate(seeds):
            print("=== %s: seed %d" % (label, seed))
            sys.stdout.flush()
            transcript["seeds"][str(seed)] = walk_seed(binary, seed, with_idle and index == 0, patch)
        crash.stop_probe()
        transcript["evidence"] = {"format": EVIDENCE_FORMAT, "seeds": dict(EVIDENCE), "browser_dns": dict(BROWSER_DNS), "telemetry_connects": dict(TELEMETRY_CONNECTS)}
        transcript["exits"] = probe.document()
        probe.write()
        for line in crash.exit_problems(probe.launches, label, windows=sys.platform == "win32"):
            print("EXIT " + line)
        write_json(out, transcript)
        for path in transcript_errors(transcript["seeds"]):
            print("ERROR in the transcript at %s" % path)
        print("transcript written: %s (%d leaves)" % (out, len(flatten(transcript["seeds"]))))
        return 0
    finally:
        crash.stop_probe()
        patch.undo()
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------------------
#  The A/A, the A/B, and the command line
# ---------------------------------------------------------------------------------------------------------------------------------
def judge(report: Dict[str, Any], control: bool) -> int:
    """The exit code of a report: 0 green, 1 red, 2 red as a control (an A/A that differs says the oracle is broken, not the candidate)."""
    if report["verdict"] == "green":
        return 0
    return 2 if control else 1


def engine_env(seal: Optional[str], python: Optional[str] = None) -> Dict[str, str]:
    """The environment of a process that runs one engine: its seal, no autofix, no pin check, no browser logging. With `python` (the published set's venv,
    scripts/ci_published_set.py) it is the set's: nothing of the candidate's job that makes it import another core or run another seal, and the pin check stays on."""
    if python:
        from ci_published_set import clean_env

        env = clean_env({"INVISIBLE_CORE_AUTOFIX": "off"})
    else:
        env = dict(os.environ, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    if seal:
        env["INVISIBLE_SEAL_FILE"] = str(seal)
    for name in ("MOZ_LOG", "MOZ_LOG_FILE"):
        env.pop(name, None)
    return env


def run_engine(binary: str, seal: Optional[str], label: str, seeds: Tuple[int, ...], out: Path, python: Optional[str] = None, with_idle: bool = True) -> int:
    """``run`` in a process of its own: the seal a process runs under is read at import, so each engine gets its own. `python` is the published set's: the control
    side runs in the venv that holds the published core and wrapper, never in the candidate's."""
    env = engine_env(seal, python)
    env[crash.CRASH_DIR_ENV] = str(Path(out).parent / (Path(out).stem + ".crash"))  # footprint-68.json -> transcript-68.crash/: what a launch that did not end with 0 left
    command = [python or sys.executable, "-u", str(Path(__file__).resolve()), "run", "--binary", binary, "--label", label, "--seeds", ",".join(map(str, seeds)), "--out", str(out)]
    if not with_idle:
        command.append("--no-idle")
    print("=== run %s: %s (seal %s)" % (label, binary, seal or "the one this process has"))
    sys.stdout.flush()
    from ci_ab_oracle import own_cache_env

    try:
        with tempfile.TemporaryDirectory(prefix="ab-network-cache-") as cache:
            return subprocess.run(command, env=own_cache_env(env, cache), timeout=RUN_TIMEOUT_S).returncode
    except subprocess.TimeoutExpired:
        return 124


# ---------------------------------------------------------------------------------------------------------------------------------
#  The hunt: one walk of one seed, repeated, and the evidence of each repetition (never a verdict)
# ---------------------------------------------------------------------------------------------------------------------------------
def parse_hunt(text: str) -> Tuple[str, int, int]:
    """``webrtc:<seed>:<n>`` -> ``("webrtc", seed, n)``. Anything else is a usage error: the walk is named, the seed and the count are whole numbers, and n is at least 1."""
    parts = (text or "").strip().split(":")
    if len(parts) != 3 or parts[0] != "webrtc":
        raise ValueError("%s is %r: expected webrtc:<seed>:<n>" % (HUNT_ENV, text))
    try:
        seed, n = int(parts[1]), int(parts[2])
    except ValueError:
        raise ValueError("%s is %r: the seed and n are whole numbers" % (HUNT_ENV, text)) from None
    if n < 1:
        raise ValueError("%s is %r: n is at least 1" % (HUNT_ENV, text))
    return parts[0], seed, n


def hunt_counts(evidence: Optional[Dict[str, Any]]) -> Dict[str, int]:
    """Datagrams to the TURN server in a repetition: ``counted`` as the summary of the walk (what the A/A compares) took them, ``all`` with the ones that came after."""
    turn = [d for d in (evidence or {}).get("datagrams") or [] if d.get("target") == TURN_TARGET]
    return {"counted": sum(1 for d in turn if d.get("counted")), "all": len(turn)}


def hunt_repetition(binary: str, label: str, i: int, seed: int, patch: Any, out_dir: Optional[Path] = None) -> Dict[str, Any]:
    """One repetition: a launch behind a lab as the main launch has it, the WebRTC walk only, the close, and what the lab saw of it. A failure is the ``error`` of the record."""
    record: Dict[str, Any] = {"format": HUNT_FORMAT, "engine": label, "i": i, "seed": seed, "error": None, "evidence": None}
    if out_dir is not None:
        # The engine logs to ``<out_dir>/<engine>-<i>-mozlog`` (its child processes to the same name with ``.child-N``): the launch inherits this process's environment.
        record["mozlog"] = "%s-%d-mozlog" % (label, i)
        patch.setenv("MOZ_LOG", HUNT_MOZ_LOG)
        patch.setenv("MOZ_LOG_FILE", str(Path(out_dir) / record["mozlog"]))
    try:
        with open_lab(journey=True, wire=True) as lab:
            begin_launch(seed, "hunt")
            session = launch(binary, seed, lab, patch)
            with session as browser:
                browser.new_context(ignore_https_errors=True).new_page()     # Glean is born when a window opens (``glean_ready``); the walk opens its own context
                record.update(glean_ready(session, seed, "hunt"))
                record["walk"] = guarded(lambda: walk_webrtc(browser, lab))
            record["evidence"] = webrtc_evidence(lab)                        # after the close: the datagrams the close leaves in flight are in it
    except Exception as exc:  # noqa: BLE001 - evidence, never a verdict
        record["error"] = _first_line(exc)
    finally:
        if out_dir is not None:
            patch.delenv("MOZ_LOG", raising=False)
            patch.delenv("MOZ_LOG_FILE", raising=False)
    record["counts"] = hunt_counts(record["evidence"])
    return record


def hunt_run(binary: str, label: str, seed: int, n: int, out_dir: Path) -> int:
    """``n`` repetitions of the WebRTC walk of ``seed`` with one engine, each written to ``<out_dir>/<label>-<i>.json``. Exits 0: it decides nothing."""
    import pytest

    patch = pytest.MonkeyPatch()
    work = Path(tempfile.mkdtemp(prefix="ab-network-hunt-"))
    try:
        import _lab_egress

        _lab_egress.install(patch, work)
        global RUN_LABEL
        RUN_LABEL = label
        out_dir.mkdir(parents=True, exist_ok=True)
        for i in range(1, n + 1):
            record = hunt_repetition(binary, label, i, seed, patch, out_dir)
            write_json(out_dir / ("%s-%d.json" % (label, i)), record)
            print("hunt %s %d/%d: %d datagrams to the TURN server (%d with the late ones)%s" % (
                label, i, n, record["counts"]["counted"], record["counts"]["all"], "" if record["error"] is None else ", ERROR " + record["error"]))
            sys.stdout.flush()
        return 0
    finally:
        patch.undo()
        shutil.rmtree(work, ignore_errors=True)


def hunt_summary(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    """The summary of the repetition files: per repetition the count of datagrams to the TURN server (``count_3478``: as the A/A counts them; ``count_3478_all``: with the late ones) and, per
    target, the transaction ids in the order they first appeared with the number of datagrams each carried (``[tid, n]``: a retransmission repeats its request's id); per engine, how often
    each count came."""
    repetitions = []
    distribution: Dict[str, collections.Counter] = {}
    for record in records:
        counts = hunt_counts(record.get("evidence"))
        groups: Dict[str, Dict[Any, int]] = {}
        for d in (record.get("evidence") or {}).get("datagrams") or []:
            tids = groups.setdefault(d["target"], {})
            tids[d.get("tid")] = tids.get(d.get("tid"), 0) + 1
        repetitions.append({"engine": record["engine"], "i": record["i"], "count_3478": counts["counted"], "count_3478_all": counts["all"],
                            "targets": {t: [[tid, n] for tid, n in groups[t].items()] for t in sorted(groups)}, "error": record.get("error")})
        distribution.setdefault(record["engine"], collections.Counter())[counts["counted"]] += 1
    return {"format": HUNT_SUMMARY_FORMAT, "target": TURN_TARGET, "repetitions": repetitions,
            "count_3478_by_engine": {engine: {str(k): v for k, v in sorted(c.items())} for engine, c in sorted(distribution.items())}}


def read_hunt_records(folder: Path) -> List[Dict[str, Any]]:
    """The repetition files of a folder, by engine and repetition."""
    records = []
    for path in sorted(Path(folder).glob("*.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("format") == HUNT_FORMAT:
            records.append(document)
    return sorted(records, key=lambda r: (r["engine"], r["i"]))


#: The safety net of a hunt's engine run, in seconds: a base and a share per repetition (a launch, Glean, the gather's own 30 s). Never a verdict.
HUNT_BASE_S = 600
HUNT_PER_REPETITION_S = 120


def hunt_engine(binary: str, seal: Optional[str], label: str, seed: int, n: int, out_dir: Path, python: Optional[str] = None) -> int:
    """``hunt_run`` in a process of its own, as ``run_engine`` runs ``run``: each engine its own seal and its own cache."""
    env = engine_env(seal, python)
    command = [python or sys.executable, "-u", str(Path(__file__).resolve()), "hunt-run", "--binary", binary, "--label", label, "--seed", str(seed), "--n", str(n), "--out", str(out_dir)]
    print("=== hunt %s: %s (seal %s), %d repetitions of the WebRTC walk of seed %d" % (label, binary, seal or "the one this process has", n, seed))
    sys.stdout.flush()
    from ci_ab_oracle import own_cache_env

    try:
        with tempfile.TemporaryDirectory(prefix="ab-network-cache-") as cache:
            return subprocess.run(command, env=own_cache_env(env, cache), timeout=HUNT_BASE_S + n * HUNT_PER_REPETITION_S).returncode
    except subprocess.TimeoutExpired:
        return 124


def published_engine(args: argparse.Namespace, work: Path) -> Tuple[str, Optional[str], Optional[str]]:
    """The published engine of an ``ab``: the binary the caller gave (run as this process is), or the one the published set fetches with its own core (its seal and its
    python: the control side runs in that venv)."""
    if args.published_binary:
        return str(args.published_binary), (str(args.published_seal) if args.published_seal else None), None
    import ci_ab_oracle as oracle

    binary, seal, python = oracle.split_published(oracle.fetch_published(args.engine_tag, work))
    return binary, (str(seal) if seal else None), python


def cmd_hunt(args: argparse.Namespace, spec: str) -> int:
    """``ab`` with ``AB_NETWORK_HUNT=webrtc:<seed>:<n>``: the WebRTC walk of that seed, ``n`` times, for each engine of the A/A (the published engine twice), written to ``<out>/hunt``:
    ``<engine>-<i>.json`` per repetition and ``summary.json``. It decides nothing and exits 0 (2 only for a spec that does not read)."""
    try:
        _walk, seed, n = parse_hunt(spec)
    except ValueError as exc:
        print("FAIL " + str(exc))
        return 2
    out = Path(args.out) / "hunt"
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="ab-network-"))
    try:
        binary, seal, python = published_engine(args, work)
        for label in (args.engine_tag, args.engine_tag + "-again"):
            code = hunt_engine(binary, seal, label, seed, n, out, **({"python": python} if python else {}))
            if code != 0:
                print("hunt %s ended with %s" % (label, code))
        summary = hunt_summary(read_hunt_records(out))
        write_json(out / "summary.json", summary)
        for r in summary["repetitions"]:
            print("hunt %s %d: %d to the TURN server (%d with the late ones); %s" % (r["engine"], r["i"], r["count_3478"], r["count_3478_all"], r["targets"].get(TURN_TARGET)))
        print("hunt summary written: %s" % (out / "summary.json"))
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def compare_files(a: Path, b: Path, out: Optional[Path], floor: int, volatile_path: Path, control: bool, declared_path: Optional[Path] = None) -> Dict[str, Any]:
    """The comparison of two transcript files. ``declared_path`` is the A/B's file of declared differences (ci/ab-network-expected.json); the A/A never has one."""
    ta, tb = read_transcript(a), read_transcript(b)
    declared = None if control or declared_path is None else load_declared(declared_path)
    report = compare_transcripts(ta, tb, load_volatile(volatile_path), floor, ta.get("label", "A"), tb.get("label", "B"), declared)
    report["control"] = control
    if out is not None:
        write_json(out, report)
    print_report(report, control)
    return report


def aa_step(args: argparse.Namespace, first: Path, again: Path, out: Path) -> Dict[str, Any]:
    """The A/A of two transcripts: the diff, and the proposal of the volatile entries for the leaves that differed."""
    aa = compare_files(first, again, out / "diff-a-a.json", args.floor, args.volatile, control=True)
    proposal = propose_volatile(aa)
    if proposal:
        write_json(out / "volatile-proposal.json", {"format": VOLATILE_FORMAT + "-proposal", "patterns": proposal,
                                                     "note": "leaves that differed between two runs of one engine; each needs a reason before it enters ci/ab-network-volatile.json"})
    return aa


def ab_step(args: argparse.Namespace, first: Path, candidate: Path, out: Path, broken: bool) -> int:
    """The A/B of two transcripts and the exit code; a broken control is 2 whatever the candidate says."""
    result = compare_files(first, candidate, out / "diff.json", args.floor, args.volatile, control=False, declared_path=args.declared)
    return 2 if broken else judge(result, control=False)


# ---------------------------------------------------------------------------------------------------------------------------------
#  PARTS. A run over many seeds is split by seed: part i of n runs seeds[i-1::n] with every engine (published, again, candidate) on one machine and judges nothing;
#  `ab-join` puts the "seeds" of the parts together and runs the very same comparisons once. The idle launches and exit pings are in the part that holds the first seed.
# ---------------------------------------------------------------------------------------------------------------------------------
def parse_part(text: str) -> Tuple[int, int]:
    """``i/n`` -> ``(i, n)`` with 1 <= i <= n and n at least 2."""
    found = re.match(r"^(\d+)/(\d+)$", (text or "").strip())
    if not found or not 1 <= int(found.group(1)) <= int(found.group(2)) or int(found.group(2)) < 2:
        raise ValueError("--part is %r: expected i/n with 1 <= i <= n and n at least 2" % text)
    return int(found.group(1)), int(found.group(2))


def part_seeds(seeds: Tuple[int, ...], part: int, of: int) -> Tuple[int, ...]:
    return tuple(seeds[part - 1::of])


def transcript_names(tag: str, with_candidate: bool) -> List[Tuple[str, str]]:
    """(file name, label) of the engines a run writes: the published one, its repetition and, with a candidate, the candidate."""
    short = tag.rsplit("-", 1)[-1]
    names = [("transcript-%s.json" % short, tag), ("transcript-%s-again.json" % short, tag + "-again")]
    if with_candidate:
        names.append(("transcript-%s.json" % CANDIDATE, CANDIDATE))
    return names


def cmd_part(args: argparse.Namespace, binary: str, seal: Optional[str], python: Optional[str], seeds: Tuple[int, ...], out: Path) -> int:
    part, of = parse_part(args.part)
    mine = part_seeds(seeds, part, of)
    if not mine:
        print("FAIL part %s of the %d seeds holds no seed" % (args.part, len(seeds)))
        return 2
    idle = {} if part == 1 else {"with_idle": False}
    problems = []
    for name, label in transcript_names(args.engine_tag, bool(args.candidate and not args.a_a)):
        path = out / name
        if label == CANDIDATE:
            code = run_engine(args.candidate, args.candidate_seal, label, mine, path, **idle)
        else:
            code = run_engine(binary, seal, label, mine, path, **dict(idle, **({"python": python} if python else {})))
        if code != 0 or not path.is_file():
            problems.append("the run %s did not produce a transcript" % label)
    write_json(out / PART_FILE, {"format": PART_FORMAT, "part": part, "of": of, "engine_tag": args.engine_tag, "seeds": list(seeds), "part_seeds": list(mine),
                                 "candidate": bool(args.candidate and not args.a_a)})
    if problems:
        print("\n".join("FAIL " + p for p in problems))
        return 2
    print("part %d/%d written for seeds %s: nothing is judged here, ab-join judges the parts together" % (part, of, ",".join(map(str, mine))))
    return 0


def join_parts(folders: List[Path], seeds: Tuple[int, ...], with_candidate: bool, work: Path) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """``(problems, {file name: merged transcript})``. A part, a seed or an engine that is missing, a seed twice, or a tag, build, version or seal that differs between the
    parts or between the published engine and its repetition, is a problem; with any problem nothing is judged."""
    problems: List[str] = []
    parts: Dict[int, Tuple[Path, Dict[str, Any]]] = {}
    for folder in folders:
        try:
            manifest = json.loads((Path(folder) / PART_FILE).read_text(encoding="utf-8"))
            assert manifest["format"] == PART_FORMAT
        except (OSError, ValueError, KeyError, AssertionError):
            problems.append("%s holds no %s of format %s" % (folder, PART_FILE, PART_FORMAT))
            continue
        if manifest["part"] in parts:
            problems.append("part %s is there twice" % manifest["part"])
        parts[manifest["part"]] = (Path(folder), manifest)
    if problems or not parts:
        return problems or ["no part was given"], {}
    of = parts[min(parts)][1]["of"]
    tag = parts[min(parts)][1]["engine_tag"]
    missing = [i for i in range(1, of + 1) if i not in parts]
    if missing or len(parts) != of:
        problems.append("the parts are %s of %d: missing %s" % (sorted(parts), of, missing))
    for index, (folder, manifest) in sorted(parts.items()):
        if (manifest["of"], manifest["engine_tag"]) != (of, tag):
            problems.append("part %d is of %s parts of %s, the first of %d of %s" % (index, manifest["of"], manifest["engine_tag"], of, tag))
        if manifest["seeds"] != list(seeds) or manifest["part_seeds"] != list(part_seeds(seeds, index, of)):
            problems.append("part %d ran seeds %s of %s, not its seeds of %s" % (index, manifest["part_seeds"], manifest["seeds"], list(seeds)))
        if manifest["candidate"] != with_candidate:
            problems.append("part %d ran %s candidate" % (index, "with a" if manifest["candidate"] else "without a"))
    if problems:
        return problems, {}
    merged: Dict[str, Dict[str, Any]] = {}
    for name, label in transcript_names(tag, with_candidate):
        loaded = []
        for index, (folder, manifest) in sorted(parts.items()):
            try:
                t = json.loads((folder / name).read_text(encoding="utf-8"))
                assert t["format"] == FORMAT and t["label"] == label and t["identity"]["build"] and t["identity"]["version"]
                assert t["exits"]["format"] and t["evidence"]["format"]
            except (OSError, ValueError, KeyError, TypeError, AssertionError):
                problems.append("part %d has no whole transcript %s of the run %s (with its identity, exits and evidence)" % (index, name, label))
                continue
            if sorted(t["seeds"]) != sorted(str(s) for s in manifest["part_seeds"]):
                problems.append("part %d, run %s: the transcript holds seeds %s, not %s" % (index, label, sorted(t["seeds"]), manifest["part_seeds"]))
            idle = sorted(seed for seed, body in t["seeds"].items() if "idle" in body)
            if idle != ([str(seeds[0])] if index == 1 else []):
                problems.append("part %d, run %s: the idle launches ran on seeds %s" % (index, label, idle))
            loaded.append((index, t))
        if len(loaded) != of:
            continue
        head = loaded[0][1]
        for index, t in loaded[1:]:
            if (t["identity"], t["platform"]) != (head["identity"], head["platform"]):
                problems.append("run %s: part %d ran %s on %s, part 1 ran %s on %s" % (label, index, t["identity"], t["platform"], head["identity"], head["platform"]))
        whole = dict(head, seeds={}, evidence=dict(head["evidence"], seeds={}, browser_dns={}, telemetry_connects={}))
        whole["exits"] = dict(head["exits"], launches=[], launches_without_connection=[],
                              stderr_said=" ".join(t["exits"].get("stderr_said") or "" for _i, t in loaded).strip() or head["exits"].get("stderr_said"))
        for _index, t in loaded:
            whole["seeds"].update(t["seeds"])
            whole["evidence"]["seeds"].update(t["evidence"].get("seeds") or {})
            whole["evidence"]["browser_dns"].update(t["evidence"].get("browser_dns") or {})
            whole["evidence"]["telemetry_connects"].update(t["evidence"].get("telemetry_connects") or {})
            whole["exits"]["launches"] += t["exits"].get("launches") or []
            whole["exits"]["launches_without_connection"] += t["exits"].get("launches_without_connection") or []
        # The known Mozilla defects are judged by the engine version beside the binary: this machine has no engine, so it gets the version the parts recorded.
        engine = work / label
        engine.mkdir(parents=True, exist_ok=True)
        (engine / "application.ini").write_text("[App]\nVersion=%s\n" % head["identity"]["version"], encoding="utf-8", newline="\n")
        whole["binary"] = str(engine / "firefox")
        merged[name] = whole
    if not problems:
        published, again = [merged[name]["identity"] for name, _label in transcript_names(tag, False)]
        if published != again:
            problems.append("the published engine ran %s and its repetition %s" % (published, again))
    return problems, merged


def cmd_join(args: argparse.Namespace) -> int:
    load_declared(args.declared) if args.candidate else None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = parse_seeds(args.seeds)
    work = Path(tempfile.mkdtemp(prefix="ab-network-join-"))
    try:
        problems, merged = join_parts(list(args.parts), seeds, args.candidate, work)
        if problems:
            print("\n".join("FAIL " + p for p in problems))
            return 2
        names = []
        for name, transcript in merged.items():
            write_json(out / name, transcript)
            names.append(out / name)
        if args.floor is None:
            args.floor = FLOOR["win32" if merged[names[0].name]["platform"] == "win32" else "linux"]
        aa = aa_step(args, names[0], names[1], out)
        broken = aa["verdict"] != "green"
        if not args.candidate:
            return judge(aa, control=True)
        return ab_step(args, names[0], names[2], out, broken)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def cmd_ab(args: argparse.Namespace) -> int:
    if args.candidate and not args.a_a:
        load_declared(args.declared)  # a malformed file is refused before the runs, not after them
    if args.engine_tag is None:
        from ci_ab_oracle import default_tag

        args.engine_tag = default_tag()
    spec = os.environ.get(HUNT_ENV)
    if spec:
        return cmd_hunt(args, spec)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    seeds = parse_seeds(args.seeds)
    if not args.a_a and not args.candidate:
        print("ab needs --candidate (and its seal) or --a-a")
        return 2
    if args.candidate and not args.candidate_seal and not args.a_a:
        print("--candidate-seal (or INVISIBLE_SEAL_FILE) is required: the candidate runs under its own seal")
        return 2
    work = Path(tempfile.mkdtemp(prefix="ab-network-"))
    try:
        binary, seal, python = published_engine(args, work)
        if args.part:
            return cmd_part(args, binary, seal, python, seeds, out)
        tag = args.engine_tag.rsplit("-", 1)[-1]
        first, again = out / ("transcript-%s.json" % tag), out / ("transcript-%s-again.json" % tag)
        problems = []
        for path, label in ((first, args.engine_tag), (again, args.engine_tag + "-again")):
            if run_engine(binary, seal, label, seeds, path, **({"python": python} if python else {})) != 0 or not path.is_file():
                problems.append("the run %s did not produce a transcript" % label)
        if problems:
            print("\n".join("FAIL " + p for p in problems))
            return 2
        aa = aa_step(args, first, again, out)
        broken = aa["verdict"] != "green"
        if args.a_a or not args.candidate or (broken and not args.measure):
            return judge(aa, control=True)
        candidate = out / ("transcript-%s.json" % CANDIDATE)
        if run_engine(args.candidate, args.candidate_seal, CANDIDATE, seeds, candidate) != 0 or not candidate.is_file():
            print("FAIL the run of the candidate did not produce a transcript")
            return 2
        return ab_step(args, first, candidate, out, broken)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="one engine: the transcript")
    r.add_argument("--binary", required=True)
    r.add_argument("--label", default="engine")
    r.add_argument("--seeds", default=None)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--no-idle", action="store_true", help="a part of a split run that does not hold the first seed of the whole list")
    h = sub.add_parser("hunt-run", help="one engine: the WebRTC walk of one seed, n times (what AB_NETWORK_HUNT makes `ab` run)")
    h.add_argument("--binary", required=True)
    h.add_argument("--label", required=True)
    h.add_argument("--seed", type=int, required=True)
    h.add_argument("--n", type=int, required=True)
    h.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("compare", help="two transcripts: the diff and the leaf count")
    c.add_argument("a", type=Path)
    c.add_argument("b", type=Path)
    c.add_argument("--out", type=Path, default=None)
    c.add_argument("--floor", type=int, default=0, help="the fewest leaves a comparison may hold (per operating system: the caller names it)")
    c.add_argument("--volatile", type=Path, default=VOLATILE_FILE)
    c.add_argument("--declared", type=Path, default=DECLARED_FILE, help="the declared differences of the A/B (not applied with --a-a)")
    c.add_argument("--a-a", action="store_true", help="the two transcripts are of one engine: a difference is a broken control (exit 2)")
    j = sub.add_parser("judge", help="the exit code of a diff file")
    j.add_argument("diff", type=Path)
    j.add_argument("--a-a", action="store_true")
    a = sub.add_parser("ab", help="the A/A (the published engine twice), then, with a candidate, the A/B")
    a.add_argument("--out", type=Path, required=True)
    a.add_argument("--candidate", default=None, help="the candidate's firefox binary")
    a.add_argument("--candidate-seal", default=os.environ.get("INVISIBLE_SEAL_FILE"))
    a.add_argument("--published-binary", type=Path, default=None, help="use this binary as the published engine instead of fetching it")
    a.add_argument("--published-seal", type=Path, default=None)
    a.add_argument("--engine-tag", default=None, help="the label of the control side (default: the tag the published set's seal names)")
    a.add_argument("--seeds", default=None)
    a.add_argument("--floor", type=int, default=0)
    a.add_argument("--volatile", type=Path, default=VOLATILE_FILE)
    a.add_argument("--declared", type=Path, default=DECLARED_FILE, help="the declared differences of the A/B (the A/A never applies them)")
    a.add_argument("--a-a", action="store_true", help="only the A/A")
    a.add_argument("--part", default=None, help="i/n: run only seeds[i-1::n] with every engine and judge nothing (ab-join judges the parts)")
    w = sub.add_parser("ab-join", help="the parts of a split `ab`: their transcripts put together, judged as one run")
    w.add_argument("--parts", type=Path, nargs="+", required=True, help="one folder per part (its transcripts and its part.json)")
    w.add_argument("--out", type=Path, required=True)
    w.add_argument("--candidate", action="store_true", help="the parts ran a candidate")
    w.add_argument("--seeds", default=None)
    w.add_argument("--floor", type=int, default=None, help="the fewest leaves (default: FLOOR of the parts' system)")
    w.add_argument("--volatile", type=Path, default=VOLATILE_FILE)
    w.add_argument("--declared", type=Path, default=DECLARED_FILE)
    a.add_argument("--measure", action="store_true", help="with a candidate: run the A/B even when the A/A is broken (the exit code is still 2)")
    args = ap.parse_args(argv)
    if args.cmd == "run":
        return run(args.binary, args.label, parse_seeds(args.seeds), args.out, not args.no_idle)
    if args.cmd == "hunt-run":
        return hunt_run(args.binary, args.label, args.seed, args.n, args.out)
    if args.cmd == "compare":
        return judge(compare_files(args.a, args.b, args.out, args.floor, args.volatile, args.a_a, args.declared), args.a_a)
    if args.cmd == "judge":
        return judge(json.loads(args.diff.read_text(encoding="utf-8")), args.a_a)
    if args.cmd == "ab-join":
        return cmd_join(args)
    return cmd_ab(args)


if __name__ == "__main__":
    sys.exit(main())
