"""Copies of the engine under test with calls of its omni.ja turned into calls that do nothing, so that an arm runs
without what the call starts. Every copy, the unchanged one too, gets its omni.ja written again by the same code.

    python probe/e2/variants.py <engine folder> <folder of the copies>

Every edit names one file of the engine's JavaScript, the text to replace, what stands in its place and how many times
the text must be there: any other count stops the run. A new arm is one entry of ``VARIANTS``.

Here (probe/e1) every copy but ``base`` first takes the edits ``head`` of the file named by ``VARIANTS_FILE``: the
JavaScript of the head, whole files. Of ``head`` only whether its counts are right is printed.

The edits of an arm marked ``PRIVATE`` are not written here: they come from the JSON file named by ``VARIANTS_FILE``
(arm -> list of [file, text, what stands in its place, times]). Of such an arm only its name and whether the counts are
right are printed, never a text, a file or a count, in an error too.
"""
from __future__ import annotations

import json
import os
import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path

#: (file, text, what stands in its place, how many times the text is there). ``toString`` takes the arguments and does nothing.
NO_PAGE_ACTORS = (("juggler/components/Juggler.js", "registerFrameActors();", "registerFrameActors.toString();", 1),)

PRIVATE = "from the file"
#: arm -> its edits
VARIANTS = {
    "ours": (),
    # probe/e1: today, the head (the anchor of the run)
    "b": (),
    # probe/e1: no agent of ours in a page process until the client asks (gp); gp with the browsing context of a frame
    # asked by its id instead of walked for in the tree (gp1); gp1 with what the parent hears of the frames below said
    # when the parent is free, in the order it came (gp12); the same without the piece of gp1 (gp2). Their texts in the
    # file, every one counted
    "gp": (),
    "gp1": (),
    "gp12": (),
    "gp2": (),
    # gp2 with DOMContentLoaded said when Mozilla says it for the main document (content-document-interactive) and the
    # name of a frame as today (gp3); gp3 that never drains when the parent is free (gp3n); gp3 with DOMContentLoaded
    # said when Mozilla says it for every document (gp4)
    "gp3": (),
    "gp3n": (),
    "gp4": (),
}
#: the copies that keep the driver of the archive; every other one runs the head, or the texts named here
AS_BUILT = ()
TEXTS = {key: key for key in ("b", "gp", "gp1", "gp12", "gp2", "gp3", "gp3n", "gp4")}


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


def rewrite(archive, edits, found, private=False, every=False):
    files = list(entries(archive.read_bytes()))
    if not every and not any(is_the_file(name, "juggler/NetworkObserver.js") for name, _ in files):
        return 0
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
        for name, body in files:
            for file, text, instead, _ in edits:
                if is_the_file(name, file):
                    if private:
                        body = body.replace(b"\r\n", b"\n")
                    found[file, text] = found.get((file, text), 0) + body.count(text.encode("utf-8"))
                    body = body.replace(text.encode("utf-8"), instead.encode("utf-8"))
            out.writestr(name, body)
    return 1


def copy_with(engine, folder, edits, private):
    """One copy of the engine with ``edits``; the archives written and, for every edit, how often its text was there."""
    shutil.copytree(engine, folder, symlinks=True)
    found = {}
    archives = sum(rewrite(path, edits, found, private) for path in sorted(folder.rglob("omni.ja")))
    return archives, found


def rewritten_release(executable, folder):
    """Mozilla's release with its root ``omni.ja`` (the archive that holds the driver in the engine) written again by
    the code of every copy, nothing edited: what the rewrite itself costs."""
    shutil.copytree(Path(executable).parent, folder, symlinks=True)
    return rewrite(folder / "omni.ja", (), {}, every=True)


def main():
    engine, copies = Path(sys.argv[1]), Path(sys.argv[2])
    only = os.environ.get("VARIANTS_ONLY", "").split()
    try:
        data = json.loads(Path(os.environ["VARIANTS_FILE"]).read_text("utf-8"))
        texts = {key: [tuple(edit) for edit in data[key]] for key in ["head", *TEXTS.values()]}
    except BaseException as error:  # noqa: BLE001  nothing of the file may be printed, a traceback neither
        print("head: non applicato (%s)" % type(error).__name__)
        sys.exit(1)
    refused = False
    for variant, edits in VARIANTS.items():
        if only and variant not in only:
            continue
        private = () if variant in AS_BUILT else texts[TEXTS.get(variant, "head")]
        try:
            archives, found = copy_with(engine, copies / variant, [*private, *edits], bool(private))
            right = archives == 1 and all(found.get((file, text), 0) == times for file, text, _, times in private)
        except BaseException as error:  # noqa: BLE001  nothing of the file may be printed, a traceback neither
            print("head: non applicato (%s)" % type(error).__name__)
            sys.exit(1)
        if private:
            print("head: conto %s" % ("ok" if right else "diverso"))
            refused = refused or not right
        public = [found.get((file, text), 0) for file, text, _, _ in edits]
        print("VARIANT %s: archives written %d, texts found %s" % (variant, archives, public))
        refused = refused or archives != 1 or public != [times for _, _, _, times in edits]
    release = os.environ.get("INVPW_RETAIL_FIREFOX")
    if release:
        try:
            archives = rewritten_release(release, copies / "retail-rw")
        except BaseException as error:  # noqa: BLE001
            print("VARIANT retail-rw: non applicato (%s)" % type(error).__name__)
            sys.exit(1)
        print("VARIANT retail-rw: archives written %d, texts found []" % archives)
        refused = refused or archives != 1
    if refused:
        sys.exit(1)


if __name__ == "__main__":
    main()
