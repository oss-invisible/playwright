"""The package of a release is built once, and every check before the upload installs those very bytes.

`describe DIR` runs in the job `build`: the sha256 of the wheel and of the sdist, as one JSON output (`digests`).
`signed PREDICATE DIR` runs in a publication, right after the signature is verified and before anything is installed: it refuses a DIR that is not
exactly the files the signed verdict lists, and outputs those sha256, which every later step compares with.
`check DIR DIGESTS` runs in whoever takes the artifact: the files of DIR are exactly those of DIGESTS, byte for byte; it
outputs the path of the wheel. `on-index NAME VERSION DIGESTS` runs after the upload: the index serves this version with
exactly those files and those sha256, the only thing that could not be proved before.

Each writes `key=value` lines to $GITHUB_OUTPUT when it is set, and prints them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

#: The index serves a new version after a while, and not from every node at once.
WAIT_SECONDS = 600
POLL_SECONDS = 15


class Refused(Exception):
    """The files are not the ones that were built: the step is red."""


def digests_of(directory: Path) -> dict:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.iterdir()) if p.is_file()}


def one_wheel(names) -> str:
    wheels = [n for n in names if n.endswith(".whl")]
    if len(wheels) != 1:
        raise Refused(f"one build has one wheel, and these are {sorted(names)}")
    return wheels[0]


def differences(built: dict, found: dict) -> list:
    """What is wrong with `found` against `built` (file name to sha256); empty when they are the same."""
    out = [f"{n}: missing" for n in sorted(set(built) - set(found))]
    out += [f"{n}: not one of the files that were built" for n in sorted(set(found) - set(built))]
    out += [f"{n}: sha256 {found[n]}, built {built[n]}" for n in sorted(set(built) & set(found)) if found[n] != built[n]]
    return out


def served_by_index(name: str, version: str) -> dict:
    """{file name: sha256} of a version on the index; empty while the index does not have it."""
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as resp:
            return {f["filename"]: f["digests"]["sha256"] for f in json.load(resp)["urls"]}
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {}
        raise


def wait_for_index(built: dict, ask, clock=time.monotonic, sleep=time.sleep) -> None:
    deadline = clock() + WAIT_SECONDS
    while True:
        try:
            wrong = differences(built, ask())
        except OSError as exc:
            wrong = [f"the index was not read ({exc})"]
        if not wrong:
            return
        if clock() >= deadline:
            raise Refused("the index does not serve the files that were built: " + "; ".join(wrong))
        sleep(POLL_SECONDS)


def answer(**values: str) -> None:
    text = "".join(f"{k}={v}\n" for k, v in values.items())
    print(text, end="")
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(text)


def cmd_describe(args) -> None:
    built = digests_of(Path(args.dir))
    one_wheel(built)
    answer(digests=json.dumps(built, separators=(",", ":"), sort_keys=True))


def cmd_signed(args) -> None:
    verdict = json.loads(Path(args.predicate).read_text(encoding="utf-8"))
    signed = (verdict.get("package") or {}).get("files")
    if not signed:
        raise Refused("the signed verdict lists no file of a package")
    wrong = differences(signed, digests_of(Path(args.dir)))
    if wrong:
        raise Refused("the files are not what was signed: " + "; ".join(wrong))
    one_wheel(signed)
    answer(digests=json.dumps(signed, separators=(",", ":"), sort_keys=True))


def cmd_check(args) -> None:
    built = json.loads(args.digests)
    directory = Path(args.dir)
    wrong = differences(built, digests_of(directory))
    if wrong:
        raise Refused("the artifact is not what was built: " + "; ".join(wrong))
    answer(wheel=(directory.resolve() / one_wheel(built)).as_posix())


def cmd_on_index(args) -> None:
    built = json.loads(args.digests)
    wait_for_index(built, lambda: served_by_index(args.name, args.version))
    print(f"::notice::the index serves {args.name} {args.version} with the files that were built")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    describe = sub.add_parser("describe")
    describe.add_argument("dir")
    signed = sub.add_parser("signed")
    signed.add_argument("predicate")
    signed.add_argument("dir")
    check = sub.add_parser("check")
    check.add_argument("dir")
    check.add_argument("digests")
    on_index = sub.add_parser("on-index")
    on_index.add_argument("name")
    on_index.add_argument("version")
    on_index.add_argument("digests")
    args = ap.parse_args(argv)
    try:
        {"describe": cmd_describe, "signed": cmd_signed, "check": cmd_check, "on-index": cmd_on_index}[args.cmd](args)
    except Refused as why:
        print(f"::error::{why}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
