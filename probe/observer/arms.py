"""Probe (branch only): sealed copies of the published engine that differ only in Juggler's NetworkObserver.js inside omni.ja.

    python probe/observer/arms.py <engine executable> <work dir>

Every copy drops the precompiled Juggler scripts, so they compare among themselves. Every replacement has to find its text exactly once: an engine whose source moved stops here.
Arms: ``ours`` (repacked, unchanged), ``nobody`` (no copy of the response body), ``nolistener`` (no setNewListener: the end of a request comes from http-on-stop-request),
``off`` (no listener, no http observers, no redirect sink, no proxy filter), ``nofilter`` (no proxy filter, everything else as it is).
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

TARGET = "juggler/NetworkObserver.js"

NO_BODY = [(
    "  _keepBody() {\n    if (this._bodyGivenUp)\n",
    "  _keepBody() {\n    return null;\n    if (this._bodyGivenUp)\n",
)]

NO_LISTENER = [
    (
        "    httpChannel.QueryInterface(Ci.nsITraceableChannel);\n"
        "    this._originalListener = httpChannel.setNewListener(this);\n"
        "    if (redirectedFrom) {\n"
        "      // Listener is inherited for regular redirects, so we'd like to avoid\n"
        "      // calling into previous NetworkRequest.\n"
        "      this._originalListener = redirectedFrom._originalListener;\n"
        "    }\n",
        "    this._originalListener = undefined;\n",
    ),
    (
        "      helper.addObserver(this._onRequest.bind(this), 'http-on-modify-request'),\n",
        "      helper.addObserver(this._onRequest.bind(this), 'http-on-modify-request'),\n"
        "      helper.addObserver(this._onStop.bind(this), 'http-on-stop-request'),\n",
    ),
    (
        "  _onRequest(channel, topic) {\n",
        "  _onStop(channel) {\n"
        "    const request = this._channelToRequest.get(channel);\n"
        "    if (request)\n"
        "      request._endAtStop(request._whichChannel(channel), channel.QueryInterface(Ci.nsIRequest).status);\n"
        "  }\n"
        "\n"
        "  _onRequest(channel, topic) {\n",
    ),
]

NO_FILTER = [(
    "      earlyHold.adopt(this._channelProxyFilter.applyFilter);\n",
    "      {\n"
    "        Cc['@mozilla.org/network/protocol-proxy-service;1'].getService(Ci.nsIProtocolProxyService).unregisterChannelFilter(earlyHold._filter);\n"
    "        for (const held of earlyHold.pending.splice(0))\n"
    "          held.proxyFilter.onProxyFilterResult(held.defaultProxyInfo);\n"
    "      }\n",
)]

NO_OBSERVERS = [
    ("ChannelEventSinkFactory.getService().registerCollector({", "void ({"),
    ("'http-on-modify-request'", "'probe-off-modify-request'"),
    ("'http-on-examine-response'", "'probe-off-examine-response'"),
    ("'http-on-examine-cached-response'", "'probe-off-examine-cached-response'"),
    ("'http-on-examine-merged-response'", "'probe-off-examine-merged-response'"),
    ("'service-worker-synthesized-response'", "'probe-off-synthesized-response'"),
]

ARMS = {
    "ours": [],
    "nobody": NO_BODY,
    # nolistener comes before the rename of the topics in ``off``: its own anchor names http-on-modify-request.
    "nolistener": NO_LISTENER,
    "off": NO_LISTENER[:1] + NO_FILTER + NO_OBSERVERS,
    "nofilter": NO_FILTER,
}


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    blob = Path(path).read_bytes()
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


def patched(data, arm, replacements):
    text = data.decode("utf-8").replace("\r\n", "\n")
    for old, new in replacements:
        if text.count(old) != 1:
            raise SystemExit("FAIL arm %s: %d places for %r" % (arm, text.count(old), old[:70]))
        text = text.replace(old, new)
    return text.encode("utf-8")


def repack(engine_dir, arm):
    done = []
    for omni in (engine_dir / "omni.ja", engine_dir / "browser" / "omni.ja"):
        if not omni.exists():
            continue
        found = entries(omni)
        if not any("juggler" in name for name, _ in found):
            continue
        cached = 0
        with zipfile.ZipFile(str(omni) + ".new", "w", zipfile.ZIP_STORED) as new:
            for name, data in found:
                if name.startswith("jsloader/") and "juggler" in name:
                    cached += 1
                    continue
                if name.endswith(TARGET):
                    data = patched(data, arm, ARMS[arm])
                    done.append(name)
                new.writestr(name, data)
        os.replace(str(omni) + ".new", omni)
        print("arm %s: rewrote %s, %d precompiled Juggler scripts dropped" % (arm, omni.name, cached), flush=True)
    if len(done) != 1:
        raise SystemExit("FAIL arm %s: %s found in %s" % (arm, TARGET, done))


def main():
    executable, root = Path(sys.argv[1]), Path(sys.argv[2])
    root.mkdir(parents=True, exist_ok=True)
    arms = {}
    for arm in ARMS:
        copy = root / ("engine-" + arm)
        shutil.copytree(executable.parent, copy, symlinks=True)
        repack(copy, arm)
        seal = root / ("seal-%s.json" % arm)
        subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", str(copy / executable.name),
                        "--tag", os.environ["SEAL_TAG"], "-o", str(seal)], check=True)
        arms[arm] = {"binary": str(copy / executable.name), "seal": str(seal)}
    (root / "arms.json").write_text(json.dumps(arms), encoding="utf-8")


if __name__ == "__main__":
    main()
