"""The verdict of the host keys of the page-bytes probe (tests/_page_bytes.py, HOST_KEYS), on known inputs, with no browser.

On Windows, test 3 of tests/test_software_compositing_is_declared_e2e.py compares 16 keys with stock Firefox 162.0.2 launched in the same job: the 11 text keys
(drawn by the dwrite.dll of the host), the 4 RGBA/UNSIGNED_BYTE texture keys of WebGL (stock's value: what is sampled is left exact) and the float target,
whose values the noise of the engine moves (stock's value, read with that noise declared off; with the noise on it must read another). The text keys that
ours draws with other bytes are declared, one by one, in tests/data/page_bytes_windows_declared.json. The verdict is RED when:

  (a) a host key that is not declared is not what is expected;       (b) a declared key is what is expected (the declaration must shorten);
  (c) stock is not stable: its two launches differ on a host key;    (d) stock, or a host key in stock or in ours, is missing;
  (e) a declared key is not a host key;                              (f) a key that the noise moves reads the same with the noise on and declared off.

Every problem prints ours, what is expected, and the host (the build of Windows, the sha256 of dwrite.dll and d3d10warp.dll). The declaration file may only
shorten against origin/main (the first version is free); that rule is tested here with injected contents of main, and against the real origin/main in
tests/test_the_working_clone_has_main_to_compare_the_declared_page_bytes.py.
"""
from __future__ import annotations

import base64
import copy
import json
import struct
import subprocess
import zlib
from typing import Any, Dict

import pytest

import _page_bytes as pb
import _page_bytes_stock as stock_helper

pytestmark = pytest.mark.unit

HOST = pb.describe_host("26100.33828", {"dwrite.dll": "a" * 64, "d3d10warp.dll": "b" * 64})
PNG_KEYS = [k for k in pb.HOST_KEYS if pb.is_png_key(k)]
SAMPLED = list(pb.HOST_WEBGL_SAMPLED_KEYS)
COMPUTED = list(pb.HOST_WEBGL_COMPUTED_KEYS)


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def _png(variant: str, extra: bytes = b"", level: int = 6) -> bytes:
    """A 4x2 RGBA PNG whose pixels are those of `variant`: the same variant is the same pixels, whatever the extra chunk and the compression."""
    seed = sum(variant.encode())
    pixels = bytes((seed * 7 + 5 * i) % 256 for i in range(4 * 2 * 4))
    rows = b"".join(b"\x00" + pixels[y * 16:(y + 1) * 16] for y in range(2))
    return (pb.PNG_SIGNATURE + _chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 2, 8, 6, 0, 0, 0)) + _chunk(b"IDAT", zlib.compress(rows, level))
            + extra + _chunk(b"IEND", b""))


def value(key: str, variant: str, **png: Any) -> Dict[str, Any]:
    """A probe value of `key`: the same variant is the same bytes."""
    if pb.is_png_key(key):
        data = _png(variant, **png)
        return {"h": "x", "n": len(data), "b64": base64.b64encode(data).decode()}
    if key in SAMPLED:
        return {"h": "%s-%s" % (key[:3], variant), "n": 16384, "w": 64, "bpp": 4, "b64": "AAAA"}
    return {"h": "%s-%s" % (key, variant), "n": 100}


def scenario(**changes: Any) -> Dict[str, Any]:
    """Everything the verdict reads, green: stock's two launches equal, ours with the noise off the same as stock, ours with the noise on the same as stock but for
    the keys the noise moves (variant `n`). `changes` replace a part."""
    stock_launch = {k: value(k, "s") for k in pb.HOST_KEYS}
    ours = {k: value(k, "n" if k in COMPUTED else "s") for k in pb.HOST_KEYS}
    state = dict(declared={}, stock=[dict(stock_launch), dict(stock_launch)], ours=ours,
                 ours_raw={k: value(k, "s") for k in pb.HOST_KEYS}, host=HOST)
    state.update(changes)
    return state


def verdict(**changes: Any):
    return pb.host_verdict(**scenario(**changes))


def declared_entry() -> Dict[str, str]:
    return {"why": "measured: 3 px", "closes": "phase 4: text from idwr"}


# ------------------------------------------------------------------------------------------------------------------ the keys

