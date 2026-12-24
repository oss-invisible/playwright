"""Temporary probe (never merged): where /webrtc/RTCDataChannel-close.html stops, retail and ours in turn on one runner.
The traced copy of the page logs what its peer connections do; the plain page is the control. No address is ever logged."""
from __future__ import annotations

import argparse
import collections
import contextlib
import ipaddress
import json
import subprocess
import sys
import os
import re
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree

import run  # first: it puts tests/ and this folder on the path
import collect
import hunt

SOURCE = "webrtc/RTCDataChannel-close.html"
TRACED = "webrtc/invpw-close.html"
SPY = r"""<script>
(() => {
  const start = performance.now(), log = [], send = window.fetch.bind(window), json = JSON.stringify.bind(JSON);
  const post = () => send("/_invpw/collect.py", { method: "POST", body: json({ url: location.href + "?trace", tests: log }) });
  let count = 0, dirty = false;
  const say = (...what) => { log.push(Math.round(performance.now() - start) + " " + what.join(" ")); dirty = true; };
  setInterval(() => { if (dirty) { dirty = false; post(); } }, 500);
  const kind = c => !c || !c.candidate ? "end" : [c.type, c.protocol, (c.address || "").endsWith(".local") ? "mdns" : (c.address || "").includes(":") ? "v6" : "v4"].join("/");
  const watch = (channel, who) => { for (const name of ["open", "closing", "close", "error"]) channel.addEventListener(name, () => say(who, "channel", channel.id, name)); };
  const Native = window.RTCPeerConnection;
  window.RTCPeerConnection = class extends Native {
    constructor(...args) {
      super(...args);
      const who = this.who = "pc" + ++count;
      say(who, "new");
      for (const [name, state] of [["signalingstatechange", "signalingState"], ["icegatheringstatechange", "iceGatheringState"], ["iceconnectionstatechange", "iceConnectionState"], ["connectionstatechange", "connectionState"]])
        this.addEventListener(name, () => say(who, state, this[state]));
      this.addEventListener("icecandidate", e => say(who, "candidate", kind(e.candidate)));
      this.addEventListener("icecandidateerror", e => say(who, "candidateerror", e.errorCode));
      this.addEventListener("datachannel", e => { say(who, "datachannel", e.channel.id); watch(e.channel, who); });
    }
    createDataChannel(...args) { const channel = super.createDataChannel(...args); watch(channel, this.who); return channel; }
    close() { say(this.who, "close()"); return super.close(); }
  };
  for (const name of ["createOffer", "createAnswer", "setLocalDescription", "setRemoteDescription", "addIceCandidate"]) {
    const call = Native.prototype[name];
    window.RTCPeerConnection.prototype[name] = function (...args) {
      say(this.who, name, "called");
      return call.apply(this, args).then(v => { say(this.who, name, "done"); return v; }, e => { say(this.who, name, "rejected", e.name); throw e; });
    };
  }
  add_result_callback(t => say("RESULT", t.status, t.name));
  add_completion_callback(() => post());
})();
</script>
"""


def load(go, reports: Path, page: str) -> tuple:
    url = run.address("/" + page)
    main, trace = (reports / (collect.key_of(u) + ".json") for u in (url, url + "?trace"))
    main.unlink(missing_ok=True)
    trace.unlink(missing_ok=True)
    started = time.monotonic()
    go(url)
    while time.monotonic() < started + 90 and not main.exists():
        time.sleep(0.1)
    time.sleep(1)
    said = json.loads(main.read_text(encoding="utf-8")) if main.exists() else {}
    lines = json.loads(trace.read_text(encoding="utf-8"))["tests"] if trace.exists() else []
    tally = {}
    for row in said.get("tests", []):
        tally[row[1]] = tally.get(row[1], 0) + 1
    return {"seconds": round(time.monotonic() - started, 1), "harness": said.get("harness"), "tally": tally}, lines


HIDDEN: dict = {}


def mask(text: str) -> str:
    """Every address becomes a stable alias, so two snapshots still compare; loopback, multicast and unspecified stay."""
    def alias(kind, value):
        return HIDDEN.setdefault((kind, value.lower()), "%s%d" % (kind, len(HIDDEN) + 1))

    def address(found):
        try:
            ip = ipaddress.ip_address(found.group(0))
        except ValueError:
            return found.group(0)
        if ip.is_loopback or ip.is_multicast or ip.is_unspecified or str(ip) == "255.255.255.255":
            return found.group(0)
        return alias("ip", found.group(0))

    text = re.sub(r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f]{2}[-:]){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f])", lambda m: alias("mac", m.group(0)), text)
    text = re.sub(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d]|\.\d)", address, text)
    return re.sub(r"(?<![\w:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![\w:])", address, text)


