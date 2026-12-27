"""Probe (branch only): sealed copies of the published engine that differ only in files of Juggler inside omni.ja.

    python probe/observer/arms.py <engine executable> <work dir>

Every copy drops the precompiled Juggler scripts, so they compare among themselves. Every replacement has to find its text exactly once: an engine whose source moved stops here.
Arms: ``ours`` (repacked, unchanged); ``off`` (no listener, no http observers, no redirect sink, no proxy filter); ``off-a`` .. ``off-e``, ``off-m3`` (``off`` with a part of the content
side taken away); ``off-n`` (``off`` with no agent in the container the pref ``probe.agents.off`` names); ``nobody`` (no copy of the response body), ``nofile`` (the copy is made and never written), ``nolistener`` (no setNewListener: the end of a request comes from
http-on-stop-request), ``cpplist`` (Mozilla's nsStreamListenerTee is the listener of the channel, not the JavaScript object); ``ab`` (the events made cheaper and written when the
main thread is idle, ``variants.py``), ``abfix`` (``ab`` with the heavy reads of the channel replaced by fixed values).
"""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import variants


OBSERVER = "juggler/NetworkObserver.js"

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

NO_BODY = [(
    "  _keepBody() {\n    if (this._bodyGivenUp)\n",
    "  _keepBody() {\n    return null;\n    if (this._bodyGivenUp)\n",
)]

