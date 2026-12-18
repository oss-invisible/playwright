"""What the page-bytes e2e needs, apart from the browser: the probe's values, the PNG comparison on decoded pixels, and the
comparison with a reference committed per operating system (tests/data/page_bytes_<os>.json).

The probe (tests/page_bytes_probe.js) resolves to a flat object {key: value} where a value is
  {"s": "a short string"}                       a string of at most 3000 characters, or
  {"h": ..., "n": ..., "s0": ...}               a longer string: the hash of its bytes (cyrb53), its length, its first 200 characters, or
  {"h": ..., "n": ..., "w": ..., "b64": ...}    bytes: hash, length, pixels per row, the bytes themselves when at most 400 KiB.
A PNG that the page reads (toDataURL, toBlob, convertToBlob) also carries `b64`: the bytes of the file.

Two kinds of key in the reference:
  "keys"  stable values, equal in every launch: compared as they are (the string, or the hash and the length);
  "pngs"  the keys that are PNG files. A PNG the engine writes holds a 16-byte ancillary chunk, `deBG`, that differs in every
          launch (measured on the Windows runner, run 43652292533: the same arm launched twice differs in that chunk and
          nowhere else, the length is the same). So its bytes are not compared: its length, and the pixels it decodes to
          (width, height, colour type, and the sha256 of the unfiltered scanlines).

No value here is made up: an entry the reference does not hold is a problem (the test is red), and the problem carries the
entry the run measured, in the form the reference file takes, so that a run on the engine of the day writes it down.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
DATA_PREFIX = "data:image/png;base64,"
#: the end of a key that is a PNG file (the jpeg and webp encodings are stable and are compared as they are)
PNG_KEY_ENDS = (".png", ".toBlob", ".convertToBlob", ".toDataURL")
DATA_DIR = Path(__file__).resolve().parent / "data"
ROOT = Path(__file__).resolve().parent.parent


# ------------------------------------------------------------------------------------------------------------------ PNG

class NotAPng(ValueError):
    pass


def png_chunks(png: bytes) -> List[Tuple[bytes, bytes]]:
    if not png.startswith(PNG_SIGNATURE):
        raise NotAPng("no PNG signature")
    out, i = [], len(PNG_SIGNATURE)
    while i + 12 <= len(png):
        size = struct.unpack(">I", png[i:i + 4])[0]
        tag, data = png[i + 4:i + 8], png[i + 8:i + 8 + size]
        if len(data) != size:
            raise NotAPng("a chunk is cut")
        out.append((tag, data))
        i += 12 + size
    return out


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


def unfiltered(png: bytes) -> Dict[str, Any]:
    """{w, h, ct, channels, data} of a non-interlaced 8-bit PNG (grey, RGB, grey+alpha, RGBA): `data` is the scanlines with their filters
    undone, `w * channels` bytes a row and `h` rows."""
    chunks = png_chunks(png)
    head = [d for t, d in chunks if t == b"IHDR"]
    if not head:
        raise NotAPng("no IHDR")
    w, h, depth, ct, _comp, _filt, interlace = struct.unpack(">IIBBBBB", head[0])
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(ct)
    if depth != 8 or interlace != 0 or channels is None:
        raise NotAPng("only 8-bit, non-interlaced, non-palette PNG is decoded here (bit depth %d, colour type %d, interlace %d)"
                      % (depth, ct, interlace))
    raw = zlib.decompress(b"".join(d for t, d in chunks if t == b"IDAT"))
    stride = w * channels
    if len(raw) != h * (stride + 1):
        raise NotAPng("the scanlines are %d bytes, %d expected" % (len(raw), h * (stride + 1)))
    out = bytearray()
    prev = bytearray(stride)
    pos = 0
    for _ in range(h):
        ftype = raw[pos]
        line = bytearray(raw[pos + 1:pos + 1 + stride])
        pos += 1 + stride
        if ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 255
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif ftype == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
        elif ftype == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                upleft = prev[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, prev[i], upleft)) & 255
        elif ftype != 0:
            raise NotAPng("filter type %d" % ftype)
        out += line
        prev = line
    return {"w": w, "h": h, "ct": ct, "channels": channels, "data": bytes(out)}


def decode_png(png: bytes) -> Dict[str, Any]:
    """{w, h, ct, sha256} of a non-interlaced 8-bit PNG (grey, RGB, grey+alpha, RGBA): the sha256 is over the unfiltered
    scanlines, so two files with the same pixels and different ancillary chunks or compression give the same answer."""
    u = unfiltered(png)
    return {"w": u["w"], "h": u["h"], "ct": u["ct"], "sha256": hashlib.sha256(u["data"]).hexdigest()}


def crop(image: Dict[str, Any], x: int, y: int, w: int, h: int) -> Dict[str, Any]:
    """The box (x, y, w, h) of an `unfiltered` image, as an image of its own (same colour type). A box that is not inside it is an error:
    a crop that silently ends at the edge would compare less than it was asked to."""
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > image["w"] or y + h > image["h"]:
        raise ValueError("the box %r is not inside the %dx%d image" % ((x, y, w, h), image["w"], image["h"]))
    ch, stride = image["channels"], image["w"] * image["channels"]
    rows = [image["data"][(y + r) * stride + x * ch:(y + r) * stride + (x + w) * ch] for r in range(h)]
    return {"w": w, "h": h, "ct": image["ct"], "channels": ch, "data": b"".join(rows)}


def encode_png(image: Dict[str, Any]) -> bytes:
    """The PNG file of an `unfiltered`-shaped image (no filter, one IDAT): what a crop is kept as."""
    w, h, ch = image["w"], image["h"], image["channels"]
    stride = w * ch
    raw = b"".join(b"\x00" + image["data"][r * stride:(r + 1) * stride] for r in range(h))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, image["ct"], 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def pixels_differ(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """How two images of the same size and colour type differ: {pixels, first: [x, y] | None, box: [x0, y0, x1, y1] | None}; a pixel
    differs when any of its channels does. Different sizes or colour types are an error, not a difference."""
    if (a["w"], a["h"], a["ct"]) != (b["w"], b["h"], b["ct"]):
        raise ValueError("%dx%d (colour type %d) against %dx%d (colour type %d)" % (a["w"], a["h"], a["ct"], b["w"], b["h"], b["ct"]))
    ch, w = a["channels"], a["w"]
    count, first, x0, y0, x1, y1 = 0, None, w, a["h"], -1, -1
    da, db = a["data"], b["data"]
    for i in range(0, len(da), ch):
        if da[i:i + ch] != db[i:i + ch]:
            x, y = (i // ch) % w, (i // ch) // w
            count += 1
            first = first or [x, y]
            x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x), max(y1, y)
    return {"pixels": count, "first": first, "box": [x0, y0, x1, y1] if count else None}


def coloured_pixels(image: Dict[str, Any]) -> int:
    """How many pixels of an RGB or RGBA image have a red, green and blue that are not equal: black text on white that is drawn with grey
    antialiasing has none, and one drawn with subpixel (LCD) antialiasing has them at its edges."""
    ch = image["channels"]
    if ch < 3:
        return 0
    d = image["data"]
    return sum(1 for i in range(0, len(d), ch) if not d[i] == d[i + 1] == d[i + 2])


def png_bytes_of(value: Dict[str, Any]) -> Optional[bytes]:
    """The PNG file a probe value holds, or None when the probe did not keep its bytes."""
    if "b64" in value:
        return base64.b64decode(value["b64"])
    text = value.get("s")
    if isinstance(text, str) and text.startswith(DATA_PREFIX):
        return base64.b64decode(text[len(DATA_PREFIX):])
    return None


def is_png_key(key: str) -> bool:
    return key.endswith(PNG_KEY_ENDS)


# --------------------------------------------------------------------------------------------------------- the reference

def ident(value: Dict[str, Any]) -> Dict[str, Any]:
    """What identifies a stable value: its string, or the hash and the length of its bytes."""
    if "s" in value:
        return {"s": value["s"]}
    return {"h": value.get("h"), "n": value.get("n")}


def png_entry(value: Dict[str, Any]) -> Dict[str, Any]:
    """The entry of a PNG key: its length and, when the bytes were kept, the pixels they decode to."""
    # n: the length of the string for a data URL, of the file for bytes
    entry: Dict[str, Any] = {"n": value["n"] if "n" in value else len(value.get("s", ""))}
    data = png_bytes_of(value)
    if data is None:
        return entry
    try:
        entry.update(decode_png(data))
    except (NotAPng, zlib.error) as exc:
        entry["undecodable"] = str(exc)
    return entry


def entry_of(key: str, value: Dict[str, Any]) -> Dict[str, Any]:
    return png_entry(value) if is_png_key(key) else ident(value)


def reference_path(os_name: str) -> Path:
    return DATA_DIR / ("page_bytes_%s.json" % os_name)


def load_reference(os_name: str) -> Dict[str, Any]:
    """The reference of an operating system; an empty one when the file does not exist yet (every key is then a problem
    that carries its own entry, which is how the first reference is written)."""
    path = reference_path(os_name)
    if not path.is_file():
        return {"keys": {}, "pngs": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def compare(reference: Dict[str, Any], measured: Dict[str, Dict[str, Any]]) -> Tuple[List[str], Dict[str, Dict[str, Any]]]:
    """(problems, record). `problems` is empty when every key the probe returned is in the reference with the same value
    and the reference holds no key the probe did not return. `record` is the entry the run measured for every key that is
    missing from the reference or incomplete in it (a PNG with no decoded pixels), in the form the reference file takes."""
    problems: List[str] = []
    record: Dict[str, Dict[str, Any]] = {}
    stable, pngs = reference.get("keys", {}), reference.get("pngs", {})
    for key in sorted(measured):
        mine = entry_of(key, measured[key])
        if is_png_key(key):
            if "undecodable" in mine:
                problems.append("%s: the PNG the page read does not decode (%s)" % (key, mine["undecodable"]))
                continue
            if "sha256" not in mine:
                problems.append("%s: the probe did not keep the bytes of this PNG" % key)
                continue
            ref = pngs.get(key)
            if ref is None:
                problems.append("%s: not in the reference" % key)
                record[key] = mine
            elif ref.get("n") != mine.get("n"):
                problems.append("%s: the PNG is %s bytes, the reference says %s" % (key, mine.get("n"), ref.get("n")))
            elif "sha256" not in ref:
                problems.append("%s: the reference has the length of this PNG and not yet its decoded pixels" % key)
                record[key] = mine
            elif (ref["w"], ref["h"], ref["ct"], ref["sha256"]) != (mine["w"], mine["h"], mine["ct"], mine["sha256"]):
                problems.append("%s: the decoded pixels differ (%sx%s ct %s %s, the reference %sx%s ct %s %s)"
                                % (key, mine["w"], mine["h"], mine["ct"], mine["sha256"][:12],
                                   ref["w"], ref["h"], ref["ct"], ref["sha256"][:12]))
        else:
            ref = stable.get(key)
            if ref is None:
                problems.append("%s: not in the reference" % key)
                record[key] = mine
            elif ref != mine:
                problems.append("%s: %s, the reference %s" % (key, _short(mine), _short(ref)))
    for key in sorted((set(stable) | set(pngs)) - set(measured)):
        problems.append("%s: in the reference and not read by the probe" % key)
    return problems, record


def _short(entry: Dict[str, Any], limit: int = 120) -> str:
    return json.dumps(entry, sort_keys=True)[:limit]


def message(os_name: str, problems: List[str], record: Dict[str, Dict[str, Any]]) -> str:
    """The failure text: the problems, and the entries to add to tests/data/page_bytes_<os>.json."""
    text = "%d problem(s) in the bytes a page reads on %s against %s:\n  %s" % (
        len(problems), os_name, reference_path(os_name).name, "\n  ".join(problems[:60]))
    if record:
        keys = {k: v for k, v in record.items() if not is_png_key(k)}
        pngs = {k: v for k, v in record.items() if is_png_key(k)}
        text += ("\nTO RECORD (merge into tests/data/page_bytes_%s.json, from a run on the engine whose bytes are the reference):\n"
                 "RECORD-BEGIN %s\n%s\nRECORD-END" % (os_name, os_name, json.dumps({"keys": keys, "pngs": pngs}, sort_keys=True)))
    return text


# ------------------------------------------------------------------------------------------------------- the keys of the host

#: The keys of the probe that the HOST draws, so that on Windows they are compared with stock Firefox launched in the same job and not with a
#: committed file. The text keys are drawn by the dwrite.dll of the host (the face, the hinting and the fallback of its fonts); the WebGL keys by
#: the WARP of the host (d3d10warp.dll). A committed file would hold the bytes of one build of the system: any other build draws other bytes.
HOST_TEXT_KEYS = (
    "c2d.text.getImageData", "c2d.text.png", "c2d.text.jpeg", "c2d.text.webp", "c2d.text.toBlob",
    "c2d.gradtext.getImageData", "c2d.gradtext.png", "c2d.measure", "dom.span_boxes",
    "c2d.offscreen.getImageData", "c2d.offscreen.convertToBlob",
)
#: RGBA / UNSIGNED_BYTE readPixels of a texture: the engine projects them with its seed (gfx::StealthProjectPixels), so what a page reads from ours is
#: the projection of the bytes of stock, never the bytes of stock.
HOST_WEBGL_PROJECTED_KEYS = (
    "gl1.texture.linear.readPixels", "gl1.texture.mip.readPixels", "gl2.texture.linear.readPixels", "gl2.texture.mip.readPixels",
)
#: FLOAT readPixels of a float render target: returned raw by the engine, so it is stock's value.
HOST_WEBGL_RAW_KEYS = ("gl2.float_target.readPixels",)
HOST_KEYS = tuple(sorted(HOST_TEXT_KEYS + HOST_WEBGL_PROJECTED_KEYS + HOST_WEBGL_RAW_KEYS))
#: How many launches of stock Firefox the comparison reads (after the warm-up that is thrown away): two that differ make stock unstable.
STOCK_LAUNCHES = 2
#: Windows libraries whose build is printed with every problem: what draws the host keys.
HOST_LIBRARIES = ("dwrite.dll", "d3d10warp.dll")

DECLARED_RELATIVE = "tests/data/page_bytes_windows_declared.json"
DECLARED_FIELDS = ("why", "closes")
#: The ref the declaration is compared with: it may only shorten against it.
MAIN_REF = "origin/main"
FETCH_HINT = "git fetch --no-tags --depth=1 origin main:refs/remotes/origin/main"
MAIN_FILE_VARIABLE = "PAGE_BYTES_MAIN_DECLARED"


def without_keys(mapping: Dict[str, Any], keys: Any) -> Dict[str, Any]:
    """`mapping` (the probe values of a launch) without `keys`."""
    gone = set(keys)
    return {k: v for k, v in mapping.items() if k not in gone}


def reference_without(reference: Dict[str, Any], keys: Any) -> Dict[str, Any]:
    """The reference of an operating system without `keys`: what remains is compared with a committed file, the keys are compared with stock."""
    return dict(reference, keys=without_keys(reference.get("keys", {}), keys), pngs=without_keys(reference.get("pngs", {}), keys))


def comparable(key: str, value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What two launches are compared on for `key`: the string, or the hash and the length of the bytes; for a PNG the pixels it decodes to (its
    length is not compared: the `deBG` chunk and the file are another size in another browser). None when there is no value; {"unreadable": why}
    for a PNG that the probe did not keep or that does not decode."""
    if value is None:
        return None
    if not is_png_key(key):
        return ident(value)
    entry = png_entry(value)
    if "sha256" not in entry:
        return {"unreadable": entry.get("undecodable") or "the probe did not keep the bytes of this PNG"}
    return {k: entry[k] for k in ("w", "h", "ct", "sha256")}