SNAPSHOTS = {
    "firewall": "$p=@{}; Get-NetFirewallPortFilter -PolicyStore ActiveStore | %{$p[$_.InstanceID]=$_}; $a=@{}; Get-NetFirewallApplicationFilter -PolicyStore ActiveStore | %{$a[$_.InstanceID]=$_}; Get-NetFirewallRule -PolicyStore ActiveStore | %{'{0}|{1}|{2}|{3}|{4}|{5}|{6}|{7}' -f $_.DisplayName,$_.Direction,$_.Action,$_.Enabled,$_.Profile,$p[$_.InstanceID].Protocol,$p[$_.InstanceID].LocalPort,$a[$_.InstanceID].Program}",
    "joins": "netsh interface ipv4 show joins; netsh interface ipv6 show joins",
    "neighbors": "netsh interface ipv4 show neighbors; netsh interface ipv6 show neighbors",
    "route": "netsh interface ipv4 show route; netsh interface ipv6 show route",
    "udp": "Get-NetUDPEndpoint | %{'{0}|{1}|{2}' -f $_.LocalAddress,$_.LocalPort,(Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue).ProcessName}",
    "dnscache": "Get-DnsClientCache | %{'{0}|{1}|{2}' -f $_.Entry,$_.Type,$_.Data}",
    "profile": "Get-NetConnectionProfile | %{'{0}|{1}' -f $_.InterfaceAlias,$_.NetworkCategory}",
    "processes": "Get-Process | %{$_.ProcessName}",
    "services": "Get-Service | %{'{0}|{1}' -f $_.Name,$_.Status}",
}


def shell(command: str) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True, errors="replace").stdout


def snapshot(name: str, out: Path, work: Path) -> dict:
    got = {key: shell(command) for key, command in SNAPSHOTS.items()}
    raw = work / "wfp.xml"
    subprocess.run(["netsh", "wfp", "show", "filters", "file=%s" % raw], capture_output=True)
    items = []
    if raw.exists():
        for item in ElementTree.parse(raw).getroot().findall("./filters/item"):
            for tag in ("filterKey", "filterId", "effectiveWeight"):
                for child in item.findall(tag):
                    item.remove(child)
            items.append(" ".join(ElementTree.tostring(item, encoding="unicode").split()))
        raw.unlink()
    got["wfp"] = "\n".join(items)
    for key, text in got.items():
        got[key] = sorted(line.strip() for line in mask(text).splitlines() if line.strip())
        (out / ("snap-%s-%s.txt" % (name, key))).write_text("\n".join(got[key]), encoding="utf-8")
    print("SNAP %s %s" % (name, json.dumps({key: len(v) for key, v in got.items()})), flush=True)
    return got


def differ(a: str, b: str, snaps: dict) -> None:
    for key in snaps[a]:
        before, after = collections.Counter(snaps[a][key]), collections.Counter(snaps[b][key])
        for sign, lines in (("-", before - after), ("+", after - before)):
            for line in list(lines)[:40]:
                print("DIFF %s>%s %s %s %s" % (a, b, key, sign, line[:400]), flush=True)
            if len(lines) > 40:
                print("DIFF %s>%s %s %s ...%d more" % (a, b, key, sign, len(lines) - 40), flush=True)


LOGGING = {"MOZ_LOG": "timestamp,sync,mtransport:5,signaling:4,StunRequest:5,mdns_service:5,mdns_service::*:5", "RUST_LOG": "mdns_service=debug"}


def logged(phase: str, out: Path, work: Path, retail, trust_model: Path, reports: Path) -> None:
    logs = work / ("log-" + phase)
    logs.mkdir()
    os.environ.update(LOGGING, MOZ_LOG_FILE=str(logs / "moz"))
    try:
        with run.Retail(retail, 1, trust_model) as got:
            print("LOAD %s %s" % (phase, json.dumps(load(got.go, reports, SOURCE)[0])), flush=True)
    finally:
        for name in (*LOGGING, "MOZ_LOG_FILE"):
            os.environ.pop(name, None)
        for path in logs.iterdir():
            (out / ("%s-%s.txt" % (phase, path.name))).write_text(mask(path.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")


def cause(out: Path, work: Path, retail, trust_model: Path, reports: Path) -> None:
    snaps = {"start": snapshot("start", out, work)}
    logged("good", out, work, retail, trust_model, reports)
    time.sleep(10)
    snaps["retail"] = snapshot("retail", out, work)
    ours_apart(trust_model, reports)
    time.sleep(10)
    left = time.monotonic()
    snaps["ours"] = snapshot("ours", out, work)
    differ("start", "retail", snaps)
    differ("retail", "ours", snaps)
    logged("broken", out, work, retail, trust_model, reports)
    print("FLUSH %s" % shell("ipconfig /flushdns").strip().splitlines()[-1], flush=True)
    logged("flushed", out, work, retail, trust_model, reports)
    for minutes in (5, 10, 20):
        time.sleep(max(0, left + minutes * 60 - time.monotonic()))
        logged("after%d" % minutes, out, work, retail, trust_model, reports)
    snaps["end"] = snapshot("end", out, work)
    differ("ours", "end", snaps)


def ours_apart(trust_model: Path, reports: Path) -> None:
    code = ("import sys, json; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import dc\n"
            "with dc.run.ours(Path(sys.argv[2]), 1) as go: print('LOAD ours-child ' + json.dumps(dc.load(go, Path(sys.argv[3]), dc.SOURCE)[0]))")
    subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parent), str(trust_model), str(reports)], check=True)


