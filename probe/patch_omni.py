"""Diagnostic only: adds notes to the Juggler of an unpacked engine (never of a repository)."""
import pathlib, subprocess, sys, tempfile, zipfile

NOTE = """try { const file = Cc['@mozilla.org/file/local;1'].createInstance(Ci.nsIFile); file.initWithPath(Services.env.get('INVPW_PROBE_LOG'));
const out = Cc['@mozilla.org/network/file-output-stream;1'].createInstance(Ci.nsIFileOutputStream); out.init(file, 0x02 | 0x08 | 0x10, 0o644, 0);
const line = 'PROBE ' + Date.now() + ' ' + (%s) + '\\n'; out.write(line, line.length); out.close(); } catch (e) { Components.utils.printStderr('PROBE ' + e.message + '\\n'); }
"""
EDITS = {
    "modules/juggler/TargetRegistry.js": [
        ("  _onProcessCrashed(event) {\n", "  _onProcessCrashed(event) {\n" + NOTE % "`handler type=${event.type} top=${event.isTopFrame} ctx=${event.browsingContextId} found=${!!BrowsingContext.get(event.browsingContextId)}`"),
        ("      helper.addEventListener(this._linkedBrowser, 'oop-browser-crashed', event => this._onProcessCrashed(event)),\n",
         "      helper.addEventListener(this._linkedBrowser, 'oop-browser-crashed', event => this._onProcessCrashed(event)),\n"
         "      helper.addEventListener(this._window, 'oop-browser-crashed', event => {\n" + NOTE % "`window top=${event.isTopFrame} onBrowser=${event.target === this._linkedBrowser}`" + "}),\n"),
    ],
    "modules/juggler/protocol/PageHandler.js": [
        ("        this._session.emitEvent('Page.crashed', {});\n", NOTE % "'Page.crashed emitted'" + "        this._session.emitEvent('Page.crashed', {});\n"),
    ],
    "modules/juggler/content/FrameTree.js": [
        ("    const isStop = flag & Ci.nsIWebProgressListener.STATE_STOP;\n",
         "    const isStop = flag & Ci.nsIWebProgressListener.STATE_STOP;\n"
         "    traceFrameTree('probe', 'state', {flag, status, pending: frame._pendingNavigationId, uri: channel.URI.spec, documentURI: String(progress.DOMWindow.document.documentURI).slice(0, 80)});\n"),
        ("    const heldAbort = frame._suppressedAbort;\n",
         "    traceFrameTree('probe', 'inserted', {pending: frame._pendingNavigationId, documentURI: String(event.target.documentURI).slice(0, 80), failed: docShell.failedChannel ? docShell.failedChannel.status : null});\n"
         "    const heldAbort = frame._suppressedAbort;\n"),
    ],
}
done = set()
for omni in pathlib.Path(sys.argv[1]).rglob("omni.ja"):
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        if subprocess.run(["unzip", "-q", "-o", str(omni), "-d", tmp]).returncode > 2:
            sys.exit("unzip failed on %s" % omni)
        hits = [n for n in EDITS if (root / n).is_file()]
        if not hits:
            continue
        for name in hits:
            path = root / name
            text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
            for old, new in EDITS[name]:
                if text.count(old) != 1:
                    sys.exit("%s: anchor found %d times: %r" % (name, text.count(old), old))
                text = text.replace(old, new)
            path.write_bytes(text.encode("utf-8"))
            done.add(name)
        stale = [p for p in root.rglob("*") if p.is_file() and "juggler" in p.as_posix() and p.relative_to(root).parts[0].startswith("jsloader")]
        for p in stale:
            p.unlink()
        files = [p for p in root.rglob("*") if p.is_file()]
        omni.unlink()
        with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as z:
            for p in files:
                z.write(p, p.relative_to(root).as_posix())
        print("patched", omni, hits, "cache entries removed", len(stale))
if done != set(EDITS):
    sys.exit("not patched: %s" % sorted(set(EDITS) - done))
