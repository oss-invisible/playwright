"""Copies of the engine under test with one call of its omni.ja turned into a call that does nothing, so that an arm runs
without what the call starts. Every copy, the unchanged one too, gets its omni.ja written again by the same code.

    python probe/e2/variants.py <engine folder> <folder of the copies>

Prints, per copy, how many calls were changed and nothing else.
"""
from __future__ import annotations

import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

#: edit -> the files it applies to, the call, what stands in its place (``toString`` takes the arguments and does nothing)
EDITS = {
    "filter": (("EarlyProxyHold.js", "NetworkObserver.js"), b".registerChannelFilter(", b".toString("),
    "start": (("NetworkObserver.js",), b".start(", b".toString("),
}
#: copy -> the edits it gets, and how many calls each must change
VARIANTS = {"ours": (), "nofilter": ("filter",), "nostart": ("start",), "neither": ("filter", "start")}
CALLS = {"filter": 2, "start": 1}


def entries(data):
    """The entries of a zip, read from the central directory the last end record points to (an omni.ja puts it first,
    which ``zipfile`` does not read)."""
    end = data.rindex(b"PK\x05\x06")
    count, _, at = struct.unpack_from("<HII", data, end + 10)
    for _ in range(count):
        assert data[at:at + 4] == b"PK\x01\x02"
        method = struct.unpack_from("<H", data, at + 10)[0]
        size = struct.unpack_from("<I", data, at + 20)[0]
        name_len, extra_len, comment_len = struct.unpack_from("<HHH", data, at + 28)
        local = struct.unpack_from("<I", data, at + 42)[0]
        name = data[at + 46:at + 46 + name_len].decode("utf-8")
        local_name_len, local_extra_len = struct.unpack_from("<HH", data, local + 26)
        start = local + 30 + local_name_len + local_extra_len
        body = data[start:start + size]
        assert method in (0, 8)
        yield name, zlib.decompress(body, -15) if method == 8 else body
        at += 46 + name_len + extra_len + comment_len


def rewrite(archive, edits, changed):
    files = list(entries(archive.read_bytes()))
    if not any("juggler" in name and name.endswith("/NetworkObserver.js") for name, _ in files):
        return 0
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
        for name, body in files:
            for edit in edits:
                targets, call, instead = EDITS[edit]
                if "juggler" in name and name.rsplit("/", 1)[-1] in targets:
                    changed[edit] += body.count(call)
                    body = body.replace(call, instead)
            out.writestr(name, body)
    return 1


def main():
    engine, copies = Path(sys.argv[1]), Path(sys.argv[2])
    for variant, edits in VARIANTS.items():
        folder = copies / variant
        shutil.copytree(engine, folder, symlinks=True)
        changed = dict.fromkeys(edits, 0)
        archives = sum(rewrite(path, edits, changed) for path in sorted(folder.rglob("omni.ja")))
        print("VARIANT %s: archives written %d, calls changed %s" % (variant, archives, changed))
        assert archives == 1
        assert changed == {edit: CALLS[edit] for edit in edits}


if __name__ == "__main__":
    main()
