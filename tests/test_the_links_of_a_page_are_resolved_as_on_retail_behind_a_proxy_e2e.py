"""E2E: the links of a page are resolved behind an HTTP, an HTTPS and a SOCKS5 proxy as on retail: the DNS server of a site is asked the names of the links, and the types, before any click.

What a site reads. Its DNS server sees which names, and which record types, a browser asks for the links of the page it showed. On retail Firefox 159 connected directly a page that holds an http link, an https link and a
``<link rel=dns-prefetch>`` to names nobody resolved makes the browser look the three names up at once (``HTMLDNSPrefetch.cpp:224-247``, ``IssueSpeculativeAddrPrefetch``: the lookups carry ``RESOLVE_SPECULATE``), and each
name is asked for its address (A) and for its HTTPS record (65). A browser that asks nothing for the links, or other types, is a browser a DNS server tells from retail without a click. Behind a proxy a core that leaves
``network.dns.disablePrefetch`` true, or ``network.dns.prefetch_via_proxy`` false, asks nothing for the links: ``nsProtocolProxyService::MaybeDisableDNSPrefetch`` (``netwerk/base/nsProtocolProxyService.cpp:2331-2350``) switches the prefetch
of the DNS service off for a proxy unless that pref is true (``StaticPrefList.yaml:15675``), and ``nsDNSService2.cpp:1062`` then refuses every ``RESOLVE_SPECULATE`` lookup.

The stimulus. In the http page of the lab the test adds ``<a href=http://<name>:<port>/>``, ``<a href=https://<name>/>`` and ``<link rel=dns-prefetch href=//<name>>``, each to a new name of the zone that nobody resolved and
that the FakeDoh knows. Nothing is clicked and nothing connects: only the questions are read. ``ROUNDS`` rounds in one browser, new names each round; every round is judged alone.

The arms, one lab, loopback only (the lab proxies refuse every address outside it, the names resolve at the FakeDoh and nowhere else, the machine's network and hosts file are not touched):

* retail Firefox 159 connected directly, DNS over HTTPS (TRR mode 3) to the FakeDoh: the control;
* ours behind the lab HTTP proxy, the lab HTTPS proxy and the lab SOCKS5 proxy, each launched as the product launches it: the proxy goes to the core, the DoH provider and its bootstrap address are the FakeDoh's.

What is read. For each of the three names, the record types the FakeDoh was asked, as ``<prefix><type>``: the prefix is what the browser put before the name (``_<port>._https.`` for the HTTPS record of a name with a port, none otherwise).

The waiting. The event is that the questions the round expects have arrived at the FakeDoh (the address and an HTTPS record of each of the three names), under a deadline (``QUESTIONS_DEADLINE_S``, the time a healthy run is allowed, in
which the questions arrive in milliseconds); a question that never comes is found at the deadline, and the message says what arrived. To see a question MORE than the expected, which would come after them, the round then fetches another new name
and reads the list when that fetch has ended, once: its own lookup has ended by then, so no fixed pause is needed. The HTTPS question of a channel also waits for the answer of the browser's connectivity check
(``CONNECTIVITY_CHECK_NAME``): ours waits, with the deadline, for that question to reach the FakeDoh before its first round; retail of the lab has the connectivity service off and never asks it.

The control. In every retail round the FakeDoh must have been asked at least A and HTTPS for each of the three names, else ``BrokenControl``, and nothing is said about ours.

The verdict. Round by round, on ours, for every kind of proxy: the types asked for each name are exactly the types retail asked (all the rounds of retail together: the address, the IPv6 address and the HTTPS record). A type missing (AAAA included), a name for which nothing was asked, or a type more than retail, is RED.
A visit of the lab that fails, or a connectivity check that never reaches the FakeDoh, is a failure of the lab (``LAB FAILURE``), never a finding. ``<link rel=preconnect>`` is not judged here.
"""
from __future__ import annotations

import json
import secrets
from typing import Any, Dict, Iterable, List, Optional, Set

import pytest

from invisible_core import SessionGeo, decide_session_locale
from _stock_twin import BrokenControl
from invisible_playwright import InvisiblePlaywright

import _lab_egress
import _proxy_lab as pl
from _doh_servers import CONNECTIVITY_CHECK_NAME, QTYPE_A, QTYPE_AAAA, QTYPE_HTTPS
from _proxy_lab import KINDS, Lab, ours_page, retail_page, visit
from _waits import wait_until

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: Rounds in one browser (new names each): every one is judged alone.
ROUNDS = 3
#: The deadline of the wait for the questions of a round, and for the connectivity check: the time a healthy run is allowed, never a measure.
QUESTIONS_DEADLINE_S = 30
#: The three links of a page, in the order they are written and read.
LINKS = ("http link", "https link", "dns-prefetch link")
TYPE_NAMES = {QTYPE_A: "A", QTYPE_AAAA: "AAAA", QTYPE_HTTPS: "HTTPS"}
GEO = SessionGeo("America/New_York", _lab_egress.an_exit(), latitude=40.7128, longitude=-74.0060, locale=decide_session_locale("en-US"))


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    import h2  # noqa: F401 - the dev extra installs it: a missing one is a failure, never a skip

    made = Lab(tmp_path_factory.mktemp("links-of-a-page"))
    yield made
    made.close()


