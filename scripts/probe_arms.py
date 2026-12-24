"""TEMPORARY probe, never merged: what do Juggler events without a reply (X) and, on top, no body copy (Y) buy.

    python scripts/probe_arms.py <our firefox> <retail firefox> <out dir>

Arms, alternated: 0 the published engine; X content events are one message (no response, no RESPONSE_ACK); Y is X plus
NetworkObserver without the body copy; R retail without geckodriver's preferences. Timing launches have no profiler;
a few profiled launches count the raw messages of the three engines of ours.
"""
import glob
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time

import probe_juggler_messages as jm
import probe_parent_profile as base

CONTENT = "typeof Services !== 'undefined' && Services.appinfo.processType === 2"
EMIT = "emit: (...args) => void this._send(namespace, connectorId, ...args).catch(e => {}),"
# every variant: count each raw message of the channel (a marker is a no-op without the profiler)
RAW = [("this.transport.sendMessage(", "this._raw("),
       ("  async _send(namespace, connectorId, methodName, ...params) {",
        "  _raw(m) {\n    if (typeof ChromeUtils !== 'undefined') ChromeUtils.addProfilerMarker?.('JugglerRaw');\n"
        "    return this.transport.sendMessage(m);\n  }\n\n  async _send(namespace, connectorId, methodName, ...params) {")]
# X: kept in the queue only while there is no peer, so the order with the requests stays
NOTIFY = [(EMIT, "emit: (...args) => %s ? this._notify(namespace, connectorId, ...args) : void this._send(namespace, connectorId, ...args).catch(e => {})," % CONTENT),
          ("  async _send(namespace, connectorId, methodName, ...params) {",
           "  _notify(namespace, connectorId, methodName, ...params) {\n    if (this._disposed)\n      return;\n    const id = ++this._messageId;\n"
           "    const message = {requestId: id, uid: this._uid, methodName, params, namespace, noReply: true};\n"
           "    if (this._ready)\n      this._raw(message);\n    else\n"
           "      this._pendingMessages.set(id, {connectorId, resolve: () => {}, reject: () => {}, methodName, namespace, message});\n  }\n\n"
           "  async _send(namespace, connectorId, methodName, ...params) {"),
          ("      callback.sent = true;\n      this._raw(callback.message);",
           "      callback.sent = true;\n      this._raw(callback.message);\n      if (callback.message.noReply)\n        this._pendingMessages.delete(callback.message.requestId);"),
          ("        this._raw({responseId: data.requestId, error:", "        if (!data.noReply) this._raw({responseId: data.requestId, error:"),
          ("      if (connectedToUID === this._connectedToUID) {", "      if (!data.noReply && connectedToUID === this._connectedToUID) {")]
TEE = "    // Stealthfox 2026-12-13: the copy for the client is made"
NOBODY = [(TEE, "    try { this._originalListener.onDataAvailable(aRequest, aInputStream, aOffset, aCount); } catch (e) {}\n    return;\n" + TEE),
          ("pageNetwork._responseStorage.addResponseBody(this, file, this._responseBodySize, this._bodyLost);", ";")]
CLOSE = [(jm.MARK_CLOSE[0], jm.MARK_CLOSE[1].replace("await Services.profiler", "if (Services.profiler.IsActive()) await Services.profiler"))]
VARIANTS = {"0": {}, "X": {"juggler/SimpleChannel.js": NOTIFY}, "Y": {"juggler/SimpleChannel.js": NOTIFY, "juggler/NetworkObserver.js": NOBODY}}
ROUNDS = (("away", 30), ("frames", 15))


def patch(folder, extra):
    patches = {"juggler/SimpleChannel.js": list(RAW), "juggler/protocol/BrowserHandler.js": CLOSE}
    for suffix, more in extra.items():
        patches[suffix] = patches.get(suffix, []) + more
    path = os.path.join(folder, "omni.ja")
    found, done = jm.entries(path), set()
    with jm.zipfile.ZipFile(path + ".new", "w", jm.zipfile.ZIP_STORED) as new:
        for name, data in found:
            for suffix, changes in patches.items():
                if name.endswith(suffix):
                    text = data.decode("utf-8")
                    for before, after in changes:
                        assert before in text, (name, before)
                        # the raw send is replaced everywhere, the rest once
                        text = text.replace(before, after) if before == "this.transport.sendMessage(" else text.replace(before, after, 1)
                    if suffix.endswith("SimpleChannel.js"):      # the counter itself must still send
                        text = text.replace("    return this._raw(m);\n", "    return this.transport.sendMessage(m);\n")
                    data = text.encode("utf-8")
                    done.add(suffix)
            new.writestr(name, data)
    assert done == set(patches), done
    os.replace(path + ".new", path)


def on_start(folder, init_at):
    """The first DocumentLoadListener::OnStartRequest of the parent after the Init of the channel."""
    times = []
    for f in glob.glob(os.path.join(folder, "log-*")):
        for text in open(f, encoding="utf-8", errors="replace"):
            m = base.TS.match(text.rstrip("\n"))
            if m and m.group(2) == "Parent" and m.group(5).startswith("DocumentLoadListener OnStartRequest"):
                times.append(base.when_ms(m.group(1)))
    after = [t - init_at for t in times if t >= init_at]
    return round(min(after), 2) if after else None


