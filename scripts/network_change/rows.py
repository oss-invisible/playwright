"""The rows of cases A and B: each one is read from the page's records, the servers' events, the relay's and the driver's records, the lab's DNS and services logs and the browser's log, every time against the control command (``t_cmd``).

The plan's table (section Case A) gives the readings; case B reads the same page rows and adds its own. A row says what was seen with its time after the command, or ``nothing within N s (observation window)``, or
``not measured: blocked: <what did not happen before the command>``. No row is a verdict.

    context = Context(harness, t_cmd, mode, dns_after, services_after, log_lines)
    for make in PAGE_ROWS: make(context)
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import step0
from measure import NAMES, STAGE_GUARD_S, WINDOW_S, Harness, ms_text

NOTHING = "nothing within %d s (observation window)" % WINDOW_S
#: The seconds of ``network.http.network-changed.timeout`` (modules/libpref/init/all.js:1217): an idle connection with no traffic is closed this long after the change.
NETWORK_CHANGED_TIMEOUT_MS = 5000.0
TYPE = re.compile(r" typ (\w+)")


class Context:
    def __init__(self, h: Harness, t_cmd: float, mode: str, dns_after: List[Dict[str, Any]], services_after: List[Dict[str, Any]], log_lines: List[Any]) -> None:
        self.h, self.t, self.mode = h, t_cmd, mode
        self.dns_after, self.services_after, self.log_lines = dns_after, services_after, log_lines
        #: The lines of the browser's log before the command (case B reads the exclusion of an origin from HTTP/3 in them).
        self.lines_before: List[Any] = []
        self.events = h.events.since(0)
        self.page = h.page

    def rel(self, moment: float) -> float:
        return round(moment - self.t, 1)

    def after(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [item for item in items if item["t"] >= self.t]

    def before(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [item for item in items if item["t"] < self.t]

    def ev(self, *kinds: str) -> List[Dict[str, Any]]:
        return [e for e in self.events if e["kind"] in kinds]

    def page_ev(self, *names: str, **match: Any) -> List[Dict[str, Any]]:
        return [r for r in self.page if r["ev"] in names and all(r.get(k) == v for k, v in match.items())]

    def accepted_before(self) -> Dict[int, Dict[str, Any]]:
        return {e["conn"]: e for e in self.ev("srv_accept") if e["t"] < self.t}

    def blocked(self, row: str, what: str) -> Dict[str, Any]:
        return self.h.row(row, "not measured: blocked: %s" % what, measured=False)


def runs(items: List[Tuple[float, str]]) -> str:
    """``[(ms, value)]`` as ``value x N from +ms`` for each run of the same value, in order; ``-`` when there is none."""
    out: List[List[Any]] = []
    for moment, value in items:
        if out and out[-1][1] == value:
            out[-1][2] += 1
        else:
            out.append([moment, value, 1])
    return "; ".join("%s x%d from %s" % (value, count, ms_text(moment)) for moment, value, count in out) or "-"


def timing_summary(timing: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The Resource Timing fields of the plan, as the page read them (ms of the page's clock) and the three durations they give."""
    if not timing:
        return {"timing": None}
    return {"timing": timing, "dns_ms": round(timing["dnsEnd"] - timing["dnsStart"], 2), "connect_ms": round(timing["connectEnd"] - timing["connectStart"], 2),
            "secure_ms": round(timing["connectEnd"] - timing["secureStart"], 2) if timing.get("secureStart") else 0.0, "protocol": timing.get("protocol")}


