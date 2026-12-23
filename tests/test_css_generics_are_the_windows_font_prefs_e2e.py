"""A CSS generic draws with the family retail Firefox 159 for Windows draws it with, in every language group of Firefox's font preferences.

A page asks ``serif``, ``sans-serif``, ``monospace``, ``cursive``, ``fantasy``, ``system-ui``, ``math`` or nothing at all, under a ``lang``, or writes an emoji, and reads the size of its text.
The expectation is a record of retail: ``data/css_generics_retail_159.json`` names, for each of those, the Windows families that draw exactly what retail drew with the generic, once on a Latin
string and once on a string of the script of the language (two strings, because a family can draw the one and leave the other to a fallback). The record names families, not sizes, so it holds on
every host: the generic and the family are measured in the same browser.

The record is written from a retail Firefox, never by hand: ``python tests/test_css_generics_are_the_windows_font_prefs_e2e.py <retail firefox.exe>``, on a Windows with the fonts of the reference.
"""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import pytest
from _font_families import FAMILIES

pytestmark = pytest.mark.e2e

RECORD = Path(__file__).resolve().parent / "data" / "css_generics_retail_159.json"

#: A language tag Gecko puts in each language group, and a string of its script.
LANGS = {
    "ar": "العربية", "el": "αβγδεζηθ", "he": "אבגדהוז", "ja": "日本語かなカナ", "ko": "한글가나다", "th": "ภาษาไทย", "hy": "հայերեն", "bn": "বাংলা", "iu": "ᐃᓄᒃᑎᑐᑦ",
    "ru": "привет мир", "hi": "हिन्दी", "am": "አማርኛ", "ka": "ქართული", "gu": "ગુજરાતી", "pa": "ਪੰਜਾਬੀ", "km": "ភាសាខ្មែរ", "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "or": "ଓଡ଼ିଆ", "si": "සිංහල", "ta": "தமிழ்",
    "te": "తెలుగు", "bo": "བོད་ཡིག", "en": "∑∫√π≈≠", "zh-CN": "中文简体字", "zh-HK": "中文繁體字", "zh-TW": "中文繁體字",
}
#: The empty generic is a text with no ``font-family``: the default of the language.
GENERICS = ("serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "math", "")
LATIN = "mmmmWWWWlli0123 The quick brown fox jumps"
EMOJI = "😀👍🏽🎉❤️"

#: [row name, lang, generic, script string]
ROWS = [["%s %s" % (lang, generic or "(none)"), lang, generic, script] for lang, script in LANGS.items() for generic in GENERICS] + [["emoji", "en", "", EMOJI]]

#: Size of a span of ``text`` under ``lang`` with ``family`` (empty: no ``font-family``). For the emoji only the width: the height is the primary font's line, which the emoji do not come from.
SIZE = """
const size = (lang, family, text) => {
  const span = document.createElement("span");
  span.lang = lang;
  span.style.cssText = "font-size:64px;white-space:pre";
  if (family) span.style.fontFamily = family;
  span.textContent = text;
  document.body.appendChild(span);
  const box = span.getBoundingClientRect();
  span.remove();
  return text === %s ? String(box.width) : box.width + "x" + box.height;
};
// Under "en" the three generics are three different fonts, so a list with a present family differs from at least one of them.
const present = family => ["serif", "sans-serif", "monospace"].some(after => size("en", '"' + family + '", ' + after, %s) !== size("en", after, %s));
""" % (json.dumps(EMOJI), json.dumps(LATIN), json.dumps(LATIN))

#: The families of the record a browser does not have, and every row whose generic does not draw as the first family recorded for it.
COMPARE = """([rows, record, latin]) => {
  %s
  const missing = new Set(), wrong = {};
  let compared = 0;
  for (const [name, lang, generic, script] of rows) {
    for (const [key, text] of [["latin", latin], ["script", script]]) {
      const families = (record[name] || {})[key];
      if (!families) continue;
      compared++;
      if (!present(families[0])) missing.add(families[0]);
      const got = size(lang, generic, text), want = size(lang, '"' + families[0] + '"', text);
      if (got !== want) wrong[name + " " + key] = [got, want, families[0]];
    }
  }
  return {compared, missing: [...missing], wrong};
}""" % SIZE

#: Run on retail to write the record.
CAPTURE = """([rows, families, latin]) => {
  %s
  const there = families.filter(present), record = {};
  for (const [name, lang, generic, script] of rows) {
    for (const [key, text] of [["latin", latin], ["script", script]]) {
      const got = size(lang, generic, text);
      if (name === "emoji" && key === "latin") continue;
      const same = there.filter(family => size(lang, '"' + family + '"', text) === got);
      if (same.length) (record[name] = record[name] || {})[key] = same;
    }
    // The test draws the first family: the one that also draws the Latin string (a family without the script draws it by the same fallback as
    // the generic, and says nothing about which font the generic took), and for the emoji an emoji font.
    const answers = record[name] || {}, rank = family => (name === "emoji" ? !family.includes("Emoji") : !(answers.latin || []).includes(family)) ? 1 : 0;
    if (answers.script) answers.script.sort((a, b) => rank(a) - rank(b));
  }
  return record;
}""" % SIZE


@pytest.fixture(scope="module")
def page(firefox_binary):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=4282, binary_path=firefox_binary, headless=True) as browser:
        yield browser.new_page()


