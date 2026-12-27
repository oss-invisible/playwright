"""The host gate's retail reference is read with the page the gate asks: a change of the page makes the reference stale, and no leaf is typed.

``scripts/ci_host_gate.py`` holds each leg to what retail Firefox answered on ``scripts/host_gate/host_gate_page.html``, kept in ``scripts/host_gate/reference/firefox-162/dpr<x>.json.gz``. Candidate
52086118731's host gate was red on ``surface.media.capabilities audio.mp3``: the page asked a type the API takes (the commit that changed the question of the mp3 leaf), while the reference still had
the TypeError retail gave to the old question. Nothing tied the reference to the page it was read with. ``scripts/record_retail_host_gate_leaves.py`` now writes a leaf from a warm reading of retail
Firefox with the page of the gate, and records the sha256 of that page in ``page-source.json``. With no browser and no reading:

1. the committed record is of the page as it is now and of retail Firefox 162.0.2, and the reference has, at every DPR, the leaves the record says were written;
2. every audio type the page asks Media Capabilities about has an answer in the reference, not the error of a question the API refuses;
3. on a small reference and reading made here, the script writes the named leaf and no other, whatever else the reading gives;
4. it refuses readings that are not like the reference's (warm reads that disagree, a neighbour read another way, another user agent, a missing leaf, a leaf that differs by DPR, no control), a
   reading of another page, and a build that is not the reference's verified retail.

The rest of the reference was read with the page as it was before that one question (GitHub Actions run 52039786727); the two pages differ in that line only.

Known-bad: a reference with no record of its page, a record of another page, or an error where the page's question has an answer. Green: the state of the repository.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import extract_retail_syscolors as ex  # noqa: E402

pytestmark = pytest.mark.unit

PAGE = ROOT / "scripts" / "host_gate" / "host_gate_page.html"
MC = "surface.media.capabilities"
MP3 = (MC, "audio.mp3")
AUDIO = (MC, "audio.")


def test_the_reference_was_read_with_the_page_the_gate_asks():
    path = ex.REFERENCE / "page-source.json"
    assert path.is_file(), "no record of the page the reference was read with: read it on retail (scripts/record_retail_host_gate_leaves.py)"
    import record_retail_host_gate_leaves as rec

    source = json.loads(path.read_text(encoding="utf-8"))
    assert source["page_sha256"] == rec.page_sha256(PAGE), "the page of the gate is not the one the reference was read with: the leaves it asks have to be read again on retail"
    assert (source["retail"]["firefox_version"], source["retail"]["platform"]) == ("162.0.2", "win64")
    files = ex.reference_files()
    assert [p.name for p in files] == ["dpr1.0.json.gz", "dpr1.5.json.gz"]
    assert source["leaves"]
    for reference in files:
        items = ex._load(reference)["items"]
        assert {item: {key: items[item][key] for key in leaves} for item, leaves in source["leaves"].items()} == source["leaves"], reference.name


def test_every_audio_type_the_page_asks_media_capabilities_has_an_answer_in_the_reference():
    page = PAGE.read_text(encoding="utf-8")
    asked = page.split("decodingInfo({type: 'file', audio:")[0].rsplit("Object.entries({", 1)[1]
    names = [name for name, _ in re.findall(r"(\w+): '([^']+)'", asked)]
    assert names
    for reference in ex.reference_files():
        answers = ex._load(reference)["items"][MC]
        for name in names:
            assert isinstance(answers["audio." + name], list), (reference.name, name, answers["audio." + name])


def _items(mp3: Any, **other: Any) -> Dict[str, Any]:
    items = {MC: {"audio.aac": [True, True, True], "audio.mp3": mp3, "video.h264": [True, True, True]}, "surface.other": {"a": 1}}
    for name, value in other.items():
        items[MC][name.replace("_", ".")] = value
    return items


def _sheet(dpr: float, items: Dict[str, Any], agent: str = "agent") -> Dict[str, Any]:
    return {"meta": {"userAgent": agent, "devicePixelRatio": dpr}, "items": items}


def _case(folder: Path):
    """A reference with the old answer to mp3 and four warm reads that give the new one, and differ in a video leaf and another item (the machine of the reading)."""
    reference, reading = folder / "reference", folder / "reading"
    reference.mkdir(parents=True)
    reading.mkdir()
    for dpr in (1.0, 1.5):
        (reference / ("dpr%s.json.gz" % dpr)).write_bytes(ex._dump(_sheet(dpr, _items("ERR TypeError: x"))))
        read = _items([True, True, True], video_h264=[True, True, False])
        read["surface.other"]["a"] = 2
        for launch in ("warm1", "warm2"):
            (reading / ("host-dpr%s-%s.json" % (dpr, launch))).write_text(json.dumps(_sheet(dpr, read)), encoding="utf-8")
    return reference, reading


def test_the_named_leaf_is_written_from_the_warm_reading_and_no_other(tmp_path):
    import record_retail_host_gate_leaves as rec

    reference, reading = _case(tmp_path)
    files, written, shas = rec.apply(reference, reading, [MP3], [AUDIO])
    assert written == {MC: {"audio.mp3": [True, True, True]}}
    assert sorted(shas) == sorted(p.name for p in reading.iterdir())
    assert [p.name for p in sorted(files)] == ["dpr1.0.json.gz", "dpr1.5.json.gz"]
    for path, data in files.items():
        assert data["items"] == _items([True, True, True]), path.name


def _rewrite(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_a_reading_that_is_not_like_the_reference_is_refused(tmp_path):
    import record_retail_host_gate_leaves as rec

    def refused(name, fragment, file, change, controls=(AUDIO,)):
        reference, reading = _case(tmp_path / name)
        if file:
            _rewrite(reading / file, change)
        with pytest.raises(rec.ExtractError, match=fragment):
            rec.apply(reference, reading, [MP3], list(controls))

    refused("disagree", "disagree", "host-dpr1.0-warm2.json", lambda d: d["items"][MC].update({"audio.mp3": [True, False, True]}))
    refused("neighbour", "control", "host-dpr1.5-warm1.json", lambda d: d["items"][MC].update({"audio.aac": [False, False, False]}))
    refused("agent", "the reference is", "host-dpr1.0-warm1.json", lambda d: d["meta"].update({"userAgent": "another"}))
    refused("absent", "nothing is invented", "host-dpr1.0-warm1.json", lambda d: d["items"][MC].pop("audio.mp3"))
    refused("no-control", "at least one", None, None, controls=())

    reference, reading = _case(tmp_path / "by-dpr")
    for launch in ("warm1", "warm2"):
        _rewrite(reading / ("host-dpr1.5-%s.json" % launch), lambda d: d["items"][MC].update({"audio.mp3": [False, False, False]}))
    with pytest.raises(rec.ExtractError, match="does not depend on the DPR"):
        rec.apply(reference, reading, [MP3], [AUDIO])


def test_a_reading_of_another_page_or_of_another_build_is_refused(tmp_path):
    import record_retail_host_gate_leaves as rec

    gate_page, same, other = tmp_path / "gate.html", tmp_path / "same.html", tmp_path / "other.html"
    gate_page.write_bytes(b"ask mp3\n")
    same.write_bytes(b"ask mp3\r\n")
    other.write_bytes(b"ask mpeg\n")
    record = rec.record({}, same, gate_page, "0" * 40, 1, [AUDIO], {}, {})
    assert record["page_sha256"] == rec.page_sha256(gate_page)
    with pytest.raises(rec.ExtractError, match="not the page of the gate"):
        rec.record({}, other, gate_page, "0" * 40, 1, [AUDIO], {}, {})

    build = {"firefox_version": rec.FIREFOX, "platform": "win64", "build_id": "1", "installer_sha256": "a" * 64, "signature": {"verified": True}}
    path = tmp_path / "build.json"
    path.write_text(json.dumps(build), encoding="utf-8")
    assert rec.read_build(path)["installer_sha256"] == "a" * 64
    for change in ({"firefox_version": "159.0"}, {"platform": "linux-x86_64"}, {"signature": {"verified": False}}, {"installer_sha256": "none"}):
        path.write_text(json.dumps({**build, **change}), encoding="utf-8")
        with pytest.raises(rec.ExtractError):
            rec.read_build(path)
