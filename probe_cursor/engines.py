"""PROBE, never merged: copies of the published engine for the arms of one job, each with its own seal.

``python probe_cursor/engines.py <firefox.exe> <dir>`` writes ``<dir>/engines.json``: {key: [executable, seal file]}.
Every copy has browser/omni.ja rewritten the same way (stored, without Mozilla's layout); ``n`` and ``n2`` change nothing in it,
``rule`` stops the loading animations of the tabs and ``hidden`` keeps them running and draws nothing of them.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib

SHEET = "tabbrowser/tabs.css"
RULES = {
    "n": "",
    "n2": "",
    "rule": "\n.tab-throbber::before { animation: none !important; }\n.tab-loading-burst::before { animation-duration: 0s !important; }\n",
    "hidden": "\n.tab-throbber::before, .tab-loading-burst::before { visibility: hidden !important; }\n",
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


def patch(engine_dir, rule):
    omni = os.path.join(engine_dir, "browser", "omni.ja")
    found = entries(omni)
    hits = [name for name, _ in found if name.endswith(SHEET)]
    assert len(hits) == 1, hits
    with zipfile.ZipFile(omni + ".new", "w", zipfile.ZIP_STORED) as new:
        for name, data in found:
            if name == hits[0]:
                assert b".tab-throbber" in data and b".tab-loading-burst" in data
                data += rule.encode("utf-8")
            new.writestr(name, data)
    os.replace(omni + ".new", omni)
    print("rewrote %s, %d bytes added to %s" % (omni, len(rule), hits[0]), flush=True)


def build(executable, root):
    out = {}
    for key, rule in RULES.items():
        copy = os.path.join(root, "engine-" + key)
        shutil.copytree(os.path.dirname(executable), copy)
        patch(copy, rule)
        path = os.path.join(copy, os.path.basename(executable))
        seal = os.path.join(root, "seal-%s.json" % key)
        subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", path, "--tag", os.environ["SEAL_TAG"], "-o", seal], check=True)
        out[key] = [path, seal]
    with open(os.path.join(root, "engines.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh)


def environment(root, key):
    """The environment of a process that drives the copy ``key``."""
    with open(os.path.join(root, "engines.json"), encoding="utf-8") as fh:
        path, seal = json.load(fh)[key]
    return dict(os.environ, STEALTHFOX_E2E_BINARY=path, INVPW_BINARY_PATH=path, INVISIBLE_SEAL_FILE=seal, PYTHONIOENCODING="utf-8")


if __name__ == "__main__":
    os.makedirs(sys.argv[2], exist_ok=True)
    build(os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2]))
