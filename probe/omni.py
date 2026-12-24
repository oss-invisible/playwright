"""Adds log lines to the Juggler inside the published engine's omni.ja, on the runner only."""
import pathlib, struct, sys, zipfile, zlib

ff, strict = pathlib.Path(sys.argv[1]).parent, sys.argv[2] == "strict"
EDITS = {
    "FrameTree.js": [
        ("        frame._pendingNavigationId = helper.toProtocolNavigationId(loadIdentifier);\n        traceFrameTree(",
         "        frame._pendingNavigationId = helper.toProtocolNavigationId(loadIdentifier);\n        frame._plog = (frame._plog || '') + 'S:' + frame._pendingNavigationId + ';';\n        traceFrameTree("),
        ("    const navigationId = frame._pendingNavigationId;\n    // An abort held back",
         "    frame._plog = (frame._plog || '') + 'I:' + frame._pendingNavigationId + ' ' + docShell.QueryInterface(Ci.nsIWebNavigation).currentURI.spec + ';';\n    const navigationId = frame._pendingNavigationId;\n    // An abort held back"),
        ("    frame._lastCommittedNavigationId = navigationId;",
         "    frame._plog = (frame._plog || '') + 'C:' + navigationId + ' ' + url + ';';\n    frame._lastCommittedNavigationId = navigationId;"),
        ("      frame._pendingNavigationId = null;\n      // Always report download",
         "      frame._pendingNavigationId = null;\n      frame._plog = (frame._plog || '') + 'X:' + navigationId + ' ' + status + ' ' + channel.URI.spec + ';';\n      // Always report download"),
        ("    if (frame._pendingNavigationId !== navigationId)\n      return;\n    frame._pendingNavigationId = null;",
         "    frame._plog = (frame._plog || '') + 'F:' + navigationId + ' ' + status + ' pending ' + frame._pendingNavigationId + ';';\n    if (frame._pendingNavigationId !== navigationId)\n      return;\n    frame._pendingNavigationId = null;"),
    ],
    "PageAgent.js": [
        ("      navigationId,\n      url: frame.url(),\n      name: frame.name(),\n    };",
         "      navigationId,\n      url: frame.url(),\n      name: frame.name(),\n      plog: String(frame._plog || '').slice(-900),\n    };"),
    ],
    "PageHandler.js": [
        ("  _onDocumentInserted({frameId, url, name, navigationId}) {\n    this._aroundCommit(frameId, navigationId,\n        () => this._frameNavigations.onDocumentInserted(frameId, url, name, navigationId));\n",
         "  _onDocumentInserted(p) {\n"
         "    const {frameId, url, name, navigationId} = p;\n"
         "    this._aroundCommit(frameId, navigationId, () => {\n"
         "      const b = this._frameNavigations._pending.get(frameId);\n"
         "      const say = {p, pending: b ? [b.navigationId, [...b.urls]] : null, replaced: [...(this._frameNavigations._replaced.get(frameId)?.keys() || [])]};\n"
         "      this._frameNavigations.onDocumentInserted(frameId, url, name, navigationId);\n"
         "      say.after = this._frameNavigations._pending.get(frameId)?.navigationId || null;\n"
         "      this._session.emitEvent('Page.uncaughtError', {frameId, message: 'JPROBE ' + JSON.stringify(say), stack: ''});\n"
         "    });\n"),
    ],
}
def read_jar(jar):
    """Entries of Mozilla's optimized jar: the central directory comes first, so zipfile refuses it."""
    data = jar.read_bytes()
    end = data.rfind(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    entries = {}
    for _ in range(count):
        method, = struct.unpack_from("<H", data, at + 10)
        size, = struct.unpack_from("<I", data, at + 20)
        n, extra, comment = struct.unpack_from("<HHH", data, at + 28)
        local, = struct.unpack_from("<I", data, at + 42)
        name = data[at + 46:at + 46 + n].decode("utf-8")
        ln, le = struct.unpack_from("<HH", data, local + 26)
        raw = data[local + 30 + ln + le:local + 30 + ln + le + size]
        entries[name] = zlib.decompress(raw, -15) if method == 8 else raw
        at += 46 + n + extra + comment
    return entries


# The candidate fix (source branch e79/frame-commit), put on top of the probes in the lanes that try it.
if len(sys.argv) > 3 and sys.argv[3] == "fix":
    EDITS["FrameTree.js"] += [
        ("frame._pendingNavigationId + ';';\n        traceFrameTree(",
         "frame._pendingNavigationId + ';';\n        frame._supersededRequests = new Set(frame._openRequests);\n        traceFrameTree("),
        ("    const isStop = flag & Ci.nsIWebProgressListener.STATE_STOP;\n",
         "    const isStop = flag & Ci.nsIWebProgressListener.STATE_STOP;\n"
         "    if (flag & Ci.nsIWebProgressListener.STATE_START)\n"
         "      (frame._openRequests ||= new Set()).add(request);\n"
         "    if (isStop) {\n"
         "      frame._openRequests?.delete(request);\n"
         "      if (frame._supersededRequests?.delete(request)) {\n"
         "        frame._plog = (frame._plog || '') + 'K:' + status + ' ' + channel.URI.spec + ';';\n"
         "        return;\n"
         "      }\n"
         "    }\n"),
    ]
# Content side: every state change of a document channel, every window created and every document element inserted,
# and what the handler of the latter throws, said to the client as a page error.
EDITS["FrameTree.js"] += [
    ("  onStateChange(progress, request, flag, status) {\n",
     "  onStateChange(progress, request, flag, status) {\n"
     "    try { if (request.isDocument) { const f = this.frameForDocShell(progress.DOMWindow.docShell); if (f) this.emit('jprobe', f, 'SC ' + flag.toString(16) + ' ' + status.toString(16) + ' ' + request.URI.spec + ' pend ' + f._pendingNavigationId); } } catch (e) {}\n"),
    ("  onWindowEvent(event) {\n",
     "  onWindowEvent(event) {\n"
     "    const say = m => { try { const d = event.target.documentGlobal?.docShell; const f = d && this.frameForDocShell(d); this.emit('jprobe', f || this._mainFrame, 'WE ' + event.type + ' known=' + !!f + ' bc=' + d?.browsingContext.id + ' ' + d?.QueryInterface(Ci.nsIWebNavigation).currentURI.spec + ' pend ' + f?._pendingNavigationId + m); } catch (e) { dump('jprobe ' + e); } };\n"
     "    say('');\n"
     "    try { this._jpWindowEvent(event); } catch (e) { say(' THREW ' + e + ' ' + e.stack); throw e; }\n"
     "  }\n\n"
     "  _jpWindowEvent(event) {\n"),
    ("  _onDOMWindowCreated(window) {\n    const frame = this.frameForDocShell(window.docShell);\n",
     "  _onDOMWindowCreated(window) {\n    const frame = this.frameForDocShell(window.docShell);\n"
     "    try { if (frame) this.emit('jprobe', frame, 'DW ' + window.location.href + ' pend ' + frame._pendingNavigationId); } catch (e) {}\n"),
]
EDITS["PageAgent.js"] += [
    ("      helper.on(this._frameTree, 'documentinserted', this._onDocumentInserted.bind(this)),\n",
     "      helper.on(this._frameTree, 'documentinserted', this._onDocumentInserted.bind(this)),\n"
     "      helper.on(this._frameTree, 'jprobe', (frame, message) => this._browserPage.emit('pageUncaughtError', {frameId: frame.id(), message: 'JPROBE ' + message, stack: '', location: {url: '', lineNumber: 0, columnNumber: 0}})),\n"),
]
# Who writes the pending navigation id of a frame, and whether the renderer-side notification arrives at all.
EDITS["FrameTree.js"] += [
    ("    this._lastCommittedNavigationId = null;\n    this._pendingNavigationId = null;\n",
     "    this._lastCommittedNavigationId = null;\n"
     "    this._wlog = '';\n"
     "    let pendingValue = null;\n"
     "    Object.defineProperty(this, '_pendingNavigationId', {get: () => pendingValue, set: v => { pendingValue = v; if (v !== null || this._wlog) this._wlog = (this._wlog + ' [' + Date.now() % 100000 + ' ' + v + ' ' + new Error().stack.split('\\n').slice(1, 3).join(' < ').replace(/resource:\\S*\\//g, '') + ']').slice(-700); }});\n"
     "    this._pendingNavigationId = null;\n"),
    ("        const frame = this.frameForDocShell(docShell);\n        if (!frame)\n          return;\n        frame._pendingNavigationId = helper.toProtocolNavigationId(loadIdentifier);\n",
     "        const frame = this.frameForDocShell(docShell);\n"
     "        try { this.emit('jprobe', frame || this._mainFrame, 'NS known=' + !!frame + ' id=' + loadIdentifier + ' bc=' + docShell.QueryInterface(Ci.nsIDocShell).browsingContext?.id); } catch (e) { dump('jprobe ' + e); }\n"
     "        if (!frame)\n          return;\n        frame._pendingNavigationId = helper.toProtocolNavigationId(loadIdentifier);\n"),
    ("' pend ' + f?._pendingNavigationId + m", "' pend ' + f?._pendingNavigationId + ' W=' + f?._wlog + m"),
]
# The fix under trial (source branch e79/frame-commit): ask the docshell for its interface before the frame lookup.
EDITS["FrameTree.js"] += [
    ("      helper.addObserver((docShell, topic, loadIdentifier) => {\n",
     "      helper.addObserver((docShell, topic, loadIdentifier) => {\n        docShell.QueryInterface(Ci.nsIDocShell);\n"),
    ("      helper.addObserver((docShell, topic, payload) => {\n",
     "      helper.addObserver((docShell, topic, payload) => {\n        docShell.QueryInterface(Ci.nsIDocShell);\n"),
]
done = {}
for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
    entries = read_jar(jar)
    print(jar.parent.name, len(entries), "entries")
    hit = False
    for name, edits in EDITS.items():
        for entry in [e for e in entries if "juggler" in e and e.rsplit("/", 1)[-1] == name]:
            text = entries[entry].decode("utf-8").replace("\r\n", "\n")
            for old, new in edits:
                n = text.count(old)
                print(entry, "anchor", done.get(name, 0), "count", n)
                if n == 1:
                    text = text.replace(old, new)
                    done[name] = done.get(name, 0) + 1
                    hit = True
            entries[entry] = text.encode("utf-8")
    if hit:
        with zipfile.ZipFile(jar, "w", zipfile.ZIP_STORED) as out:
            for entry, body in entries.items():
                if not (entry.startswith("jsloader/") and "juggler" in entry):
                    out.writestr(entry, body)
want = {k: len(v) for k, v in EDITS.items()}
print("applied", done, "of", want)
if strict and done != want:
    sys.exit("anchors do not match the published juggler")