def test_the_host_keys_are_16_text_and_webgl_keys_of_the_windows_reference():
    assert len(pb.HOST_KEYS) == 16 == len(set(pb.HOST_KEYS))
    assert (len(pb.HOST_TEXT_KEYS), len(pb.HOST_WEBGL_SAMPLED_KEYS), len(pb.HOST_WEBGL_COMPUTED_KEYS)) == (11, 4, 1)
    reference = json.loads(pb.reference_path("windows").read_text(encoding="utf-8"))
    assert set(pb.HOST_KEYS) <= set(reference["keys"]) | set(reference["pngs"])


def test_the_host_keys_are_taken_out_of_the_reference_and_out_of_the_launch_and_nothing_else_is():
    reference = json.loads(pb.reference_path("windows").read_text(encoding="utf-8"))
    rest = pb.reference_without(reference, pb.HOST_KEYS)
    assert not set(pb.HOST_KEYS) & (set(rest["keys"]) | set(rest["pngs"]))
    assert len(rest["keys"]) + len(rest["pngs"]) == len(reference["keys"]) + len(reference["pngs"]) - 16
    assert rest["os"] == reference["os"]
    assert pb.without_keys({"a": 1, "b": 2}, ["a"]) == {"b": 2}


# --------------------------------------------------------------------------------------------------------------- the verdict

def test_a_launch_that_reads_what_stock_reads_but_for_what_the_noise_moves_is_green():
    assert verdict() == []


@pytest.mark.parametrize("key", [k for k in pb.HOST_KEYS if k not in COMPUTED])
def test_a_host_key_that_is_not_declared_and_is_not_stock_s_is_red_with_both_values(key):
    ours = scenario()["ours"]
    ours[key] = value(key, "other")
    found = verdict(ours=ours)
    assert len(found) == 1 and found[0].startswith(key + ": ") and "not declared" in found[0], found
    assert pb._show(pb.comparable(key, ours[key])) in found[0] and pb._show(pb.comparable(key, value(key, "s"))) in found[0], found


def test_the_float_target_with_the_noise_off_is_stock_s_value():
    key = COMPUTED[0]
    raw = scenario()["ours_raw"]
    raw[key] = value(key, "other")
    found = verdict(ours_raw=raw)
    assert len(found) == 1 and "expected" in found[0] and "stock" in found[0] and found[0].startswith(key + ": "), found


def test_the_float_target_with_the_noise_on_must_not_read_what_it_reads_with_the_noise_off():
    key = COMPUTED[0]
    ours = scenario()["ours"]
    ours[key] = value(key, "s")
    found = verdict(ours=ours)
    assert len(found) == 1 and "the noise is not in the drawing" in found[0] and found[0].startswith(key + ": "), found
    del ours[key]
    found = verdict(ours=ours)
    assert len(found) == 1 and "with the noise on did not return it" in found[0] and found[0].startswith(key + ": "), found


def test_a_declared_key_that_differs_is_green():
    ours = scenario()["ours"]
    ours["c2d.text.png"] = value("c2d.text.png", "other")
    assert verdict(ours=ours, declared={"c2d.text.png": declared_entry()}) == []


def test_a_declared_key_that_is_what_is_expected_is_red_and_says_to_drop_it():
    found = verdict(declared={"c2d.measure": declared_entry()})
    assert len(found) == 1 and "must shorten" in found[0] and "drop c2d.measure from tests/data/page_bytes_windows_declared.json" in found[0], found


def test_a_declared_texture_key_that_is_what_is_expected_is_red_too():
    found = verdict(declared={SAMPLED[1]: declared_entry()})
    assert len(found) == 1 and "must shorten" in found[0] and SAMPLED[1] in found[0], found


def test_stock_that_is_not_stable_is_red_on_the_key_it_differs_in_and_declared_or_not():
    second = {k: value(k, "s") for k in pb.HOST_KEYS}
    second["dom.span_boxes"] = value("dom.span_boxes", "again")
    first = {k: value(k, "s") for k in pb.HOST_KEYS}
    for declared in ({}, {"dom.span_boxes": declared_entry()}):
        found = verdict(stock=[first, second], declared=declared)
        assert len(found) == 1 and "stock is not stable" in found[0] and found[0].startswith("dom.span_boxes: "), found
        assert "dom.span_boxes-s" in found[0] and "dom.span_boxes-again" in found[0] and "ours" in found[0], found


