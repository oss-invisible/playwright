"""Probe, never merged: which Juggler messages one launch sends, and what its network observer costs per request.

The published engine is instrumented in place (profiler markers in SimpleChannel.js and NetworkObserver.js inside
omni.ja), then the same cells as probe_parent_profile run with the profiler and the markers are counted."""
import collections
import glob
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
import struct
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probe_parent_profile as base

MARK_SEND = ("const id = ++this._messageId;",
             "const id = ++this._messageId;\n    ChromeUtils?.addProfilerMarker?.('JugglerSend', undefined, `${namespace.split('-')[0]}.${methodName}`);")
MARK_RECV = ("  async _onMessageInternal(data) {",
             "  async _onMessageInternal(data) {\n    ChromeUtils?.addProfilerMarker?.('JugglerRecv', undefined, data.responseId ? 'response' : `${data.namespace?.split('-')[0]}.${data.methodName}`);")


def wrap(method, label):
    """Rename `method` and put a timed one with its name in front of it."""
    return ("\n  %s(" % method, "\n  %s(...args) {\n    const began = ChromeUtils.now();\n    try { return this._timed_%s(...args); }\n"
            "    finally { ChromeUtils.addProfilerMarker('JugglerNet', began, '%s'); }\n  }\n\n  _timed_%s(" % (method, method, label, method))


# every process writes its shutdown profile to one path and they overwrite each other: the parent dumps its own, children inside
MARK_CLOSE = ("    this._onclose();\n    Services.startup.quit(Ci.nsIAppStartup.eForceQuit);",
              "    await Services.profiler.dumpProfileToFileAsync(Services.env.get(\"MOZ_PROFILER_SHUTDOWN\") + \".parent\");\n"
              "    this._onclose();\n    Services.startup.quit(Ci.nsIAppStartup.eForceQuit);")

PATCHES = {
    "juggler/protocol/BrowserHandler.js": [MARK_CLOSE],
    "juggler/SimpleChannel.js": [MARK_SEND, MARK_RECV],
    "juggler/NetworkObserver.js": [wrap(m, m) for m in ("_sendOnRequest", "_sendOnResponse", "_sendOnRequestFinished",
                                                        "onDataAvailable", "onStartRequest", "onStopRequest")],
}


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    with open(path, "rb") as fh:
        blob = fh.read()
    if blob[4:8] != b"PK\x01\x02":
        with zipfile.ZipFile(path) as z:
            return [(i.filename, z.read(i.filename)) for i in z.infolist()]
    out, pos = [], 4
    while blob[pos:pos + 4] == b"PK\x01\x02":
        method, csize = struct.unpack_from("<H", blob, pos + 10)[0], struct.unpack_from("<I", blob, pos + 20)[0]
        n, extra, comment = struct.unpack_from("<HHH", blob, pos + 28)
        local = struct.unpack_from("<I", blob, pos + 42)[0]
        name = blob[pos + 46:pos + 46 + n].decode("utf-8")
        ln, lx = struct.unpack_from("<HH", blob, local + 26)
        data = blob[local + 30 + ln + lx:local + 30 + ln + lx + csize]
        out.append((name, zlib.decompress(data, -15) if method == 8 else data))
        pos += 46 + n + extra + comment
    return out


def instrument(folder):
    path = os.path.join(folder, "omni.ja")
    done = set()
    found = entries(path)
    with zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for name, data in found:
            for suffix, patches in PATCHES.items():
                if name.endswith(suffix):
                    text = data.decode("utf-8")
                    for before, after in patches:
                        assert before in text, (name, before)
                        text = text.replace(before, after, 1)
                    data = text.encode("utf-8")
                    done.add(suffix)
            new.writestr(name, data)
    assert done == set(PATCHES), done
    os.replace(path + ".new", path)


def count(folder):
    sends = collections.Counter()
    net = collections.defaultdict(list)

    def walk(prof):
        for th in prof.get("threads", []):
            schema, strings = th["markers"]["schema"], th["stringTable"]
            for m in th["markers"]["data"]:
                name = m[schema["name"]]
                name = strings[name] if isinstance(name, int) else name
                if not name.startswith("Juggler"):
                    continue
                data = m[schema["data"]] if len(m) > schema["data"] and m[schema["data"]] else {}
                text = data.get("name")
                text = strings[text] if isinstance(text, int) else text
                if name == "JugglerNet":
                    net[text].append(m[schema["endTime"]] - m[schema["startTime"]])
                else:
                    sends[(th.get("processType"), name, text)] += 1
        for child in prof.get("processes", []):
            walk(child)

    # every process writes its shutdown profile to the same path: the parent's, with the others inside, is the largest
    # concurrent writers can leave a version cut or mixed: the largest one that parses
    files = glob.glob(os.path.join(folder, "v*.json")) + glob.glob(os.path.join(folder, "prof.json"))
    own = os.path.join(folder, "prof.json.parent")
    print("== parent dump %s" % (os.path.getsize(own) if os.path.exists(own) else "missing"), flush=True)
    for path in ([own] if os.path.exists(own) else []) + sorted(files, key=os.path.getsize, reverse=True):
        try:
            with open(path, encoding="utf-8") as fh:
                prof = json.load(fh)
        except (OSError, ValueError) as exc:
            print("== unreadable %s %d bytes: %s" % (os.path.basename(path), os.path.getsize(path), str(exc)[:80]), flush=True)
            continue
        print("== read %s %d bytes of %d files, threads %s" % (os.path.basename(path), os.path.getsize(path), len(files),
                                                              len(prof.get("processes", []))), flush=True)
        walk(prof)
        break
    return sends, net


def main():
    exe, _, out = sys.argv[1:4]
    instrument(os.path.dirname(exe))
    os.makedirs(out, exist_ok=True)
    server = subprocess.Popen([sys.executable, "-u", "-c", base.SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=open(os.path.join(out, "server.jsonl"), "w"), text=True)
    server.stdin.write(json.dumps(base.ROUTES) + "\n")
    server.stdin.flush()
    port = int(server.stdout.readline())
    clean = dict(os.environ)
    for case in ("frames", "away"):
        for n in range(2):
            folder = os.path.join(out, "%s-%d" % (case, n))
            os.makedirs(folder)
            stop = threading.Event()
            watcher = threading.Thread(target=base.keep_every_version, args=(folder, stop))
            watcher.start()
            try:
                base.ours(case, exe, port, folder, True)
            finally:
                time.sleep(1.0)
                stop.set()
                watcher.join()
                os.environ.clear()
                os.environ.update(clean)
            sends, net = count(folder)
            print("== %s %d: %d JugglerSend, %d JugglerRecv" % (case, n, sum(v for k, v in sends.items() if k[1] == "JugglerSend"),
                                                               sum(v for k, v in sends.items() if k[1] == "JugglerRecv")))
            for key, value in sends.most_common(40):
                print("MSG %s %d %s %s %s" % (case, value, *key))
            for key, durations in sorted(net.items()):
                print("NET %s %s calls %d total %.2f ms max %.3f" % (case, key, len(durations), sum(durations), max(durations)))
            sys.stdout.flush()
    server.stdin.close()
    server.terminate()


if __name__ == "__main__":
    main()
