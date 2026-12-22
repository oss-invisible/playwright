"""Every font name a page can ask for resolves as on retail Firefox 159, with the same text width.

THE NAMES below are what is asked, not what is expected: the families and the aliases of the Windows set, and ten names asked by ``local()``. The answer of retail Firefox 159 on the same
machine is the only expectation. Retail must run on a Windows with the fonts of the reference (the job runs on windows-11-arm, whose 143 files are byte for byte those of the reference).

TWO STATES OF RETAIL, and ours is the second one. Until its font loader has run, retail answers ``local()`` from the names DirectWrite gives each face; afterwards from the name table. The loader
starts 60 s after the browser (``gfx.font_loader.delay``), or at once when a page asks for a family that does not exist whose name is a family plus a space and more ("Arial Nome"):
gfx/thebes/gfxPlatformFontList.cpp FindAndAddFamiliesLocked (lines 1753-1777) -> InitOtherFamilyNames -> InitOtherFamilyNamesInternal (lines 3082-3085, StartLoader(0)); SharedFontList.cpp
line 1312 is a second road. The CSS names of the optical sizes ("Sitka Small", "Segoe UI Variable Text") are part of the first state too: retail resolves them only after the loader. Ours answers from the first page as retail does after the loader, so the two differ only for the first page of a browser just opened. The inference that most users'
sessions are already in the second state (any earlier page with such a name started the loader) is an inference, not a measurement.

The test reads retail before and after that trigger, and fails when retail stops changing: the declaration above would be stale.
"""
from __future__ import annotations

import http.server
import json
import threading
from typing import Any, Dict

import pytest
from _retail_reference import Driver, run_retail_twin
from _stock_twin import BrokenControl
from _waits import wait_until

pytestmark = pytest.mark.e2e

CASE = "1920x1080-dpr1.0"
#: The names asked by local() in both states.
LOCAL_NAMES = ["Segoe UI Variable", "SegoeUIVariable", "Segoe UI Variable Text", "Segoe UI Variable Small", "SitkaText", "Sitka Text", "SitkaTextItalic", "Sitka Small",
               "Sans Serif Collection", "Arial"]
FAMILIES = [
    "Arial", "Arial Black", "Bahnschrift", "Calibri", "Calibri Light", "Cambria", "Cambria Math", "Candara", "Candara Light", "Comic Sans MS", "Consolas", "Constantia", "Corbel",
    "Corbel Light", "Courier New", "Ebrima", "Franklin Gothic", "Franklin Gothic Medium", "Gabriola", "Gadugi", "Georgia", "Impact", "Ink Free", "Javanese Text", "Leelawadee UI",
    "Leelawadee UI Semilight", "Lucida Console", "Lucida Sans Unicode", "MS Gothic", "MS PGothic", "MS UI Gothic", "MV Boli", "Malgun Gothic", "Malgun Gothic Semilight", "Marlett",
    "Microsoft Himalaya", "Microsoft JhengHei", "Microsoft JhengHei Light", "Microsoft JhengHei UI", "Microsoft JhengHei UI Light", "Microsoft New Tai Lue", "Microsoft PhagsPa",
    "Microsoft Sans Serif", "Microsoft Tai Le", "Microsoft YaHei", "Microsoft YaHei Light", "Microsoft YaHei UI", "Microsoft YaHei UI Light", "Microsoft Yi Baiti", "MingLiU-ExtB",
    "MingLiU_HKSCS-ExtB", "MingLiU_MSCS-ExtB", "Mongolian Baiti", "Myanmar Text", "NSimSun", "Nirmala Text", "Nirmala Text Semilight", "Nirmala UI", "Nirmala UI Semilight", "PMingLiU-ExtB",
    "Palatino Linotype", "Sans Serif Collection", "Segoe Fluent Icons", "Segoe MDL2 Assets", "Segoe Print", "Segoe Script", "Segoe UI", "Segoe UI Black", "Segoe UI Emoji",
    "Segoe UI Historic", "Segoe UI Light", "Segoe UI Semibold", "Segoe UI Semilight", "Segoe UI Symbol", "Segoe UI Variable", "SimSun", "SimSun-ExtB", "SimSun-ExtG", "Sitka", "Sitka Text",
    "Sylfaen", "Symbol", "Tahoma", "Times New Roman", "Trebuchet MS", "Twemoji Mozilla", "Verdana", "Webdings", "Wingdings", "Yu Gothic", "Yu Gothic Light", "Yu Gothic Medium",
    "Yu Gothic UI", "Yu Gothic UI Light", "Yu Gothic UI Semibold", "Yu Gothic UI Semilight",
]
ALIASES = [
    "Arabic Transparent", "Arabic Transparent Bold", "Arial Baltic", "Arial CE", "Arial CYR", "Arial Greek", "Arial TUR", "Courier", "Courier New Baltic", "Courier New CE",
    "Courier New CYR", "Courier New Greek", "Courier New TUR", "Helv", "Helvetica", "MS Sans Serif", "MS Serif", "MS Shell Dlg", "MS Shell Dlg 2", "Roman", "Script",
    "Segoe UI Variable Display", "Segoe UI Variable Small", "Segoe UI Variable Text", "Sitka Banner", "Sitka Display", "Sitka Heading", "Sitka Small", "Sitka Subheading", "Small Fonts",
    "Tahoma Armenian", "Times", "Times New Roman Baltic", "Times New Roman CE", "Times New Roman CYR", "Times New Roman Greek", "Times New Roman TUR", "Tms Rmn",
]
#: A name that is a family plus a space and more: asking for it starts retail's font loader.
TRIGGER = "Arial Nome"