def test_a_png_of_stock_that_differs_in_its_file_and_not_in_its_pixels_is_stable_and_equal():
    key = "c2d.text.png"
    launch = {k: value(k, "s") for k in pb.HOST_KEYS}
    other = dict(launch)
    other[key] = value(key, "s", extra=_chunk(b"deBG", b"D5E4439F1FAC5913"), level=1)
    assert other[key]["n"] != launch[key]["n"]
    assert verdict(stock=[launch, other]) == []
    ours = scenario()["ours"]
    ours[key] = value(key, "s", extra=_chunk(b"deBG", b"4620504988720C77"), level=9)
    assert verdict(ours=ours) == []


def test_one_pixel_of_a_png_is_a_difference():
    key = "c2d.gradtext.png"
    ours = scenario()["ours"]
    ours[key] = value(key, "t")
    found = verdict(ours=ours)
    assert len(found) == 1 and found[0].startswith(key + ": "), found


def test_a_png_that_the_probe_did_not_keep_is_red_not_equal():
    key = "c2d.offscreen.convertToBlob"
    ours = scenario()["ours"]
    ours[key] = {"h": "x", "n": 2251}
    found = verdict(ours=ours)
    assert len(found) == 1 and "cannot be compared" in found[0] and key in found[0], found


def test_a_missing_stock_is_red():
    for stock in ([], [scenario()["stock"][0]]):
        found = verdict(stock=stock)
        assert any(line.startswith("stock Firefox: %d launch(es)" % len(stock)) for line in found), found


def test_a_host_key_missing_in_stock_or_in_ours_is_red_never_equal():
    key = "c2d.text.webp"
    stock = scenario()["stock"]
    del stock[1][key]
    found = verdict(stock=stock)
    assert len(found) == 1 and "stock Firefox did not return it in launch(es) 2 of 2" in found[0] and found[0].startswith(key + ": "), found
    ours = scenario()["ours"]
    del ours[key]
    found = verdict(ours=ours)
    assert len(found) == 1 and "our engine did not return it" in found[0] and found[0].startswith(key + ": "), found
    # a key that is missing in both is not an agreement
    both = scenario(stock=[{k: v for k, v in launch.items() if k != key} for launch in scenario()["stock"]], ours=ours)
    assert len(pb.host_verdict(**both)) == 2


def test_a_declared_key_that_is_not_a_host_key_is_red():
    found = verdict(declared={"env.ua": declared_entry(), "c2d.text.png": declared_entry()})
    assert any(line.startswith("env.ua: ") and "not a host key" in line for line in found), found
    assert len([line for line in found if "not a host key" in line]) == 1, found


def test_every_problem_prints_ours_what_is_expected_the_build_and_the_hashes_of_the_libraries():
    ours = scenario()["ours"]
    ours["c2d.measure"] = value("c2d.measure", "o")
    raw = scenario()["ours_raw"]
    raw["gl2.float_target.readPixels"] = value("gl2.float_target.readPixels", "o")
    second = {k: value(k, "s") for k in pb.HOST_KEYS}
    second["dom.span_boxes"] = value("dom.span_boxes", "u")
    found = verdict(ours=ours, ours_raw=raw, stock=[scenario()["stock"][0], second], declared={"c2d.text.jpeg": declared_entry(), "nope": declared_entry()})
    assert len(found) == 5, found
    for line in found:
        assert "26100.33828" in line and "dwrite.dll sha256 " + "a" * 64 in line and "d3d10warp.dll sha256 " + "b" * 64 in line, line
    by_key = {line.split(":", 1)[0]: line for line in found}
    assert "c2d.measure-o" in by_key["c2d.measure"] and "c2d.measure-s" in by_key["c2d.measure"]
    assert "gl2.float_target.readPixels-o" in by_key["gl2.float_target.readPixels"] and "gl2.float_target.readPixels-s" in by_key["gl2.float_target.readPixels"]
    assert "c2d.text.jpeg-s" in by_key["c2d.text.jpeg"]                                     # a declared key that is equal prints both values (the same)


