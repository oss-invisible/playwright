"""Case B of the network-change measure: the machine changes network (retail Firefox 159, Windows).

    python scripts/network_change/case_b.py run --run 1 --out DIR
    python scripts/network_change/case_b.py cleanup --out DIR

THE STIMULUS (decided by step 0, run 50391437408: on Windows retail 159 says ``changed`` only for an interface event, never for an address, a DNS server or a DNS suffix change; ``SkipAsSource`` held): ONE PowerShell call that first
replaces the machine's address on the lab adapter (remove ``netlab.MACHINE``, add ``step0.MOVED``, exactly as row ``d_move`` of ``step0.py`` does) and then enables the second adapter that was made before the browser started and left disabled
(``step0.make_second_adapter``). ``t_cmd`` is the time just before that call. It stands for a home case in which a second adapter comes up while the first stays up (a tethered phone, a VPN adapter) and the source address changes.

The page talks to the lab's servers directly (no relay). The rows are those of case A (``rows.PAGE_ROWS``) and, for case B: the count of ``network:link-status-changed=changed`` after the command (``changed count N, expected 1`` when it
is not 1) with every other topic the link service notified; the source the lab saw after the change; which idle HTTP connections closed and when against the 5 s of ``network.http.network-changed.timeout``; the ping on each open WebSocket;
whether a name resolved before is asked again (the DNS row); and whether an origin that had fallen back from HTTP/3 tries it again.

THE FALLBACK ORIGIN. ``site-h3b.test`` answers over TCP with an ``Alt-Svc`` for a UDP port nothing listens on, so the browser's HTTP/3 attempt meets a closed port and Firefox excludes the origin (``Http3Session.cpp:352-361``,
``HttpConnectionUDP.cpp:463``; the browser's log says ``ExcludeHttp3 exclude ci``). Just before the command the server binds that port and records every datagram it gets, answering none: a datagram after the command is an attempt
(the exclusion list is cleared by the network change, ``nsHttpHandler.cpp:2420``). The row is ``not measured: blocked`` when the log never says the origin was excluded.

NOT MEASURED BY THIS RUN: the other home case, ONE adapter going down and coming back up (where Firefox also gets ``down`` and ``up``, and a page may see ``offline`` and ``online``).
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure  # noqa: E402
import netlab  # noqa: E402
import rows  # noqa: E402
import step0  # noqa: E402
from events import now_ms  # noqa: E402
from measure import NAMES, PAGES, WINDOW_S, Harness, ms_text  # noqa: E402
from pagesrv import PageServer  # noqa: E402
from peer import Peer, PeerError  # noqa: E402

lab = netlab.lab
wait_until = netlab.wait_until

PAGE = lab.v4(203, 0, 113, 50)
PEER = lab.v4(203, 0, 113, 60)
MOZ_LOG = "timestamp,sync,nsNotifyAddr:5,nsHttp:5,nsHostResolver:5,nsWebSocket:5"
ROW_NAMES = ("idle_request", "stream", "name_resolved_before", "h3_open", "websocket_idle", "websocket_sender", "rtc_new", "rtc_open", "page_events", "tls_resumption", "firefox_own_requests", "changed_topic",
             "source_after_change", "idle_connections_closed", "websocket_ping", "h3_fallback_retry")
STIMULUS = ("Remove-NetIPAddress -IPAddress %s -Confirm:$false; New-NetIPAddress -InterfaceAlias %s -IPAddress %s -PrefixLength %d; Enable-NetAdapter -Name %s -Confirm:$false"
            % (netlab.MACHINE, netlab.ALIAS, step0.MOVED, netlab.MACHINE_PREFIX, step0.SECOND))
SUMMARY = ("Case B measures the home case in which a second adapter comes up while the first stays up and the source address changes (one call, one interface event). The other home case, ONE adapter going down and coming back up "
           "(where Firefox also gets `down` and `up`, and a page may see `offline` and `online`), is NOT measured by this run.")


def unmeasured(h: Harness, reason: str) -> None:
    for name in ROW_NAMES:
        h.row(name, "not measured: %s" % reason, measured=False)


def body(h: Harness) -> None:
    h.build({NAMES[key]: PAGE for key in ("h1", "h3", "h3b", "late", "sig", "stun")}, [PAGE, PEER], second_adapter=True)
    problem = h.document["second_adapter"]["error"]
    certificate, key = h.leaf(list(NAMES.values()))
    quic_certificate, quic_key = h.leaf([NAMES["h3"]], "quic")
    server = PageServer(h.events, PAGE, certificate, key, PAGES, NAMES, quic_certificate=quic_certificate, quic_key=quic_key)
    server.start()
    h.closers.append(server.stop)
    server.alt_port = server.h3_port or None
    peer = Peer(h.events, PEER, lambda _tag, port: (PEER, port))
    try:
        peer.start()
        h.closers.append(peer.stop)
        server.rtc = peer.answer
    except PeerError as failure:
        h.document["notes"]["peer_error"] = str(failure)
    origin = "https://%s:%d"
    server.config = {"h1": origin % (NAMES["h1"], server.tcp_port), "h3": origin % (NAMES["h3"], server.tcp_port), "h3b": origin % (NAMES["h3b"], server.tcp_port), "late": origin % (NAMES["late"], server.tcp_port),
                     "sig": origin % (NAMES["sig"], server.tcp_port), "ws": "wss://%s:%d/ws" % (NAMES["h1"], server.tcp_port), "stun": "stun:%s:%d" % (NAMES["stun"], server.stun_port)}
    h.document["notes"]["ports"] = {"server_tcp": server.tcp_port, "server_h3_udp": server.h3_port, "server_stun_udp": server.stun_port, "closed_udp_port": server.closed_port, "h3_error": server.h3_error,
                                    "hook_error": peer.hook_error}
    if problem:
        unmeasured(h, "the second adapter could not be made: %s" % problem)
        return
    if not h.launch():
        return
    failed = h.goto(server.config["h1"] + "/page.html")
    if failed is not None:
        raise RuntimeError("the page did not load: %s" % failed)
    h.poll()
    h.page_eval("window.__stage1()")
    h.stage("the first probe that used h3", lambda: h.page_eval("window.__h3 === true"))
    h.page_eval("window.__stage2()")

    def stage2_done() -> bool:
        sockets = all(h.have("ws_open", kind=k) or h.have("ws_error", kind=k) or h.have("ws_close", kind=k) for k in ("idle", "sender"))
        return bool(sockets and (h.have("stream_headers") or h.have("stream_error")) and (h.have("dc_open", tag="open") or h.have("pc_error", tag="open")))

    h.stage("the sockets, the stream and the peer connection", stage2_done)
    offsets: Dict[str, int] = {}
    pattern = re.compile(rb"ExcludeHttp3[^\n]*" + re.escape(NAMES["h3b"].encode("ascii")))
    found = {"yes": False}

    def exclusion_logged() -> bool:
        """The new whole lines of the browser's log, from where the last look ended (a log at nsHttp:5 is large): True once one says the fallback origin was excluded from HTTP/3."""
        for path in h.log.files():
            start = offsets.get(path.name, 0)
            try:
                with open(path, "rb") as handle:
                    handle.seek(start)
                    data = handle.read()
            except OSError:
                continue
            end = data.rfind(b"\n") + 1
            offsets[path.name] = start + end
            found["yes"] = found["yes"] or pattern.search(data[:end]) is not None
        return found["yes"]

    h.stage("a line of the browser's log that says the fallback origin was excluded from HTTP/3", exclusion_logged)
    h.page_eval("window.__stage3()")
    h.stage("the idle connection and the name resolved before the command", lambda: h.page_eval("window.__state.stage") == "ready")
    server.open_hole(server.closed_port)
    marks = h.mark()
    t_cmd = now_ms()
    ran = step0.run_command(STIMULUS)
    h.t_cmd = t_cmd
    h.document["notes"]["stimulus"] = {"command": STIMULUS, "exit": ran["exit"], "stderr": ran["stderr"], "script_start_ms": ran["script_start_ms"], "script_end_ms": ran["script_end_ms"]}
    if ran["exit"] != 0:
        unmeasured(h, "the command exited %s: %s" % (ran["exit"], ran["stderr"]))
        return
    ready, _last = netlab.wait_preferred([step0.MOVED], netlab.ALIAS, step0.ROW_GUARD_S)
    h.document["notes"]["moved_address_preferred"] = ready
    h.page_eval("window.__after()")
    wait_until(lambda: False, WINDOW_S, h.pump)       # the observation window: nothing but its end is waited for
    h.poll()
    h.document["notes"]["final_page"] = h.page_eval("window.__final()")
    assert h.made is not None
    context = rows.Context(h, t_cmd, "b", h.dns_records()[marks["dns"]:], h.made.read_services_log()[marks["services"]:], h.log.lines(marks["log"]))
    context.lines_before = [line for line in h.log.lines(None, marks["log"]) if "ExcludeHttp3" in line.body]
    for make in rows.PAGE_ROWS:
        try:
            make(context)
        except Exception as failure:      # noqa: BLE001 - a row that cannot be made is said and the others are made
            h.row(getattr(make, "__name__", "row"), "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    # the lab's plain site, for one fetch after the change: it takes the page away, so it comes after every reading of the page
    try:
        h.document["notes"]["plain_fetch"] = step0.fetch(h.driver, h.made, "after-change")
    except Exception as failure:      # noqa: BLE001
        h.document["notes"]["plain_fetch"] = {"source": "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:200])}
    for make_row in (lambda: rows.row_changed(context, 1), lambda: rows.row_source_after(context), lambda: rows.row_idle_connections(context), lambda: rows.row_ws_pings(context),
                     lambda: rows.row_h3_retry(context)):
        try:
            make_row()
        except Exception as failure:      # noqa: BLE001
            h.row("case B row", "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    stimulus = h.document["notes"]["stimulus"]
    for row in h.document["rows"]:
        if row["row"] == "changed_topic" and stimulus.get("script_start_ms") is not None and stimulus.get("script_end_ms") is not None:
            row["outcome"] += "; the stimulus call ran from %s to %s after t_cmd (the script's own clock)" % (ms_text(round(stimulus["script_start_ms"] - t_cmd, 1)), ms_text(round(stimulus["script_end_ms"] - t_cmd, 1)))
    h.document["notes"]["summary"] = SUMMARY


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--run", type=int, required=True)
    runner.add_argument("--out", type=Path, required=True)
    cleaner = sub.add_parser("cleanup")
    cleaner.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.command == "cleanup":
        return measure.cleanup()
    harness = Harness("b", args.run, args.out, MOZ_LOG, "moz-b.log")
    extra: Dict[str, Any] = {"stimulus": STIMULUS, "addresses": {"page_server": PAGE, "peer": PEER, "machine_before": netlab.MACHINE, "machine_after": step0.MOVED}}
    return harness.run(body, extra)


if __name__ == "__main__":
    raise SystemExit(main())
