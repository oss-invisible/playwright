"""The canvases of every realm of the host gate's ab page (scripts/host_gate/ab: the document, the frames, the page that came back from the history
and the workers), read in a browser of ja-JP, in its own context and in a context of de-DE, against what retail Firefox 159 for Windows reads.

WHAT A PAGE READS: ``measureText`` and the bytes of a text canvas and of an OffscreenCanvas, in each realm. These are the ``ab.`` leaves the A/B
oracle compares between two engines; this test compares them with retail (tests/data/ab_realm_retail_159.json).

DECLARED (F100): on Linux the glyphs are drawn by FreeType, so the painted bytes of LINUX_DIFFERS are not those of retail; the advance widths
(``measure``) are. A declared leaf that reads as retail is red too.

NOT COMPARED WITH RETAIL OF de-DE: canvas.pixels and canvas.toDataURL in the context of de-DE. The fallback of the Japanese characters of a context
follows the context's language (F378, gtest StealthCjkOrder). The value of a retail of de-DE depends on its regional format and on the frame
(oss-invisible/Fonts, runs 51593216963 and 51594835449), so tests/data/ab_realm_retail_159.json holds none for these two leaves: they are compared
with the retail of ja-JP and must differ from it. In the A/B of firefox-79 they were declared as differing from the retail of ja-JP:
tests/data/ab_oracle_expected_firefox_79.json holds their values against the published engine; on Linux FreeType draws their glyphs too (F100).
stock-test: tests/test_the_ab_realm_canvases_are_those_of_retail_e2e.py::test_the_canvases_of_every_realm_are_those_of_retail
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
    # F378: retail has no context of a language of its own, so the leaves are compared with its reading of ja-JP, and must differ from it
    open_leaves = {"ab.%s.%s.%s" % (context, realm, leaf): record["launch"][leaf] for context, leaf in OPEN for realm in LEAVES[leaf]}
    expected.update(open_leaves)
    missing = sorted(set(expected) - set(read))
    assert not missing, "BROKEN CONTROL, no finding about ours: the page did not read %r" % missing
    differing = {name for name, value in expected.items() if read[name] != value}
    declared = {name for name in expected if platform.system() == "Linux" and name.endswith(LINUX_DIFFERS)} | set(open_leaves)
    new = sorted(differing - declared)
    gone = sorted(declared - differing)
    assert not new, "%d leaves differ from retail and are not declared: %r" % (len(new), [(n, read[n], expected[n]) for n in new[:12]])
    assert not gone, "%d declared leaves now read as retail, take them out of the list: %r" % (len(gone), gone)
