"""An image with a colour space tag is converted to the same output colours as on retail Firefox on Windows.

Retail Firefox converts a tagged image (sRGB chunk, gAMA and cHRM, iCCP, ICC in a JPEG) to the colour profile of the display, on Windows the sRGB profile Windows ships, and a page
reads the converted bytes from a canvas. Our browser used qcms' own sRGB as the output profile, so the conversion was skipped and the bytes differed by one or two.

THE SOURCE OF THE EXPECTATION is retail Firefox 159 on Windows, reading the same page in the same run: every canvas is compared byte for byte. On Linux there is no retail build, so
ours is held to the one fact the Windows leg proves on retail: the sRGB tagged green (0,255,0) is not read back untouched (the profile of Windows is not exactly sRGB).
"""
from __future__ import annotations

import base64
import json
import struct
import sys
import zlib
from typing import Dict, List

import pytest

from _fission_frames import Sites
from _waits import wait_until

pytestmark = pytest.mark.e2e

_DEADLINE_S = 30.0
#: Four 8 pixel wide vertical bands: the colours every image carries.
COLOURS = [(0, 255, 0), (200, 30, 60), (12, 200, 255), (128, 128, 128)]
_WIDTH, _HEIGHT = 8 * len(COLOURS), 8


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def _png(*tags: bytes) -> bytes:
    row = b"\x00" + b"".join(bytes(colour) * 8 for colour in COLOURS)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", struct.pack(">IIBBBBB", _WIDTH, _HEIGHT, 8, 2, 0, 0, 0)) + b"".join(tags)
            + _chunk(b"IDAT", zlib.compress(row * _HEIGHT)) + _chunk(b"IEND", b""))


def _icc(colorants: List[List[float]]) -> bytes:
    """An ICC version 2 monitor profile with these D50 XYZ colorants and a gamma 2.2 curve."""
    def xyz(values) -> bytes:
        return b"XYZ \x00\x00\x00\x00" + b"".join(struct.pack(">i", round(v * 65536)) for v in values)

    curve = b"curv\x00\x00\x00\x00" + struct.pack(">IH", 1, round(2.2 * 256)) + b"\x00\x00"
    tags = [(b"wtpt", xyz([0.9642, 1.0, 0.8249])), (b"rXYZ", xyz(colorants[0])), (b"gXYZ", xyz(colorants[1])), (b"bXYZ", xyz(colorants[2])),
            (b"rTRC", curve), (b"gTRC", curve), (b"bTRC", curve)]
    offset = 132 + 12 * len(tags)
    table, body = b"", b""
    for name, data in tags:
        table += name + struct.pack(">II", offset + len(body), len(data))
        body += data
    size = offset + len(body)
    header = struct.pack(">I4sI4s4s4s", size, b"none", 0x02100000, b"mntr", b"RGB ", b"XYZ ") + b"\x00" * 12 + b"acsp" + b"\x00" * 28
    header += b"".join(struct.pack(">i", round(v * 65536)) for v in (0.9642, 1.0, 0.8249))
    return header + b"\x00" * (128 - len(header)) + struct.pack(">I", len(tags)) + table + body


#: The D50 adapted colorants of sRGB and of Display P3 (the inputs of the images, not expectations).
SRGB = [[0.4361, 0.2225, 0.0139], [0.3851, 0.7169, 0.0971], [0.1431, 0.0606, 0.7141]]
P3 = [[0.5151, 0.2412, -0.0011], [0.2920, 0.6922, 0.0419], [0.1571, 0.0666, 0.7841]]


def _jpeg(profile: bytes) -> bytes:
    """A baseline JPEG of the four bands, each an 8x8 block with only its DC coefficient (quantiser 1), with ``profile`` in an APP2 segment."""
    def segment(marker: int, data: bytes) -> bytes:
        return struct.pack(">BBH", 0xFF, marker, len(data) + 2) + data

    bits, count, out = 0, 0, bytearray()

    def put(value: int, length: int) -> None:
        nonlocal bits, count
        bits, count = (bits << length) | value, count + length
        while count >= 8:
            count -= 8
            byte = (bits >> count) & 0xFF
            out.append(byte)
            if byte == 0xFF:
                out.append(0)

    previous = [0, 0, 0]
    for r, g, b in COLOURS:
        ycc = (0.299 * r + 0.587 * g + 0.114 * b, -0.168736 * r - 0.331264 * g + 0.5 * b + 128, 0.5 * r - 0.418688 * g - 0.081312 * b + 128)
        for index, sample in enumerate(ycc):
            dc = 8 * (min(255, max(0, round(sample))) - 128)
            diff, previous[index] = dc - previous[index], dc
            size = abs(diff).bit_length()
            put(size, 4)  # the DC table: the twelve sizes, 4 bits each
            if size:
                put(diff if diff > 0 else diff + (1 << size) - 1, size)
            put(0, 1)  # the AC table: end of block, 1 bit
    if count:
        put((1 << (8 - count)) - 1, 8 - count)
    return (b"\xff\xd8" + segment(0xE2, b"ICC_PROFILE\x00\x01\x01" + profile) + segment(0xDB, b"\x00" + b"\x01" * 64)
            + segment(0xC0, struct.pack(">BHHB", 8, _HEIGHT, _WIDTH, 3) + b"\x01\x11\x00\x02\x11\x00\x03\x11\x00")
            + segment(0xC4, b"\x00" + bytes([0, 0, 0, 12] + [0] * 12) + bytes(range(12))) + segment(0xC4, b"\x10" + bytes([1] + [0] * 15) + b"\x00")
            + segment(0xDA, b"\x03\x01\x00\x02\x00\x03\x00\x00\x3f\x00") + bytes(out) + b"\xff\xd9")


