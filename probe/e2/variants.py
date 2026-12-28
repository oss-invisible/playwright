"""Copies of the engine under test with calls of its omni.ja turned into calls that do nothing, so that an arm runs
without what the call starts. Every copy, the unchanged one too, gets its omni.ja written again by the same code.

    python probe/e2/variants.py <engine folder> <folder of the copies>

Every edit names one file of the engine's JavaScript, the text to replace, what stands in its place and how many times
the text must be there: any other count stops the run. A new arm is one entry of ``VARIANTS``.
"""
from __future__ import annotations

import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

#: (file, text, what stands in its place, how many times the text is there). ``toString`` takes the arguments and does nothing.
NO_PROXY_FILTER = (
    ("juggler/EarlyProxyHold.js", ".registerChannelFilter(", ".toString(", 1),
    ("juggler/NetworkObserver.js", ".registerChannelFilter(", ".toString(", 1),
)
NO_TAP = (("juggler/NetworkObserver.js", ".start(", ".toString(", 1),)
NO_PAGE_ACTORS = (("juggler/components/Juggler.js", "registerFrameActors();", "registerFrameActors.toString();", 1),)

#: arm -> its edits
VARIANTS = {
    "ours": (),
    "nofilter": NO_PROXY_FILTER,
    "nostart": NO_TAP,
    "neither": NO_PROXY_FILTER + NO_TAP,
    "noactors": NO_PROXY_FILTER + NO_TAP + NO_PAGE_ACTORS,
}
#: arms whose pages no client can drive: they measure themselves
PAGELESS = {"noactors"}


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


def is_the_file(name, wanted):
    """``wanted`` is ``juggler/<path in the folder of the engine's JavaScript>``; the archive may put folders between the two."""
    folder, _, rest = wanted.partition("/")
    return folder in name.split("/") and (name == rest or name.endswith("/" + rest))


def rewrite(archive, edits, found):
    files = list(entries(archive.read_bytes()))
    if not any(is_the_file(name, "juggler/NetworkObserver.js") for name, _ in files):
        return 0
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
        for name, body in files:
            for file, text, instead, _ in edits:
                if is_the_file(name, file):
                    found[file, text] = found.get((file, text), 0) + body.count(text.encode("utf-8"))
                    body = body.replace(text.encode("utf-8"), instead.encode("utf-8"))
            out.writestr(name, body)
    return 1


def main():
    engine, copies = Path(sys.argv[1]), Path(sys.argv[2])
    for variant, edits in VARIANTS.items():
        folder = copies / variant
        shutil.copytree(engine, folder, symlinks=True)
        found = {}
        archives = sum(rewrite(path, edits, found) for path in sorted(folder.rglob("omni.ja")))
        print("VARIANT %s: archives written %d, texts found %s" % (variant, archives, sorted(found.values())))
        assert archives == 1, variant
        for file, text, _, times in edits:
            assert found.get((file, text), 0) == times, "%s: %r in %s found %d times, expected %d" % (
                variant, text, file, found.get((file, text), 0), times)


if __name__ == "__main__":
    main()
