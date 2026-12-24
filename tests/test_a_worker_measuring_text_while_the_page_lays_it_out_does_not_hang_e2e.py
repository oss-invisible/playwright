"""A page stays alive while a dedicated worker measures text in the same font the document is laying out.

Both sides ask the same font face for the advances of the same glyphs at sizes nobody has used yet, so every one of them is read from the font and not
from a cache. On Linux the content process used to stop for ever there: the document held the FreeType face and asked for the lock of the font entry,
while the worker held that lock and asked for the face (the lock order is in FEATURE.md of the engine's fingerprint/fonts/metrics). Retail Firefox draws
text with DirectWrite and has no such pair of locks. The deterministic proof is in the engine's gtests (StealthFontMetrics.AnAdvance*); this is the
page's side of it: many new pages, and every one must finish.
"""
from __future__ import annotations

import pytest

from _persona_live import serving
from _session_end import EndingPlaywright

pytestmark = pytest.mark.e2e

SEED = 43
PAGES = 40
ROUNDS = 60
#: A page that does not finish in this time is hung: a healthy one takes well under a second or two.
HANG_MS = 60_000

PAGE = b"""<!doctype html><title>text in two threads</title>
<div id="box" style="position:absolute;white-space:nowrap;font-family:Arial"></div>
<script>
const rounds = %d;
const text = Array.from({length: 95}, (_, i) => String.fromCharCode(33 + i)).join('').replace(/[<&]/g, 'a');
const worker = new Worker('/worker.js');
const box = document.getElementById('box');
// Every page asks sizes of its own: a size already seen is answered by the cache of the process, not by the font.
const first = 9 + Number(location.search.slice(1)) * 0.009;
window.__widths = null;
worker.onmessage = event => {
  if (event.data === 'ready') {
    worker.postMessage({text, rounds, first});
    let width = 0;
    for (let i = 0; i < rounds; i++) {
      box.style.fontSize = (first + i * 0.37) + 'px';
      box.textContent = text;
      width += box.getBoundingClientRect().width;
    }
    window.__mine = width;
  } else {
    window.__widths = {page: window.__mine, worker: event.data};
  }
};
</script>""" % ROUNDS

WORKER = b"""
const context = new OffscreenCanvas(10, 10).getContext('2d');
onmessage = event => {
  let width = 0;
  for (let i = 0; i < event.data.rounds; i++) {
    context.font = (event.data.first + i * 0.37) + 'px Arial';
    width += context.measureText(event.data.text).width;
  }
  postMessage(width);
};
postMessage('ready');
"""


def test_every_page_finishes_while_its_worker_measures_the_font_it_is_laying_out(firefox_binary, tmp_path):
    routes = {"/": ("text/html", PAGE), "/worker.js": ("text/javascript", WORKER)}
    with serving(routes) as base, EndingPlaywright(seed=SEED, binary_path=firefox_binary, headless=True, humanize=False,
                                                   profile_dir=tmp_path) as context:
        for number in range(PAGES):
            page = context.new_page()
            page.goto(f"{base}/?{number}", timeout=HANG_MS)
            # The wait has its deadline on the client's side: a hung page cannot answer, and the deadline still ends the test.
            page.wait_for_function("() => window.__widths !== null", timeout=HANG_MS)
            widths = page.evaluate("() => window.__widths")
            assert widths["page"] > 0 and widths["worker"] > 0, (number, widths)
            page.close()