def request_row(c: Context, row: str, tag: str) -> Dict[str, Any]:
    """The outcome of the request ``tag`` made after the command, and what the server saw of it (how many times, on which connection, from which address)."""
    start = next((r for r in c.page_ev("req_start", tag=tag)), None)
    if start is None:
        return c.h.row(row, "not measured: the page never started the request", measured=False)
    end = next((r for r in c.page if r["ev"] in ("req_done", "req_fail") and r.get("id") == start["id"]), None)
    seen = [e for e in c.ev("srv_request") if e.get("id") == start["id"]]
    accepts = {e["conn"]: e for e in c.ev("srv_accept")}
    where = []
    for e in seen:
        accepted = accepts.get(e["conn"])
        age = "old connection (accepted %s before the command)" % ms_text(c.rel(accepted["t"])) if accepted and accepted["t"] < c.t else "new connection (accepted %s after the command)" % ms_text(c.rel(accepted["t"])) if accepted else "connection unknown"
        where.append("conn %s, request %s on it, %s, from %s at %s" % (e["conn"], e["n"], age, e["peer"], ms_text(c.rel(e["t"]))))
    detail: Dict[str, Any] = {"id": start["id"], "server_requests": len(seen), "server": where}
    if end is None:
        page = "pending: %s" % NOTHING
    elif end["ev"] == "req_done":
        page = "ok, status %s, answered %s after the command (%.0f ms long)" % (end["status"], ms_text(c.rel(end["t"])), end["ms"])
        detail.update(timing_summary(end.get("timing")))
        detail["body"] = end.get("body")
    else:
        page = "failed: %s (%s) %s after the command (%.0f ms long)" % (end["error"], end["message"], ms_text(c.rel(end["t"])), end["ms"])
    server = "the server saw it %d time(s)%s" % (len(seen), (": " + " | ".join(where)) if where else "")
    return c.h.row(row, "page: %s; %s" % (page, server), **detail)


# ----------------------------------------------------------------------------------------------------------------------------------------------- the page rows

def row_idle_request(c: Context) -> Dict[str, Any]:
    if c.h.have("req_done", tag="idle_prime") is None:
        return c.blocked("idle_request", "the request that leaves the connection idle never completed before the command")
    return request_row(c, "idle_request", "after_idle")


def row_stream(c: Context) -> Dict[str, Any]:
    if not c.before(c.page_ev("stream_headers")):
        return c.blocked("stream", "the streaming answer never began before the command")
    chunks = c.after(c.page_ev("stream_chunk"))
    last_before = c.before(c.page_ev("stream_chunk"))
    ended = next(iter(c.after(c.page_ev("stream_error", "stream_end"))), None)
    if ended is not None:
        page = "%s %s after the command (%s, %s); %d chunk(s) after the command" % (ended["ev"], ms_text(c.rel(ended["t"])), ended.get("error", ended.get("how")), ended.get("message", ""), len(chunks))
    else:
        page = "no end and no error within %d s (observation window); %d chunk(s) after the command, the last at %s (the last one before it at %s)" % (
            WINDOW_S, len(chunks), ms_text(c.rel(chunks[-1]["t"])) if chunks else "none", ms_text(c.rel(last_before[-1]["t"])) if last_before else "none")
    end = next((e for e in c.ev("srv_stream_end") if e["t"] >= c.t), None)
    last_sent = [e for e in c.ev("srv_stream_chunk") if e["t"] >= c.t]
    server = ("the old connection ended %s after the command: %s" % (ms_text(c.rel(end["t"])), end["how"]) if end is not None
              else "the old connection never ended within %d s (the server was still writing: chunk events %d, last seq %s)" % (WINDOW_S, len(last_sent), last_sent[-1]["seq"] if last_sent else "-"))
    relay = [e for e in c.ev("relay_discard_first") if e["t"] >= c.t]
    return c.h.row("stream", "page: %s; server: %s%s" % (page, server, "; relay: first server bytes thrown away at %s" % ms_text(relay[0]["ms_after_command"]) if relay else ""),
                   chunks_after=len(chunks), page_end=ended)


def row_name_resolved_before(c: Context) -> Dict[str, Any]:
    before = c.h.have("req_done", tag="late_before")
    if before is None:
        return c.blocked("name_resolved_before", "the request that resolves the name before the command never completed")
    again = [r for r in c.dns_after if str(r.get("name", "")).lower() == NAMES["late"]]
    row = request_row(c, "name_resolved_before", "after_late")
    row["outcome"] += "; the name was resolved %.1f s before the command; the lab's DNS asked again after it: %s" % ((c.t - before["t"]) / 1000.0, ("yes (%s)" % ", ".join("%s" % r.get("type") for r in again)) if again else "no")
    row["detail"]["dns_questions_after"] = [{"type": r.get("type"), "transport": r.get("transport")} for r in again]
    return row


