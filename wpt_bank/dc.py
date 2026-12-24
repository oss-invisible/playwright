"""Temporary probe (never merged): where /webrtc/RTCDataChannel-close.html stops, retail and ours in turn on one runner.
The traced copy of the page logs what its peer connections do; the plain page is the control. No address is ever logged."""
from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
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
    counts, shown = {}, {}
    with run.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"):
        text = (args.wpt / SOURCE).read_text(encoding="utf-8")
        mark = '<script src="RTCPeerConnection-helper.js"></script>'
        if text.count(mark) != 1:
            raise RuntimeError("the test page changed")
        (args.wpt / TRACED).write_text(text.replace(mark, SPY + mark), encoding="utf-8")
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=run.SEED, binary_path=run.ENGINE, headless=True, timezone=run.ZONE, locale=run.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        def theirs():
            return run.Retail(retail, dpr, trust_model)

        def mine():
            return hunt.apart(run.ours(trust_model, dpr))

        # Which browser was already up, with one load of the page done, when the measured one started.
        phases = (("retail-alone", None, theirs), ("retail-after-retail", theirs, theirs), ("retail-after-ours", mine, theirs),
                  ("ours-after-retail", theirs, mine), ("retail-alone-again", None, theirs))
        for phase, before, measured in phases:
            with contextlib.ExitStack() as stack:
                def up(maker):
                    got = stack.enter_context(maker())
                    return got.go if isinstance(got, run.Retail) else got

                if before:
                    print(f"LOAD {phase} first {json.dumps(load(up(before), reports, SOURCE)[0])}", flush=True)
                go = up(measured)
                for n in range(6):
                    print(f"LOAD {phase} {n} {json.dumps(load(go, reports, SOURCE)[0])}", flush=True)
                    if n == 0:
                        holders(phase)
    return 0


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
