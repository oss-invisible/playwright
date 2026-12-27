"""The text leaves of the host gate's page (the TEXT section, 3129 readings per scale: canvas pixels of text and emoji, metrics, rectangles, SVG) are
byte for byte those of retail Firefox 162 on Windows 11, at scale 1.0 and 1.5.

WHAT A PAGE READS: the bytes of ``getImageData`` of text drawn on a canvas, ``measureText``, the boxes of spans and SVG text. The expectation is
tests/data/text_leaves_retail_162.json: the sha256 of each leaf as retail 162 reads it on Windows 11, with the same font files as the engine's (its
"retail" entry says how: the reading of retail 159 with the alpha rounding of 162).

DECLARED (F367): the leaves of OURS_DIFFERS are not yet those of retail. The set of leaves that differ is exactly that one: a new one is red, and
one of the list that reads as retail is red too.

DECLARED, WINDOWS 11 AGAINST WINDOWS SERVER 2025: a few leaves are not the same between the two retails. The record holds both values (``reading``
and ``reading_server_2025``). The Windows round of this test runs on Server 2025, where ours reads what that retail reads; ours was not read on
Windows 11.

ON LINUX the glyphs are drawn by FreeType (F100): the leaves that differ there are exactly those of tests/data/text_leaves_linux_f100.json, a new one is
red and one that reads as retail is red. The blended canvases run on Windows only.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.server
import json
import os
import platform
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterator

import pytest
from _retail_record import record_for

from invisible_playwright import InvisiblePlaywright

pytestmark = pytest.mark.e2e

RECORD = "text_leaves_retail_162"
PAGE_FILE = Path(__file__).resolve().parent.parent / "scripts" / "host_gate" / "host_gate_page.html"
_BANNER = "// ================================================================= "

_CANVAS_OF_1_5 = {
    "Arial": ("7.digits", "8.word", "9.word", "10.digits", "11.digits", "12.digits", "12.word", "16.digits", "16.word"),
    "sans-serif": ("7.digits", "8.word", "9.word", "10.digits", "11.digits", "12.digits", "12.word", "16.digits", "16.word"),
    "Times New Roman": ("8.word", "11.word"),
    "serif": ("8.word", "11.word"),
}
OURS_DIFFERS = {
    "1.0": set(),
    "1.5": {"text.canvas.%s.%s" % (font, leaf) for font, leaves in _CANVAS_OF_1_5.items() for leaf in leaves}
    | {"text.fallback.math.%s" % font for font in ("monospace", "sans-serif", "serif")}
    | {"text.svg.%s.%s" % (font, line) for font in ("Times New Roman", "serif") for line in ("plain", "underline", "overline", "linethrough")},
}


def _page(section: str, following: str) -> bytes:
    """The host gate's page cut to its helpers and one of its sections, posting what it read."""
    source = PAGE_FILE.read_text(encoding="utf-8")
    head = source[: source.index(_BANNER + "TEXT")]
    text = source[source.index(_BANNER + section) : source.index(_BANNER + following)]
    tail = (
        "await fetch('/out', {method: 'POST', body: JSON.stringify(G)});\n"
        "} )().catch(e => fetch('/out', {method: 'POST', body: JSON.stringify({error: String(e && e.stack || e)})}));\n</script>\n"
    )
    return (head + text + tail).encode("utf-8")


