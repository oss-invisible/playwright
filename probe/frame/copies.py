"""Probe (branch only, never merged): copies of the engine that differ only in Juggler's files inside omni.ja.

``nf``: the actor of Juggler is for top documents only (the frame of another site has no actor and no agent; the module is still loaded when a content process is born).
``nf0``: ``nf`` and no module loaded at the birth of a content process. ``ec``: nothing replaced (the precompiled scripts of Juggler are dropped, as in every copy).
``ei``: the product, plus the time of the module's load and of the agents' start written on the window of the document.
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
HELPER = "const { Helper } = ChromeUtils.importESModule('resource://gre/modules/juggler/Helper.js');\n"
MAIN = "const { initialize } = ChromeUtils.importESModule('resource://gre/modules/juggler/content/main.js');\n"
BUILD = "      agents = initialize(this.browsingContext, this.docShell);\n"
NF = (JUGGLER, "      allFrames: true,\n", "      allFrames: false,\n")
COPIES = {
    "ec": [],
    "nf": [NF],
    "nf0": [NF, (JUGGLER, 'Services.ppmm.loadProcessScript("data:,', 'void ("data:,')],
    "ei": [
        (CHILD, HELPER, "const __probeT0 = Components.utils.now();\n" + HELPER),
        (CHILD, MAIN, MAIN + "const __probeImportMs = Components.utils.now() - __probeT0;\n"),
        (CHILD, BUILD, "      const __a = Components.utils.now();\n" + BUILD
         + "      try { this.contentWindow.wrappedJSObject.__probeActor = JSON.stringify({importMs: __probeImportMs, initMs: Components.utils.now() - __a,"
           " ageAtImport: __probeT0, ageAtInit: __a}); } catch (e) {}\n"),
    ],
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
