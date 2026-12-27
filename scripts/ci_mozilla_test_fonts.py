#!/usr/bin/env python3
"""The web fonts of Mozilla's test trees, fetched on a runner: only the font files, by a partial and sparse checkout of the public Firefox repository.

    python scripts/ci_mozilla_test_fonts.py --work DIR    # DIR/tree holds the files, DIR/fonts.json the tag and the sha256 of each file

The files are the ones of ``FOLDERS`` with an extension of ``EXTENSIONS``, at the release tag of the Firefox the package is built on
(``FIREFOX_UPSTREAM_VERSION``, from the seal of the engine). The list is read from the tree of that tag, the same on every system, and each file is
checked out as the bytes of its blob (no line-ending conversion). Only a runner runs this (the step of e2e.yml that runs the web-font test).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPOSITORY = "https://github.com/mozilla-firefox/firefox.git"
FOLDERS = ("testing/web-platform/tests", "layout/reftests/fonts")
EXTENSIONS = ("ttf", "otf", "woff", "woff2", "ttc")
#: One git command that asks the network, tried again when it fails.
RETRY = Path(__file__).resolve().parent / "ci_git_network.py"


def tag_of(version: str) -> str:
    """``162.0.2`` -> ``FIREFOX_162_0_2_RELEASE``."""
    return "FIREFOX_%s_RELEASE" % version.replace(".", "_")


def _git(tree: Path, *arguments: str) -> str:
    done = subprocess.run(["git", "-C", str(tree), *arguments], check=True, stdout=subprocess.PIPE, timeout=300)
    return done.stdout.decode("utf-8")


def _git_network(tree: Path, *arguments: str) -> None:
    subprocess.run([sys.executable, str(RETRY), "git", "-C", str(tree), *arguments], check=True, timeout=900)


def fetch(tree: Path, version: str) -> list[str]:
    """Check out in ``tree`` every font file of ``FOLDERS`` at the tag of ``version``; their paths in the Firefox tree, in order."""
    tree.mkdir(parents=True, exist_ok=True)
    if not (tree / ".git").is_dir():
        _git(tree, "init", "-q")
    for key, value in (("core.autocrlf", "false"), ("core.ignorecase", "false"), ("core.longpaths", "true"), ("core.sparseCheckout", "true"),
                       ("remote.origin.url", REPOSITORY), ("remote.origin.promisor", "true"), ("remote.origin.partialclonefilter", "blob:none")):
        _git(tree, "config", key, value)
    patterns = ["/%s/**/*.%s" % (top, extension) for top in FOLDERS for extension in EXTENSIONS]
    (tree / ".git" / "info").mkdir(exist_ok=True)
    (tree / ".git" / "info" / "sparse-checkout").write_text("".join(p + "\n" for p in patterns), encoding="utf-8", newline="\n")
    _git_network(tree, "fetch", "-q", "--depth=1", "--filter=blob:none", "origin", "refs/tags/%s" % tag_of(version))
    _git_network(tree, "checkout", "-q", "FETCH_HEAD")

    found = []
    for entry in _git(tree, "ls-tree", "-r", "-z", "FETCH_HEAD", "--", *FOLDERS).split("\0"):
        if not entry:
            continue
        head, path = entry.split("\t", 1)
        if head.split()[0] in ("100644", "100755") and path.rpartition(".")[2] in EXTENSIONS:
            found.append(path)
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    from invisible_core import FIREFOX_UPSTREAM_VERSION

    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--work", type=Path, required=True)
    work = parser.parse_args(argv).work
    tree = work / "tree"
    names = fetch(tree, FIREFOX_UPSTREAM_VERSION)
    tag = tag_of(FIREFOX_UPSTREAM_VERSION)
    fonts = {name: hashlib.sha256((tree / name).read_bytes()).hexdigest() for name in names}
    (work / "fonts.json").write_text(json.dumps({"tag": tag, "fonts": fonts}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("%d font files at %s" % (len(fonts), tag))
    return 0


if __name__ == "__main__":
    sys.exit(main())