@pytest.fixture(scope="module")
def trust_model(lab):
    """The files of a profile that trusts the CA of the lab (``Lab.trust_model``, made once by the retail browser) and copied into the profile of every launch of ours."""
    return lab.trust_model()


@pytest.fixture(autouse=True)
def _hermetic_session(monkeypatch):
    """No egress lookup on the internet and no egress drift check through the proxy: this test is about the browser's questions, so the exit is declared."""
    monkeypatch.setattr("invisible_playwright.launcher.prepare_session_geo", lambda tz, proxy, locale, **_kw: GEO)
    monkeypatch.setattr(InvisiblePlaywright, "_assert_uscita_invariata", lambda self: None)
    monkeypatch.setattr("invisible_core._geo._http_get", _lab_egress.echoes_of(GEO.exit.v4))


# ---------------------------------------------------------------------------------------------------------- the judgement
def _type_of(question: str) -> str:
    """The type name of a question ``<prefix><type>`` (the prefix ends with a dot or is empty)."""
    return question.rpartition(".")[2]


def _why_control(retail_asked: Dict[str, Iterable[str]]) -> List[str]:
    """Why a round of retail is no control: for some link the FakeDoh was not asked both the address (A) and the HTTPS record (65) of its name."""
    why = []
    for link in LINKS:
        types = {_type_of(q) for q in retail_asked.get(link, ())}
        for needed in ("A", "HTTPS"):
            if needed not in types:
                why.append("the %s: retail was asked no %s question (it was asked %s)" % (link, needed, sorted(retail_asked.get(link, ())) or "nothing"))
    return why


def _why(kind: str, retail_asked: Dict[str, Iterable[str]], ours_asked: Dict[str, Iterable[str]]) -> List[str]:
    """Why a round of ours behind a ``kind`` proxy is red: for each link, exactly what retail was asked (all its rounds together) must have been asked of ours, no type missing and none more. A link for which
    nothing was asked says so (a core that leaves the prefetch off behind a proxy)."""
    why = []
    for link in LINKS:
        theirs, mine = set(retail_asked.get(link, ())), set(ours_asked.get(link, ()))
        if not mine:
            why.append("nothing was asked for the %s behind the %s proxy, retail was asked %s" % (link, kind, sorted(theirs)))
            continue
        missing = sorted(theirs - mine)
        more = sorted(mine - theirs)
        if missing:
            why.append("the %s: ours was not asked %s behind the %s proxy, retail was asked them" % (link, missing, kind))
        if more:
            why.append("the %s: ours was asked %s behind the %s proxy, retail never was" % (link, more, kind))
    return why


# ------------------------------------------------------------------------------------------------------- what an arm reads
def _labels_of(questions: Iterable[Any], name: str) -> Set[str]:
    """The questions of the FakeDoh about ``name`` as ``<prefix><type>``: the name itself, or the name with a prefix of labels before it."""
    return {q.name[:len(q.name) - len(name)] + TYPE_NAMES.get(q.qtype, str(q.qtype)) for q in questions if q.name == name or q.name.endswith("." + name)}


def _links_script(lab: Lab, names: Dict[str, str]) -> str:
    """The expression that adds the three links to the page of the lab, as ``probe-links`` does: the two anchors in a div made with ``innerHTML``, the ``dns-prefetch`` link in the head."""
    html = '<a href="http://%s:%d/">a</a><a href="https://%s/">b</a>' % (names["http link"], lab.site_port, names["https link"])
    return ("(()=>{const d=document.createElement('div'); d.innerHTML=%s; document.body.appendChild(d); const l=document.createElement('link'); l.rel='dns-prefetch'; l.href=%s; document.head.appendChild(l); return 1})()"
            % (json.dumps(html), json.dumps("//" + names["dns-prefetch link"])))


