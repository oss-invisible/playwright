"""A TrueType font built from nothing, whose vertical metrics are chosen by the caller.

No font file is read or shipped: the tables are written here. Three characters (space, ``X``, ``p``) draw one square glyph; only the vertical metrics differ from one font to another, which is
what a test of line boxes and ``measureText`` needs.
"""
from __future__ import annotations

import struct
from typing import Dict, Tuple

UPEM = 1000
USE_TYPO_METRICS = 1 << 7


def build_font(name: str, *, hhea: Tuple[int, int, int], typo: Tuple[int, int, int], win: Tuple[int, int], use_typo: bool) -> bytes:
    """``hhea`` and ``typo`` are (ascender, descender, line gap) with the descender negative; ``win`` is (usWinAscent, usWinDescent), both positive."""
    side = 800
    square = struct.pack(">hhhhh", 1, 0, 0, side, side)                      # one contour, its bounding box
    square += struct.pack(">HH", 3, 0)                                       # last point index, no instructions
    square += bytes([1, 1, 1, 1])                                            # four on-curve points
    square += struct.pack(">hhhh", 0, side, 0, -side) + struct.pack(">hhhh", 0, 0, side, 0)
    square += b"\0" * (-len(square) % 4)
    glyf = square + square                                                   # .notdef and the letter
    loca = struct.pack(">HHH", 0, len(square) // 2, len(glyf) // 2)

    codes = (0x20, 0x58, 0x70)
    segments = [(c, c, (1 - c) & 0xFFFF) for c in codes] + [(0xFFFF, 0xFFFF, 1)]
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
    hhea_table = struct.pack(">IhhhHhhhhhhhhhhhH", 0x00010000, hhea[0], hhea[1], hhea[2], 1000, 0, 200, side, 1, 0, 0, 0, 0, 0, 0, 0, 2)
    maxp = struct.pack(">IHHHHHHHHHHHHHH", 0x00010000, 2, 4, 1, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0)
    hmtx = struct.pack(">HhHh", 1000, 0, 1000, 0)

    selection = (USE_TYPO_METRICS if use_typo else 0) | 0x40                 # REGULAR
    os2 = struct.pack(">HhHHH", 4, 1000, 400, 5, 0)
    os2 += struct.pack(">hhhhhhhhhhh", 650, 600, 0, 75, 650, 600, 0, 350, 50, 250, 0)
    os2 += b"\0" * 10 + struct.pack(">IIII", 1, 0, 0, 0) + b"NONE"
    os2 += struct.pack(">HHH", selection, 0x20, 0x70)
    os2 += struct.pack(">hhhHH", typo[0], typo[1], typo[2], win[0], win[1])
    os2 += struct.pack(">IIhhHHH", 1, 0, 500, 700, 0, 0x20, 1)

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