def _images() -> Dict[str, str]:
    """``{name: data URL}`` of every image."""
    srgb, p3 = _icc(SRGB), _icc(P3)
    primaries = struct.pack(">8I", 31270, 32900, 64000, 33000, 30000, 60000, 15000, 6000)
    pngs = {"untagged": _png(), "srgb": _png(_chunk(b"sRGB", b"\x00")), "gama": _png(_chunk(b"gAMA", struct.pack(">I", 45455)), _chunk(b"cHRM", primaries)),
            "iccp srgb": _png(_chunk(b"iCCP", b"i\x00\x00" + zlib.compress(srgb))), "iccp p3": _png(_chunk(b"iCCP", b"i\x00\x00" + zlib.compress(p3)))}
    out = {name: "data:image/png;base64," + base64.b64encode(data).decode() for name, data in pngs.items()}
    out["jpeg p3"] = "data:image/jpeg;base64," + base64.b64encode(_jpeg(p3)).decode()
    return out


PAGE = """<!doctype html><title>t</title><body><pre id=out></pre><script>
const images = @IMAGES@;
const read = source => {
  const canvas = document.createElement('canvas');
  canvas.width = @WIDTH@; canvas.height = @HEIGHT@;
  const context = canvas.getContext('2d');
  context.drawImage(source, 0, 0);
  return [0, 1, 2, 3].map(band => Array.from(context.getImageData(8 * band + 4, 4, 1, 1).data));
};
(async () => {
  const out = {};
  for (const [name, url] of Object.entries(images)) {
    const image = new Image();
    image.src = url;
    await image.decode();
    out[name] = read(image);
    out[name + ' bitmap'] = read(await createImageBitmap(await (await fetch(url)).blob()));
  }
  document.getElementById('out').textContent = JSON.stringify(out);
})().catch(error => { document.getElementById('out').textContent = JSON.stringify({error: String(error)}); });
</script>"""

READ = "document.getElementById('out').textContent"


def _retail(url: str) -> Dict[str, list]:
    from _retail_reference import RetailDriver, RetailSession, retail_executable

    with RetailSession(retail_executable(), 1.0) as session:
        driver = RetailDriver(session)
        driver.goto(url)
        assert wait_until(lambda: driver.eval(READ), _DEADLINE_S, lambda: driver.wait_for_timeout(100)), "BROKEN CONTROL: retail never read the images"
        return json.loads(driver.eval(READ))


def _ours(firefox_binary: str, url: str) -> Dict[str, list]:
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(binary_path=firefox_binary, headless=True) as browser:
        page = browser.new_context().new_page()
        page.goto(url, wait_until="load")
        assert wait_until(lambda: page.evaluate("() => %s" % READ), _DEADLINE_S, lambda: page.wait_for_timeout(100)), "the page never read the images"
        return json.loads(page.evaluate("() => %s" % READ))


def _the_p3_images_were_read_through_their_profile(read) -> bool:
    """Both engines could drop a hand-made ICC profile and still agree: band 1 of the two Display P3 images must be far from its P3 numbers."""
    return all(max(abs(got - sent) for got, sent in zip(read[name][1], COLOURS[1])) > 5 for name in ("iccp p3", "jpeg p3"))


def test_a_tagged_image_reads_back_the_bytes_of_retail(firefox_binary):
    images = _images()
    with Sites() as sites:
        sites.route("A", "/page", PAGE.replace("@IMAGES@", json.dumps(images)).replace("@WIDTH@", str(_WIDTH)).replace("@HEIGHT@", str(_HEIGHT)))
        url = sites.url("A", "/page")
        retail = None
        if sys.platform == "win32":
            retail = _retail(url)
            assert "error" not in retail and len(retail) == 2 * len(images), "BROKEN CONTROL: retail did not read every image: %r" % retail
            assert retail["srgb"][0] != retail["untagged"][0], "BROKEN CONTROL: retail does not convert a tagged image: %r" % retail["srgb"]
            assert _the_p3_images_were_read_through_their_profile(retail), "BROKEN CONTROL: retail did not use the P3 profile: %r" % retail
        ours = _ours(firefox_binary, url)
    assert "error" not in ours and len(ours) == 2 * len(images), "our browser did not read every image: %r" % ours
    assert ours["srgb"][0] != ours["untagged"][0], "a tagged image is not converted to the output profile: %r" % ours["srgb"]
    assert _the_p3_images_were_read_through_their_profile(ours), "our browser did not use the P3 profile: %r" % ours
    if retail is not None:
        differ = ["%s: retail %r, ours %r" % (name, retail[name], ours[name]) for name in retail if retail[name] != ours[name]]
        assert not differ, "tagged images read other bytes than on retail: %s" % "; ".join(differ)