def test_the_host_is_the_build_of_windows_and_the_hashes_of_the_two_libraries():
    assert HOST == "Windows build 26100.33828; dwrite.dll sha256 %s; d3d10warp.dll sha256 %s" % ("a" * 64, "b" * 64)
    assert pb.describe_host("1.2", {}) == "Windows build 1.2; dwrite.dll sha256 unreadable; d3d10warp.dll sha256 unreadable"
    assert pb.HOST_LIBRARIES == ("dwrite.dll", "d3d10warp.dll")


def test_the_host_of_a_machine_that_is_not_windows_says_so(monkeypatch):
    monkeypatch.setattr(pb.sys, "platform", "linux")
    assert pb.host_facts() == "not Windows"


# ------------------------------------------------------------------------------------------------------ the declaration file

def test_the_committed_declaration_has_its_fields_and_declares_the_9_text_keys_only():
    raw = pb.load_declared()
    assert pb.declared_shape_problems(raw) == []
    # The two OffscreenCanvas keys are stock's bytes on Windows (oss-invisible/firefox_antidetect_patch run 51585262718, job 159438131563, core 06b0f9af): no longer declared, so a difference in them is red.
    assert set(raw["keys"]) == set(pb.HOST_TEXT_KEYS) - {"c2d.offscreen.getImageData", "c2d.offscreen.convertToBlob"}
    assert raw["stock_test"] == "tests/test_software_compositing_is_declared_e2e.py::test_the_bytes_a_page_reads_are_the_reference_of_the_system"
    assert all(entry["closes"].startswith("phase 4: text from idwr") for entry in raw["keys"].values())


def test_a_declaration_with_a_missing_field_or_an_empty_reason_says_where():
    raw = copy.deepcopy(pb.load_declared())
    del raw["capture"]
    raw["keys"]["c2d.measure"]["why"] = " "
    raw["keys"]["dom.span_boxes"]["extra"] = "x"
    found = pb.declared_shape_problems(raw)
    assert any("'capture'" in p for p in found) and any("c2d.measure has an empty why" in p for p in found) and any("dom.span_boxes must have exactly" in p for p in found), found
    assert pb.declared_shape_problems([]) != [] and pb.declared_shape_problems({"keys": []})


# --------------------------------------------------------------------------------------------------------- it only shortens

def _file(*keys: str) -> Dict[str, Any]:
    return {"exposes": "x", "keys": {k: declared_entry() for k in keys}}


def test_the_first_version_is_free_and_a_file_equal_to_main_or_shorter_is_green():
    mine = _file("c2d.measure", "dom.span_boxes")
    assert pb.shrink_problems(mine, None, "absent") == []
    assert pb.shrink_problems(mine, mine, "present") == []
    assert pb.shrink_problems(_file("c2d.measure"), mine, "present") == []        # a key removed: shortened
    assert pb.shrink_problems(_file(), mine, "present") == []
    changed = copy.deepcopy(mine)
    changed["keys"]["c2d.measure"]["why"] = "measured again: 2 px"
    assert pb.shrink_problems(changed, mine, "present") == []                     # the same fields with another text


def test_a_key_that_main_does_not_declare_is_red_and_the_text_says_it_may_only_shorten():
    found = pb.shrink_problems(_file("c2d.measure", "dom.span_boxes"), _file("c2d.measure"), "present")
    assert len(found) == 1 and "dom.span_boxes" in found[0] and "may only shorten" in found[0] and "origin/main" in found[0], found


def test_an_entry_that_adds_a_field_to_the_entry_of_main_is_red():
    mine = _file("c2d.measure")
    mine["keys"]["c2d.measure"]["until"] = "75"
    found = pb.shrink_problems(mine, _file("c2d.measure"), "present")
    assert len(found) == 1 and "adds until" in found[0] and "may only shorten" in found[0], found


def test_a_checkout_without_origin_main_is_red_with_the_command_that_fetches_it():
    found = pb.shrink_problems(_file("c2d.measure"), None, "unknown")
    assert len(found) == 1 and "git fetch --no-tags --depth=1 origin main:refs/remotes/origin/main" in found[0], found


