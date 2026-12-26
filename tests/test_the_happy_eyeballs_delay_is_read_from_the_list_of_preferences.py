"""The resolution delay of Happy Eyeballs that the dual-stack lab multiplies (``ci/firefox-happy-eyeballs-delay.json``) is what the list of preferences of the retail tag says, read by a script and never written by hand.

``scripts/extract_happy_eyeballs_delay.py`` reads ``network.http.happy_eyeballs_resolution_delay`` from ``modules/libpref/init/StaticPrefList.yaml`` of ``FIREFOX_162_0_2_RELEASE`` and writes the value with its line and the sha256
of the file. The list itself is not in this repository, so the tests hold the script to the entry as the list writes it, and the file to the shape the script gives.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import extract_happy_eyeballs_delay as extractor  # noqa: E402
import _dualstack_heorder as heorder  # noqa: E402

pytestmark = pytest.mark.unit

ENTRY = """\
- name: network.http.happy_eyeballs_enabled
  type: RelaxedAtomicBool
  value: false
  mirror: always

# The delay before the connection phase (ms).
- name: network.http.happy_eyeballs_resolution_delay
  type: RelaxedAtomicUint32
  value: 25
  mirror: always
  rust: true

- name: network.http.something_else
  type: uint32_t
  value: 7
"""


def test_the_entry_is_found_by_its_name_and_its_value_is_the_one_of_its_own_entry():
    found = extractor.extract(ENTRY)
    assert found == {"pref": "network.http.happy_eyeballs_resolution_delay", "value_ms": 25, "line": 7, "type": "RelaxedAtomicUint32"}


def test_a_list_with_no_entry_or_no_number_is_an_error_that_names_the_pref():
    with pytest.raises(extractor.ExtractError, match="happy_eyeballs_resolution_delay"):
        extractor.extract("- name: something.else\n  value: 1\n")
    with pytest.raises(extractor.ExtractError, match="no whole-number value"):
        extractor.extract("- name: network.http.happy_eyeballs_resolution_delay\n  type: int32_t\n  value: @IS_NIGHTLY_BUILD@\n")


def test_the_file_holds_what_the_script_writes_for_the_tag_of_the_retail_build():
    held = json.loads((ROOT / "ci" / "firefox-happy-eyeballs-delay.json").read_text(encoding="utf-8"))
    assert set(held) == {"about", "enabled_by_default", "pref", "source", "type", "value_ms"}
    assert held["pref"] == extractor.PREF and held["source"]["file"] == extractor.SOURCE
    assert held["source"]["tag"] == "FIREFOX_162_0_2_RELEASE" and len(held["source"]["commit"]) == 40 and len(held["source"]["sha256"]) == 64
    assert held["value_ms"] == heorder.resolution_delay_ms() and isinstance(held["source"]["line"], int)
    assert extractor.record(ENTRY, held["source"]["tag"], held["source"]["commit"])["pref"] == held["pref"]
    assert held["enabled_by_default"]["pref"] == extractor.ENABLED_PREF and held["enabled_by_default"]["value"] in ("true", "false", "@IS_NIGHTLY_BUILD@") and isinstance(held["enabled_by_default"]["line"], int)


def test_whether_happy_eyeballs_is_on_by_default_is_read_from_its_own_entry_and_a_value_the_script_cannot_read_is_an_error():
    assert extractor.extract_enabled(ENTRY) == {"pref": "network.http.happy_eyeballs_enabled", "value": "false", "line": 1}
    nightly = ENTRY.replace("value: false", "value: @IS_NIGHTLY_BUILD@", 1)
    assert extractor.extract_enabled(nightly)["value"] == "@IS_NIGHTLY_BUILD@"
    with pytest.raises(extractor.ExtractError, match="does not know how to read"):
        extractor.extract_enabled(ENTRY.replace("value: false", "value: @IS_EARLY_BETA_OR_EARLIER@", 1))
    with pytest.raises(extractor.ExtractError, match="happy_eyeballs_enabled"):
        extractor.extract_enabled("- name: something.else\n  value: true\n")
