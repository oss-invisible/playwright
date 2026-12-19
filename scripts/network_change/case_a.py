"""Case A of the network-change measure: the public address changes behind the same router (retail Firefox 159, Windows).

    python scripts/network_change/case_a.py run --case a1 --run 1 --out DIR                         # A1: old flows get a reset
    python scripts/network_change/case_a.py run --case a2 --run 1 --out DIR --windivert DIR2        # A2: old flows are dropped in silence (WinDivert 2.2.2, the folder of its x64 files)
    python scripts/network_change/case_a.py cleanup --out DIR                                       # the lab torn down whatever state a failed run left

A user-space relay (``relay.py``) on a documentation address stands for the home router: the lab names the page uses resolve to it, it forwards TCP and UDP to the page server (``pagesrv.py``, a lab server on its own address) and its outgoing
sockets are bound to exit 1. Both exits and the relay's address exist on the lab adapter before the browser starts and are never touched: no interface changes, no event for the link service, no proxy in the browser.

THE ORDER OF A RUN. The lab (zone, adapter addresses, trust model); the page server, the relay and the WebRTC peer; the retail browser; the page; stage 1 (HTTP/3 probes until one says h3), stage 2 (two WebSockets, the stream, the peer
connection), stage 3 (the idle connection, the name resolved now); the marks; THE COMMAND (``relay.command``: new flows leave from exit 2, flows born before are old); the page's readings (``window.__after``); an observation window
of ``WINDOW_S`` seconds in which nothing is waited for but the end of the window; the rows.

A1 AND A2. In A1 the next payload the browser sends on an old flow is answered with a reset (``SO_LINGER`` 0); in A2 the old flows are dropped at the IP layer in both directions by the driver, opened at the command on the 4-tuples of the
flows the relay held then, with a second handle on the same filter that counts what the filter matched (the positive control: a count of 0 says the drop did not apply, and the control row says so). If the driver cannot be loaded every row
of A2 says ``not measured: <the error>`` and nothing else is built.

THE MODEL AND ITS LIMITS (also in the summary): a user-space relay sees payload and FIN, never a bare ACK or a keep-alive, so an old flow in A1 is answered with a reset only when the browser sends payload on it; the server's side of an old flow
is left open and drained (a router that forgot the mapping leaves it as it is), so the server learns nothing of it; the relay is on loopback-like local delivery: its addresses and the browser's are all local to the machine.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import measure  # noqa: E402
import netlab  # noqa: E402
import rows  # noqa: E402
import windivert  # noqa: E402
from events import now_ms  # noqa: E402
from measure import NAMES, PAGES, WINDOW_S, Harness  # noqa: E402
from pagesrv import PageServer  # noqa: E402
from peer import Peer, PeerError  # noqa: E402
from relay import Relay  # noqa: E402

lab = netlab.lab
wait_until = netlab.wait_until

#: The two public addresses of the home, the relay's address (where the lab's names lead), the page server's and the peer's addresses (documentation range, held by the lab adapter as hosts).
EXIT1 = lab.v4(203, 0, 113, 1)
EXIT2 = lab.v4(203, 0, 113, 2)
RELAY = lab.v4(203, 0, 113, 10)
PAGE = lab.v4(203, 0, 113, 50)
PEER = lab.v4(203, 0, 113, 60)
MODES = {"a1": "reset", "a2": "silence"}
MOZ_LOG = "timestamp,sync,nsNotifyAddr:5,nsHostResolver:5,nsHttp:5"
ROW_NAMES = ("idle_request", "stream", "name_resolved_before", "h3_open", "websocket_idle", "websocket_sender", "rtc_new", "rtc_open", "page_events", "tls_resumption", "firefox_own_requests", "changed_topic", "control")
SUMMARY = ("Model and limits: the relay is a user-space process that moves bytes between the browser and a lab server; it sees payload and FIN, never a bare ACK, so in A1 an old flow is reset only when the browser sends payload on it. "
           "The server's side of an old flow is left open and its bytes are thrown away. The browser's own packets and the relay's are local deliveries on one machine. Case A does not touch an interface: the link service "
           "of the browser has nothing to notify, and the changed-topic row says whether it did.")


def unmeasured(h: Harness, reason: str) -> None:
    for name in ROW_NAMES:
        h.row(name, "not measured: %s" % reason, measured=False)


def control_row(h: Harness, c: rows.Context, relay: Relay, drop_record: Optional[Dict[str, Any]]) -> None:
    totals = relay.totals()
    resets = [e for e in c.after(c.ev("relay_reset"))]
    arrived = [e for e in c.after(c.ev("relay_silence_payload_arrived"))]
    if relay.mode == "reset":
        outcome = "old TCP flows at the command: %d; resets sent on payload from the browser: %d (%s); server bytes thrown away: %d; flows born after the command: %d" % (
            totals["old_flows"], totals["resets_sent"], ", ".join("flow %s at %s" % (e["flow"], rows.ms_text(e["ms_after_command"])) for e in resets) or "none within %d s" % WINDOW_S,
            totals["server_bytes_thrown_away"], totals["new_flows"])
        h.row("control", outcome, **totals)
        return
    matched = (drop_record or {}).get("matched_packets", 0)
    if drop_record is None:
        h.row("control", "not measured: the driver was not opened", measured=False)
        return
    applied = matched > 0
    outcome = ("the drop applied: the filter matched %d packet(s) after the command (%s)" % (matched, ", ".join("%s %d packet(s), %d payload bytes, first at %s" % (
        name, row["packets"], row["payload_bytes"], rows.ms_text(round(row["first_ms"] - c.t, 1) if row["first_ms"] is not None else None)) for name, row in (drop_record.get("matched") or {}).items() if row["packets"]))
               if applied else "THE DROP DID NOT APPLY: the filter matched no packet after the command (%d flows named, form %s, loopback flag seen on %d packets)" % (
                   drop_record.get("flows", 0), drop_record.get("form"), drop_record.get("loopback_flag", 0)))
    outcome += "; payload of the browser that reached the relay on old flows after the command: %d bytes (%d event(s)); server bytes thrown away: %d" % (
        totals["silence_payload_bytes"], len(arrived), totals["server_bytes_thrown_away"])
    h.row("control", outcome, driver=drop_record, **totals)


def body(h: Harness, driver_dir: Optional[Path]) -> None:
    mode = MODES[h.case]
    drop: Optional[windivert.DropSession] = None
    if mode == "silence":
        if driver_dir is None:
            unmeasured(h, "no folder of the driver was given (--windivert)")
            return
        drop = windivert.DropSession(driver_dir)
        error = drop.probe()
        if error is not None:
            h.document["notes"]["driver_error"] = error
            unmeasured(h, error)
            return
    leaf_names = list(NAMES.values())
    h.build({NAMES[key]: RELAY for key in ("h1", "h3", "late", "sig", "stun")}, [EXIT1, EXIT2, RELAY, PAGE, PEER])
    certificate, key = h.leaf(leaf_names)
    events = h.events
    quic_certificate, quic_key = h.leaf([NAMES["h3"]], "quic")
    server = PageServer(events, PAGE, certificate, key, PAGES, NAMES, quic_certificate=quic_certificate, quic_key=quic_key)
    server.start()
    h.closers.append(server.stop)
    relay = Relay(events, RELAY, EXIT1, EXIT2, mode)
    h.closers.append(relay.stop)
    tcp_port = relay.add_tcp("web", (PAGE, server.tcp_port))
    h3_port = relay.add_udp("h3", (PAGE, server.h3_port)) if server.h3_port else None
    stun_port = relay.add_udp("stun", (PAGE, server.stun_port))
    server.alt_port = h3_port
    peer = Peer(events, PEER, lambda tag, port: (RELAY, relay.add_udp("peer-%s" % tag, (PEER, port), each=True)))
    try:
        peer.start()
        h.closers.append(peer.stop)
        server.rtc = peer.answer
    except PeerError as failure:
        h.document["notes"]["peer_error"] = str(failure)
    origin = "https://%s:%d"
    server.config = {"h1": origin % (NAMES["h1"], tcp_port), "h3": origin % (NAMES["h3"], tcp_port), "h3b": None, "late": origin % (NAMES["late"], tcp_port), "sig": origin % (NAMES["sig"], tcp_port),
                     "ws": "wss://%s:%d/ws" % (NAMES["h1"], tcp_port), "stun": "stun:%s:%d" % (NAMES["stun"], stun_port)}
    h.document["notes"]["ports"] = {"relay_tcp": tcp_port, "relay_h3_udp": h3_port, "relay_stun_udp": stun_port, "server_tcp": server.tcp_port, "server_h3_udp": server.h3_port, "server_stun_udp": server.stun_port,
                                    "h3_error": server.h3_error, "hook_error": peer.hook_error}
    if not h.launch():
        return
    problem = h.goto(server.config["h1"] + "/page.html")
    if problem is not None:
        raise RuntimeError("the page did not load: %s" % problem)
    h.poll()
    h.page_eval("window.__stage1()")
    h.stage("the first probe that used h3", lambda: h.page_eval("window.__h3 === true"))
    h.page_eval("window.__stage2()")

    def stage2_done() -> bool:
        sockets = all(h.have("ws_open", kind=k) or h.have("ws_error", kind=k) or h.have("ws_close", kind=k) for k in ("idle", "sender"))
        return bool(sockets and (h.have("stream_headers") or h.have("stream_error")) and (h.have("dc_open", tag="open") or h.have("pc_error", tag="open")))

    h.stage("the sockets, the stream and the peer connection", stage2_done)
    h.page_eval("window.__stage3()")
    h.stage("the idle connection and the name resolved before the command", lambda: h.page_eval("window.__state.stage") == "ready")
    marks = h.mark()

    drop_record: Optional[Dict[str, Any]] = None
    t_cmd = now_ms()
    if drop is not None:
        flows = relay.live_tcp_flows()
        try:
            drop.start(flows, netlab.MACHINE, RELAY)
        except windivert.DriverError as failure:
            h.document["notes"]["driver_error"] = str(failure)
            unmeasured(h, str(failure))
            return
    relay.command(t_cmd)
    h.t_cmd = t_cmd
    h.page_eval("window.__after()")
    # A fixed observation window of a measure (what retail does during WINDOW_S is recorded), not a wait of a product test.
    wait_until(lambda: False, WINDOW_S, h.pump)       # the observation window: nothing but its end is waited for
    h.poll()
    h.document["notes"]["final_page"] = h.page_eval("window.__final()")
    if drop is not None:
        drop_record = drop.stop()
        events.add("drop_record", **{k: v for k, v in drop_record.items() if k != "first_packets"})
    assert h.made is not None
    context = rows.Context(h, t_cmd, mode, h.dns_records()[marks["dns"]:], h.made.read_services_log()[marks["services"]:], h.log.lines(marks["log"]))
    for make in rows.PAGE_ROWS:
        try:
            make(context)
        except Exception as failure:      # noqa: BLE001 - a row that cannot be made is said and the others are made
            h.row(getattr(make, "__name__", "row"), "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    for make_row in (lambda: rows.row_changed(context, 0), lambda: control_row(h, context, relay, drop_record)):
        try:
            make_row()
        except Exception as failure:      # noqa: BLE001
            h.row("changed_topic or control", "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    try:
        h.row_happy_eyeballs(t_cmd)
    except Exception as failure:      # noqa: BLE001
        h.row("happy_eyeballs_state", "not measured: %s: %s" % (type(failure).__name__, " ".join(str(failure).split())[:300]), measured=False)
    h.document["notes"]["summary"] = SUMMARY
    if "peer_error" in h.document["notes"]:
        for row in h.document["rows"]:
            if row["row"] in ("rtc_new", "rtc_open") and row["measured"]:
                row["outcome"] += "; the peer could not be built (%s): the page's connections had no answer" % h.document["notes"]["peer_error"]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--case", choices=sorted(MODES), required=True)
    runner.add_argument("--run", type=int, required=True)
    runner.add_argument("--out", type=Path, required=True)
    runner.add_argument("--windivert", type=Path, default=None, help="the folder holding WinDivert.dll and WinDivert64.sys (A2 only)")
    cleaner = sub.add_parser("cleanup")
    cleaner.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.command == "cleanup":
        return measure.cleanup()
    harness = Harness(args.case, args.run, args.out, MOZ_LOG, "moz-%s.log" % args.case)
    extra = {"variant": MODES[args.case], "addresses": {"exit1": EXIT1, "exit2": EXIT2, "relay": RELAY, "page_server": PAGE, "peer": PEER}, "windivert": "2.2.2" if args.case == "a2" else None}
    return harness.run(lambda h: body(h, args.windivert), extra)


if __name__ == "__main__":
    raise SystemExit(main())
