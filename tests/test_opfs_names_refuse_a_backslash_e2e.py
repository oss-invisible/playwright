"""A private file system name with a backslash is refused on every host.

On retail Windows Firefox `getFileHandle('a\\b', {create: true})` of
`navigator.storage.getDirectory()` is rejected with a TypeError, because the
backslash is the path separator there (dom/fs/shared/FileSystemHelpers.cpp,
`IsValidName`, under `XP_WIN`); on retail Linux the file is created. A page
reads both, so the engine refuses the name on every build (hook
`fingerprint/js-surface/opfs-names`). The test is the same on Linux and
Windows. A published engine older than firefox-78 is only printed.

Control: an ordinary name is still created, and a slash is refused on every
platform already.
"""
from __future__ import annotations

import pytest

from _persona_live import serving

pytestmark = pytest.mark.e2e

PROBE = r"""async () => {
  const root = await navigator.storage.getDirectory();
  const outcome = async (run) => {
    try { await run(); return 'ok'; } catch (e) { return e.name; }
  };
  return {
    file: await outcome(() => root.getFileHandle('a\\b', {create: true})),
    directory: await outcome(() => root.getDirectoryHandle('c\\d', {create: true})),
    remove: await outcome(() => root.removeEntry('a\\b')),
    slash: await outcome(() => root.getFileHandle('a/b', {create: true})),
    plain: await outcome(() => root.getFileHandle('plain.txt', {create: true})),
  };
}"""


def test_opfs_names_refuse_a_backslash(firefox_binary, engine_reaches):
    from invisible_playwright import InvisiblePlaywright

    with serving({"/": ("text/html", b"<!doctype html><title>opfs</title>")}) as base:
        with InvisiblePlaywright(seed=42, binary_path=firefox_binary, headless=True) as browser:
            page = browser.new_page()
            page.goto(base + "/")
            got = page.evaluate(PROBE)
    assert got["slash"] == "TypeError" and got["plain"] == "ok", got
    if not engine_reaches("firefox-78"):
        print("published engine, backslash names:", got)
        return
    assert (got["file"], got["directory"], got["remove"]) == ("TypeError", "TypeError", "TypeError"), got
