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


PATCHES = {
    "juggler/SimpleChannel.js": [MARK_SEND, MARK_RECV],
    "juggler/NetworkObserver.js": [wrap(m, m) for m in ("_sendOnRequest", "_sendOnResponse", "_sendOnRequestFinished",
                                                        "onDataAvailable", "onStartRequest", "onStopRequest")],
}


def instrument(folder):
    path = os.path.join(folder, "omni.ja")
    done = set()
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(path + ".new", "w", zipfile.ZIP_STORED) as new:
        for info in old.infolist():
            data = old.read(info.filename)
            for suffix, patches in PATCHES.items():
                if info.filename.endswith(suffix):
                    text = data.decode("utf-8")
                    for before, after in patches:
                        assert before in text, (info.filename, before)
                        text = text.replace(before, after, 1)
                    data = text.encode("utf-8")
                    done.add(suffix)
            new.writestr(info.filename, data)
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
    path = max(glob.glob(os.path.join(folder, "v*.json")) + glob.glob(os.path.join(folder, "prof.json")), key=os.path.getsize)
    with open(path, encoding="utf-8") as fh:
        walk(json.load(fh))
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
