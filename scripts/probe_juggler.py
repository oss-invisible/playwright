"""Probe, not for merge: put older juggler files into the omni.ja of an engine, to find which change breaks a test."""
import subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

RAW = "https://raw.githubusercontent.com/oss-invisible/firefox_antidetect_patch/%s/automation/juggler/src/juggler/%s"
THIRD = "b089c6d77f0eae9464b1645cdfb91d94763e1f9b"
BEFORE_216 = "fba368666161e812151fd5e06360501141d12856"
BEFORE_229 = "d5f3e4cbbd3a160b15bea85793e73c30226ae61d"
ALL = ["ContentMux.js", "JugglerFrameParent.sys.mjs", "NetworkObserver.js", "SimpleChannel.js", "TargetRegistry.js",
       "components/Juggler.js", "content/JugglerFrameChild.sys.mjs", "content/PageAgent.js", "protocol/BrowserHandler.js",
       "protocol/PageHandler.js"]
VARIANTS = {
    "asbuilt": (None, []),
    "third": (THIRD, ALL),
    "netobs-third": (THIRD, ["NetworkObserver.js"]),
    "nof216": (BEFORE_216, ["NetworkObserver.js"]),
    "nof229": (BEFORE_229, ["components/Juggler.js", "content/JugglerFrameChild.sys.mjs", "content/PageAgent.js"]),
}

root, variant = Path(sys.argv[1]), sys.argv[2]
sha, files = VARIANTS[variant]
new = {}
for rel in files:
    new[rel] = urllib.request.urlopen(RAW % (sha, rel)).read()
done = set()
for omni in [p for p in (root / "omni.ja", root / "browser" / "omni.ja") if p.is_file()]:
    # An optimized omni.ja keeps its central directory at the start, which zipfile refuses: unzip reads it (exit 2 with a warning).
    tree = Path(tempfile.mkdtemp())
    code = subprocess.run(["unzip", "-q", "-o", str(omni), "-d", str(tree)]).returncode
    if code > 2:
        sys.exit("unzip %s: exit %d" % (omni, code))
    entries = [(f.relative_to(tree).as_posix(), f.read_bytes()) for f in sorted(tree.rglob("*")) if f.is_file()]
    ours = [name for name, _ in entries if "juggler" in name.lower()]
    if not entries:
        sys.exit("nothing extracted from %s" % omni)
    print(omni, "juggler entries:", ours)
    if not new or not ours:
        continue
    out = []
    for name, data in entries:
        low = name.lower()
        if "juggler" in low:
            if name.startswith("jsloader/"):
                continue        # the precompiled copy of a module would win over the source
            for rel, body in new.items():
                if name.rsplit("/", 1)[-1] == rel.rsplit("/", 1)[-1]:
                    print("replace", name, "with", rel, "of", sha[:12], "changed" if body != data else "IDENTICAL")
                    data = body
                    done.add(rel)
        out.append((name, data))
    with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as target:
        for name, data in out:
            target.writestr(name, data)
missing = sorted(set(new) - done)
if missing:
    sys.exit("not found in omni.ja: %s" % missing)
