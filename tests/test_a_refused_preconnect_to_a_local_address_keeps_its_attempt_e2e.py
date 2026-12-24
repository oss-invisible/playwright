"""E2E: what a preconnect of a page to a name at a local address leaves alive, retail and ours, directly and behind a SOCKS5 proxy.

What it proves. ``ConnectionEstablisher::RefuseIfLocalAddress`` (Mozilla's) refuses a speculative connection to a private address, and ``Start()`` then returns false with the completion callback kept: the
attempt stays in memory (Mozilla's defect, D71; the engine does not patch it). The declared cells, by the sign of the refused establishers still alive after the waits:

* directly, retail and ours keep some;
* behind a SOCKS5 proxy, retail keeps none (Mozilla makes no speculative connection through a proxy, ``nsIOService.cpp``, so it asks the connection manager for none and refuses none), and ours keeps some: ``StealthSpeculativeConnectionInfo`` turns Happy Eyeballs on for the session's
  SOCKS5 proxy and the session resolves the name itself (DoH), so the preconnect reaches the local address.

A cell that changes sign reds the test. No threshold on the counts: they are printed, by kind and address, with the speculative connections the connection manager was asked.

The waits are counted in round trips, not in time. The establisher is reference counted, not cycle collected, so no collection is asked. The counts come from the engine's own log (``MOZ_LOG``), written to the
test's own folder and removed with it; the lab proxy asks for no credentials.
"""
from __future__ import annotations

import re
import secrets
import shutil
from collections import Counter
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

import _trr_columns as shared
from _proxy_lab import DIRECT, ZONE, Lab, ours_tab, retail_page, stock_page

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: A private (RFC 1918) address no machine of the lab has.
LOCAL = "10.255.255.1"
PORT = 8443
HAPPY_EYEBALLS = {"network.http.happy_eyeballs_enabled": True}
#: The rounds waited for a line of the log, and for the objects to go: a number of round trips, not a time.
ROUNDS = 100
MOZ_LOG = "sync,nsHttp:5"
PRECONNECT = "(() => { const l = document.createElement('link'); l.rel = 'preconnect'; l.href = '%s'; document.head.appendChild(l); return true; })()"
#: The declared cells: whether a refused establisher is still alive.
KEEPS = {"retail direct": True, "ours direct": True, "retail socks5": False, "ours socks5": True}

REFUSED = re.compile(r"ConnectionEstablisher::RefuseIfLocalAddress (?P<at>\w+) refusing speculative connection to local address \[(?P<address>[^\]]*)\]")
UDP = re.compile(r"UDPConnectionEstablisher::Start (?P<at>\w+)")
GONE = re.compile(r"ConnectionEstablisher dtor:(?P<at>\w+)")
#: The steps of the Happy Eyeballs state machine, printed and not judged: what asks for each attempt (which record, which protocol, which port).
STEP = re.compile(r"(?:HappyEyeballsConnectionAttempt (?:ctor )|HappyEyeballsConnectionAttempt::(?:OnARecord|OnAAAARecord|OnHTTPSRecord|ProcessConnectionResult)|HappyEyeballsEvent::Tag::AttemptConnection|connect to:\[).*")
#: The host of each speculative connection the connection manager was asked. With every name forced to a dead address, the background requests of Firefox are refused too, so the cells check who they are by name.
ASKED = re.compile(r"::SpeculativeConnect \[ci=[^\n]*?\[tlsflags0x[0-9a-f]+\](?P<host>[A-Za-z0-9.-]+):\d+")
#: What Firefox itself asks for: Mozilla's domains and the other hosts retail was seen to ask (portal detection, OHTTP relay, media plugin downloads), plus the lab's own.
FIREFOX_DOMAINS = ("mozilla.org", "mozilla.com", "mozilla.net", "mozgcp.net", "firefox.com")
FIREFOX_HOSTS = {"firefox-portal-detection.com", "mozilla-ohttp.fastly-edge.com", "ciscobinary.openh264.org", "edgedl.me.gvt1.com", "update.googleapis.com", "www.google.com", "127.0.0.1", "doh.gateway.test"}
#: Ours only: the launch counter (the engine's ``browser/components/StealthLaunchCounter.sys.mjs``), wanted.
LAUNCH_COUNTER = "github.com"


