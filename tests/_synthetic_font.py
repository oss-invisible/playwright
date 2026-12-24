"""A TrueType font built from nothing, whose vertical metrics are chosen by the caller.

No font file is read or shipped: the tables are written here. Three characters (space, ``X``, ``p``) draw one square glyph; only the vertical metrics differ from one font to another, which is
what a test of line boxes and ``measureText`` needs; ``extra`` adds square glyphs of a chosen height, for the x-height and cap-height a font does not state.
"""
from __future__ import annotations

import struct
from typing import Dict, Tuple

UPEM = 1000
USE_TYPO_METRICS = 1 << 7


def build_font(name: str, *, hhea: Tuple[int, int, int], typo: Tuple[int, int, int], win: Tuple[int, int], use_typo: bool, extra=(), version=4, xh=500, caph=700, avg=1000, widest=1000) -> bytes:
    """``hhea`` and ``typo`` are (ascender, descender, line gap) with the descender negative; ``win`` is (usWinAscent, usWinDescent), both positive. ``extra`` is ((codepoint, glyph height), ...); ``xh`` and ``caph`` are sxHeight and sCapHeight,
    which an OS/2 table of ``version`` below 2 does not hold. ``avg`` is xAvgCharWidth and ``widest`` hhea advanceWidthMax, the advance of the missing-glyph box."""
    side = 800
    def box(h):
        g = struct.pack(">hhhhh", 1, 0, 0, side, h) + struct.pack(">HH", 3, 0) + bytes([1, 1, 1, 1])
        g += struct.pack(">hhhh", 0, side, 0, -side) + struct.pack(">hhhh", 0, 0, h, 0)
        return g + b"\0" * (-len(g) % 4)
    heights = [side, side] + [h for _, h in extra]
    glyphs = [box(h) for h in heights]
    glyf = b"".join(glyphs)
    off = [0]
    for g in glyphs: off.append(off[-1] + len(g))
    loca = b"".join(struct.pack(">H", o // 2) for o in off)
    numg = len(glyphs)

    codes = sorted([(0x20, 1), (0x58, 1), (0x70, 1)] + [(c, 2 + i) for i, (c, _) in enumerate(extra)])
    segments = [(c, c, (g - c) & 0xFFFF) for c, g in codes] + [(0xFFFF, 0xFFFF, 1)]
    count = len(segments)
    search = 2 * (1 << (count.bit_length() - 1))
    body = struct.pack(">HHHH", count * 2, search, (search // 2).bit_length() - 1, count * 2 - search)
    body += b"".join(struct.pack(">H", end) for _, end, _ in segments) + b"\0\0"
    body += b"".join(struct.pack(">H", start) for start, _, _ in segments)
    body += b"".join(struct.pack(">H", delta) for _, _, delta in segments)
    body += b"\0\0" * count
    sub = struct.pack(">HHH", 4, len(body) + 6, 0) + body
    cmap = struct.pack(">HHHHI", 0, 1, 3, 1, 12) + sub

    head = struct.pack(">IIIIHHqqhhhhHHhhh", 0x00010000, 0x00010000, 0, 0x5F0F3CF5, 0x000B, UPEM, 0, 0, 0, 0, side, side, 0, 8, 2, 0, 0)
    hhea_table = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, hhea[0], hhea[1], hhea[2], widest, 0, 200, side, 1, 0, 0, 0, 0, 0, 0, 0, numg)
    maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, numg, 4, 1, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0)
    hmtx = struct.pack(">Hh", widest, 0) + struct.pack(">Hh", 1000, 0) * (numg - 1)

    selection = (USE_TYPO_METRICS if use_typo else 0) | 0x40                 # REGULAR
    os2 = struct.pack(">HhHHH", version, avg, 400, 5, 0)
    os2 += struct.pack(">hhhhhhhhhhh", 650, 600, 0, 75, 650, 600, 0, 350, 50, 250, 0)
    os2 += b"\0" * 10 + struct.pack(">IIII", 1, 0, 0, 0) + b"NONE"
    os2 += struct.pack(">HHH", selection, 0x20, 0x70)
    os2 += struct.pack(">hhhHH", typo[0], typo[1], typo[2], win[0], win[1])
    os2 += (struct.pack(">IIhhHHH", 1, 0, xh, caph, 0, 0x20, 1) if version >= 2 else struct.pack(">II", 1, 0))

    strings: Dict[int, str] = {1: name, 2: "Regular", 3: name, 4: name, 5: "Version 1.0", 6: name}
    records, pool = b"", b""
    for key, text in sorted(strings.items()):
        raw = text.encode("utf-16-be")
        records += struct.pack(">HHHHHH", 3, 1, 0x409, key, len(raw), len(pool))
        pool += raw
    name_table = struct.pack(">HHH", 0, len(strings), 6 + len(records)) + records + pool
    post = struct.pack(">IIhhIIIII", 0x00030000, 0, -100, 50, 0, 0, 0, 0, 0)

    tables = {b"OS/2": os2, b"cmap": cmap, b"glyf": glyf, b"head": head, b"hhea": hhea_table, b"hmtx": hmtx, b"loca": loca, b"maxp": maxp, b"name": name_table, b"post": post}
    number = len(tables)
    search = 16 * (1 << (number.bit_length() - 1))
    offset = 12 + 16 * number
    directory, data = struct.pack(">IHHHH", 0x00010000, number, search, number.bit_length() - 1, number * 16 - search), b""
    head_offset = 0
    for tag, table in sorted(tables.items()):
        padded = table + b"\0" * (-len(table) % 4)
        directory += struct.pack(">4sIII", tag, _checksum(padded), offset, len(table))
        if tag == b"head":
            head_offset = offset
        data += padded
        offset += len(padded)
    font = bytearray(directory + data)
    struct.pack_into(">I", font, head_offset + 8, (0xB1B0AFBA - _checksum(bytes(font))) & 0xFFFFFFFF)
    return bytes(font)


def _checksum(data: bytes) -> int:
    return sum(struct.unpack(">%dI" % (len(data) // 4), data)) & 0xFFFFFFFF
