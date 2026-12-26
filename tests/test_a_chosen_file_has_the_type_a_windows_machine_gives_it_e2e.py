"""A file a user chooses has the type a Windows machine gives it, whatever the machine the browser runs on.

WHAT A PAGE READS: ``File.type`` of a chosen file, and the ``Content-Type`` of its part in a multipart body, which the server of the page reads. Firefox takes it from its own
default entries, then from the operating system, then from its own extra entries (uriloader/exthandler/nsExternalHelperAppService.cpp, ``GetTypeFromExtension``), so an engine
built for Linux answered the types of the Linux desktop of the host, which no Firefox for Windows answers. A declared machine reads instead the ``Content Type`` values of the
registry of a Windows 11 image (build 10.0.26300.9457) at the step of the operating system.

THE MEASURE, the same on each browser: one file of one byte per extension, chosen in ``<input type=file multiple>``; the page reads the type of each and serializes them as the
body of an upload.

THE VERDICT. Ours reads the expected types on both legs. On a Windows leg it also reads what retail Firefox, driven by Marionette alone on the same page in the same run, reads
for the same files. The extensions are ones for which the Windows runner registers what the image does: a program installed there (Python, for ``.py``) adds types the image does
not have, and such an extension is not in the list.

RED ON THE OLD VALUE on the Linux leg: ``a.zip`` reads the type of the host (``application/zip``) and ``a.md`` reads ``text/markdown``.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest
from _fission_frames import Sites
from _retail_record import ours_alone
from _retail_reference import Driver, run_retail_twin
from _window_origin import DEADLINE_S, wait_for

# wall_clock: a reference browser has the desktop of the job alone (on Windows one desktop has one foreground window; on Linux each session has its own X display)
pytestmark = [pytest.mark.e2e, *([pytest.mark.wall_clock] if sys.platform == "win32" else [])]

CASE = "1920x1080-dpr1.0"

#: The content process of Marionette makes the File, as that of the client does: a driver of retail sets this preference too.
PREFS = {"dom.file.createInChild": True}

_ZIP = "application/x-zip-compressed"
_COMPRESSED = "application/x-compressed"

#: name of the file -> the type a page reads.
EXPECTED = {
    # Firefox's default entries, before the operating system
    "a.txt": "text/plain", "a.png": "image/png", "a.pdf": "application/pdf", "a.ogg": "application/ogg", "a.mp4": "video/mp4",
    # the registry of the Windows image
    "a.zip": _ZIP, "b.ZIP": _ZIP, "a.7z": _COMPRESSED, "a.bz2": _COMPRESSED, "a.tgz": _COMPRESSED,
    # Firefox's extra entries, after an operating system that has none
    "a.docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "a.vtt": "text/vtt",
    # nothing has one
    "a.md": "", "a.yaml": "", "a.sh": "", "a.iso": "", "a.stealthprobe": "",
}

PAGE = r"""<!doctype html><meta charset=utf-8><title>types of files</title>
<input id=f type=file multiple>
<script>
window.start = () => { (async () => {
  const files = [...document.getElementById("f").files];
  const upload = new FormData();
  for (const file of files) upload.append("u", file);
  const sent = {};
  for (const part of (await new Response(upload).text()).matchAll(/filename="([^"]*)"\r\nContent-Type: ([^\r]*)/g)) sent[part[1]] = part[2];
  window.read = {types: Object.fromEntries(files.map(file => [file.name, file.type])), sent};
})(); };
</script>"""


def _choose(driver: Driver, paths: List[str]) -> None:
    if driver.kind == "ours":
        driver.page.set_input_files("#f", paths)
        return
    found = driver.session.call("content", "WebDriver:FindElement", {"using": "css selector", "value": "#f"})["value"]
    driver.session.call("content", "WebDriver:ElementSendKeys", {"id": next(iter(found.values())), "text": "\n".join(paths)})


def _types(sites: Sites, driver: Driver, paths: List[str]) -> Dict[str, Any]:
    """What one browser reads of the chosen files."""
    driver.goto(sites.url("A", "/page"))
    _choose(driver, paths)
    driver.eval("(window.start(), true)")
    assert wait_for(driver, lambda: driver.eval("window.read !== undefined"), DEADLINE_S), "the page never read its files (%s)" % driver.kind
    return {"scales": driver.scales(), **driver.eval("window.read")}


def test_a_chosen_file_has_the_type_a_windows_machine_gives_it(firefox_binary, monkeypatch, tmp_path: Path):
    monkeypatch.setenv("MOZ_REMOTE_ALLOW_SYSTEM_ACCESS", "1")      # the chrome-scope reads
    paths = []
    for name in EXPECTED:      # the upper-case one has a stem of its own: two files on a file system that ignores case too
        (tmp_path / name).write_bytes(b"x")
        paths.append(str(tmp_path / name))

    with Sites() as sites:
        sites.route("A", "/page", PAGE)
        if sys.platform == "win32":
            retail, ours = run_retail_twin(CASE, firefox_binary, lambda driver: _types(sites, driver, paths), prefs=PREFS)
        else:
            retail, ours = None, ours_alone(CASE, firefox_binary, lambda driver: _types(sites, driver, paths))

    assert ours["types"] == EXPECTED, "ours reads other types (expected, ours): %r %r" % (EXPECTED, ours["types"])
    assert ours["sent"] == {name: kind or "application/octet-stream" for name, kind in EXPECTED.items()}, "the upload of ours has other types: %r" % ours["sent"]
    if retail is not None:
        assert ours["types"] == retail["types"], "ours and retail read other types (retail, ours): %r %r" % (retail["types"], ours["types"])
        assert ours["sent"] == retail["sent"], "the upload of ours and of retail differ (retail, ours): %r %r" % (retail["sent"], ours["sent"])