def row_h3_open(c: Context) -> Dict[str, Any]:
    probes = [r for r in c.page_ev("req_done", tag="h3")]
    if not any(r["t"] < c.t and r.get("timing") and r["timing"].get("protocol") == "h3" for r in probes):
        return c.blocked("h3_open", "no probe used h3 (nextHopProtocol) before the command")
    series = []
    for r in c.after(c.page_ev("req_done", "req_fail", tag="h3")):
        series.append((c.rel(r["t"]), ((r.get("timing") or {}).get("protocol") or "?") if r["ev"] == "req_done" else "failed:%s" % r.get("error")))
    started = {r["id"] for r in c.after(c.page_ev("req_start", tag="h3"))}
    finished = {r["id"] for r in c.after(c.page_ev("req_done", "req_fail", tag="h3"))}
    paths = c.after(c.ev("h3_path"))
    handshakes = c.after(c.ev("h3_handshake"))
    tcp = [e for e in c.after(c.ev("srv_request")) if str(e.get("host", "")).split(":")[0] == NAMES["h3"]]
    server = "QUIC paths seen after the command: %s; new QUIC handshakes: %d; requests to the name over TCP: %d" % (
        "; ".join("conn h3-%s from %s%s at %s" % (e["cid"], e["peer"], (" (was %s)" % e["previous"]) if e.get("previous") else " (first)", ms_text(c.rel(e["t"]))) for e in paths) or "none", len(handshakes), len(tcp))
    return c.h.row("h3_open", "page: next requests after the command: %s; sent after the command and unanswered at the end: %d; server: %s" % (runs(series), len(started - finished), server),
                   series=series, paths=paths, tcp_requests=len(tcp))


def row_websocket(c: Context, kind: str) -> Dict[str, Any]:
    name = "websocket_" + kind
    if not c.before(c.page_ev("ws_open", kind=kind)):
        return c.blocked(name, "the WebSocket '%s' never opened before the command" % kind)
    seen = [r for r in c.after(c.page_ev("ws_close", "ws_error", "ws_message", "ws_sent", "ws_send_error", kind=kind))]
    page = "; ".join("%s%s at %s" % (r["ev"], (" (code %s, clean %s)" % (r["code"], r["clean"])) if r["ev"] == "ws_close" else (" %r" % r["data"]) if r["ev"] == "ws_message" else "", ms_text(c.rel(r["t"]))) for r in seen) or NOTHING
    opened = next((e for e in c.ev("srv_ws_open") if e["ws_kind"] == kind), None)
    if opened is None:
        server = "not measured: the server has no record of the socket"
    else:
        frames = [e for e in c.after(c.ev("srv_ws_frame")) if e["ws"] == opened["ws"]]
        ended = next((e for e in c.after(c.ev("srv_ws_end")) if e["ws"] == opened["ws"]), None)
        server = "frames after the command: %s; %s" % ("; ".join("%s %s at %s" % (e["direction"], e["opcode"], ms_text(c.rel(e["t"]))) for e in frames) or "none",
                                                      ("socket ended %s: %s" % (ms_text(c.rel(ended["t"])), ended["how"])) if ended else "socket not ended within %d s" % WINDOW_S)
    return c.h.row(name, "page: %s; server: %s" % (page, server), page_events=seen)


def candidates_of(records: List[Dict[str, Any]]) -> List[Tuple[str, str, float]]:
    """``(type, address, time)`` of each candidate string the page's events carried."""
    out = []
    for r in records:
        text = r.get("cand")
        if not text:
            continue
        found = TYPE.search(text)
        fields = text.split()
        out.append((found.group(1) if found else "?", fields[4] if len(fields) > 4 else "?", r["t"]))
    return out


def states_text(c: Context, records: List[Dict[str, Any]]) -> str:
    return "; ".join("%s %s at %s" % ("ice" if r["ev"] == "pc_ice" else "connection" if r["ev"] == "pc_conn" else r["ev"], r.get("state", r.get("message", "")), ms_text(c.rel(r["t"]))) for r in records) or "none"


def row_rtc_new(c: Context) -> Dict[str, Any]:
    mine = [r for r in c.page if r.get("tag") == "new" and r["ev"].startswith(("pc_", "dc_"))]
    if not mine:
        return c.h.row("rtc_new", "not measured: the page never started the connection", measured=False)
    found = candidates_of([r for r in mine if r["ev"] == "pc_candidate"])
    stun = c.after(c.ev("stun_binding"))
    reflexive = ["%s (at %s)" % (address, ms_text(c.rel(moment))) for kind, address, moment in found if kind == "srflx"]
    errors = [r for r in mine if r["ev"] == "pc_error"]
    return c.h.row("rtc_new", "page: reflexive candidates: %s; host candidates: %d; states: %s%s; lab STUN saw source(s) after the command: %s" % (
        ", ".join(reflexive) or "none", sum(1 for k, _a, _m in found if k == "host"), states_text(c, [r for r in mine if r["ev"] in ("pc_ice", "pc_conn")]),
        ("; error: %s" % errors[0]["message"]) if errors else "", ", ".join("%s at %s" % (e["src"], ms_text(c.rel(e["t"]))) for e in stun) or "none"),
        candidates=found, stun_sources=[e["src"] for e in stun])


