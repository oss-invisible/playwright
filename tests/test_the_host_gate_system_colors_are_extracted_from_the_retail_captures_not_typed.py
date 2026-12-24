"""The system colors of the host gate's retail reference come from the retail captures by a script, and the committed reference is what that script writes: nothing is typed.

``scripts/ci_host_gate.py`` holds every CSS system color keyword (``surface.systemColors``) of each leg to the reading of retail Firefox 159 on Windows, kept in
``scripts/host_gate/reference/firefox-159/dpr<x>.json.gz``. Candidate 46941424205's host gate was red on 8 leaves (Highlight and SelectedItem, linux and win, DPR 1.0 and 1.5): the reference said
the value of a Windows build no current Windows runs, and nobody had read it from the two retail captures (``syscolors``, build 26100 on 2026-12-01 and client build 26200 on 2026-12-02,
run 46828919060), which agree. ``scripts/extract_retail_syscolors.py`` now writes ``surface.systemColors`` of every reference file from them. With no browser and no capture:

1. the extraction runs on two small captures made here (the shape of ``result.json`` and ``meta.json``): it gives their colors, with the sha256 of the files read;
2. known-bad captures are refused, never filled in: one capture alone, a ``result.json`` that is not the file ``meta.json`` lists, two captures that read a keyword two ways, a capture that is not
   Windows, one that does not read a keyword of the reference, one of another Firefox;
3. the committed reference has, at every DPR it holds, exactly the colors of ``syscolors-source.json`` (what the script wrote from the captures), the source lists two captures on two builds with
   the sha256 of their ``result.json``, and the key order of the gate's list is the reference's;
4. the same for ``items["surface.mq"]["prefers-color-scheme"]``: the host gate (candidate e77/candidate-2) was red on 4 leaves, "retail surface.mq.prefers-color-scheme", because the reference said
   ["dark"], present since the root commit and written by no script, while the two captures read ``media.prefersLight`` true and ``media.prefersDark`` false (the page reads
   ``matchMedia('(prefers-color-scheme: light|dark)').matches``, RetailCaptures ``pages/syscolors-1.html``, the reading of ``host_gate_page.html``). The script writes that key from them at every
   DPR; it refuses a capture without ``media``, one whose value is not a boolean, one that reads no scheme or two, and two captures that read two schemes.

5. the same colors with `color-scheme: dark` on the element (`surface.systemColorsDark`), from `element.dark` of the captures: the gate held only the light scheme.

Known-bad: a reference with a color or a scheme nobody read from a capture (the old file has no ``syscolors-source.json`` at all; the old ``prefers-color-scheme`` is ["dark"] against the captures'
["light"]). Green: the state of the repository.
"""
from __future__ import annotations

import copy
import gzip
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import extract_retail_syscolors as ex  # noqa: E402

pytestmark = pytest.mark.unit

KEYWORDS = ["Canvas", "Highlight", "-moz-buttonhoverface"]
COLORS = {"Canvas": ("rgb(255, 255, 255)", True), "Highlight": ("rgb(1, 2, 3)", True), "-moz-buttonhoverface": ("rgb(0, 0, 0)", False)}


LIGHT = {"prefersLight": True, "prefersDark": False, "forcedColors": False, "prefersContrastMore": False}  # what the retail captures read
_DEFAULT_MEDIA = object()


DARK = {k: ("rgb(%d, %d, %d)" % (i, i, i), ok) for i, (k, (_, ok)) in enumerate(COLORS.items(), 20)}


def _result(colors: Dict[str, Any] = None, platform: str = "Win32", media: Any = _DEFAULT_MEDIA, dark: Dict[str, Any] = None) -> Dict[str, Any]:
    colors = colors or COLORS
    dark = dark or DARK
    out = {"env": {"platform": platform},
           "element": {scheme: {k: {"accepted": ok, "color": c, "backgroundColor": c, "group": "g"} for k, (c, ok) in read.items()} for scheme, read in (("light", colors), ("dark", dark))}}
    if media is _DEFAULT_MEDIA:
        media = LIGHT
    if media is not None:
        out["media"] = media
    return out


def _capture(tmp_path: Path, image: str, date: str, result: Dict[str, Any] = None, *, listed_sha: str = None, firefox: str = "159.0") -> Path:
    folder = tmp_path / "captures" / "firefox-159.0" / image / "syscolors" / date
    folder.mkdir(parents=True)
    path = folder / "result.json"
    path.write_text(json.dumps(result or _result()), encoding="utf-8")
    meta = {"format": "retail-syscolors/1", "firefox_version": firefox, "build_id": "20261022150525",
            "files": {"result.json": {"sha256": listed_sha or hashlib.sha256(path.read_bytes()).hexdigest()}},
            "binaries": {"xul_dll_sha256": image.encode().hex() * 4, "firefox_exe_sha256": "cd" * 32}}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return folder


