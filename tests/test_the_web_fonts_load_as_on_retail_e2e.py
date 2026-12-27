"""Every web font of Mozilla's test trees loads, or does not, as it does on retail Firefox for Windows.

The fonts are the .ttf, .otf, .woff, .woff2 and .ttc files of testing/web-platform/tests and layout/reftests/fonts of the public Firefox repository, at
the release tag of the Firefox the package is built on, fetched in CI by ``scripts/ci_mozilla_test_fonts.py`` (in the step of e2e.yml that runs this file, into ``INVPW_MOZILLA_TEST_FONTS``).
A page of a local server loads each one with ``FontFace.load()`` and keeps ``loaded`` or the name of the error.

On Windows the same page runs on ours and on retail, the second launch of its profile (``run_retail_twin``): the same outcome, file by file. What retail
answered is kept in the evidence of the job as ``retail_records/web_fonts_retail.json``. On Linux there is no retail: that file, put in tests/data as it
is, is the expectation, keyed by the path and the sha256 of each font file. While it is not there the Linux test is red and says how to make it.
"""
from __future__ import annotations

import contextlib
import http.server
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any, Dict, Iterator, List, Tuple

import pytest
from _retail_record import keep_reading, kept, ours_alone
from _retail_reference import Driver, run_retail_twin
from _waits import wait_until

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
RECORD = "web_fonts_retail"
#: The trees hold about 800 font files: far fewer means the corpus was not fetched.
AT_LEAST = 500

PAGE = """<!doctype html><meta charset=utf-8><body><script>
window.result = null;
window.pending = [];
(async () => {
  const urls = await (await fetch('/list')).json();
  const outcomes = new Array(urls.length);
  let next = 0;
  async function one() {
    while (next < urls.length) {
      const i = next++;
      window.pending.push(i);
      try { await new FontFace('f' + i, 'url(' + JSON.stringify(urls[i]) + ')').load(); outcomes[i] = 'loaded'; }
      catch (e) { outcomes[i] = e.name; }
      window.pending.splice(window.pending.indexOf(i), 1);
    }
  }
  await Promise.all(Array.from({length: 8}, one));
  window.result = outcomes;
})().catch(e => { window.result = 'the page failed: ' + e; });
</script>"""


@contextlib.contextmanager
def _serving(files: List[Path]) -> Iterator[str]:
    urls = ["/f/%d%s" % (index, path.suffix) for index, path in enumerate(files)]

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/":
                body, kind = PAGE.encode("utf-8"), "text/html; charset=utf-8"
            elif self.path == "/list":
                body, kind = json.dumps(urls).encode("utf-8"), "application/json"
            elif self.path in urls:
                path = files[urls.index(self.path)]
                body, kind = path.read_bytes(), "font/" + path.suffix[1:]
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_port
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="module")
def web_fonts() -> Tuple[Dict[str, str], List[Path]]:
    """({path in the Firefox tree: sha256}, the files on disk in the same order), as the script left them."""
    folder = os.environ.get("INVPW_MOZILLA_TEST_FONTS")
    if not folder:
        pytest.fail("INVPW_MOZILLA_TEST_FONTS is not set: the fonts are fetched in CI by scripts/ci_mozilla_test_fonts.py (e2e.yml)")
    corpus = json.loads((Path(folder) / "fonts.json").read_text(encoding="utf-8"))["fonts"]
    assert len(corpus) >= AT_LEAST, "only %d font files in %s" % (len(corpus), folder)
    return corpus, [Path(folder) / "tree" / name for name in corpus]


def test_every_web_font_loads_or_not_as_on_retail(firefox_binary: str, web_fonts: Tuple[Dict[str, str], List[Path]],
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    corpus, files = web_fonts
    names = list(corpus)

    with _serving(files) as url:
        def measure(driver: Driver) -> Dict[str, Any]:
            driver.goto(url)
            if not wait_until(lambda: driver.eval("window.result !== null"), 600, lambda: driver.wait_for_timeout(500)):
                still = [names[i] for i in driver.eval("window.pending")]
                raise AssertionError("the loads did not end on %s; still loading: %r" % (driver.kind, still[:20]))
            outcomes = driver.eval("window.result")
            assert isinstance(outcomes, list) and len(outcomes) == len(names), "%s answers %r" % (driver.kind, str(outcomes)[:200])
            return {"scales": driver.scales(), "outcomes": dict(zip(names, outcomes))}

        if sys.platform == "win32":
            retail, ours = run_retail_twin(CASE, firefox_binary, measure)
            expected = retail["outcomes"]
            keep_reading(RECORD, corpus, expected)
            stale = kept(RECORD)
            assert stale is None or (stale["fonts"], stale["reading"]) == (corpus, expected), (
                "tests/data/%s.json is not what retail reads here: take the file of this run's evidence" % RECORD)
        else:
            record = kept(RECORD)
            assert record is not None, (
                "tests/data/%s.json is not there: run this test on Windows (the e2e round) and put invpw-evidence/retail_records/%s.json of that job's "
                "artifact in tests/data as it is" % (RECORD, RECORD))
            assert record["fonts"] == corpus, "the record was read with other font files: run this test on Windows again and take its record"
            expected = record["reading"]
            ours = ours_alone(CASE, firefox_binary, measure)

    loaded = sum(1 for outcome in expected.values() if outcome == "loaded")
    assert loaded > len(names) // 2, "BROKEN CONTROL, no finding about ours: retail loaded only %d of %d fonts" % (loaded, len(names))
    differ = {name: (expected[name], ours["outcomes"][name]) for name in names if expected[name] != ours["outcomes"][name]}
    assert not differ, "%d of %d web fonts answer otherwise than on retail (retail, ours): %r" % (len(differ), len(names), dict(list(differ.items())[:40]))