def row_rtc_open(c: Context) -> Dict[str, Any]:
    if not c.before(c.page_ev("dc_open", tag="open")):
        return c.blocked("rtc_open", "the peer connection never opened its data channel before the command")
    states = c.after(c.page_ev("pc_ice", "pc_conn", "dc_close", "pc_error", tag="open"))
    candidates = candidates_of(c.after(c.page_ev("pc_candidate", tag="open")))
    peer_states = c.after([e for e in c.ev("peer_state") if e.get("tag") == "open"])
    peer_stun = c.after(c.ev("peer_stun"))
    forwarded = c.after([e for e in c.ev("relay_udp_out") if str(e.get("route", "")).startswith("peer-open")])
    rebinds = c.after([e for e in c.ev("relay_udp_rebind") if str(e.get("route", "")).startswith("peer-open")])
    sources = sorted({e["src"] for e in peer_stun})
    leaves = sorted({e["from_address"] for e in forwarded})
    peer = "peer states: %s; STUN messages the peer received after the command: %d from %s (first at %s); relay: datagrams to the peer left from %s, rebinding events %d" % (
        "; ".join("%s %s at %s" % (e["what"], e["state"], ms_text(c.rel(e["t"]))) for e in peer_states) or "none", len(peer_stun), ", ".join(sources) or "none",
        ms_text(c.rel(peer_stun[0]["t"])) if peer_stun else "-", ", ".join(leaves) or "no datagram", len(rebinds))
    return c.h.row("rtc_open", "page: state changes after the command: %s; candidate events after the command: %s; %s" % (
        states_text(c, states) if states else NOTHING, ", ".join("%s %s" % (k, a) for k, a, _m in candidates) or "none", peer),
        peer_sources=sources, relay_from=leaves)


def row_page_events(c: Context) -> Dict[str, Any]:
    events = c.after(c.page_ev("page_event"))
    before = c.h.have("onLine_before")
    called = c.h.have("after_called")
    final = c.h.document["notes"].get("final_page")
    return c.h.row("page_events", "events after the command: %s; navigator.onLine: before %s, at the call %s, at the end %s" % (
        "; ".join("%s at %s" % (e["name"], ms_text(c.rel(e["t"]))) for e in events) or NOTHING, before["onLine"] if before else "-", called["onLine"] if called else "-",
        final["onLine"] if isinstance(final, dict) else "-"), events=events)


def row_tls(c: Context) -> Dict[str, Any]:
    accepts = c.after(c.ev("srv_accept"))
    earlier = c.before(c.ev("srv_accept"))
    text = "; ".join("conn %s to %s from %s, %s, at %s" % (e["conn"], e["host"], e["peer"], "RESUMED" if e["resumed"] else "full handshake", ms_text(c.rel(e["t"]))) for e in accepts) or "no new TLS connection within %d s" % WINDOW_S
    return c.h.row("tls_resumption", "new connections after the command: %s; before the command: %d connections, %d resumed" % (text, len(earlier), sum(1 for e in earlier if e["resumed"])), accepts=accepts)


def row_firefox_requests(c: Context) -> Dict[str, Any]:
    portal = [r for r in c.services_after if r.get("service") == "portal" and r.get("event") == "request"]
    names = sorted({str(r.get("name")) for r in c.dns_after if str(r.get("name", "")).lower() in ("example.org", "cloudflare-dns.com", "firefox-portal-detection.com", "ipv4only.arpa")})
    return c.h.row("firefox_own_requests", "after the command (order only: the lab's records carry no time): portal requests %d (%s); connectivity names asked of the lab's DNS: %s" % (
        len(portal), ", ".join(sorted({str(r.get("path")) for r in portal})) or "none", ", ".join(names) or "none"), portal=len(portal), names=names)


