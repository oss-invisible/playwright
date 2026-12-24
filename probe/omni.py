"""Adds log lines to the Juggler inside the published engine's omni.ja, on the runner only."""
import pathlib, shutil, subprocess, sys, tempfile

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
done = {}
for jar in [ff / "omni.ja", ff / "browser" / "omni.ja"]:
    d = pathlib.Path(tempfile.mkdtemp())
    # unzip reads the optimized jar; 7z drops entries of it. Exit 2 is its warning about the layout.
    code = subprocess.run([shutil.which("unzip") or r"C:\Program Files\Git\usr\bin\unzip.exe", "-q", "-o", str(jar), "-d", str(d)], stdout=subprocess.DEVNULL).returncode
    print(jar.parent.name, "unzip", code, sum(f.is_file() for f in d.rglob("*")), "files")
    if code > 2:
        sys.exit("cannot read omni.ja")
    hit = False
    for name, edits in EDITS.items():
        for f in d.rglob(name):
            if "juggler" not in f.as_posix():
                continue
            text = f.read_bytes().decode("utf-8").replace("\r\n", "\n")
            for old, new in edits:
                n = text.count(old)
                print(jar.parent.name, f.name, "anchor", done.get(name, 0), "count", n)
                if n == 1:
                    text = text.replace(old, new)
                    done[name] = done.get(name, 0) + 1
                    hit = True
            f.write_bytes(text.encode("utf-8"))
    if hit:
        for c in d.rglob("*"):
            if c.is_file() and "jsloader" in c.parts and "juggler" in c.as_posix():
                c.unlink()
        jar.unlink()
        subprocess.run(["7z", "a", "-tzip", "-mx=0", str(jar), "."], cwd=d, stdout=subprocess.DEVNULL, check=True)
want = {k: len(v) for k, v in EDITS.items()}
print("applied", done, "of", want)
if strict and done != want:
    sys.exit("anchors do not match the published juggler")
