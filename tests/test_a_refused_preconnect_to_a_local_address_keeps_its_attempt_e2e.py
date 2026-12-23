"""E2E: a preconnect of a page to a name that resolves to a local address, which the engine refuses, keeps its connection attempt alive for ever, with no proxy, in retail Firefox 159 as in ours.

What it proves. With Happy Eyeballs on, the speculative connection of ``<link rel=preconnect>`` is refused at a local address by ``ConnectionEstablisher::RefuseIfLocalAddress``: ``Start()`` returns
false, the callback that holds the establisher and the attempt is never emptied (Mozilla's ``ConnectionEstablisher`` and ``HappyEyeballsConnectionAttempt``), and both stay. The code is Mozilla's, so
this is a defect retail has too, and it is declared here as such: the test is red the day either browser stops keeping it.

Behind the SOCKS5 proxy of the lab, where Happy Eyeballs runs only because of our hook, the same preconnect makes no attempt at all: the ban on a local literal drops it before a connection is made
(``StealthConnectSpeculationPending``). That is the second test.

The refusal is asserted before anything is counted. The counts come from the engine's own log (``MOZ_LOG``), written to the test's own folder and removed with it. Happy Eyeballs is turned on in both
browsers by its pref (the rollout of a release Firefox).

The road with no proxy. A name of a browser with no proxy is resolved by the machine, so ``network.dns.forceResolve`` gives every name the local address ``10.255.255.1`` (the page of the lab is on the
loopback literal, which the pref leaves alone). The refusal is before the first packet: nothing is sent to the address.
"""
from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

import _trr_columns as shared
from _proxy_lab import DIRECT, ZONE, Lab, ours_tab, retail_tab

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: A private (RFC 1918) address no machine of the lab has.
LOCAL = "10.255.255.1"
PORT = 8443
HAPPY_EYEBALLS = {"network.http.happy_eyeballs_enabled": True}
#: The rounds waited for a line of the log, and for the objects to go: a number of round trips, not a time.
ROUNDS = 100
MOZ_LOG = "sync,nsHttp:5"
PRECONNECT = "(() => { const l = document.createElement('link'); l.rel = 'preconnect'; l.href = '%s'; document.head.appendChild(l); return true; })()"

REFUSED = re.compile(r"ConnectionEstablisher::RefuseIfLocalAddress (?P<at>\w+) refusing")
GONE = re.compile(r"ConnectionEstablisher dtor:(?P<at>\w+)")


def _log(folder: Path) -> str:
    """The log of the parent process (the child processes write their own files, ``.child-``)."""
    return "".join(path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")) if ".child-" not in path.name)


def _read(folder: Path, name: str) -> Dict[str, Any]:
    text = _log(folder)
    refused = {m.group("at") for m in REFUSED.finditer(text)}
    gone = {m.group("at") for m in GONE.finditer(text)}
    return {"speculative": any("SpeculativeConnect [ci=" in line and name in line for line in text.splitlines()), "refused": len(refused), "alive": len(refused - gone)}


def _preconnect(evaluate: Callable[[str], Any], pause: Callable[[], Any], logs: Path, name: str, until: str) -> Dict[str, Any]:
    """The page preconnects to ``name``; the log is read until it says ``until`` (a bounded number of rounds), then for as many rounds again as long as a refused establisher is alive."""
    evaluate(PRECONNECT % ("https://%s:%d/" % (name, PORT)))
    for _ in range(ROUNDS):
        pause()
        if _read(logs, name)[until]:
            break
    for _ in range(ROUNDS):
        pause()
        if not _read(logs, name)["alive"]:
            break
    return _read(logs, name)


def _logs(tmp_path: Path, monkeypatch: Any, which: str) -> Path:
    folder = tmp_path / ("moz-log-" + which)
    folder.mkdir()
    monkeypatch.setenv("MOZ_LOG", MOZ_LOG)
    monkeypatch.setenv("MOZ_LOG_FILE", str(folder / "moz-%PID"))
    return folder


def test_a_refused_preconnect_to_a_local_address_keeps_its_attempt_in_retail_and_in_ours(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    folders: List[Path] = []
    try:
        name = "p%s.%s" % (secrets.token_hex(6), ZONE)
        prefs = dict(HAPPY_EYEBALLS, **{"network.dns.forceResolve": LOCAL})
        read: Dict[str, Dict[str, Any]] = {}

        folders.append(_logs(tmp_path, monkeypatch, "retail"))
        with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **prefs)) as (evaluate, pause, goto):
            goto(lab.page_url())
            read["retail"] = _preconnect(evaluate, pause, folders[-1], name, "refused")

        folders.append(_logs(tmp_path, monkeypatch, "ours"))
        with ours_tab(lab, DIRECT, lab.trust_model(), tmp_path, extra_prefs=prefs) as (evaluate, pause, goto, _proxy):
            goto(lab.page_url())
            read["ours"] = _preconnect(evaluate, pause, folders[-1], name, "refused")

        for who, seen in read.items():
            assert seen["refused"] >= 1, "%s never refused the preconnect to the local address, so there is nothing to count: %s" % (who, seen)
        for who, seen in read.items():
            assert seen["alive"] >= 1, "%s let go of the refused attempt (%s): the declared defect is gone from it, and this expectation has to be updated" % (who, seen)
        assert read["ours"]["alive"] == read["retail"]["alive"], "ours keeps another number of refused establishers than retail: %s" % read
    finally:
        lab.close()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


def test_the_same_preconnect_behind_the_socks_proxy_makes_no_attempt_to_keep(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    folders: List[Path] = []
    try:
        name = "p%s.%s" % (secrets.token_hex(6), ZONE)
        lab.doh.names[name] = LOCAL
        folders.append(_logs(tmp_path, monkeypatch, "ours"))
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=HAPPY_EYEBALLS) as (evaluate, pause, goto, _proxy):
            goto(lab.page_url())
            seen = _preconnect(evaluate, pause, folders[-1], name, "speculative")
        assert seen["speculative"], "the preconnect never reached the connection manager: %s" % seen
        assert lab.doh.queries_for(name), "the name of the preconnect was never resolved by the session, so the ban had no address to judge: %s" % seen
        assert seen == {"speculative": True, "refused": 0, "alive": 0}, "behind the proxy a preconnect to a local address made a connection attempt: %s" % seen
    finally:
        lab.close()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