def _show(entry: Optional[Dict[str, Any]]) -> str:
    return "missing" if entry is None else _short(entry, 160)


def load_declared() -> Dict[str, Any]:
    return json.loads((ROOT / DECLARED_RELATIVE).read_text(encoding="utf-8"))


def declared_shape_problems(raw: Any) -> List[str]:
    """What is wrong with the declaration file itself: its fields, and for every key the measured reason and the work that closes it."""
    if not isinstance(raw, dict):
        return ["%s must be an object" % DECLARED_RELATIVE]
    problems = ["%s: the field %r is missing or empty" % (DECLARED_RELATIVE, name)
                for name in ("exposes", "capture", "rule", "stock_test") if not isinstance(raw.get(name), str) or not raw[name].strip()]
    keys = raw.get("keys")
    if not isinstance(keys, dict):
        return problems + ["%s: `keys` must be an object, one entry per declared key" % DECLARED_RELATIVE]
    for key, entry in sorted(keys.items()):
        if not isinstance(entry, dict) or set(entry) != set(DECLARED_FIELDS):
            problems.append("%s: the entry of %s must have exactly the fields %s" % (DECLARED_RELATIVE, key, ", ".join(DECLARED_FIELDS)))
            continue
        problems += ["%s: the entry of %s has an empty %s" % (DECLARED_RELATIVE, key, name)
                     for name in DECLARED_FIELDS if not isinstance(entry[name], str) or not entry[name].strip()]
    return problems