def test_every_css_generic_draws_with_the_family_of_retail(page):
    record = json.loads(RECORD.read_text(encoding="utf-8"))["rows"]
    out = page.evaluate(COMPARE, [ROWS, record, LATIN])
    expected = sum(len(record.get(name, {})) for name, *_ in ROWS)
    assert set(record) <= {name for name, *_ in ROWS}, "the record names rows the test does not measure"
    assert out["compared"] == expected, "%d of %d recorded answers compared" % (out["compared"], expected)
    assert not out["missing"], "families retail draws a generic with are not installed: %r" % out["missing"]
    assert not out["wrong"], "%d generics do not draw as on retail (generic, family, family name): %r" % (len(out["wrong"]), out["wrong"])


def capture(retail: str) -> None:
    """Writes RECORD from the retail Firefox at ``retail``: a page on 127.0.0.1 measures and posts its answer back."""
    answer: List[bytes] = []
    done = threading.Event()
    page_html = ('<!doctype html><meta charset="utf-8"><body><script>const run = %s;\n'
                 'fetch("/", {method: "POST", body: JSON.stringify(run(%s))});</script>' % (CAPTURE, json.dumps([ROWS, FAMILIES, LATIN]))).encode("utf-8")

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page_html)))
            self.end_headers()
            self.wfile.write(page_html)

        def do_POST(self):  # noqa: N802
            answer.append(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(204)
            self.end_headers()
            done.set()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    profile = tempfile.mkdtemp(prefix="generics-record-")
    with open(os.path.join(profile, "user.js"), "w", encoding="utf-8") as fh:
        for name, value in (("browser.shell.checkDefaultBrowser", "false"), ("browser.aboutwelcome.enabled", "false"),
                            ("datareporting.policy.dataSubmissionEnabled", "false"), ("app.update.disabledForTesting", "true")):
            fh.write('user_pref("%s", %s);\n' % (name, value))
    process = subprocess.Popen([retail, "-headless", "-no-remote", "-wait-for-browser", "-profile", profile, "http://127.0.0.1:%d/" % server.server_port],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not done.wait(300):
            raise SystemExit("retail did not answer")
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
        time.sleep(2)
        shutil.rmtree(profile, ignore_errors=True)
        server.shutdown()
    rows: Dict[str, Any] = json.loads(answer[0])
    ini = (Path(retail).parent / "application.ini").read_text(encoding="utf-8")
    build = {key: next(line.split("=", 1)[1] for line in ini.splitlines() if line.startswith(key + "=")) for key in ("Version", "BuildID")}
    build["xul.dll sha256"] = hashlib.sha256((Path(retail).parent / "xul.dll").read_bytes()).hexdigest()
    RECORD.write_text(json.dumps({"retail": build, "rows": rows}, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print("%d rows with a family, %d without: %s" % (len(rows), len(ROWS) - len(rows), [name for name, *_ in ROWS if name not in rows]))


if __name__ == "__main__":
    capture(sys.argv[1])
