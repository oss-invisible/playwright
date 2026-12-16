"""The record of Nimbus the dual-stack lab serves (``tests/data/nimbus_rs``, ``_nimbus_record.py``) is the one that was pinned: every byte, and the day its signature stops verifying is known."""
from __future__ import annotations

import datetime
import gzip
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _nimbus_record as record  # noqa: E402

pytestmark = pytest.mark.unit

#: What the reading of 2026-12-16 says of the files (the sha256 of the whole bodies and of the chain), written here once more so that a change of PINNED.json and of a file together does not pass.
BODY_SHA = {"nimbus-desktop-experiments": "f28b15d48f5b02dce5d1fbeaa8a285c3a573fc516ea07274b0ae7209f158921a", "nimbus-secure-experiments": "0e3f811a3246bd1d6f37046d95324ccbdbfc87125dc4b4c61902b4a30e66e9b3"}
TIMESTAMP = {"nimbus-desktop-experiments": 1797373647691, "nimbus-secure-experiments": 1797004294717}
CHAIN_SHA = "4a06216843a51a9f4b219c958c7cd30a354999f8bd6cb70bb29530073e5ddce0"


def test_the_files_are_the_pinned_bytes() -> None:
    assert record.problems() == []


def test_the_pinned_numbers_are_those_of_the_record_that_was_read() -> None:
    pin = record.pinned()
    assert {c: pin["collections"][c]["sha256"] for c in record.COLLECTIONS} == BODY_SHA
    assert {c: pin["collections"][c]["timestamp"] for c in record.COLLECTIONS} == TIMESTAMP
    assert pin["chain"]["sha256"] == CHAIN_SHA and pin["chain"]["bytes"] == 5303 and pin["chain"]["certificates"] == 3
    assert {c: pin["collections"][c]["records"] for c in record.COLLECTIONS} == {"nimbus-desktop-experiments": 321, "nimbus-secure-experiments": 19}


def test_a_changed_byte_of_a_changeset_is_a_problem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "nimbus_rs"
    shutil.copytree(record.DATA, folder)
    victim = folder / "nimbus-secure-experiments.changeset.json.gz"
    raw = bytearray(gzip.decompress(victim.read_bytes()))
    index = raw.index(b'"id"')
    raw[index + 1] = ord("I")
    victim.write_bytes(gzip.compress(bytes(raw), mtime=0))
    monkeypatch.setattr(record, "DATA", folder)
    monkeypatch.setattr(record, "PINNED_FILE", folder / "PINNED.json")
    found = record.problems()
    assert len(found) == 1 and found[0].startswith("nimbus-secure-experiments: the bytes are not the pinned ones"), found


def test_a_changed_byte_of_the_chain_is_a_problem(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "nimbus_rs"
    shutil.copytree(record.DATA, folder)
    chain = bytearray((folder / "chain.pem").read_bytes())
    chain[100] = ord("A") if chain[100] != ord("A") else ord("B")
    (folder / "chain.pem").write_bytes(bytes(chain))
    monkeypatch.setattr(record, "DATA", folder)
    monkeypatch.setattr(record, "PINNED_FILE", folder / "PINNED.json")
    found = record.problems()
    assert len(found) == 1 and found[0].startswith("chain.pem: "), found


def test_the_canonical_form_is_the_sorted_compact_one() -> None:
    changes = [{"id": "b", "x": 1}, {"id": "a", "é": 2}]
    assert record.canonical_records_sha256(changes) == record.canonical_records_sha256(list(reversed(changes)))
    import hashlib

    assert record.canonical_records_sha256(changes) == hashlib.sha256('[{"id":"a","é":2},{"id":"b","x":1}]'.encode("utf-8")).hexdigest()


def test_the_day_the_leaf_stops_being_valid_is_read_from_the_certificate_and_is_the_pinned_one() -> None:
    assert record.leaf_not_after() == datetime.date(2027, 1, 23)
    assert record.pinned()["chain"]["leaf_not_after"] == record.leaf_not_after().isoformat()


def test_the_days_left_are_counted_from_the_day_given() -> None:
    assert record.leaf_days_left(datetime.date(2026, 12, 16)) == 38
    assert record.leaf_days_left(datetime.date(2027, 1, 23)) == 0
    assert record.leaf_days_left(datetime.date(2027, 1, 24)) == -1


def test_a_chain_with_no_certificate_is_refused() -> None:
    with pytest.raises(ValueError):
        record.leaf_not_after(b"not a chain")


def test_the_pinned_file_is_json_the_function_reads_back() -> None:
    assert json.loads(record.PINNED_FILE.read_text(encoding="utf-8"))["format"] == "nimbus-rs-record/1"
