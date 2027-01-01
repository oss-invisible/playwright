"""Nothing the bench read or found leaves a job in the clear: the logs and the artifacts of this repository are public,
and what the bench finds says where our browser differs from the retail one, with the values.

    python tests/bench/seal.py seal <folder> <sealed file> <folder of the key>
    python tests/bench/seal.py open <folder with sealed files> <folder for what they hold> <folder of the key> [<name>]

The key is made from the Python files of the folder of the key, one file of random bytes in the private data of a run,
next to its questions: who has it opens the files. A step may not read the key of the engine
(test_the_engine_key_is_read_only_by_trusted_code.py). Nothing but the type of an error is printed.
"""
from __future__ import annotations

import hashlib
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path

#: The memory dumps of a browser that crashed hold what its process held: they do not leave even sealed.
DUMPS = (".dmp", ".mdmp")


def key(key_folder: Path) -> str:
    files = sorted(Path(key_folder).glob("*.py"))
    if not files:
        raise FileNotFoundError("no key")
    digest = hashlib.sha256()
    for path in files:
        # a checkout on Windows may end the lines differently
        body = path.read_bytes().replace(b"\r\n", b"\n")
        name = path.name.encode("utf-8")
        digest.update(b"%d %d\n" % (len(name), len(body)) + name + body)
    return digest.hexdigest()


def openssl(data: bytes, key_folder: Path, *more: str) -> bytes:
    return subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-md", "sha256", "-pass", "env:BENCH_SEAL", *more],
                          input=data, capture_output=True, check=True,
                          env=dict(os.environ, BENCH_SEAL=key(key_folder))).stdout


def seal(folder: Path, sealed: Path, key_folder: Path) -> None:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix not in DUMPS:
                archive.add(path, arcname=path.relative_to(folder).as_posix())
    sealed.parent.mkdir(parents=True, exist_ok=True)
    sealed.write_bytes(openssl(packed.getvalue(), key_folder))


def open_sealed(folder: Path, out: Path, key_folder: Path, name: str = "*.sealed") -> int:
    """Each sealed file in a folder of its own. Returns how many."""
    out.mkdir(parents=True, exist_ok=True)
    found = sorted(folder.rglob(name))
    for number, sealed in enumerate(found):
        packed = io.BytesIO(openssl(sealed.read_bytes(), key_folder, "-d"))
        with tarfile.open(fileobj=packed, mode="r:gz") as archive:
            safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
            archive.extractall(out / str(number), **safe)
    return len(found)


def main() -> int:
    try:
        if sys.argv[1] == "seal":
            seal(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
        else:
            count = open_sealed(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), *sys.argv[5:6])
            print("sealed files opened: %d" % count)
    except BaseException as error:  # noqa: BLE001  a traceback can carry the names of the files
        print("sealed files: %s" % type(error).__name__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
