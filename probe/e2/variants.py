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

import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

#: (file, text, what stands in its place, how many times the text is there). ``toString`` takes the arguments and does nothing.
NO_PAGE_ACTORS = (("juggler/components/Juggler.js", "registerFrameActors();", "registerFrameActors.toString();", 1),)

PRIVATE = "from the file"
#: arm -> its edits
VARIANTS = {
    "ours": (),
    # probe/e1: the good reference of run 52823569099 (gp13 with the tap not started) and gp17 with the tap not started
    "gp13nn": (), "gp17nt": (),
    # probe/e1: where the milliseconds between gp13nn and gp17nt are, all with the tap not started. gp14nn: gp14, only
    # the popups apart from gp13nn. gp17ntx: gp17nt less the listener of the end of a document and less the one of
    # WebNavigation. gp17ntnc: gp17nt less WebNavigation. gp17ntnr: gp17nt that listens for pagehide and reads
    # nothing. gp22nt: the final form. Texts in the file
    "gp14nn": (), "gp17ntx": (), "gp17ntnc": (), "gp17ntnr": (), "gp22nt": (),
    # probe/e1: gp22 that says at the end of a document the errors it declared too, each once. Texts in the file
    "gp23": (), "gp22": (), "b": (),
}
#: arm -> the key of the data file whose texts it runs. Every arm is named: a variant without texts is an error, never
#: another variant.
TEXTS = {"ours": "head", **{key: key for key in VARIANTS if key != "ours"}}
#: hands out the counts and zeroes them
COUNTS_OUT = b"\nServices.obs.addObserver(s => { s.QueryInterface(Ci.nsISupportsString).data = JSON.stringify(globalThis.__e2n || {}); globalThis.__e2n = {}; }, 'e2-fn');\n"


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


def fingerprint(folder):
    """A digest of every file of the engine's JavaScript in every archive of the copy, as it stands after the edits."""
    digest = hashlib.sha256()
    for archive in sorted(folder.rglob("omni.ja")):
        for name, body in sorted(entries(archive.read_bytes())):
            if "juggler" in name.split("/"):
                digest.update(name.encode("utf-8") + b"\0" + hashlib.sha256(body).digest())
    return digest.hexdigest()[:16]


def counted(folder):
    """The counters in the parent's files of the driver, in every archive of the copy: how many functions have one."""
    total, heard = 0, False
    for archive in sorted(folder.rglob("omni.ja")):
        files = list(entries(archive.read_bytes()))
        wanted = [at for at, (name, _) in enumerate(files)
                  if "juggler" in name.split("/") and name.endswith((".js", ".mjs")) and "/content/" not in name and "JugglerFrameChild" not in name]
        if not wanted:
            continue
        with tempfile.TemporaryDirectory() as work:
            manifest = []
            for at in wanted:
                path = Path(work) / ("%d.js" % at)
                path.write_bytes(files[at][1])
                manifest.append([str(path), files[at][0].split("juggler/", 1)[1]])
            (Path(work) / "manifest.json").write_text(json.dumps(manifest), "utf-8")
            said = subprocess.run(["node", str(Path(__file__).with_name("instrument.js")), str(Path(work) / "manifest.json")],
                                  capture_output=True, text=True, check=True).stdout
            total += int(said.strip())
            for at, (path, told) in zip(wanted, manifest):
                body = Path(path).read_bytes()
                if told == "protocol/Dispatcher.js":
                    body, heard = body + COUNTS_OUT, True
                files[at] = (files[at][0], body)
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
            for name, body in files:
                out.writestr(name, body)
    if not heard:
        raise RuntimeError("no dispatcher")
    return total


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
    # the arms of the whole table, those of other jobs too: two names, one set of texts, is one arm run twice
    named = {}
    for variant, edits in VARIANTS.items():
        named.setdefault(repr((texts[TEXTS[variant]], edits)), []).append(variant)
    for same in named.values():
        if len(same) > 1:
            print("FINGERPRINT same: %s" % " ".join(same))
            refused = True
    prints = {}
    for variant, edits in VARIANTS.items():
        if only and variant not in only:
            continue
        private = texts[TEXTS[variant]]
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
        applied = fingerprint(copies / variant)
        print("FINGERPRINT %s %s" % (variant, applied))
        prints.setdefault(applied, []).append(variant)
        if variant == "gp5n":
            try:
                print("VARIANT gp5n: counted functions %d" % counted(copies / variant))
            except BaseException as error:  # noqa: BLE001  nothing of the file may be printed, a traceback neither
                print("head: non applicato (%s)" % type(error).__name__)
                sys.exit(1)
        refused = refused or archives != 1 or public != [times for _, _, _, times in edits]
    for same in prints.values():
        if len(same) > 1:
            print("FINGERPRINT same: %s" % " ".join(same))
            refused = True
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