def host_verdict(declared: Dict[str, Any], stock: List[Dict[str, Any]], ours: Dict[str, Any],
                 projected_stock: Dict[str, Any], projected_raw: Dict[str, Any], host: str = "") -> List[str]:
    """The problems of the host keys, empty when the verdict is green.

    `declared` is the `keys` of the declaration file; `stock` the probe values of the launches of stock Firefox (STOCK_LAUNCHES of them, the warm-up
    not among them); `ours` the probe values of our engine; `projected_stock` and `projected_raw` {key: value} of the bytes of stock and of our
    engine without the projection, drawn as a texture in our browser and read back (the projection of the engine applied to those bytes), for the
    keys of HOST_WEBGL_PROJECTED_KEYS. What is expected of each key is stock's value, or for those keys the projection of stock's bytes.

    RED when: (a) a host key that is not declared differs from what is expected; (b) a declared key equals what is expected (the declaration must
    shorten); (c) stock is not stable: its launches differ on a host key; (d) stock, or a host key in stock or in ours, is missing; (e) a declared
    key is not a host key; (f) the control fails: the projection of the bytes of our engine without the projection is not what our engine returns,
    so the formula is not the engine's. Every problem carries the value of ours, the expected one and the host (`host`)."""
    problems: List[str] = []

    def say(text: str) -> None:
        problems.append("%s | host: %s" % (text, host) if host else text)

    for key in sorted(set(declared) - set(HOST_KEYS)):
        say("%s: declared in %s and it is not a host key (the host keys are drawn by dwrite.dll or by WARP: %s): drop it from the declaration"
            % (key, DECLARED_RELATIVE, ", ".join(HOST_KEYS)))
    if len(stock) != STOCK_LAUNCHES:
        say("stock Firefox: %d launch(es) of the %d read, so there is nothing to compare the host keys with" % (len(stock), STOCK_LAUNCHES))
    for key in HOST_KEYS:
        projected = key in HOST_WEBGL_PROJECTED_KEYS
        mine = comparable(key, ours.get(key))
        theirs = [comparable(key, launch.get(key)) for launch in stock]
        if mine is None:
            say("%s: our engine did not return it (ours missing, expected: stock%s)" % (key, "'s bytes projected" if projected else ""))
        if any(t is None for t in theirs):
            say("%s: stock Firefox did not return it in launch(es) %s of %d (ours %s)"
                % (key, ", ".join(str(i + 1) for i, t in enumerate(theirs) if t is None), STOCK_LAUNCHES, _show(mine)))
            continue
        if not theirs:
            continue
        if any(t != theirs[0] for t in theirs):
            say("%s: stock is not stable, its launches differ: %s (ours %s)"
                % (key, " / ".join(_show(t) for t in theirs), _show(mine)))
            continue
        if any("unreadable" in (t or {}) for t in theirs + [mine]):
            say("%s: a PNG cannot be compared (ours %s, stock %s)" % (key, _show(mine), _show(theirs[0])))
            continue
        expected, expected_what = theirs[0], "stock"
        if projected:
            expected_what = "the projection of the bytes of stock"
            expected = comparable(key, projected_stock.get(key)) if isinstance(projected_stock.get(key), dict) and "h" in projected_stock[key] else None
            if expected is None:
                say("%s: the bytes of stock could not be projected in our browser (%s): ours %s"
                    % (key, _show(projected_stock.get(key)), _show(mine)))
                continue
            control = comparable(key, projected_raw.get(key)) if isinstance(projected_raw.get(key), dict) and "h" in projected_raw[key] else None
            if control is None:
                say("%s: the bytes of our engine without the projection could not be projected (%s): ours %s"
                    % (key, _show(projected_raw.get(key)), _show(mine)))
            elif mine is not None and control != mine:
                say("%s: the control fails: the projection of the bytes of our engine with the projection off is %s and ours is %s: the formula is not the engine's, "
                    "so what is expected here (%s) is not known" % (key, _show(control), _show(mine), _show(expected)))
                continue
        if mine is None:
            continue
        equal = mine == expected
        if key in declared and equal:
            say("%s: declared as different and equal: ours %s is %s (%s): the declaration must shorten, drop %s from %s"
                % (key, _show(mine), _show(expected), expected_what, key, DECLARED_RELATIVE))
        elif key not in declared and not equal:
            say("%s: ours %s, expected %s (%s): this host key is not declared and it differs; the declaration may only shorten, so this is a defect of the product to fix"
                % (key, _show(mine), _show(expected), expected_what))
    return problems