def test_the_file_of_main_is_read_from_git_or_from_the_copy_a_job_without_history_names(tmp_path):
    def fake(returns: Dict[str, Any]):
        def runner(argv, **_kw):
            key = "show" if "show" in argv else "verify"
            code, text = returns[key]
            return subprocess.CompletedProcess(argv, code, text, "")
        return runner

    body = json.dumps(_file("c2d.measure"))
    assert pb.main_declared(fake({"verify": (0, ""), "show": (0, body)}), environ={}) == ("present", _file("c2d.measure"))
    assert pb.main_declared(fake({"verify": (0, ""), "show": (128, "")}), environ={}) == ("absent", None)
    assert pb.main_declared(fake({"verify": (1, ""), "show": (128, "")}), environ={}) == ("unknown", None)
    copy_of_main = tmp_path / "main.json"
    copy_of_main.write_text(body, encoding="utf-8")
    assert pb.main_declared(environ={pb.MAIN_FILE_VARIABLE: str(copy_of_main)}) == ("present", _file("c2d.measure"))
    assert pb.main_declared(environ={pb.MAIN_FILE_VARIABLE: "absent"}) == ("absent", None)


def test_the_file_is_read_from_the_ref_origin_main_at_its_relative_path():
    seen = []

    def runner(argv, **_kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 128, "", "")

    pb.main_declared(runner, environ={})
    assert seen[0][-1] == "origin/main" and pb.MAIN_REF == "origin/main"
    assert pb.DECLARED_RELATIVE == "tests/data/page_bytes_windows_declared.json" and (pb.DATA_DIR / "page_bytes_windows_declared.json").is_file()


# ------------------------------------------------------------------------------------------- the helper that drives the browsers

def test_the_profile_of_stock_gets_the_pref_for_webgl_and_is_given_back_as_it_was():
    import _retail_reference as rr

    before = dict(rr.PROFILE_PREFS)
    with stock_helper._profile_prefs(stock_helper.RETAIL_PREFS):
        assert rr.PROFILE_PREFS["webgl.force-enabled"] is True and all(rr.PROFILE_PREFS[k] == v for k, v in before.items())
    assert rr.PROFILE_PREFS == before and "webgl.force-enabled" not in rr.PROFILE_PREFS
    assert stock_helper.OURS_RAW_PREFS == {"zoom.stealth.webgl.interpolator_noise": False}


def test_stock_of_the_host_key_test_reads_the_settled_font_fallback_and_no_other_profile_of_stock_has_the_pref(monkeypatch):
    """Both browsers of the test read the settled fallback of the fonts: stock and ours defer alike."""
    import sys
    from pathlib import Path

    import _dualstack_cells as dualstack
    import _proxy_lab as proxy_lab
    import _retail_reference as rr

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    ab_retail = __import__("ci_ab_retail")
    pref = "gfx.font_rendering.fallback.async"
    seen: Dict[str, Any] = {}

    class FakeSession:
        def __init__(self, executable, dpr):
            self._marionette = None

        def __enter__(self):
            seen["user_js"] = dict(rr.PROFILE_PREFS)       # what RetailSession.__enter__ writes into user.js
            raise RuntimeError("stop: no browser")

        def __exit__(self, *args):
            return None

    monkeypatch.setattr(rr, "RetailSession", FakeSession)
    monkeypatch.setattr(rr, "RetailDriver", lambda session: pytest.fail("no browser"))
    before = dict(rr.PROFILE_PREFS)
    with pytest.raises(RuntimeError, match="no browser"):
        stock_helper.stock_launch("firefox.exe", "probe", "http://localhost/")
    assert seen["user_js"].get(pref) is False and seen["user_js"]["webgl.force-enabled"] is True
    assert rr.PROFILE_PREFS == before and pref not in rr.PROFILE_PREFS

    launches = []

    def fake_ours(**kwargs):
        launches.append(kwargs["extra_prefs"])
        raise RuntimeError("stop: no browser")

    monkeypatch.setattr("invisible_playwright.InvisiblePlaywright", fake_ours)
    for extra in (None, stock_helper.OURS_RAW_PREFS):
        with pytest.raises(RuntimeError, match="no browser"):
            stock_helper.ours_launch("firefox.exe", "probe", "http://localhost/", {"seed": 1}, extra)
    assert launches == [{pref: False}, dict({pref: False}, **stock_helper.OURS_RAW_PREFS)]

    # no other profile of stock is changed
    assert pref not in rr.PROFILE_PREFS and pref not in proxy_lab.RETAIL_PREFS and pref not in ab_retail.RETAIL_PREFS
    assert pref not in dualstack.lab_retail_prefs(1.0)
