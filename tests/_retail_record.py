"""What retail Firefox 159 for Windows reads of text, kept for the systems with no retail to compare with: ours draws the same bundled files there and must read the same.

A Windows leg reads the retail browser itself and keeps what it read, with the retail build, the date and the sha256 of every font file, in
``invpw-evidence/retail_records/<name>.json`` (the build: version, BuildID and the sha256 of its executable and of ``xul.dll``). That file goes into ``tests/data`` as it is, never by hand. On Linux the file is the expectation, and a
missing one is red. Both check that the fonts of the reference are those of the engine under test, byte for byte.
"""
from __future__ import annotations

import configparser
import datetime
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Optional

from _font_names import bundle_manifest
from _retail_reference import Driver, PlaywrightDriver, retail_executable
import _marionette
from _stock_twin import PRODUCT_FOCUS_PREFS, BrokenControl, Chrome
from _window_origin import launch_case

DATA = Path(__file__).resolve().parent / "data"
#: Firefox's own emoji font: no Windows ships it.
NOT_OF_WINDOWS = {"TwemojiMozilla.ttf"}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def engine_fonts(firefox_binary: str) -> Dict[str, str]:
    folder = Path(firefox_binary).parent / "fonts"
    return {p.name: _sha256(p) for p in sorted(folder.iterdir()) if p.suffix.lower() in (".ttf", ".ttc") and p.name not in NOT_OF_WINDOWS}


def check_the_fonts_of_this_windows(firefox_binary: str, asked: Optional[Iterable[str]] = None) -> Dict[str, str]:
    """The font files of this Windows are those the engine declares, or the retail browser here is no reference.

    A test whose page asks a closed set of names passes them in ``asked`` (families and aliases): only their files are compared, and the families that differ are named. The answer is every
    font file of the engine in both cases.
    """
    fonts = engine_fonts(firefox_binary)
    system = Path(os.environ["WINDIR"]) / "Fonts"

    def differs(name: str) -> bool:
        return not (system / name).is_file() or _sha256(system / name) != fonts[name]

    if asked is None:
        other = [name for name in fonts if differs(name)]
        if not fonts or other:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: %d of the %d font files of the engine are not on this Windows byte for byte: %r" % (len(other), len(fonts), other[:10]))
        return fonts
    manifest = bundle_manifest()
    files = {name.lower(): name for name in fonts}
    of_family = {}
    for name in asked:
        family = manifest.aliases.get(name, name)
        of_family[family] = [files[face["file"].lower()] for face in manifest.faces.get(family, []) if face["file"].lower() in files]
    other = sorted(family for family, names in of_family.items() if any(differs(name) for name in names))
    if not any(of_family.values()) or other:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the font files of %d of the families this test asks are not on this Windows byte for byte: %r" % (len(other), other))
    return fonts


def keep_reading(name: str, fonts: Dict[str, str], reading: Dict[str, Any], executable: str | None = None) -> None:
    """Write what retail read into the evidence of the job, as the record of ``name``. ``executable`` is the retail build that read it (by default the en-US one of the job)."""
    application = configparser.ConfigParser(interpolation=None)
    install = Path(executable or retail_executable()).parent
    application.read(install / "application.ini", encoding="utf-8")
    record = {"retail": {"Version": application["App"]["Version"], "BuildID": application["App"]["BuildID"], "date": datetime.date.today().isoformat(),
                         "sha256": {name: _sha256(install / name) for name in ("firefox.exe", "xul.dll")}},
              "fonts": fonts, "reading": reading}
    folder = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()) / "invpw-evidence" / "retail_records"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def kept(name: str) -> Dict[str, Any] | None:
    path = DATA / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def record_for(name: str, firefox_binary: str) -> Dict[str, Any]:
    """The record of ``name``, taken with the font files of the engine under test."""
    record = kept(name)
    if record is None:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: tests/data/%s.json is not there; a Windows leg of this test writes it in its evidence" % name)
    fonts = engine_fonts(firefox_binary)
    other = sorted(k for k in set(fonts) | set(record["fonts"]) if fonts.get(k) != record["fonts"].get(k))
    if other:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the record %s was read with other font files than the engine's: %r" % (name, other[:10]))
    return record["reading"]


def ours_alone(case: str, firefox_binary: str, measure: Callable[[Driver], Dict[str, Any]]) -> Dict[str, Any]:
    """Ours, launched and driven as ``run_retail_twin`` launches and drives it."""
    with launch_case(firefox_binary, case, **_marionette.launch(PRODUCT_FOCUS_PREFS)) as browser:
        page = browser.new_page()
        chrome = Chrome(page)
        try:
            return measure(PlaywrightDriver(page, chrome))
        finally:
            chrome.close()