def row_changed(c: Context, expected: int) -> Dict[str, Any]:
    """The count of ``network:link-status-changed=changed`` after the command, with every other topic the link service notified, from the browser's log."""
    read = step0.read_log(c.log_lines, c.t)
    topics: Dict[str, float] = {}
    for item in read["notified"]:
        topics.setdefault("%s=%s" % (item["topic"], item["data"]), item["ms_after_cmd"])
    count = read["changed_count"]
    first = next((n["ms_after_cmd"] for n in read["notified"] if n["topic"] == step0.TOPIC and n["data"] == step0.CHANGED), None)
    text = ("changed count %d, expected %d" % (count, expected)) if count != expected else "changed count %d (as expected)" % count
    since = c.h.document.get("first_line_ms")
    if since is not None and c.t - since < step0.COOL_DOWN_MS:
        text += "; the command came %.0f ms after the first line of the link service, under its %d ms cool-down: the count may be 0 because of it" % (c.t - since, step0.COOL_DOWN_MS)
    return c.h.row("changed_topic", "%s; first changed at %s; every notification after the command: %s; adapter checks %d, coalescing periods %d" % (
        text, ms_text(first), "; ".join("%s at %s" % (k, ms_text(v)) for k, v in topics.items()) or "none", read["checks"], read["coalescing_started"]), log=read)


def row_source_after(c: Context) -> Dict[str, Any]:
    """The source address the lab saw before and after the change: the page server's connections, and the lab's plain site for one fetch made after the window (the page is left for it)."""
    sources_before = sorted({e["peer"].rsplit(":", 1)[0] for e in c.before(c.ev("srv_accept"))})
    sources_after = sorted({e["peer"].rsplit(":", 1)[0] for e in c.after(c.ev("srv_accept"))})
    fetch = c.h.document["notes"].get("plain_fetch") or {}
    return c.h.row("source_after_change", "the page server saw connections from %s before the command and from %s after it; the lab's plain site saw %s for one fetch made after the window (accepted from %s)" % (
        ", ".join(sources_before) or "none", ", ".join(sources_after) or "none", fetch.get("source", "no fetch was made"), ", ".join(fetch.get("accepted_sources") or []) or "none"), plain_fetch=fetch)


def row_idle_connections(c: Context) -> Dict[str, Any]:
    """Which HTTP connections were open and idle at the change, when each closed and how, against the ``NETWORK_CHANGED_TIMEOUT_MS`` of the traffic check."""
    accepted = c.accepted_before()
    paths: Dict[int, List[str]] = {}
    for e in c.ev("srv_request"):
        paths.setdefault(e["conn"], []).append(e["path"])
    ends = {e["conn"]: e for e in c.ev("srv_conn_end")}
    inside, later, never, other = [], [], [], []
    for conn, accept in sorted(accepted.items()):
        kinds = paths.get(conn, [])
        if "/ws" in kinds or "/stream" in kinds:
            other.append("conn %s (%s)" % (conn, "websocket" if "/ws" in kinds else "stream"))
            continue
        end = ends.get(conn)
        if end is not None and end["t"] < c.t:
            continue
        if end is None:
            never.append("conn %s (%s)" % (conn, accept["host"]))
        else:
            moment = c.rel(end["t"])
            (inside if moment <= NETWORK_CHANGED_TIMEOUT_MS else later).append("conn %s (%s) at %s: %s" % (conn, accept["host"], ms_text(moment), end["how"]))
    return c.h.row("idle_connections_closed", "HTTP connections open at the change: closed within %d ms: %s; closed later: %s; still open at the end of the window: %s (not counted: %s)" % (
        NETWORK_CHANGED_TIMEOUT_MS, "; ".join(inside) or "none", "; ".join(later) or "none", "; ".join(never) or "none", "; ".join(other) or "none"), within=inside, later=later, open=never)


def row_ws_pings(c: Context) -> Dict[str, Any]:
    """The ping on each open WebSocket, from the server's log of the frames after the command."""
    opened = {e["ws"]: e["ws_kind"] for e in c.ev("srv_ws_open")}
    pings = [e for e in c.after(c.ev("srv_ws_frame")) if e["opcode"] == "ping" and e["direction"] == "in"]
    return c.h.row("websocket_ping", "pings the server received after the command: %s" % ("; ".join("%s socket at %s" % (opened.get(e["ws"], "?"), ms_text(c.rel(e["t"]))) for e in pings) or NOTHING),
                   pings=[(opened.get(e["ws"]), c.rel(e["t"])) for e in pings])


#: The lines of the browser's log for a session of HTTP/3 (netwerk/protocol/http/Http3Session.cpp): ``Init`` names the origin and the session, ``Close`` ends it. A session address is reused later by other objects, so a pair is kept only until the next ``Init`` of the same address.
H3_INIT = re.compile(r"Http3Session::Init origin=(?P<origin>[^,\s]+),.*\[this=(?P<session>[0-9a-fA-F]+)\]")
H3_CLOSE = re.compile(r"Http3Session::Close \[this=(?P<session>[0-9a-fA-F]+)\]")


