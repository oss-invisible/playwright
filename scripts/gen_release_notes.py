#!/usr/bin/env python3
"""Generate the GitHub release body for a firefox-N build.

From firefox-80 on, "What changed" is the text of this repository's
``CHANGELOG.md`` (``--changelog``): the sections ``[Unreleased]`` and
``[N.x.y]``. The engine's source and its commits are not public, so no commit
subject goes into a release. A changelog with nothing for the release stops the
run: the body is published as written here, and a missing section is not
something anyone would notice afterwards.

Up to firefox-79, whose source was public, the list can still be built from the
commits between the previous release and this one (``--current``,
``--prev-sha``), through GitHub's compare API. It is not a raw ``git log``: the
non-user-facing commits (docs/chore/ci/test/style) are dropped, and a failed
compare leaves the section out.

Usage:
    python scripts/gen_release_notes.py --tag firefox-80 --changelog CHANGELOG.md \\
        [--firefox-version 162.0]
    python scripts/gen_release_notes.py --tag firefox-79 --current <sha> \\
        [--prev-sha <sha>] [--source-repo oss-invisible/firefox_antidetect_patch]
    # the second form reads GITHUB_TOKEN for the compare API (optional).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
import urllib.error

# Conventional-commit prefixes that never belong in user-facing release notes.
_SKIP = re.compile(r"^(docs|chore|ci|test|style|build)(\(|:)", re.I)

#: Where the install commands live. ⛔ NOT RESTATED HERE: the body used to carry
#: its own `pip install invisible-playwright`, a second copy of the README's
#: install block that nothing kept in step with it. A command written in two
#: places is two commands the day one of them changes; the release points at the
#: one the README keeps.
INSTALL_DOC = "https://github.com/oss-invisible/playwright#install"

#: The first release whose "What changed" comes from the changelog only.
FIRST_CHANGELOG_RELEASE = 80

#: From that release on the code of the engine is in a repository the reader of
#: a release cannot open: its text names neither it nor one of its commits.
_CODE_REFERENCE = re.compile(
    r"oss-invisible/engine(?![\w-])"
    r"|\bengine[ -]repo(sitory|sitories|s)?\b"
    r"|@[0-9a-f]{7,40}\b"
    r"|\bcommit [0-9a-f]{7,40}\b"
    r"|\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{10,40}\b", re.I)


def _api(url: str, token: str | None) -> dict:
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "invisible-playwright-release-notes"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def changelog_bullets(source_repo: str, prev_sha: str, current_sha: str,
                      token: str | None) -> list[str]:
    """Return the user-facing commit subjects in prev_sha..current_sha, or []."""
    if not prev_sha or not current_sha or prev_sha == current_sha:
        return []
    url = f"https://api.github.com/repos/{source_repo}/compare/{prev_sha}...{current_sha}"
    try:
        data = _api(url, token)
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError) as e:
        print(f"[gen_release_notes] compare API failed ({e}); no changelog section",
              file=sys.stderr)
        return []
    bullets: list[str] = []
    for c in data.get("commits", []):
        subject = (c.get("commit", {}).get("message") or "").splitlines()[0].strip()
        if not subject or _SKIP.match(subject):
            continue
        bullets.append(subject.rstrip("."))
    return bullets


def release_number(tag: str) -> int | None:
    m = re.search(r"(\d+)", tag)
    return int(m.group(1)) if m else None


def changelog_text(changelog: str, number: int) -> str:
    """The sections of a CHANGELOG.md that firefox-<number> releases:
    ``[Unreleased]`` and every ``[<number>.x.y]``. "" when they list nothing."""
    sections: list[list[str]] = []
    current: list[str] | None = None
    for line in changelog.splitlines():
        head = re.match(r"^## \[([^\]]+)\]", line)
        if head:
            name = head.group(1)
            if name == "Unreleased" or name.split(".")[0] == str(number):
                current = []
                sections.append(current)
            else:
                current = None
        # The link definitions at the foot of the file are not text.
        elif current is not None and not re.match(r"^\[[^\]]+\]:\s", line):
            current.append(line)
    texts = ["\n".join(lines).strip() for lines in sections]
    return "\n\n".join(t for t in texts if re.search(r"(?m)^\s*[-*] ", t))


def firefox_version() -> str:
    """The upstream Firefox version this build rebases on, or "" if unknown.

    Never hardcoded here. The number used to be written into the body as a
    literal, which meant the release notes kept announcing 150.0.1 after the
    binary had moved on, and a version marker that lies is a tell in its own
    right. The seal is the single source of truth; if invisible_core is not
    importable in the job that generates the notes, the sentence drops the
    number rather than guessing it.
    """
    try:
        from invisible_core import FIREFOX_UPSTREAM_VERSION  # noqa: PLC0415
    except Exception:
        return ""
    return str(FIREFOX_UPSTREAM_VERSION or "")


def build_body(tag: str, current_sha: str, bullets: list[str],
               ff_version: str = "", changes: str = "") -> str:
    n = release_number(tag)
    prev_label = f"firefox-{n - 1}" if n else "the previous build"
    short = (current_sha or "")[:8]

    headline = (f"Patched Firefox {ff_version}, the stealth build invisible_playwright drives."
                if ff_version
                else "The patched Firefox build invisible_playwright drives.")
    parts = [headline, ""]
    if changes:
        parts += [f"What changed since {prev_label}:", "", changes, ""]
    elif bullets:
        parts.append(f"What changed since {prev_label}:")
        parts += [f"- {b}" for b in bullets]
        parts.append("")
    parts += [
        "Builds: Linux x86_64, Windows x86_64.",
        "",
        "Most people won't grab these by hand. The wrapper fetches the right one for "
        "your platform on first run; how to install it is in " + INSTALL_DOC + ".",
        "",
        "If you do download manually, `checksums.txt` has the SHA256s.",
    ]
    if short:
        parts += ["", f"Built from firefox_antidetect_patch @{short}."]
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="release tag, e.g. firefox-80")
    ap.add_argument("--changelog", default="",
                    help="CHANGELOG.md of this repository: where \"What changed\" "
                         "comes from, the only source from firefox-80 on")
    ap.add_argument("--current", default="",
                    help="up to firefox-79: the source SHA this build was built from")
    ap.add_argument("--prev-sha", default="",
                    help="up to firefox-79: previous release's source SHA (omit for none)")
    ap.add_argument("--source-repo", default="oss-invisible/firefox_antidetect_patch")
    ap.add_argument("--firefox-version", default="",
                    help="upstream Firefox version of this build; read from the "
                         "seal via invisible_core when omitted")
    args = ap.parse_args(argv)

    number = release_number(args.tag)
    if number is None:
        ap.error(f"{args.tag!r} is not a firefox-N tag")
    changes, bullets = "", []
    if args.changelog:
        if args.current or args.prev_sha:
            ap.error("--changelog is all of \"What changed\": --current and "
                     "--prev-sha do not go with it")
        with open(args.changelog, encoding="utf-8") as f:
            changes = changelog_text(f.read(), number)
        if not changes:
            ap.error(f"{args.changelog} lists nothing for {args.tag}: write the "
                     f"changes under [Unreleased] or [{number}.x.y]")
    else:
        if number >= FIRST_CHANGELOG_RELEASE or not args.current:
            ap.error(f"{args.tag} takes its text from the changelog: pass "
                     "--changelog CHANGELOG.md")
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        bullets = changelog_bullets(args.source_repo, args.prev_sha, args.current, token)
    ff = args.firefox_version or firefox_version()
    body = build_body(args.tag, args.current, bullets, ff, changes)
    named = _CODE_REFERENCE.search(body) if number >= FIRST_CHANGELOG_RELEASE else None
    if named:
        ap.error(f"the text of {args.tag} says {named.group(0)!r}: a release does not "
                 "name the code repository of the engine or one of its commits, "
                 "change the line in the changelog")
    sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
