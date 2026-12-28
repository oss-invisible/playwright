#!/usr/bin/env python3
"""The `patch` input of .github/workflows/e2e-cells.yml: a difference applied to the starting commit, without a push.

A run with a patch is a try and never a verdict: what it tests is in no commit.

  apply --event FILE   reads `inputs.patch` and `inputs.base` from the event file of the run, checks the patch, checks out the
                       base and applies it, in the current directory. The workflow names the file, and runs a copy of this script
                       taken before the checkout: the base may not hold it.

`patch` is a `git diff` from `base` (the commit of the run when empty), gzip in base64. Its text is not printed in the log
of the run: no step is handed it, and a called workflow declares an empty input of that name (tests/test_a_try_run_is_never_a_verdict.py).
It is not a secret for all that: the run is public, it names the files the patch changes, and a failure shows the lines it ran.
An input does not pass the push protection of the repository, so a patch that adds something shaped like a secret is refused
here, and so is a binary change, which cannot be read.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
import subprocess
import sys
import zlib
from pathlib import Path

#: GitHub takes 65535 characters of inputs in all.
MAX_CHARS = 65000
MAX_BYTES = 4 * 1024 * 1024
SECRETS = (
    ("a private key", r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"),
    ("a GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}"),
    ("a GitHub token", r"\bgithub_pat_[A-Za-z0-9_]{60,}"),
    ("an AWS key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("an API key", r"\bsk-[A-Za-z0-9_-]{32,}"),
    ("a Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{20,}"),
    ("a Google key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("a PyPI token", r"\bpypi-[A-Za-z0-9_-]{50,}"),
)
_PIN = re.compile(r"invisible[-_]core\s*==")
_SHA = re.compile(r"[0-9a-f]{40}")


def pack(diff: bytes) -> str:
    return base64.b64encode(gzip.compress(diff, compresslevel=9, mtime=0)).decode("ascii")


def unpack(text: str) -> bytes:
    if len(text) > MAX_CHARS:
        sys.exit("the patch is %d characters and the input takes %d: push a branch instead" % (len(text), MAX_CHARS))
    opener = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        out = opener.decompress(base64.b64decode(text, validate=True), MAX_BYTES + 1)
    except (ValueError, zlib.error):
        sys.exit("`patch` is not a gzip in base64")
    if len(out) > MAX_BYTES:
        sys.exit("the patch is more than %d bytes when opened" % MAX_BYTES)
    if not opener.eof:
        sys.exit("`patch` is not a whole gzip in base64")
    return out


def files(diff: bytes) -> list[str]:
    return [line.rsplit(" b/", 1)[-1] for line in diff.decode("utf-8", "replace").split("\n") if line.startswith("diff --git ")]


def problems(diff: bytes) -> list[str]:
    """Why the patch is refused, one line each; never the value that was found."""
    bad: list[str] = []
    path = "?"
    for number, line in enumerate(diff.decode("utf-8", "replace").split("\n"), 1):
        if line.startswith("diff --git "):
            path = line.rsplit(" b/", 1)[-1]
            continue
        if line.startswith(("Binary files ", "GIT binary patch")):
            bad.append("%s: a binary change cannot be read: push a branch instead" % path)
            continue
        # Every line that starts with `+`, the `+++` header of a file too: an added line that starts with `++` looks like one.
        if line.startswith("+"):
            found = next((what for what, pattern in SECRETS if re.search(pattern, line)), None)
            if found:
                bad.append("%s: line %d of the patch adds what looks like %s" % (path, number, found))
        if line.startswith(("+", "-")) and path == "pyproject.toml" and _PIN.search(line):
            why = "pyproject.toml: it changes the pin of the core, which the jobs before the cells read: push a branch instead"
            if why not in bad:
                bad.append(why)
    return bad


def apply(event_path: Path, root: Path) -> None:
    inputs = json.loads(event_path.read_text(encoding="utf-8")).get("inputs") or {}
    patch, base = (inputs.get("patch") or "").strip(), (inputs.get("base") or "").strip()
    if not patch:
        sys.exit("there is no patch to apply (`base` is only the commit a patch was taken from)")
    if base and not _SHA.fullmatch(base):
        sys.exit("`base` is a commit sha of 40 hexadecimal characters")
    diff = unpack(patch)
    found = problems(diff)
    if found:
        sys.exit("the patch is refused:\n  " + "\n  ".join(found))
    git = ["git", "-C", str(root)]
    if base:
        if subprocess.run(git + ["cat-file", "-e", base + "^{commit}"], capture_output=True).returncode:
            subprocess.run(git + ["fetch", "--quiet", "--no-tags", "--depth=1", "origin", base], check=True)
        subprocess.run(git + ["checkout", "--quiet", "--detach", base], check=True)
    # --index: the patch is applied to the content of the repository, whatever line ends the checkout wrote (Windows).
    done = subprocess.run(git + ["apply", "--index", "--whitespace=nowarn", "-"], input=diff, capture_output=True)
    if done.returncode:
        sys.exit("the patch does not apply to %s:\n%s" % (base or "the commit of the run", done.stderr.decode("utf-8", "replace")[:2000]))
    print("A TRY RUN, never a verdict. The patch is applied to %s: %s" % (base or "the commit of the run", ", ".join(files(diff))))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("what", choices=["apply"])
    parser.add_argument("--event", required=True, type=Path)
    apply(parser.parse_args(argv).event, Path("."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