def _round(lab: Lab, evaluate: Any, pause: Any) -> Dict[str, Any]:
    """One round: new names, the links added, the wait for the expected questions, a fetch of another new name, one read of the questions."""
    names = {link: "%s%s.%s" % (link.split()[0].replace("-", ""), secrets.token_hex(4), pl.ZONE) for link in LINKS}
    for name in names.values():
        lab.doh.names[name] = "127.0.0.1"
    start = len(lab.doh.queries)
    evaluate(_links_script(lab, names))

    def expected_arrived() -> bool:
        seen = lab.doh.queries[start:]
        return all({"A", "HTTPS"} <= {_type_of(q) for q in _labels_of(seen, name)} for name in names.values())

    arrived = wait_until(expected_arrived, QUESTIONS_DEADLINE_S, pause)
    reading = visit(lab, evaluate, pause)
    if "error" in reading:
        pytest.fail("LAB FAILURE, no finding about ours: the fetch of %s, made after the links to see a question more, failed: %s" % (reading["url"], reading["error"]), pytrace=False)
    seen = lab.doh.queries[start:]
    return {"names": names, "arrived": arrived, "asked": {link: sorted(_labels_of(seen, name)) for link, name in names.items()}}


def _rounds(lab: Lab, evaluate: Any, pause: Any, since: Optional[int]) -> List[Dict[str, Any]]:
    """``ROUNDS`` rounds in the one browser. With ``since`` (the number of questions the FakeDoh had when the browser was launched) the first round waits, with the deadline, for the question of the connectivity check."""
    if since is not None:
        def asked_the_check() -> bool:
            return any(q.name == CONNECTIVITY_CHECK_NAME and q.qtype == QTYPE_HTTPS for q in lab.doh.queries[since:])

        if not wait_until(asked_the_check, QUESTIONS_DEADLINE_S, pause):
            pytest.fail("LAB FAILURE, no finding about ours: the HTTPS question of the connectivity check (%s) did not reach the FakeDoh within %d s, and the HTTPS question of a channel waits for its answer; the FakeDoh was asked %s"
                        % (CONNECTIVITY_CHECK_NAME, QUESTIONS_DEADLINE_S, sorted({(q.name, q.qtype) for q in lab.doh.queries[since:]})[:12]), pytrace=False)
    return [_round(lab, evaluate, pause) for _ in range(ROUNDS)]


def _union(rounds: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """What retail was asked for each link, all its rounds together."""
    return {link: sorted({q for r in rounds for q in r["asked"][link]}) for link in LINKS}


def _round_line(name: str, number: int, round_: Dict[str, Any], why: List[str]) -> str:
    asked = "; ".join("%s: %s" % (link, " ".join(round_["asked"][link]) or "nothing") for link in LINKS)
    late = "" if round_["arrived"] else " (the expected questions were not all there at the deadline of %d s)" % QUESTIONS_DEADLINE_S
    return "%-7s round %d: %s%s  -> %s" % (name, number + 1, asked, late, "ok" if not why else "RED: " + " and ".join(why))


@pytest.fixture(scope="module")
def retail_rounds(lab):
    """Retail Firefox 159, directly connected, resolving by DoH to the FakeDoh: ``ROUNDS`` rounds, read once per module."""
    with retail_page(lab) as (evaluate, pause):
        return _rounds(lab, evaluate, pause, None)


# ============================================================================================================ tests
@pytest.mark.parametrize("kind", KINDS)
def test_the_links_of_a_page_are_resolved_as_on_retail_behind_a_proxy(kind, lab, retail_rounds, trust_model, tmp_path):
    """Behind a ``kind`` proxy, the FakeDoh is asked for the three links of a page the types retail asks for them (the module docstring says what a site reads).

    The control first (``BrokenControl`` otherwise): in every retail round the FakeDoh was asked at least A and HTTPS for each of the three names. Then ours, round by round (``_why``): exactly the types of retail, none missing
    (AAAA included) and none more. A core that leaves the prefetch off behind a proxy is asked nothing for the links, and every round is red."""
    broken = ["round %d: %s" % (n + 1, " and ".join(_why_control(r["asked"]))) for n, r in enumerate(retail_rounds) if _why_control(r["asked"])]
    if broken:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: retail Firefox 159, connected directly, was not asked the address and the HTTPS record of each link of the page: %s\n  %s"
                            % (" | ".join(broken), "\n  ".join(_round_line("retail", n, r, []) for n, r in enumerate(retail_rounds))))
    since = len(lab.doh.queries)
    with ours_page(lab, kind, trust_model, tmp_path) as (evaluate, pause, _proxy):
        ours = _rounds(lab, evaluate, pause, since)
    theirs = _union(retail_rounds)
    whys = [_why(kind, theirs, r["asked"]) for r in ours]
    report = "\n  " + "\n  ".join([_round_line("retail", n, r, []) for n, r in enumerate(retail_rounds)] + [_round_line(kind, n, r, w) for n, (r, w) in enumerate(zip(ours, whys))])
    print("the questions asked for the links of a page, every round of both arms (each judged alone):%s" % report)
    red = [n + 1 for n, w in enumerate(whys) if w]
    assert not red, ("behind the %s proxy %d of %d rounds are red (rounds %s; retail asks the address and the HTTPS record of every link, and ours must ask what retail asks):%s"
                     % (kind, len(red), len(ours), red, report))
