"""The copies of the engine under test, one for each arm of ours of ``arms.json``, each with its JavaScript of Juggler,
all written by the same code.

    python tests/bench/install.py <engine folder> <folder of the copies> <data folder>

``<data folder>/<juggler of the arm>.json`` is ``{"files": {"juggler/<path>": text}}``, from the private repository.
Nothing of it is printed: only the arm and whether every file was found exactly once.
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import zipfile
import zlib
from pathlib import Path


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


def the_file(name, files):
    """The key of ``files`` that ``name`` is: the archive may put folders between ``juggler`` and the rest."""
    parts = name.split("/")
    for wanted in files:
        rest = wanted.split("/", 1)[1]
        if "juggler" in parts and (name == rest or name.endswith("/" + rest)):
            return wanted
    return None


def copy_with(engine: Path, folder: Path, files: dict) -> bool:
    shutil.copytree(engine, folder, symlinks=True)
    found = dict.fromkeys(files, 0)
    # the longest path first: "juggler/content/main.js" is not "juggler/main.js"
    ordered = dict(sorted(files.items(), key=lambda item: -len(item[0])))
    for archive in sorted(folder.rglob("omni.ja")):
        inside = list(entries(archive.read_bytes()))
        if not any(the_file(name, ordered) for name, _ in inside):
            continue
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as out:
            for name, body in inside:
                key = the_file(name, ordered)
                if key:
                    found[key] += 1
                    body = files[key].encode("utf-8")
                out.writestr(name, body)
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink() and path.name != "omni.ja":
            key = the_file(path.relative_to(folder).as_posix(), ordered)
            if key:
                found[key] += 1
                path.write_bytes(files[key].encode("utf-8"))
    return bool(files) and all(times == 1 for times in found.values())


def main() -> int:
    engine, copies, data = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    good = True
    chosen = json.loads((Path(__file__).parent / "arms.json").read_text("utf-8"))
    for arm, name in ((one["name"], one["juggler"]) for one in chosen["arms"] if one["kind"] == "ours"):
        try:
            files = json.loads((data / (name + ".json")).read_text("utf-8"))["files"]
            right = copy_with(engine, copies / arm, files)
            print("%s: count %s" % (arm, "ok" if right else "differs"))
        except BaseException as error:  # noqa: BLE001  nothing of the file may be printed, a traceback neither
            right = False
            print("%s: not applied (%s)" % (arm, type(error).__name__))
        good = good and right
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