SENDER = """import socket, time
group, loop = socket.inet_aton("224.0.0.251"), socket.inet_aton("127.0.0.1")
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("", 5353))
s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, loop)
s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, group + loop)
query = bytes(5) + bytes([1]) + bytes(6) + bytes([11]) + b"invpw-probe" + bytes([5]) + b"local" + bytes([0, 0, 1, 0, 1])
s.sendto(query, ("224.0.0.251", 5353))
time.sleep(1)
print("SENT")
"""


def cache(step: str) -> None:
    """The IPv4 destination cache: the interface headers and the rows of the mDNS group."""
    lines = mask(shell("netsh interface ipv4 show destinationcache")).splitlines()
    kept = [" ".join(x.split()) for x in lines if x.startswith("Interface") or "224.0.0.251" in x]
    print("CACHE %s %s" % (step, json.dumps(kept)), flush=True)


def route(trigger: str, retail, trust_model: Path, reports: Path) -> None:
    def measured(step):
        with run.Retail(retail, 1, trust_model) as got:
            print("LOAD %s %s" % (step, json.dumps(load(got.go, reports, SOURCE)[0])), flush=True)
        cache("after-" + step)

    cache("start")
    measured("retail-before")
    if trigger == "ours":
        ours_apart(trust_model, reports)
    else:
        print(subprocess.run([sys.executable, "-c", SENDER], capture_output=True, text=True, check=True).stdout.strip(), flush=True)
    cache("after-" + trigger)
    measured("retail-after-" + trigger)
    print("DELETE %s" % " ".join(shell("netsh interface ipv4 delete destinationcache").split()), flush=True)
    cache("after-delete")
    measured("retail-after-delete")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--minutes", type=float, default=20)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-wpt-"))
    reports = work / "reports"
    reports.mkdir()
    trust_model = work / "trust"
    run.cells.prepare_trust_model(run.retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    retail = run.retail.retail_executable()
    mode = os.environ.get("JOB", "0")
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"):
        start = time.monotonic()
        # Job 1: our browser starts, opens about:blank only and closes. Job 2: it loads the page in a Python of its own that exits.
        if mode == "1":
            with hunt.apart(run.ours(trust_model, 1)) as go:
                go("about:blank")
                time.sleep(5)
            print("LOAD ours-blank done", flush=True)
        if mode == "2":
            ours_apart(trust_model, reports)
        if mode == "3":
            cause(args.out, work, retail, trust_model, reports)
            return 0
        if mode in ("4", "5"):
            route("ours" if mode == "4" else "sender", retail, trust_model, reports)
            return 0
        rounds = 0
        while time.monotonic() < start + args.minutes * 60 and rounds < 30:
            with run.Retail(retail, 1, trust_model) as got:
                for n in range(3):
                    at = round(time.monotonic() - start)
                    print(f"LOAD retail round {rounds} load {n} at {at} {json.dumps(load(got.go, reports, SOURCE)[0])}", flush=True)
                holders(f"round-{rounds}")
            rules(f"round-{rounds}", {"retail": retail, "ours": run.ENGINE})
            rounds += 1
            time.sleep(10)
    return 0


def rules(when: str, programs: dict) -> None:
    """The firewall rules that name each browser's executable: direction, action, protocol and profile only."""
    for who, path in programs.items():
        script = ("Get-NetFirewallApplicationFilter -Program '%s' -ErrorAction SilentlyContinue | Get-NetFirewallRule | ForEach-Object "
                  "{ $p = $_ | Get-NetFirewallPortFilter; '{0} {1} {2} {3} {4}' -f $_.Direction, $_.Action, $p.Protocol, $_.Profile, $_.Enabled }")
        out = subprocess.run(["powershell", "-NoProfile", "-Command", script % str(Path(path).resolve()).replace("'", "''")],
                             capture_output=True, text=True).stdout.split("\n")
        print(f"RULES {when} {who} {json.dumps([x.strip() for x in out if x.strip()])}", flush=True)


def holders(phase: str) -> None:
    """Who holds the mDNS port on the runner while the measured browser runs."""
    names = {}
    for line in subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout.splitlines():
        part = line.split('","')
        if len(part) > 1:
            names[part[1]] = part[0].strip('"')
    for line in subprocess.run(["netstat", "-ano", "-p", "UDP"], capture_output=True, text=True).stdout.splitlines():
        part = line.split()
        if len(part) == 4 and part[1].endswith(":5353"):
            print(f"PORT {phase} {'v6' if part[1].startswith('[') else 'v4'} {names.get(part[3], '?')} {part[3]}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
