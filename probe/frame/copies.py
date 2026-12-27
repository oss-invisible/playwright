"""Probe (branch only, never merged): copies of the engine that differ only in Juggler's files inside omni.ja.

``nf``: the actor of Juggler is for top documents only (the frame of another site has no actor and no agent).
``nw``: the frame of another process gets no world of the client (the two empty scripts of the core make none there); the top is as the product.
``ei``: the product, plus how long each step of the agents' start and of the worlds of a document took, written on the window of the document. The precompiled scripts of
Juggler are dropped in every copy.
"""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "arms"))
from omni import entries  # noqa: E402

JUGGLER = "juggler/components/Juggler.js"
CHILD = "juggler/JugglerFrameChild.sys.mjs"
MAINJS = "juggler/content/main.js"
TREE = "juggler/content/FrameTree.js"
RUNTIME = "juggler/content/Runtime.js"
HELPER = "const { Helper } = ChromeUtils.importESModule('resource://gre/modules/juggler/Helper.js');\n"
MAIN = "const { initialize } = ChromeUtils.importESModule('resource://gre/modules/juggler/content/main.js');\n"
BUILD = "      agents = initialize(this.browsingContext, this.docShell);\n"
NF = (JUGGLER, "      allFrames: true,\n", "      allFrames: false,\n")


def timed(name, head, key, body_name):
    """The method ``name`` renamed ``body_name``, called through a timer that adds to ``this._frameTree._probe[key]`` and publishes."""
    return ("  %s {\n" % head,
            "  %s {\n    const __t = ChromeUtils.now();\n    try { return this.%s; } finally {\n      const p = this._frameTree._probe;\n"
            "      p.%s = (p.%s || 0) + ChromeUtils.now() - __t;\n      p.%sN = (p.%sN || 0) + 1;\n      this._frameTree._publishProbe();\n    }\n  }\n"
            "  %s {\n" % (head, body_name, key, key, key, key, body_name))


