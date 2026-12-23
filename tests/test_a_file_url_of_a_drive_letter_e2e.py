"""A ``file:`` URL whose path is a drive letter alone is a directory, as retail Firefox on Windows reads it (``file:///Y:`` is ``file:///Y:/``).

Mozilla compiles ``nsNoAuthURLParser::ParseFilePath`` only for Windows (netwerk/base/nsURLParsers.cpp); without it a drive letter alone is read as a file
name, so a page could tell the system from ``new URL``, from a link or from a worker. The expected strings are what that function and
``nsStandardURL::BuildNormalizedSpec`` give. ``file:///tmp/ab`` is the control: a path with no drive letter reads the same everywhere.
"""
from __future__ import annotations

import pytest

from _persona_live import serving
from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

# (input, base, expected href)
CASES = (
    ("file:///Y:", None, "file:///Y:/"),
    ("file:///y:", None, "file:///y:/"),
    ("file:///c:", None, "file:///c:/"),
    ("file:///C|", None, "file:///C:/"),
    ("//d:", "file:///C:/a/b", "file:///d:/"),
    ("file:///C|/a", None, "file:///C:/a"),
    ("file:///Y:/..", None, "file:///"),
    ("file:///tmp/ab", None, "file:///tmp/ab"),
)

PAGE = b"<!doctype html><title>file urls</title>"

WORKER = b"onmessage = e => postMessage(e.data.map(([input, base]) => new URL(input, base ?? undefined).href));"

READ = """cases => {
  const worker = new Worker('/worker.js');
  const fromWorker = new Promise(resolve => { worker.onmessage = e => resolve(e.data); });
  worker.postMessage(cases);
  const url = cases.map(([input, base]) => new URL(input, base ?? undefined).href);
  const link = cases.map(([input, base]) => {
    const doc = document.implementation.createHTMLDocument('');
    if (base) { const b = doc.createElement('base'); b.href = base; doc.head.append(b); }
    const a = doc.createElement('a');
    a.setAttribute('href', input);
    doc.body.append(a);
    return a.href;
  });
  return fromWorker.then(inWorker => ({url, link, worker: inWorker}));
}"""


def test_a_file_url_of_a_drive_letter_alone_is_a_directory(firefox_binary):
    routes = {"/": ("text/html", PAGE), "/worker.js": ("text/javascript", WORKER)}
    with serving(routes) as base, InvisiblePlaywright(seed=43, binary_path=firefox_binary, headless=True, humanize=False) as browser:
        page = browser.new_page()
        page.goto(base + "/", wait_until="load", timeout=30_000)
        read = page.evaluate(READ, [[i, b] for i, b, _ in CASES])
    expected = [e for _, _, e in CASES]
    assert read == {"url": expected, "link": expected, "worker": expected}, read