def _two(tmp_path: Path, **second) -> List[Path]:
    return [_capture(tmp_path, "windows-a", "2026-12-01"), _capture(tmp_path, "windows-b", "2026-12-02", **second)]


def _refused(captures: List[Path], fragment: str) -> None:
    with pytest.raises(ex.ExtractError) as info:
        ex.build(captures, KEYWORDS, "abc123")
    assert fragment in str(info.value), str(info.value)


def test_the_extraction_gives_the_colors_the_two_captures_read_with_the_sha256_of_the_files_read(tmp_path):
    captures = _two(tmp_path)
    data = ex.build(captures, KEYWORDS, "abc123")
    assert data["values"] == {k: c for k, (c, _) in COLORS.items()} and list(data["values"]) == KEYWORDS
    assert data["values_dark"] == {k: c for k, (c, _) in DARK.items()} and list(data["values_dark"]) == KEYWORDS
    assert data["retail_captures_commit"] == "abc123"
    assert [c["result_sha256"] for c in data["captures"]] == [ex.sha256_of(f / "result.json") for f in captures]
    assert [c["folder"] for c in data["captures"]] == ["captures/firefox-159.0/windows-a/syscolors/2026-12-01", "captures/firefox-159.0/windows-b/syscolors/2026-12-02"]


def test_one_capture_alone_is_refused(tmp_path):
    _refused(_two(tmp_path)[:1], "not from one")


def test_a_result_that_is_not_the_file_the_capture_listed_is_refused(tmp_path):
    _refused(_two(tmp_path, listed_sha="0" * 64), "not the file the capture recorded")


def test_two_captures_that_read_a_keyword_two_ways_are_refused_and_none_is_chosen(tmp_path):
    other = dict(COLORS, Highlight=("rgb(9, 9, 9)", True))
    _refused(_two(tmp_path, result=_result(other)), "read Highlight of the light scheme two ways")


def test_two_captures_that_read_a_dark_keyword_two_ways_are_refused_and_none_is_chosen(tmp_path):
    other = dict(DARK, Highlight=("rgb(9, 9, 9)", True))
    _refused(_two(tmp_path, result=_result(dark=other)), "read Highlight of the dark scheme two ways")


def test_two_captures_that_disagree_on_whether_firefox_accepts_a_keyword_are_refused(tmp_path):
    other = dict(COLORS, **{"-moz-buttonhoverface": ("rgb(0, 0, 0)", True)})
    _refused(_two(tmp_path, result=_result(other)), "read -moz-buttonhoverface of the light scheme two ways")


def test_a_capture_that_is_not_windows_is_refused(tmp_path):
    _refused(_two(tmp_path, result=_result(platform="Linux x86_64")), "not a Windows capture")


def test_a_capture_that_does_not_read_a_keyword_of_the_reference_is_refused(tmp_path):
    short = {k: v for k, v in COLORS.items() if k != "Highlight"}
    _refused(_two(tmp_path, result=_result(short)), "no retail value, none invented")


def test_a_capture_of_another_firefox_is_refused(tmp_path):
    _refused(_two(tmp_path, firefox="160.0"), "not the capture of the reference")