PROBE = [
    # the frame actor: the module's load, the start of the agents, and when
    (CHILD, HELPER, "const __probeT0 = ChromeUtils.now();\n" + HELPER),
    (CHILD, MAIN, MAIN + "const __probeImportMs = ChromeUtils.now() - __probeT0;\n"),
    (CHILD, BUILD, "      const __a = ChromeUtils.now();\n" + BUILD
     + "      try { Object.assign(agents.frameTree._probe, {init: ChromeUtils.now() - __a, importMs: __probeImportMs, ageAtImport: __probeT0, ageAtInit: __a});"
       " agents.frameTree._publishProbe(); } catch (e) {}\n"),
    # initialize(): its four steps
    (MAINJS, "  data.frameTree = new FrameTree(browsingContext);\n",
     "  const __m0 = ChromeUtils.now();\n  data.frameTree = new FrameTree(browsingContext);\n  const __m1 = ChromeUtils.now();\n"),
    (MAINJS, "  applySharedState();\n  data.channel = new SimpleChannel('', 'process-' + Services.appinfo.processID);\n  data.pageAgent = new PageAgent(data.channel, data.frameTree);\n",
     "  applySharedState();\n  const __m2 = ChromeUtils.now();\n  data.channel = new SimpleChannel('', 'process-' + Services.appinfo.processID);\n  const __m3 = ChromeUtils.now();\n"
     "  data.pageAgent = new PageAgent(data.channel, data.frameTree);\n  const __m4 = ChromeUtils.now();\n"
     "  Object.assign(data.frameTree._probe, {tree: __m1 - __m0, shared: __m2 - __m1, chan: __m3 - __m2, agent: __m4 - __m3});\n"),
    # the frame tree: the bag, the publish, the worlds of a document
    (TREE, "    helper.decorateAsEventEmitter(this);\n", "    this._probe = {};\n    helper.decorateAsEventEmitter(this);\n"),
    (TREE, "  setInitScripts(scripts) {\n",
     "  _publishProbe() {\n    try {\n      this._probe.dbg = this._runtime._probeDbg;\n      for (const frame of this.frames()) {\n        const w = frame.domWindow();\n"
     "        if (w)\n          w.wrappedJSObject.__probeT = JSON.stringify(this._probe);\n      }\n    } catch (e) {}\n  }\n\n  setInitScripts(scripts) {\n"),
    timed("_onGlobalObjectCleared", "_onGlobalObjectCleared()", "cleared", "_probeCleared()"),
    timed("_onGlobalCreated", "_onGlobalCreated()", "created", "_probeCreated()"),
    timed("_runInitScripts", "_runInitScripts(executionContext, world, made)", "scripts", "_probeScripts(executionContext, world, made)"),
    (TREE, "    const global = this._createGlobal(kind);\n",
     "    const __c0 = ChromeUtils.now();\n    const global = this._createGlobal(kind);\n    const __c1 = ChromeUtils.now();\n"),
    (TREE, "    this._worldNameToContext.set(name, world);\n    return world;\n",
     "    const __c2 = ChromeUtils.now(), __p = this._frameTree._probe, __k = kind === 'main' ? 'main' : 'sandbox';\n"
     "    __p[__k + 'Global'] = (__p[__k + 'Global'] || 0) + __c1 - __c0;\n    __p[__k + 'Context'] = (__p[__k + 'Context'] || 0) + __c2 - __c1;\n"
     "    __p[__k + 'N'] = (__p[__k + 'N'] || 0) + 1;\n    this._worldNameToContext.set(name, world);\n    return world;\n"),
    (RUNTIME, "    this._debuggee = runtime._debugger.addDebuggee(contextGlobal);\n",
     "    const __d = typeof ChromeUtils !== 'undefined' ? ChromeUtils.now() : 0;\n    this._debuggee = runtime._debugger.addDebuggee(contextGlobal);\n"
     "    runtime._probeDbg = (runtime._probeDbg || 0) + (__d ? ChromeUtils.now() - __d : 0);\n"),
]
# the frame of another process has no world of the client: neither the two of the core nor any other
NW = [
    (TREE, "      if (name)\n        this._createIsolatedContext(name);\n",
     "      if (name && this._browsingContext.parent) continue;\n      if (name)\n        this._createIsolatedContext(name);\n"),
    (TREE, "      let executionContext = this._worldNameToContext.get(name);\n      if (!executionContext) {\n",
     "      if (name && this._browsingContext.parent) continue;\n      let executionContext = this._worldNameToContext.get(name);\n      if (!executionContext) {\n"),
    (TREE, "          if (frame.domWindow())\n            frame._createIsolatedContext(worldName);\n",
     "          if (frame.domWindow() && !frame._browsingContext.parent)\n            frame._createIsolatedContext(worldName);\n"),
]
COPIES = {
    "nf": [NF],
    "nw": NW,
    # `timed` names the method, the file it lives in is the frame tree
    "ei": [(TREE,) + item if len(item) == 2 else item for item in PROBE],
}


def copy(binary, out, name):
    """The path of the executable in the copy ``name`` of the engine of ``binary``, made at ``out``."""
    wanted = COPIES[name]
    shutil.copytree(os.path.dirname(binary), out)
    done, dropped = [0] * len(wanted), 0
    for omni in (os.path.join(out, "omni.ja"), os.path.join(out, "browser", "omni.ja")):
        if not os.path.exists(omni):
            continue
        found = entries(omni)
        if not any("juggler" in entry for entry, _ in found):
            continue
        with zipfile.ZipFile(omni + ".new", "w", zipfile.ZIP_STORED) as archive:
            for entry, data in found:
                if entry.startswith("jsloader/") and "juggler" in entry:
                    dropped += 1
                    continue
                mine = [i for i, (target, _, _) in enumerate(wanted) if entry.endswith(target)]
                if mine:
                    text = data.decode("utf-8").replace("\r\n", "\n")
                    for i in mine:
                        old, new = wanted[i][1], wanted[i][2]
                        if text.count(old) != 1:
                            raise SystemExit("FAIL %s: %d places of %r in %s" % (name, text.count(old), old, entry))
                        text = text.replace(old, new)
                        done[i] += 1
                    data = text.encode("utf-8")
                    check = os.path.join(out, "check.mjs")
                    with open(check, "wb") as fh:
                        fh.write(data)
                    subprocess.run([shutil.which("node"), "--check", check], check=True)
                    os.remove(check)
                archive.writestr(entry, data)
        os.replace(omni + ".new", omni)
    print("%s: %d precompiled Juggler scripts dropped, replacements %s" % (name, dropped, done), flush=True)
    if any(count != 1 for count in done):
        raise SystemExit("FAIL %s: replacements %s" % (name, done))
    return os.path.join(os.path.abspath(out), os.path.basename(binary)).replace("\\", "/")