# Without the listener nothing tells the end of a request: http-on-stop-request does.
END_FROM_OBSERVER = [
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


def of(target, replacements):
    return [(target, old, new) for old, new in replacements]


RUNTIME, MAIN, TREE, CHILD, CHANNEL = ("juggler/content/Runtime.js", "juggler/content/main.js", "juggler/content/FrameTree.js",
                                       "juggler/JugglerFrameChild.sys.mjs", "juggler/SimpleChannel.js")
# The content arms touch only the pages of the default context (userContextId 0: the tabs Marionette opens); the page of the client's own context comes up as it does.

LAZY_DEBUGGEE = [        # a) no Debugger on the page: the global becomes a debuggee only when something evaluates in it
    ("    this._debuggee = runtime._debugger.addDebuggee(contextGlobal);\n",
     "    Object.defineProperty(this, '_debuggee', {configurable: true, get: () => {\n"
     "      const value = runtime._debugger.addDebuggee(contextGlobal);\n"
     "      Object.defineProperty(this, '_debuggee', {value, writable: true, configurable: true});\n"
     "      return value;\n"
     "    }});\n"),
    ("    this._debugger.removeDebuggee(destroyedContext._debuggee);\n",
     "    if (Object.getOwnPropertyDescriptor(destroyedContext, '_debuggee').value)\n"
     "      this._debugger.removeDebuggee(destroyedContext._debuggee);\n"),
]

QUIET_TREE = [           # b) the FrameTree is built, but listens to nothing (so no execution context is made for the documents that come after: includes a)
    ("    this._wdm.addListener(this._wdmListener);\n"
     "    for (const workerDebugger of this._wdm.getWorkerDebuggerEnumerator())\n"
     "      this._onWorkerCreated(workerDebugger);\n",
     "    if (rootBrowsingContext.originAttributes.userContextId) {\n"
     "      this._wdm.addListener(this._wdmListener);\n"
     "      for (const workerDebugger of this._wdm.getWorkerDebuggerEnumerator())\n"
     "        this._onWorkerCreated(workerDebugger);\n"
     "    }\n"),
    ("    this._eventListeners = [\n",
     "    this._eventListeners = !rootBrowsingContext.originAttributes.userContextId ? [] : [\n"),
]

NO_PAGE_AGENT = [(       # c) no PageAgent
    "  data.pageAgent = new PageAgent(data.channel, data.frameTree);\n",
    "  data.pageAgent = browsingContext.originAttributes.userContextId ? new PageAgent(data.channel, data.frameTree)\n"
    "      : {onWindowEvent() {}, enterCache() {}, leaveCache() {}, dispose() {}};\n",
)]

NOT_HELD = [(            # d) SimpleChannel holds nothing
    "  _isHeld() {\n    return this._held.length > 0 || this._leaving.some(peer => peer.owes || peer.queue.length);\n  }\n",
    "  _isHeld() {\n    return false;\n  }\n",
)]

NO_AGENTS = [(           # m3) no agent is born in the content process
    "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n",
    "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n"
    "    if (!this.browsingContext.originAttributes.userContextId)\n      return;\n",
)]

NO_AGENTS_PREF = [(      # no agent is born in the container the pref names (the probe sets it once the client's own page is up)
    "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n",
    "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n"
    "    if (this.browsingContext.originAttributes.userContextId === Services.prefs.getIntPref('probe.agents.off', -1))\n      return;\n",
)]

NO_FILE = [(             # the copy is made in memory and never written: the file is under a file, so it cannot be opened
    "    this.path = PathUtils.join(directory, name);\n",
    "    this.path = PathUtils.join(Services.dirsvc.get('GreD', Ci.nsIFile).path, 'omni.ja', name);\n",
)]

CPP_LISTENER = [         # Mozilla's own nsStreamListenerTee takes the place of the JavaScript listener: the data stays in C++, JavaScript hears the start and the end
    (
        NO_LISTENER[0][0],
        "    httpChannel.QueryInterface(Ci.nsITraceableChannel);\n"
        "    if (redirectedFrom) {\n"
        "      this._originalListener = httpChannel.setNewListener(this);\n"
        "      this._originalListener = redirectedFrom._realListener || redirectedFrom._originalListener;\n"
        "      this._realListener = this._originalListener;\n"
        "    } else {\n"
        "      const tee = Cc['@mozilla.org/network/stream-listener-tee;1'].createInstance(Ci.nsIStreamListenerTee);\n"
        "      const pipe = Cc['@mozilla.org/pipe;1'].createInstance(Ci.nsIPipe);\n"
        "      pipe.init(true, true, 65536, 0xffffffff);\n"
        "      this._realListener = httpChannel.setNewListener(tee);\n"
        "      tee.init(this._realListener, pipe.outputStream, {\n"
        "        QueryInterface: ChromeUtils.generateQI([Ci.nsIRequestObserver]),\n"
        "        onStartRequest: request => this.onStartRequest(request),\n"
        "        onStopRequest: (request, status) => this.onStopRequest(request, status),\n"
        "      });\n"
        "      this._originalListener = {onStartRequest() {}, onDataAvailable() {}, onStopRequest() {}};\n"
        "    }\n",
    ),
]

DISPATCHER = "juggler/protocol/Dispatcher.js"
AB = of(OBSERVER, variants.A_OBSERVER + variants.B_OBSERVER) + of(DISPATCHER, variants.A_DISPATCHER + variants.B_DISPATCHER)

OFF = of(OBSERVER, NO_LISTENER[:1] + NO_FILTER + NO_OBSERVERS)

# The engine with the tap, the network observation taken away whole: no service of the tap and no start, so no observer and
# no listener of the network anywhere. What a page costs then is the rest of Juggler (protocol, worlds, agents).
BLIND = of(OBSERVER, [
    ("    netTap = Cc['@mozilla.org/juggler/nettap;1'].getService(Ci.nsIJugglerNetTap);\n", "    netTap = null;\n"),
    ("    netTap.start(this._tapClient(), contentTypeNames(), tlsVersionNames(), shadowPath);\n", ""),
])

# The tap a piece at a time (phase tap of run.py with these arms). ``nosession``: no session is ever attached to a page, so no request is recorded and the callbacks are all the tap puts on a
# channel. ``nobodies``: the whole tap, with no byte of a body kept (a largest size of 0): no tee, no copy, no file. ``tap``: the engine with the tap, repacked and unchanged.
NO_SESSION = of(OBSERVER, [(
    "    this._tapAttached = true;\n"
    "    netTap.attachSession(this._target._browserId, session.sessionId(), this._bodiesDirectory(), MAX_RESPONSE_STORAGE_SIZE / 10);\n",
    "",
)])
NO_BODIES = of(OBSERVER, [(
    "session.sessionId(), this._bodiesDirectory(), MAX_RESPONSE_STORAGE_SIZE / 10);\n",
    "session.sessionId(), this._bodiesDirectory(), 0);\n",
)])

ARMS = {
    "ours": [],
    "blind": BLIND,
    "nosession": NO_SESSION,
    "nobodies": NO_BODIES,
    "tap": [],
    "off": OFF,
    "off-a": OFF + of(RUNTIME, LAZY_DEBUGGEE),
    "off-b": OFF + of(TREE, QUIET_TREE),
    "off-c": OFF + of(MAIN, NO_PAGE_AGENT),
    "off-d": OFF + of(CHANNEL, NOT_HELD),
    "off-e": OFF + of(RUNTIME, LAZY_DEBUGGEE) + of(TREE, QUIET_TREE) + of(MAIN, NO_PAGE_AGENT) + of(CHANNEL, NOT_HELD),
    "off-m3": OFF + of(CHILD, NO_AGENTS),
    "off-n": OFF + of(CHILD, NO_AGENTS_PREF),
    "nobody": of(OBSERVER, NO_BODY),
    "nofile": of(OBSERVER, NO_FILE),
    "nolistener": of(OBSERVER, NO_LISTENER + END_FROM_OBSERVER),
    "cpplist": of(OBSERVER, CPP_LISTENER),
    "ab": AB,
    "abfix": AB + of(OBSERVER, variants.FIXED_READS),
}

import arms_nettap      # noqa: E402  the arms of the C++ tap (juggler/nettap/ of the engine under test), phase tap of run.py

ARMS.update(arms_nettap.build(sys.modules[__name__]))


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


def parsed(data, path):
    """The patched script parses: a syntax error would stop the browser at launch with no message."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    subprocess.run([shutil.which("node"), "--check", str(path)], check=True)


def repack(engine_dir, arm, check):
    targets = sorted({target for target, _, _ in ARMS[arm]}) or [OBSERVER]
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
                for target in targets:
                    if name.endswith(target):
                        data = patched(data, arm, [(old, new_) for t, old, new_ in ARMS[arm] if t == target])
                        parsed(data, check / ("%s-%s%s" % (arm, Path(target).stem, ".mjs" if re.search(rb"^(export|import)\b", data, re.M) else ".cjs")))
                        done.append(target)
                new.writestr(name, data)
        os.replace(str(omni) + ".new", omni)
        print("arm %s: rewrote %s, %d precompiled Juggler scripts dropped" % (arm, omni.name, cached), flush=True)
    if sorted(done) != targets:
        raise SystemExit("FAIL arm %s: %s found, %s expected" % (arm, done, targets))


def main():
    executable, root = Path(sys.argv[1]), Path(sys.argv[2])
    root.mkdir(parents=True, exist_ok=True)
    arms = {}
    wanted = os.environ.get("PROBE_ARMS")
    for arm in (wanted.split(",") if wanted else ARMS):
        copy = root / ("engine-" + arm)
        shutil.copytree(executable.parent, copy, symlinks=True)
        repack(copy, arm, root / "check")
        seal = root / ("seal-%s.json" % arm)
        subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", str(copy / executable.name),
                        "--tag", os.environ["SEAL_TAG"], "-o", str(seal)], check=True)
        arms[arm] = {"binary": str(copy / executable.name), "seal": str(seal)}
    seal = root / "seal-published.json"         # the engine as published: every other arm runs a copy whose omni.ja this file rewrote
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", str(executable), "--tag", os.environ["SEAL_TAG"], "-o", str(seal)], check=True)
    arms["published"] = {"binary": str(executable), "seal": str(seal)}
    (root / "arms.json").write_text(json.dumps(arms), encoding="utf-8")


if __name__ == "__main__":
    main()