def test_a_reference_with_other_keywords_than_the_captures_is_refused(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    (ref / "dpr1.0.json.gz").write_bytes(gzip.compress(json.dumps({"items": {ex.ITEM: {"Canvas": "rgb(0, 0, 0)"}}}).encode()))
    with pytest.raises(ex.ExtractError) as info:
        ex.apply(ref, ex.build(_two(tmp_path), KEYWORDS, "abc123"))
    assert "with the keywords of the captures" in str(info.value)


def test_apply_changes_the_system_colors_and_the_scheme_alone_and_keeps_the_rest_of_the_reference(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    old = {"format": "host-gate/1", "items": {ex.ITEM: {k: "rgb(7, 7, 7)" for k in KEYWORDS}, "surface.math": {"sin": 1}, ex.MQ_ITEM: {"hover": ["hover"], ex.MQ_KEY: ["dark"], "pointer": ["fine"]}}}
    (ref / "dpr1.0.json.gz").write_bytes(gzip.compress(json.dumps(old).encode()))
    (out,) = ex.apply(ref, ex.build(_two(tmp_path), KEYWORDS, "abc123")).values()
    expected = copy.deepcopy(old)
    expected["items"][ex.ITEM] = {k: c for k, (c, _) in COLORS.items()}
    expected["items"][ex.DARK_ITEM] = {k: c for k, (c, _) in DARK.items()}
    expected["items"][ex.MQ_ITEM][ex.MQ_KEY] = ["light"]
    assert out == expected
    assert list(out["items"][ex.MQ_ITEM]) == ["hover", ex.MQ_KEY, "pointer"], "the key order of surface.mq is the reference's"


def test_the_extraction_gives_the_scheme_the_two_captures_read(tmp_path):
    assert ex.build(_two(tmp_path), KEYWORDS, "abc123")["media"] == {"prefers-color-scheme": ["light"]}
    dark = dict(LIGHT, prefersLight=False, prefersDark=True)
    other = tmp_path / "dark"
    other.mkdir()
    both_dark = [_capture(other, "windows-a", "2026-12-01", _result(media=dark)), _capture(other, "windows-b", "2026-12-02", _result(media=dark))]
    assert ex.build(both_dark, KEYWORDS, "abc123")["media"] == {"prefers-color-scheme": ["dark"]}


def test_two_captures_that_read_the_scheme_two_ways_are_refused_and_none_is_chosen(tmp_path):
    dark = dict(LIGHT, prefersLight=False, prefersDark=True)
    _refused(_two(tmp_path, result=_result(media=dark)), "read prefers-color-scheme two ways")


def test_a_capture_without_media_is_refused_and_no_scheme_is_invented(tmp_path):
    _refused(_two(tmp_path, result=_result(media=None)), "has no media")


@pytest.mark.parametrize("media, fragment", [
    ({"prefersLight": "true", "prefersDark": False}, "media.prefersLight is 'true', not a boolean"),
    ({"prefersLight": True}, "media.prefersDark is None, not a boolean"),
    ({"prefersLight": False, "prefersDark": False}, "a page reads exactly one scheme"),
    ({"prefersLight": True, "prefersDark": True}, "a page reads exactly one scheme"),
    ([True, False], "has no media"),
])
def test_a_capture_whose_scheme_is_not_one_boolean_pair_of_one_scheme_is_refused(tmp_path, media, fragment):
    _refused(_two(tmp_path, result=_result(media=media)), fragment)


def test_a_reference_without_the_scheme_key_is_refused(tmp_path):
    ref = tmp_path / "reference"
    ref.mkdir()
    old = {"items": {ex.ITEM: {k: "rgb(7, 7, 7)" for k in KEYWORDS}, ex.MQ_ITEM: {"hover": ["hover"]}}}
    (ref / "dpr1.0.json.gz").write_bytes(gzip.compress(json.dumps(old).encode()))
    with pytest.raises(ex.ExtractError) as info:
        ex.apply(ref, ex.build(_two(tmp_path), KEYWORDS, "abc123"))
    assert "surface.mq with prefers-color-scheme" in str(info.value)


def test_the_committed_reference_holds_exactly_the_colors_the_script_wrote_from_the_captures():
    source = json.loads(ex.SOURCE_PATH.read_text(encoding="utf-8"))
    files = ex.reference_files()
    assert [p.name for p in files] == ["dpr1.0.json.gz", "dpr1.5.json.gz"], files
    for path in files:
        items = json.loads(gzip.decompress(path.read_bytes()))["items"]
        for _, item, name in ex.SCHEME_ITEMS:
            held = items.get(item)
            assert held == source[name] and list(held) == list(source[name]), "%s: %s is not what scripts/extract_retail_syscolors.py wrote" % (path.name, item)


def test_the_source_lists_two_captures_on_two_builds_with_the_sha256_of_what_was_read():
    source = json.loads(ex.SOURCE_PATH.read_text(encoding="utf-8"))
    captures = source["captures"]
    assert len(captures) >= 2 and len({c["xul_dll_sha256"] for c in captures}) == len(captures) and len({c["folder"] for c in captures}) == len(captures)
    for c in captures:
        assert len(c["result_sha256"]) == 64 and len(c["xul_dll_sha256"]) == 64 and c["build_id"], c
        assert "/syscolors/" in c["folder"] and "windows" in c["folder"], c
    assert source["retail_captures_commit"]


def test_the_committed_reference_holds_the_scheme_the_script_wrote_from_the_captures_at_every_dpr():
    source = json.loads(ex.SOURCE_PATH.read_text(encoding="utf-8"))
    assert source["media"] == {ex.MQ_KEY: ["light"]}, "syscolors-source.json: the captures read media.prefersLight true and prefersDark false (RetailCaptures d5f8e27)"
    for path in ex.reference_files():
        held = json.loads(gzip.decompress(path.read_bytes()))["items"][ex.MQ_ITEM][ex.MQ_KEY]
        assert held == source["media"][ex.MQ_KEY], "%s: surface.mq prefers-color-scheme is %r, the retail captures read %r (syscolors-source.json, written by scripts/extract_retail_syscolors.py)" % (path.name, held, source["media"][ex.MQ_KEY])
