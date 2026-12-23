"""A CSS generic draws with the family Windows Firefox chooses for it, in every language group of ``greprefs.js``.

A page asks ``serif``, ``sans-serif``, ``monospace``, ``cursive``, ``fantasy``, ``math`` or nothing at all, under a ``lang``, and reads the width of its text. Firefox takes
``font.name.<generic>.<group>`` and then ``font.name-list.<generic>.<group>`` from the default prefs, which on Windows are the ones of ``greprefs.js``. The expectation is that list written
as a CSS ``font-family`` under the same ``lang``: the first family the machine has draws both. The prefs are read from the ``omni.ja`` of the browser under test, which the engine builds with
the Windows values on every host; the same page holds on retail Firefox for Windows.

A row whose list names no family the machine has says nothing and is left out: a family list in CSS then ends on the default of the language, the generic does not (retail does the same).
"""
from __future__ import annotations

import json
import re
import struct
import zlib
from pathlib import Path
from typing import Dict, List

import pytest

pytestmark = pytest.mark.e2e

#: A language tag Gecko puts in each language group.
LANGS = {
    "ar": "ar", "el": "el", "he": "he", "ja": "ja", "ko": "ko", "th": "th", "x-armn": "hy", "x-beng": "bn", "x-cans": "iu", "x-cyrillic": "ru", "x-devanagari": "hi",
    "x-ethi": "am", "x-geor": "ka", "x-gujr": "gu", "x-guru": "pa", "x-khmr": "km", "x-knda": "kn", "x-mlym": "ml", "x-orya": "or", "x-sinh": "si", "x-tamil": "ta",
    "x-telu": "te", "x-tibt": "bo", "x-western": "en", "zh-CN": "zh-CN", "zh-HK": "zh-HK", "zh-TW": "zh-TW",
}
GENERICS = ("serif", "sans-serif", "monospace", "cursive", "fantasy")
SAMPLE = "mmmmWWWWlli0123 The quick brown fox jumps"

PREF = re.compile(r'^\s*pref\(\s*"(font\.[^"]+)"\s*,\s*(.*?)\s*\)\s*;\s*(?://.*)?$', re.M)

#: Per row: the width the generic draws, the width the list draws, and whether the machine has a family of the list (the list then differs from some generic put after it).
MEASURE = """rows => rows.map(([lang, generic, expected]) => {
  const width = (family, under = lang) => {
    const span = document.createElement("span");
    span.lang = under;
    span.style.cssText = "font-size:64px;white-space:pre";
    if (family) span.style.fontFamily = family;
    span.textContent = %s;
    document.body.appendChild(span);
    const out = span.getBoundingClientRect().width;
    span.remove();
    return out;
  };
  // Under "en" the three generics are three different fonts, so a list with a present family differs from at least one of them.
  const present = ["serif", "sans-serif", "monospace"].some(after => width(expected + ", " + after, "en") !== width(after, "en"));
  return [width(generic), width(expected), present];
})""" % json.dumps(SAMPLE)

#: Rows that say something with the Windows 11 font set of the package: retail 159 has a family of the list for these.
CHECKED_AT_LEAST = 60


def jar_member(data: bytes, name: str) -> bytes:
    """One member of a Mozilla jar. ``zipfile`` cannot read an optimised ``omni.ja`` (its central directory comes first), so the record of the member is searched directly."""
    at = data.find(b"PK\x01\x02")
    while at >= 0:
        method, size = struct.unpack_from("<H", data, at + 10)[0], struct.unpack_from("<I", data, at + 20)[0]
        name_len, local = struct.unpack_from("<H", data, at + 28)[0], struct.unpack_from("<I", data, at + 42)[0]
        if data[at + 46:at + 46 + name_len] == name.encode():
            local_name, local_extra = struct.unpack_from("<HH", data, local + 26)
            start = local + 30 + local_name + local_extra
            raw = data[start:start + size]
            return zlib.decompress(raw, -15) if method == 8 else raw
        at = data.find(b"PK\x01\x02", at + 4)
    raise KeyError(name)


def font_prefs(install: Path) -> Dict[str, str]:
    """name -> value of the ``font.*`` string prefs of the build's ``greprefs.js``, the last line winning, as Firefox reads it."""
    text = jar_member((install / "omni.ja").read_bytes(), "greprefs.js").decode("utf-8", "replace")
    return {name: value[1:-1] for name, value in PREF.findall(text) if value.startswith('"')}


def rows(prefs: Dict[str, str]) -> List[list]:
    """[lang, the CSS generic (empty: no ``font-family``), the family list the prefs give it] for every group and generic the prefs name."""
    def families(generic: str, group: str) -> str:
        names = [prefs.get("font.name.%s.%s" % (generic, group), "")] + prefs.get("font.name-list.%s.%s" % (generic, group), "").split(",")
        return ", ".join(json.dumps(n.strip()) for n in names if n.strip())

    out = []
    for group, lang in LANGS.items():
        for generic in GENERICS:
            expected = families(generic, group)
            if expected:
                out.append([lang, generic, expected])
        out.append([lang, "", families(prefs.get("font.default.%s" % group, "serif"), group)])
    out.append(["en", "math", families("serif", "x-math")])
    return [row for row in out if row[2]]


@pytest.fixture(scope="module")
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4282, binary_path=firefox_binary, headless=True) as browser:
        yield browser.new_page()


def test_every_css_generic_draws_with_the_windows_family(page, firefox_binary):
    table = rows(font_prefs(Path(firefox_binary).parent))
    assert {lang for lang, _, _ in table} == set(LANGS.values()), "a language group with no family list at all"
    measured = [(row, got, want) for row, (got, want, present) in zip(table, page.evaluate(MEASURE, table)) if present]
    assert len(measured) >= CHECKED_AT_LEAST, "only %d rows have a family on this machine" % len(measured)
    wrong = {"%s %s" % (lang, generic or "(none)"): (got, want, expected) for (lang, generic, expected), got, want in measured if got != want}
    assert not wrong, "the generic is not drawn with the family list of the prefs: %r" % wrong