def _log(folder: Path) -> str:
    """The log of the parent process (the child processes write their own files, ``.child-``)."""
    return "".join(path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")) if ".child-" not in path.name)


def _read(folder: Path, name: str) -> Dict[str, Any]:
    text = _log(folder)
    refused = {m.group("at"): m.group("address") for m in REFUSED.finditer(text)}
    udp = {m.group("at") for m in UDP.finditer(text)}
    # In the order of the log: a destructor line written before the refusal belongs to an earlier object at the same address of memory, which the allocator hands out again.
    alive: set = set()
    for line in text.splitlines():
        if refusal := REFUSED.search(line):
            alive.add(refusal.group("at"))
        elif gone := GONE.search(line):
            alive.discard(gone.group("at"))
    return {
        "speculative": sum(1 for line in text.splitlines() if "::SpeculativeConnect [ci=" in line and name in line),
        "refused": len(refused),
        "alive": len(alive),
        "alive_by_set": len(set(refused) - {m.group("at") for m in GONE.finditer(text)}),
        "by_kind_and_address": dict(Counter("%s %s%s" % ("udp" if at in udp else "tcp", address, " alive" if at in alive else "") for at, address in refused.items())),
    }


def _unknown_hosts(asked: List[str], name: str, ours: bool) -> List[str]:
    known = FIREFOX_HOSTS | {name} | ({LAUNCH_COUNTER} if ours else set())
    return sorted({host for host in asked if host not in known and not any(host == domain or host.endswith("." + domain) for domain in FIREFOX_DOMAINS)})


def _preconnect(evaluate: Callable[[str], Any], pause: Callable[[], Any], logs: Path, name: str, until: str) -> Dict[str, Any]:
    """The page preconnects to ``name``; the log is read until it says ``until`` (a bounded number of rounds), then for as many rounds again unless everything refused is already gone."""
    evaluate(PRECONNECT % ("https://%s:%d/" % (name, PORT)))
    for _ in range(ROUNDS):
        pause()
        if _read(logs, name)[until]:
            break
    for _ in range(ROUNDS):
        pause()
        seen = _read(logs, name)
        if seen["refused"] and not seen["alive"]:
            break
    return _read(logs, name)


def _logs(tmp_path: Path, monkeypatch: Any, which: str) -> Path:
    folder = tmp_path / ("moz-log-" + which.replace(" ", "-"))
    folder.mkdir()
    monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
    monkeypatch.setenv("MOZ_LOG_FILE", str(folder / "moz-%PID"))
    return folder


@pytest.mark.parametrize("rep", range(8))
def test_a_preconnect_to_a_local_address_keeps_its_attempt_where_declared(rep, tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    folders: List[Path] = []
    read: Dict[str, Dict[str, Any]] = {}
    try:
        name = "p%s.%s" % (secrets.token_hex(6), ZONE)
        lab.doh.names[name] = LOCAL
        forced = dict(HAPPY_EYEBALLS, **{"network.dns.forceResolve": LOCAL})

        folders.append(_logs(tmp_path, monkeypatch, "retail direct"))
        with retail_page(lab, native=True, prefs=dict(shared.RETAIL_USER_PREFS, **forced)) as (evaluate, pause):
            read["retail direct"] = _preconnect(evaluate, pause, folders[-1], name, "refused")

        folders.append(_logs(tmp_path, monkeypatch, "ours direct"))
        with ours_tab(lab, DIRECT, lab.trust_model(), tmp_path, extra_prefs=forced) as (evaluate, pause, goto, _proxy):
            goto(lab.page_url())
            read["ours direct"] = _preconnect(evaluate, pause, folders[-1], name, "refused")

        folders.append(_logs(tmp_path, monkeypatch, "retail socks5"))
        with stock_page(lab, "socks5", prefs=dict(shared.RETAIL_USER_PREFS, **HAPPY_EYEBALLS)) as (evaluate, pause, _proxy):
            read["retail socks5"] = _preconnect(evaluate, pause, folders[-1], name, "speculative")
        assert "HttpBaseChannel::Init" in _log(folders[-1]), "retail behind the proxy wrote no line of its channels, so its counts of 0 would say nothing"

        folders.append(_logs(tmp_path, monkeypatch, "ours socks5"))
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=HAPPY_EYEBALLS) as (evaluate, pause, goto, _proxy):
            goto(lab.page_url())
            read["ours socks5"] = _preconnect(evaluate, pause, folders[-1], name, "refused")

        for cell, seen in read.items():
            print(cell, seen)
        for cell, folder in zip(read, folders):
            print(cell, "steps", STEP.findall(_log(folder)))
        for cell, folder in zip(read, folders):
            asked = ASKED.findall(_log(folder))
            assert not read[cell]["speculative"] or name in asked, "%s: the hosts asked were not read from the log: %s" % (cell, asked)
            unknown = _unknown_hosts(asked, name, cell.startswith("ours"))
            assert not unknown, "%s asked a speculative connection for a host nothing declares: %s" % (cell, unknown)
        assert not read["retail socks5"]["speculative"] and not read["retail socks5"]["refused"], "retail behind the proxy made a speculative connection, declared none: %s" % read
        for cell in ("retail direct", "ours direct", "ours socks5"):
            assert read[cell]["speculative"], "%s: the preconnect never reached the connection manager: %s" % (cell, read)
        for cell in ("retail direct", "ours direct", "ours socks5"):
            assert read[cell]["refused"], "%s never refused the preconnect to the local address, so there is nothing to count: %s" % (cell, read)
        assert lab.doh.queries_for(name), "behind the proxy the session never resolved the name, so it had no local address to refuse: %s" % read
        assert {cell: bool(seen["alive"]) for cell, seen in read.items()} == KEEPS, "a cell changed sign, declared %s: %s" % (KEEPS, read)
        assert False, "PROBE %d %s" % (rep, read)
    finally:
        lab.close()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