def describe_host(build: str, hashes: Dict[str, str]) -> str:
    """The text that every problem of the host keys ends with: the build of Windows and the sha256 of the libraries that draw them."""
    return "Windows build %s; %s" % (build, "; ".join("%s sha256 %s" % (name, hashes.get(name, "unreadable")) for name in HOST_LIBRARIES))


def host_facts() -> str:
    """`describe_host` of this machine: CurrentBuild.UBR of the registry and the sha256 of dwrite.dll and d3d10warp.dll in System32."""
    if sys.platform != "win32":
        return "not Windows"
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            build = "%s.%s" % (winreg.QueryValueEx(key, "CurrentBuild")[0], winreg.QueryValueEx(key, "UBR")[0])
    except OSError as exc:
        build = "unreadable (%r)" % (exc,)
    hashes = {}
    for name in HOST_LIBRARIES:
        try:
            digest = hashlib.sha256()
            with open(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name, "rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            hashes[name] = digest.hexdigest()
        except OSError as exc:
            hashes[name] = "unreadable (%r)" % (exc,)
    return describe_host(build, hashes)


# ------------------------------------------------------------------------------------------------ the declaration only shortens

def shrink_problems(raw: Any, main: Optional[Dict[str, Any]], main_status: str = "present") -> List[str]:
    """What is wrong with the declaration `raw` against the file of origin/main (`main`, None when main has none; `main_status` is `present`, `absent` or
    `unknown`, as `main_declared` says): a key that main does not declare, or an entry with a field that main's entry does not have. The file may only
    shorten, and the first version (main has no file) is free. `unknown` (origin/main is not in this checkout) is red, with the command that fetches it."""
    if main_status == "unknown":
        return ["the declaration of main cannot be read (%s is not in this checkout): fetch it with `%s`" % (MAIN_REF, FETCH_HINT)]
    if main_status == "absent" or main is None:
        return []
    mine, theirs = (raw.get("keys") or {}), (main.get("keys") or {})
    problems = []
    for key in sorted(mine):
        if key not in theirs:
            problems.append("%s: %s is not in the file of %s: this file may only shorten, a difference that is not declared there is fixed in the product, not declared"
                            % (DECLARED_RELATIVE, key, MAIN_REF))
        else:
            added = sorted(set(mine[key]) - set(theirs[key])) if isinstance(mine[key], dict) and isinstance(theirs[key], dict) else []
            if added:
                problems.append("%s: the entry of %s adds %s to the entry of %s: this file may only shorten"
                                % (DECLARED_RELATIVE, key, ", ".join(added), MAIN_REF))
    return problems


def main_declared(run: Any = subprocess.run, root: Path = ROOT, environ: Optional[Dict[str, str]] = None) -> Tuple[str, Optional[Dict[str, Any]]]:
    """``(status, the file of main)``: ``present``, ``absent`` (main has no such file: the change that introduces it is free) or ``unknown`` (``origin/main``
    is not in this checkout). The variable ``PAGE_BYTES_MAIN_DECLARED`` names a copy of main's file, or ``absent``, for a job that has no git history."""
    env = os.environ if environ is None else environ
    given = env.get(MAIN_FILE_VARIABLE)
    if given:
        return ("absent", None) if given == "absent" else ("present", json.loads(Path(given).read_text(encoding="utf-8")))
    have = run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", MAIN_REF], capture_output=True, text=True)
    if have.returncode != 0:
        return "unknown", None
    shown = run(["git", "-C", str(root), "show", "%s:%s" % (MAIN_REF, DECLARED_RELATIVE)], capture_output=True, text=True)
    if shown.returncode != 0:
        return "absent", None
    return "present", json.loads(shown.stdout)
