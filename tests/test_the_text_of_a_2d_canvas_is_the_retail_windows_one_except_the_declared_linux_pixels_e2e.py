"""The bytes a page reads from text drawn on a 2D canvas are retail Firefox 159's on Windows; on Linux they differ by a declared set of pixels.

On Linux the text is drawn by FreeType and not by the DirectWrite library of Windows. This stays as it is by decision (23/12), so it is a declared difference from retail, and this
file is its test. The source of the expectation is retail Firefox 159 on Windows: the Windows leg reads it live in the same run and compares ours with it byte for byte, and checks
that the bytes kept in ``tests/data/retail_canvas_text_windows.json`` are still the ones it gives. The Linux leg compares ours with those kept bytes: the pixels that differ must be a
subset of the set measured and kept in the same file, and there must be at least one in every line (when a line becomes identical its declaration has to go). The file is written by
``scripts/canvas_text_reference.py`` from the evidence the two legs leave; no pixel and no number is typed by hand. 2D canvas readbacks carry no canvas noise.

stock-test: tests/test_the_text_of_a_2d_canvas_is_the_retail_windows_one_except_the_declared_linux_pixels_e2e.py::test_the_text_of_a_2d_canvas_reads_as_retail_windows
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from _fission_frames import Sites  # noqa: E402
from _retail_reference import RetailDriver, RetailSession, retail_executable  # noqa: E402
from _session_end import EndingPlaywright  # noqa: E402

pytestmark = pytest.mark.e2e

OS_NAME = "windows" if sys.platform == "win32" else "linux"
REFERENCE = Path(__file__).resolve().parent / "data" / "retail_canvas_text_windows.json"
WIDTH, HEIGHT, BASELINE = 400, 64, 48
#: name, CSS font, text: families of the declared bundle, the strings of tests/page_bytes_probe.js whose text is Latin only.
LINES = [
    ("arial", "bold 44px Arial", "Stroke"),
    ("segoe", "30px 'Segoe UI'", "Shadow and alpha"),
    ("times", "36px 'Times New Roman'", "Conic text"),
    ("tahoma", "16px Tahoma", "Hamburgefonstiv 0123456789"),
]

READ_JS = """(() => {
  const out = {};
  for (const [name, font, text] of %s) {
    const c = document.createElement('canvas'); c.width = %d; c.height = %d;
    const g = c.getContext('2d', {willReadFrequently: true});
    g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
    g.font = font; g.textBaseline = 'alphabetic'; g.fillStyle = '#000'; g.fillText(text, 4, %d);
    const d = g.getImageData(0, 0, c.width, c.height).data;
    let s = ''; for (let i = 0; i < d.length; i++) s += String.fromCharCode(d[i]);
    out[name] = btoa(s);
  }
  return out;
})()""" % (json.dumps(LINES), WIDTH, HEIGHT, BASELINE)


def differing_pixels(a: bytes, b: bytes) -> list:
    assert len(a) == len(b) == WIDTH * HEIGHT * 4, ("a readback of the wrong size", len(a), len(b))
    return [i // 4 for i in range(0, len(a), 4) if a[i:i + 4] != b[i:i + 4]]


def retail_identity(executable: str) -> dict:
    ini = (Path(executable).parent / "application.ini").read_text(encoding="utf-8", errors="replace")
    return {
        "version": re.search(r"^Version=(.+)$", ini, re.M).group(1).strip(),
        "build_id": re.search(r"^BuildID=(.+)$", ini, re.M).group(1).strip(),
        "sha256_firefox": hashlib.sha256(Path(executable).read_bytes()).hexdigest(),
    }


def keep_evidence(record: dict) -> None:
    root = os.environ.get("RUNNER_TEMP")
    if root:
        folder = Path(root) / "invpw-evidence" / "canvas-text"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ("canvas-text-%s.json" % OS_NAME)).write_text(json.dumps(record, indent=1), encoding="utf-8")


def read_ours(firefox_binary, url: str) -> dict:
    with EndingPlaywright(seed=42, binary_path=firefox_binary, headless=True, locale="en-US", timezone="America/New_York") as browser:
        page = browser.new_page()
        page.goto(url)
        return page.evaluate("() => " + READ_JS)


def test_the_text_of_a_2d_canvas_reads_as_retail_windows(engine_at_least, firefox_binary):
    engine_at_least("firefox-78")
    reference = json.loads(REFERENCE.read_text(encoding="utf-8")) if REFERENCE.is_file() else None
    with Sites() as sites:
        sites.route("A", "/text", "<!doctype html><title>canvas text</title>")
        url = sites.url("A", "/text")
        ours = read_ours(firefox_binary, url)
        retail = identity = None
        if OS_NAME == "windows":
            executable = retail_executable()
            identity = retail_identity(executable)
            with RetailSession(executable, 1.0) as session:
                driver = RetailDriver(session)
                driver.goto(url)
                retail = driver.eval(READ_JS)
    keep_evidence({"os": OS_NAME, "width": WIDTH, "height": HEIGHT, "lines": LINES, "retail_identity": identity, "retail": retail, "ours": ours})
    if OS_NAME == "windows":
        differs = {name: len(differing_pixels(base64.b64decode(ours[name]), base64.b64decode(retail[name]))) for name, _, _ in LINES}
        assert not any(differs.values()), ("ours and retail differ on Windows (pixels per line)", differs)
    assert reference is not None, "MISSING REFERENCE, no finding about ours: %s is written by scripts/canvas_text_reference.py from the evidence of this run" % REFERENCE.name
    assert reference["lines"] == [list(line) for line in LINES] and (reference["width"], reference["height"]) == (WIDTH, HEIGHT), "the reference was made for other lines"
    kept = {name: zlib.decompress(base64.b64decode(reference["retail"][name])) for name, _, _ in LINES}
    if OS_NAME == "windows":
        stale = [name for name, _, _ in LINES if kept[name] != base64.b64decode(retail[name])]
        assert not stale, ("the kept retail bytes are not the ones retail gives now", stale, identity, reference["retail_identity"])
        return
    wrong = {}
    for name, _, _ in LINES:
        now = set(differing_pixels(base64.b64decode(ours[name]), kept[name]))
        declared = set(reference["linux_differs"][name])
        print("canvas text %s: %d pixels differ from retail Windows (declared %d)" % (name, len(now), len(declared)))
        if not now:
            wrong[name] = "the difference is gone: remove the declaration"
        elif not now <= declared:
            wrong[name] = "%d pixels differ outside the declared set" % len(now - declared)
    assert not wrong, ("(b) the declared difference of Linux from retail Windows changed", wrong)
