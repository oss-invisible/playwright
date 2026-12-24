"""Temporary probe (never merged): where /webrtc/RTCDataChannel-close.html stops, retail and ours in turn on one runner.
The traced copy of the page logs what its peer connections do; the plain page is the control. No address is ever logged."""
from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import os
import tempfile
import time
from pathlib import Path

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
            code = ("import sys, json; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import dc\n"
                    "with dc.run.ours(Path(sys.argv[2]), 1) as go: print('LOAD ours-child ' + json.dumps(dc.load(go, Path(sys.argv[3]), dc.SOURCE)[0]))")
            subprocess.run([sys.executable, "-c", code, str(Path(__file__).resolve().parent), str(trust_model), str(reports)], check=True)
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
