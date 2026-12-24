"""The canvases of every realm of the host gate's ab page (scripts/host_gate/ab: the document, the frames, the page that came back from the history
and the workers), read in a browser of ja-JP, in its own context and in a context of de-DE, against what retail Firefox 159 for Windows reads.

WHAT A PAGE READS: ``measureText`` and the bytes of a text canvas and of an OffscreenCanvas, in each realm. These are the ``ab.`` leaves the A/B
oracle compares between two engines; this test compares them with retail (tests/data/ab_realm_retail_159.json).

DECLARED (F100): on Linux the glyphs are drawn by FreeType, so the painted bytes of LINUX_DIFFERS are not those of retail; the advance widths
(``measure``) are. A declared leaf that reads as retail is red too.

NOT COMPARED: canvas.pixels and canvas.toDataURL in the context of de-DE (OPEN). The drawing follows the language of the pages, retail has no language
per context, and ours reads neither what a retail of de-DE reads nor what a retail of ja-JP reads (oss-invisible/Fonts@6486337 data/abcontext-20261224).
The A/B oracle stays red on those leaves: nothing declares them.
"""
from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ci_host_gate as gate  # noqa: E402

pytestmark = pytest.mark.e2e

#: the realms that have a canvas of a document, and those that have an OffscreenCanvas
_DOCUMENT = ("bfcache", "iframe_cross", "iframe_srcdoc", "top")
_OFFSCREEN = _DOCUMENT + ("service_worker", "shared_worker", "worker")
LEAVES = {"canvas.measure": _DOCUMENT, "canvas.pixels": _DOCUMENT, "canvas.toDataURL": _DOCUMENT,
          "offscreen.measure": _OFFSCREEN, "offscreen.png": _OFFSCREEN}
LINUX_DIFFERS = ("canvas.pixels", "canvas.toDataURL", "offscreen.png")
OPEN = (("context", "canvas.pixels"), ("context", "canvas.toDataURL"))


def test_the_canvases_of_every_realm_are_those_of_retail(firefox_binary: str) -> None:
    record = json.loads((ROOT / "tests" / "data" / "ab_realm_retail_159.json").read_text(encoding="utf-8"))["reading"]
    read = gate.leaves(gate.ab_visit(firefox_binary, 0, "America/New_York", dpr=1.0))
    expected = {"ab.%s.%s.%s" % (context, realm, leaf): record[context][leaf]
                for context in ("launch", "context") for leaf, realms in LEAVES.items() for realm in realms
                if (context, leaf) not in OPEN}
    missing = sorted(set(expected) - set(read))
    assert not missing, "BROKEN CONTROL, no finding about ours: the page did not read %r" % missing
    differing = {name for name, value in expected.items() if read[name] != value}
    declared = {name for name in expected if platform.system() == "Linux" and name.endswith(LINUX_DIFFERS)}
    new = sorted(differing - declared)
    gone = sorted(declared - differing)
    assert not new, "%d leaves differ from retail and are not declared: %r" % (len(new), [(n, read[n], expected[n]) for n in new[:12]])
    assert not gone, "%d declared leaves now read as retail, take them out of the list: %r" % (len(gone), gone)