def h3_sessions(lines: List[Any], origin: str) -> List[Dict[str, Any]]:
    """The sessions of HTTP/3 the log shows for ``origin``, in order: the time of ``Init`` and of the ``Close`` of the same session on the same thread (None when the log has none)."""
    sessions: List[Dict[str, Any]] = []
    open_by_key: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for line in lines:
        found = H3_INIT.search(line.body)
        if found is not None:
            key = (line.thread, found.group("session"))
            open_by_key.pop(key, None)
            if found.group("origin") == origin:
                item = {"init": line.epoch_ms, "close": None}
                sessions.append(item)
                open_by_key[key] = item
            continue
        found = H3_CLOSE.search(line.body)
        if found is not None:
            item = open_by_key.pop((line.thread, found.group("session")), None)
            if item is not None:
                item["close"] = line.epoch_ms
    return sessions


def row_h3_retry(c: Context) -> Dict[str, Any]:
    """Whether an origin that had fallen back from HTTP/3 tries it again after the change, as the retail browser is: with Happy Eyeballs on (it turns the pref on a few seconds after it starts), where no exclusion line is written
    (nsHttpHandler.cpp:2842 returns before it). The browser's own lines: a session of HTTP/3 for the origin that opens (``Http3Session::Init``) and closes (``Http3Session::Close``) before the command and after it, and the datagrams that
    reach the port nothing answers after the command."""
    name = NAMES["h3b"]
    state = c.h.document["notes"].get("happy_eyeballs") or {}
    if not c.h.document["notes"].get("flip_seen_before_probes"):
        return c.blocked("h3_fallback_retry", "the log had no PrefsChanged line for network.http.happy_eyeballs_enabled within %d s of the start, before the probes of the origin began, so Happy Eyeballs was in an unknown state" % STAGE_GUARD_S)
    before = [s for s in h3_sessions(c.lines_before, name) if s["close"] is not None]
    if not before:
        return c.blocked("h3_fallback_retry", "no line of the browser's log says a session of HTTP/3 for the origin opened and closed before the command (no 'Http3Session::Init' naming it followed by its 'Http3Session::Close')")
    if not c.ev("hole_open"):
        refused = c.ev("hole_refused")
        return c.h.row("h3_fallback_retry", "not measured: the UDP port could not be bound at the command: %s" % (refused[0]["error"] if refused else "no record"), measured=False)
    after = [s for s in h3_sessions(c.log_lines, name) if s["init"] is not None]
    holes = c.after(c.ev("hole_datagram"))
    series = [(c.rel(r["t"]), ((r.get("timing") or {}).get("protocol") or "?") if r["ev"] == "req_done" else "failed:%s" % r.get("error")) for r in c.after(c.page_ev("req_done", "req_fail", tag="h3b"))]
    first = before[0]
    return c.h.row("h3_fallback_retry", "Happy Eyeballs on (the log names the pref %d time(s), %s s after its first line; %d connection attempt lines before the command), so no exclusion line: sessions of HTTP/3 for the origin that opened and closed before the command: %d (the first at %s, closed %s after); "
                   "sessions that opened after the command: %d, %d closed (the first at %s); QUIC datagrams that reached the port after the command: %d%s; probes to the origin after the command: %s" % (
                       state["flip_lines"], state["flip_first_after_first_log_line_s"], state.get("attempt_lines_before_command", 0), len(before), ms_text(c.rel(first["init"])) if first["init"] is not None else "-",
                       ms_text(round(first["close"] - first["init"], 1)) if first["init"] is not None else "-", len(after), sum(1 for s in after if s["close"] is not None),
                       ms_text(c.rel(after[0]["init"])) if after else "-", len(holes), (", the first at %s" % ms_text(c.rel(holes[0]["t"]))) if holes else " (none within %d s)" % WINDOW_S, runs(series)),
                   sessions_before=len(before), sessions_after=len(after), datagrams=len(holes), happy_eyeballs=state)


PAGE_ROWS = (row_idle_request, row_stream, row_name_resolved_before, row_h3_open, lambda c: row_websocket(c, "idle"), lambda c: row_websocket(c, "sender"), row_rtc_new, row_rtc_open, row_page_events, row_tls,
             row_firefox_requests)
