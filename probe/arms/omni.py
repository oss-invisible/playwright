"""Probe (branch only, never merged): a copy of the engine that differs only in one file of Juggler inside omni.ja.

``noactor``: the JSWindowActor JugglerFrame is not registered (no script of Juggler in any page). ``noagents``: the actor is there and builds no agent in the default container (the
windows Marionette opens); the containers of the client come up as they do. The replaced text has to be there exactly once, and the precompiled scripts of Juggler are dropped.
"""
import os
import shutil
import struct
import subprocess
import zipfile
import zlib

SKIP = "    if (this.document.documentURI.startsWith('moz-extension://'))\n      return;\n"
ARMS = {
    "noactor": ("juggler/components/Juggler.js", "ActorManagerParent.addJSWindowActors({", "void ({"),
    "noagents": ("juggler/JugglerFrameChild.sys.mjs", SKIP, SKIP + "    if (!this.browsingContext.originAttributes.userContextId)\n      return;\n"),
}


def entries(path):
    """(name, bytes) of omni.ja: Mozilla puts the central directory at offset 4, which zipfile does not read."""
    with open(path, "rb") as fh:
        blob = fh.read()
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


def copy_without_fonts(binary, retail, out):
    """A copy of the engine of ``binary`` without the fonts that the retail of ``retail`` does not ship."""
    shutil.copytree(os.path.dirname(binary), out)
    theirs = {name for _, _, names in os.walk(os.path.join(os.path.dirname(retail), "fonts")) for name in names}
    ours = [os.path.join(where, name) for where, _, names in os.walk(os.path.join(out, "fonts")) for name in names]
    gone = [path for path in ours if os.path.basename(path) not in theirs]
    if not gone:
        raise SystemExit("FAIL no font of ours to remove: %d in the copy, %d in retail" % (len(ours), len(theirs)))
    size = sum(os.path.getsize(path) for path in gone)
    for path in gone:
        os.remove(path)
    print("b1f: %d font files removed (%.1f MB), %d kept" % (len(gone), size / 1e6, len(ours) - len(gone)), flush=True)
    return os.path.join(os.path.abspath(out), os.path.basename(binary)).replace("\\", "/")


def copy_without(binary, out, arm):
    """The path of the executable in a copy of the engine of ``binary`` made at ``out``."""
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
                        raise SystemExit("FAIL %s: %d places in %s" % (arm, text.count(old), name))
                    data = text.replace(old, new).encode("utf-8")
                    check = os.path.join(out, "check.mjs")
                    with open(check, "wb") as fh:
                        fh.write(data)
                    subprocess.run([shutil.which("node"), "--check", check], check=True)
                    os.remove(check)
                    done += 1
                archive.writestr(name, data)
        os.replace(omni + ".new", omni)
        print("%s: %s rewritten, %d precompiled Juggler scripts dropped" % (arm, os.path.basename(omni), dropped), flush=True)
    if done != 1:
        raise SystemExit("FAIL %s: %s rewritten %d times" % (arm, target, done))
    return os.path.join(os.path.abspath(out), os.path.basename(binary)).replace("\\", "/")