PAGE = """<!doctype html><meta charset="utf-8"><title>font names</title><body><script>
let id = 0;
async function local(name) {
  const face = new FontFace("f" + (id++), 'local("' + name + '")');
  return face.load().then(() => true, () => false);
}
function width(name) {
  const s = document.createElement("span");
  s.style.cssText = "position:absolute;white-space:pre;font-size:32px";
  s.style.fontFamily = '"' + name + '",monospace';
  s.textContent = "mmmmwwwwlli01";
  document.body.appendChild(s);
  const w = s.getBoundingClientRect().width;
  s.remove();
  return w;
}
window.result = null;
window.readLocal = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = await local(n);
  window.result = out;
};
window.readAll = async names => {
  window.result = null;
  const out = {};
  for (const n of names) out[n] = [await local(n), width(n)];
  window.result = out;
};
</script>"""


class _Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def page_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield "http://127.0.0.1:%d/" % server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _read(driver: Driver, function: str, names: list) -> Dict[str, Any]:
    driver.eval("(window.%s(%s), 1)" % (function, json.dumps(names)))
    if not wait_until(lambda: driver.eval("window.result !== null"), 120, lambda: driver.wait_for_timeout(100)):
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %s of %d names did not end on %s" % (function, len(names), driver.kind))
    return driver.eval("window.result")


def _measure(driver: Driver, url: str) -> Dict[str, Any]:
    driver.goto(url)
    before = _read(driver, "readLocal", LOCAL_NAMES)
    driver.eval("(document.body.style.fontFamily = %s, document.body.offsetWidth, 1)" % json.dumps('"%s",monospace' % TRIGGER))
    after = [before]

    def changed() -> bool:
        after[0] = _read(driver, "readLocal", LOCAL_NAMES)
        return after[0] != before

    # Ours never changes: only retail is waited for.
    if driver.kind == "retail":
        wait_until(changed, 30, lambda: driver.wait_for_timeout(500))
    else:
        after[0] = _read(driver, "readLocal", LOCAL_NAMES)
    return {"scales": driver.scales(), "before": before, "after": after[0], "names": _read(driver, "readAll", FAMILIES + ALIASES)}


def test_the_font_names_are_those_of_retail(firefox_binary, monkeypatch, page_url):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")
    retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _measure(driver, page_url))

    assert retail["before"] != retail["after"], (
        "retail no longer changes its answer after %r: the two states declared at the top of this test are stale, read them again" % TRIGGER)
    assert ours["before"] == ours["after"], "ours changes its answer between the two reads: %r -> %r" % (ours["before"], ours["after"])
    local = {n: (retail["after"][n], ours["after"][n]) for n in LOCAL_NAMES if retail["after"][n] != ours["after"][n]}
    assert not local, "local() differs from retail after its loader (retail, ours): %r" % local
    differing = {n: (retail["names"][n], ours["names"][n]) for n in FAMILIES + ALIASES if retail["names"][n] != ours["names"][n]}
    assert not differing, "%d names differ from retail ([local, width] retail, ours): %r" % (len(differing), differing)
