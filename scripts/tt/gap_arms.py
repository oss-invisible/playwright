"""TEMPORARY probe, never merged: a copy of the engine that differs only in one file of Juggler inside omni.ja. Prints the copied binary.

    python scripts/tt/gap_arms.py <engine executable> <out dir> noactor|noagents

``noactor``: the JSWindowActor JugglerFrame is not registered (no content script of Juggler in any page). ``noagents``: the actor is there and builds no agent in the default
container (the tabs Marionette opens); the client's own container comes up as it does. The replaced text has to be there exactly once.
"""
import os
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "round6b"))
from swap import entries

SKIP = "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n"
ARMS = {
    "noactor": ("juggler/components/Juggler.js", "ActorManagerParent.addJSWindowActors({", "void ({"),
    "noagents": ("juggler/JugglerFrameChild.sys.mjs", SKIP, SKIP + "    if (!this.browsingContext.originAttributes.userContextId)\n      return;\n"),
}


def main():
    binary, out, arm = sys.argv[1:4]
    target, old, new = ARMS[arm]
    shutil.copytree(os.path.dirname(binary), out)
    done = 0
    for omni in (os.path.join(out, "omni.ja"), os.path.join(out, "browser", "omni.ja")):
        if not os.path.exists(omni):
            continue
        found = entries(omni)
        if not any("juggler" in name for name, _ in found):
            continue
        dropped = 0
        with zipfile.ZipFile(omni + ".new", "w", zipfile.ZIP_STORED) as archive:
            for name, data in found:
                if name.startswith("jsloader/") and "juggler" in name:
                    dropped += 1
                    continue
                if name.endswith(target):
                    text = data.decode("utf-8").replace("\r\n", "\n")
                    if text.count(old) != 1:
                        raise SystemExit("FAIL arm %s: %d places in %s" % (arm, text.count(old), name))
                    data = text.replace(old, new).encode("utf-8")
                    check = os.path.join(out, "check.mjs" if name.endswith(".mjs") else "check.cjs")
                    with open(check, "wb") as fh:
                        fh.write(data)
                    subprocess.run([shutil.which("node"), "--check", check], check=True, stdout=sys.stderr)
                    os.remove(check)
                    done += 1
                archive.writestr(name, data)
        os.replace(omni + ".new", omni)
        print("arm %s: %s, %d precompiled Juggler scripts dropped" % (arm, os.path.basename(omni), dropped), file=sys.stderr, flush=True)
    if done != 1:
        raise SystemExit("FAIL arm %s: %s rewritten %d times" % (arm, target, done))
    print(os.path.join(os.path.abspath(out), os.path.basename(binary)).replace("\\", "/"))


main()
