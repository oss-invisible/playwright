"""E2E: a preconnect of a page to an HTTP/3 site whose only address is one the engine refuses leaves no connection attempt alive.

What it proves. Behind the SOCKS5 proxy of the lab (an exit with IPv4 only) the engine refuses the IPv6 address of the site before the first datagram (``StealthUdpRefusal``), with Happy Eyeballs on (the
value Mozilla's release rollout gives it). The preconnect of ``<link rel=preconnect>`` makes an HTTP/3 attempt for the name, the attempt is refused, and the UDP connection establisher of it is destroyed.
Retail Firefox 159 at the same system, with no proxy and no IPv6 road, is read for the same preconnect: it makes an attempt and leaves none alive.

A preconnect to a name at a local address is another road (Mozilla's refusal, D71): ``test_a_refused_preconnect_to_a_local_address_keeps_its_attempt_e2e``.

The refusal is asserted before anything is counted. The counts come from the engine's own log (``MOZ_LOG``), written to the test's own folder and removed with it.

Red on the engine of firefox-77: the establisher stays.
"""
from __future__ import annotations

import re
import secrets
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

import _trr_columns as shared
from _doh_servers import QTYPE_HTTPS
from _dualstack_cells import HTTP3_PREFS
from _dualstack_dns import encode_https
from _proxy_lab import ZONE, Lab, ours_tab, retail_tab
from _socks_servers import EXIT, FakeStun

pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

#: An IPv6 address of the documentation range: global scope for the engine, and routed nowhere.
ADDRESS = "2001:db8::7"
#: The port of the HTTP/3 service of the HTTPS record.
PORT = 8443
#: The SOCKS5 address type of an IPv6 destination.
ATYP_IPV6 = 4
HAPPY_EYEBALLS = {"network.http.happy_eyeballs_enabled": True}
#: The rounds waited for a line of the log, and for the objects to go: a number of round trips, not a time.
ROUNDS = 100
MOZ_LOG = "sync,nsHttp:5"
PRECONNECT = "(() => { const l = document.createElement('link'); l.rel = 'preconnect'; l.href = '%s'; document.head.appendChild(l); return true; })()"

GONE = re.compile(r"ConnectionEstablisher dtor:(?P<at>\w+)")
UDP_START = re.compile(r"UDPConnectionEstablisher::CreateAndConfigureUDPConn \[this=(?P<at>\w+) info=(?P<info>.*)")


def _log(folder: Path) -> str:
    """The log of the parent process (the child processes write their own files, ``.child-``)."""
    return "".join(path.read_text(encoding="utf-8", errors="replace") for path in sorted(folder.glob("*")) if ".child-" not in path.name)


def _read(folder: Path, name: str) -> Dict[str, int]:
    """The UDP establishers the log says were started for ``name``, and how many of them it does not say were destroyed."""
    text = _log(folder)
    started = {m.group("at") for m in UDP_START.finditer(text) if name in m.group("info")}
    return {"attempts": len(started), "alive": len(started - {m.group("at") for m in GONE.finditer(text)})}


def _preconnect(evaluate: Callable[[str], Any], pause: Callable[[], Any], logs: Path, name: str) -> Dict[str, int]:
    """The page preconnects to ``name``; the log is read until it holds an attempt (a bounded number of rounds), then for as many rounds again as long as one is alive."""
    evaluate(PRECONNECT % ("https://%s:%d/" % (name, PORT)))
    for _ in range(ROUNDS):
        pause()
        if _read(logs, name)["attempts"]:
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


def test_a_refused_preconnect_behind_the_proxy_leaves_no_attempt_alive(tmp_path, monkeypatch):
    lab = Lab(tmp_path)
    stun = FakeStun(EXIT)
    folders: List[Path] = []
    try:
        name = "p%s.%s" % (secrets.token_hex(6), ZONE)
        lab.doh.names[name] = ADDRESS
        lab.doh.records[(shared.https_question(PORT, name), QTYPE_HTTPS)] = encode_https("1 . alpn=h3 port=%d" % PORT)
        prefs = dict(HTTP3_PREFS, **HAPPY_EYEBALLS)

        folders.append(_logs(tmp_path, monkeypatch, "retail"))
        with retail_tab(lab, dict(shared.RETAIL_USER_PREFS, **prefs)) as (evaluate, pause, goto):
            goto(lab.page_url())
            retail = _preconnect(evaluate, pause, folders[-1], name)

        folders.append(_logs(tmp_path, monkeypatch, "ours"))
        with ours_tab(lab, "socks5", lab.trust_model(), tmp_path, extra_prefs=prefs, udp_stun_servers=["%s:%d" % stun.address]) as (evaluate, pause, goto, _proxy):
            goto(lab.page_url())
            ours = _preconnect(evaluate, pause, folders[-1], name)

        print("retail", retail, "ours", ours)
        assert retail["attempts"], "retail made no HTTP/3 connection attempt for %s, so it is no reference: retail %s" % (name, retail)
        assert retail["alive"] == 0, "retail keeps the attempt of the preconnect alive: retail %s" % retail
        assert ours["attempts"], "no HTTP/3 connection attempt for %s was made, so nothing was refused and there is nothing to count: ours %s, retail %s" % (name, ours, retail)
        datagrams = [r for r in lab.proxy_log if r.get("command") == "UDP" and r.get("atyp") == ATYP_IPV6]
        assert not datagrams, "the relay saw datagrams for the address the engine refuses: %s" % datagrams[:3]
        assert ours["alive"] == 0, "the refused HTTP/3 attempt of the preconnect is still alive: ours %s, retail %s" % (ours, retail)
    finally:
        stun.close()
        lab.close()
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