@contextlib.contextmanager
def _serving(html: bytes) -> Iterator[Dict[str, Any]]:
    state = {"body": None, "done": threading.Event()}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args: Any) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self) -> None:  # noqa: N802
            state["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(204)
            self.end_headers()
            state["done"].set()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state["url"] = "http://127.0.0.1:%d/" % server.server_port
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture
def served() -> Iterator[Dict[str, Any]]:
    with _serving(_page("TEXT", "CONTROL")) as state:
        yield state


def _sha_of(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _expected(dpr: str, firefox_binary: str) -> Dict[str, str]:
    expected = dict(record_for(RECORD, firefox_binary)[dpr])
    if (platform.win32_edition() or "").startswith("Server"):
        record = json.loads((Path(__file__).resolve().parent / "data" / (RECORD + ".json")).read_text(encoding="utf-8"))
        expected.update(record["reading_server_2025"][dpr])
    return expected


@pytest.mark.parametrize("dpr", ["1.0", "1.5"])
def test_the_text_leaves_are_those_of_retail(firefox_binary: str, served: Dict[str, Any], dpr: str) -> None:
    expected = _expected(dpr, firefox_binary)
    with InvisiblePlaywright(
        seed=0, headless=True, locale="en-US", timezone="America/New_York", pin={"screen.dpr": float(dpr)}, show_cursor=False, binary_path=firefox_binary
    ) as browser:
        page = browser.new_page()
        page.goto(served["url"])
        end = time.monotonic() + 240
        while not served["done"].is_set() and time.monotonic() < end:
            page.wait_for_timeout(500)
    assert served["done"].is_set(), "BROKEN CONTROL, no finding about ours: the page sent no reading"
    read = json.loads(served["body"])
    assert "error" not in read, read.get("error")
    assert read["meta"]["devicePixelRatio"] == float(dpr)

    live = {name: _sha_of(value) for name, value in read["items"].items()}
    assert len(expected) == 3129, "the record holds %d leaves" % len(expected)
    assert set(live) == set(expected), "the page reads other leaves than the record holds: take the record again"
    differing = {name for name in expected if live[name] != expected[name]}
    if differing:
        folder = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence" / "text_leaves"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ("%s.json" % dpr)).write_text(json.dumps({name: read["items"][name] for name in sorted(differing)}), encoding="utf-8")
    declared = OURS_DIFFERS[dpr]
    if platform.system() == "Linux":
        declared = set(json.loads((Path(__file__).resolve().parent / "data" / "text_leaves_linux_f100.json").read_text(encoding="utf-8"))["differs"][dpr])
    new = sorted(differing - declared)
    gone = sorted(declared - differing)
    assert not new, "%d leaves differ from retail and are not declared: %r" % (len(new), new[:40])
    assert not gone, "%d declared leaves now read as retail, take them out of the list: %r" % (len(gone), gone[:40])


#: DECLARED (F367): one pixel of each of these blended canvases is not yet that of retail on Windows 11, at both scales.
OURS_DIFFERS_BLENDED = {"blend.%s.%s" % (leaf, mode) for leaf in ("Arial.8", "Arial.16", "Times New Roman.8") for mode in ("red", "alpha", "global", "overcolour")}


@pytest.mark.parametrize("dpr", ["1.0", "1.5"])
def test_the_blended_text_is_that_of_retail(firefox_binary: str, dpr: str) -> None:
    """The BLEND section of the same page (24 canvases of text blended on the CPU), against what retail read on Windows 11."""
    record = json.loads((Path(__file__).resolve().parent / "data" / "blend_retail_162.json").read_text(encoding="utf-8"))
    expected = record["reading"][dpr]
    with _serving(_page("BLEND", "SURFACE")) as served, InvisiblePlaywright(
        seed=0, headless=True, locale="en-US", timezone="America/New_York", pin={"screen.dpr": float(dpr)}, show_cursor=False, binary_path=firefox_binary
    ) as browser:
        page = browser.new_page()
        page.goto(served["url"])
        end = time.monotonic() + 120
        while not served["done"].is_set() and time.monotonic() < end:
            page.wait_for_timeout(500)
        assert served["done"].is_set(), "BROKEN CONTROL, no finding about ours: the page sent no reading"
    read = json.loads(served["body"])
    assert "error" not in read, read.get("error")
    assert read["meta"]["devicePixelRatio"] == float(dpr)

    live = {name: _sha_of(value) for name, value in read["items"].items()}
    assert len(expected) == 24 and set(live) == set(expected), "the page reads other leaves than the record holds: take the record again"
    differing = {name for name in expected if live[name] != expected[name]}
    new = sorted(differing - OURS_DIFFERS_BLENDED)
    gone = sorted(OURS_DIFFERS_BLENDED - differing)
    assert not new, "%d blended canvases differ from retail and are not declared: %r" % (len(new), new)
    assert not gone, "%d declared canvases now read as retail, take them out of the list: %r" % (len(gone), gone)