def one(case, launch, exe, port, folder, profiled, out, clean):
    log = os.path.join(out, "server.jsonl")
    before = sum(1 for x in open(log) if x.startswith("{"))
    stop = threading.Event()
    watcher = threading.Thread(target=base.keep_every_version, args=(folder, stop))
    watcher.start()
    row = {}
    try:
        row.update(launch(case, exe, port, folder, profiled))
    except Exception as exc:  # noqa: BLE001 - a launch that failed is its own finding
        row["exception"] = str(exc).splitlines()[0][:200]
    time.sleep(1.0)
    stop.set()
    watcher.join()
    os.environ.clear()
    os.environ.update(clean)
    seen = [json.loads(x) for x in open(log) if x.startswith("{")][before:]
    if case == "away" and not profiled:
        _, times = base.windows_of_away(folder)
        row.update(times)
        other = [x for x in seen if x["path"] == "/other"]
        if other and row.get("init_at"):
            row["arrived_after_init"] = round(other[-1]["arrived"] - row["init_at"], 2)
            row["on_start_after_init"] = on_start(folder, row["init_at"])
    elif row.get("frames"):
        row["frame_ms"] = [round(b - a, 1) for a, b in row["frames"][1:]]
    return row


def raw_messages(folder):
    own = os.path.join(folder, "prof.json.parent")
    if not os.path.exists(own):
        return None
    with open(own, encoding="utf-8") as fh:
        prof = json.load(fh)
    total = 0
    todo = [prof]
    while todo:
        p = todo.pop()
        for th in p.get("threads", []):
            strings, schema = th["stringTable"], th["markers"]["schema"]
            for m in th["markers"]["data"]:
                name = m[schema["name"]]
                total += (strings[name] if isinstance(name, int) else name) == "JugglerRaw"
        todo += p.get("processes", [])
    return total


def spread(values):
    v = sorted(x for x in values if x is not None)
    if not v:
        return "none"
    return "%.2f [%.2f, %.2f] n=%d" % (statistics.median(v), v[len(v) // 10], v[(len(v) * 9) // 10], len(v))


def main():
    exe, retail_exe, out = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    os.makedirs(out, exist_ok=True)
    engines = {}
    for arm, extra in VARIANTS.items():
        copy = os.path.join(os.path.dirname(out), "engine-" + arm)
        shutil.copytree(os.path.dirname(exe), copy, symlinks=True)
        patch(copy, extra)
        engines[arm] = os.path.join(copy, os.path.basename(exe))
    server = subprocess.Popen([sys.executable, "-u", "-c", base.SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.path.join(out, "server.jsonl"), "w"), text=True)
    server.stdin.write(json.dumps(base.ROUTES) + "\n")
    server.stdin.flush()
    port = int(server.stdout.readline())
    clean = dict(os.environ)
    arms = [(a, base.ours, engines[a]) for a in VARIANTS] + [("R", base.retail_user, retail_exe)]
    rows = []
    for case, rounds in ROUNDS:
        for n in range(rounds):
            for arm, launch, binary in arms[n % 4:] + arms[:n % 4]:
                folder = os.path.join(out, "%s-%s-%02d" % (case, arm, n))
                os.makedirs(folder)
                row = dict(one(case, launch, binary, port, folder, False, out, clean), case=case, arm=arm)
                print(json.dumps({k: v for k, v in row.items() if k != "frames"}), flush=True)
                rows.append(row)
                shutil.rmtree(folder, ignore_errors=True)
    for case in ("frames", "away"):
        for n in range(2):
            for arm in VARIANTS:
                folder = os.path.join(out, "count-%s-%s-%d" % (case, arm, n))
                os.makedirs(folder)
                row = one(case, base.ours, engines[arm], port, folder, True, out, clean)
                print("RAW %s %s %d: %s %s" % (case, arm, n, raw_messages(folder), row.get("exception", "")), flush=True)
                shutil.rmtree(folder, ignore_errors=True)
    server.kill()
    json.dump(rows, open(os.path.join(out, "rows.json"), "w", encoding="utf-8"))
    keys = {"away": ("on_start_after_init", "arrived_after_init", "claim_ms", "decision_ms"), "frames": ("frame_ms",)}
    for case, names in keys.items():
        for key in names:
            got = {}
            for arm, _, _ in arms:
                sel = [r for r in rows if r["case"] == case and r["arm"] == arm]
                values = [x for r in sel for x in (r.get(key) or [])] if key == "frame_ms" else [r.get(key) for r in sel]
                print("== %s %s %s: %s | exceptions %d of %d" % (case, key, arm, spread(values), sum("exception" in r for r in sel), len(sel)), flush=True)
                clean_values = [v for v in values if v is not None]
                got[arm] = statistics.median(clean_values) if clean_values else None
            if all(v is not None for v in got.values()) and got["0"] != got["R"]:
                print("== %s %s share of the gap closed: X %.2f, Y %.2f" % (case, key, (got["0"] - got["X"]) / (got["0"] - got["R"]),
                                                                         (got["0"] - got["Y"]) / (got["0"] - got["R"])), flush=True)


if __name__ == "__main__":
    main()
