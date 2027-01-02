"""The record of Nimbus the dual-stack lab serves (``tests/data/nimbus_rs``, ``_nimbus_record.py``) is the one that was pinned: every byte, and the day its signature stops verifying is known and the suite is red from 14 days before it."""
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

#: What the reading of 2027-01-02 says of the files (the sha256 of the whole bodies and of the chain), written here once more so that a change of PINNED.json and of a file together does not pass.
BODY_SHA = {"nimbus-desktop-experiments": "368af109f612833d80868e70b7c262115a3144c55ff5465d7ac48894fe2577ee", "nimbus-secure-experiments": "d8b806c060d6d00c1c546766b54cf1642ff99f8b0c06c6cc5afd28aced616ed4"}
TIMESTAMP = {"nimbus-desktop-experiments": 1798743924231, "nimbus-secure-experiments": 1797523665338}
CHAIN_SHA = "cd808ef2559d03b84e8e81e8d345ebba1eadf964f09d3a5a435186096ea96640"


def test_the_files_are_the_pinned_bytes() -> None:
    assert record.problems() == []


def test_the_pinned_numbers_are_those_of_the_record_that_was_read() -> None:
    pin = record.pinned()
    assert {c: pin["collections"][c]["sha256"] for c in record.COLLECTIONS} == BODY_SHA
    assert {c: pin["collections"][c]["timestamp"] for c in record.COLLECTIONS} == TIMESTAMP
    assert pin["chain"]["sha256"] == CHAIN_SHA and pin["chain"]["bytes"] == 5303 and pin["chain"]["certificates"] == 3
    assert {c: pin["collections"][c]["records"] for c in record.COLLECTIONS} == {"nimbus-desktop-experiments": 309, "nimbus-secure-experiments": 18}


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
    assert record.leaf_not_after() == datetime.date(2027, 2, 12)
    assert record.pinned()["chain"]["leaf_not_after"] == record.leaf_not_after().isoformat()


def test_the_days_left_are_counted_from_the_day_given() -> None:
    assert record.leaf_days_left(datetime.date(2027, 1, 2)) == 41
    assert record.leaf_days_left(datetime.date(2027, 2, 12)) == 0
    assert record.leaf_days_left(datetime.date(2027, 2, 13)) == -1


def test_a_chain_with_no_certificate_is_refused() -> None:
    with pytest.raises(ValueError):
        record.leaf_not_after(b"not a chain")


def test_the_pinned_file_is_json_the_function_reads_back() -> None:
    assert json.loads(record.PINNED_FILE.read_text(encoding="utf-8"))["format"] == "nimbus-rs-record/1"


def test_the_pinned_record_has_more_than_14_days_before_its_signature_stops_verifying() -> None:
    """Red from 14 days before the day the leaf stops being valid (2027-02-12): the message says how the record is pinned again."""
    assert record.expiry_problem() is None, record.expiry_problem()


def test_the_day_that_is_15_days_before_is_green_and_the_14th_is_red() -> None:
    assert record.REFIX_DAYS == 14
    assert record.expiry_problem(datetime.date(2027, 1, 28)) is None
    found = record.expiry_problem(datetime.date(2027, 1, 29))
    assert found is not None and "has 14 days left" in found, found


def test_the_message_names_the_script_and_where_the_new_sha256_go() -> None:
    found = record.expiry_problem(datetime.date(2027, 2, 9))
    assert found is not None
    assert "scripts/pin_nimbus_record.py" in found and "PINNED.json" in found and "sha256" in found and "2027-02-12" in found, found


def test_a_leaf_that_has_stopped_being_valid_is_red_and_says_so() -> None:
    found = record.expiry_problem(datetime.date(2027, 2, 14))
    assert found is not None and "stopped being valid 2 days ago" in found, found


def test_the_script_that_pins_the_record_again_writes_the_pinned_file_that_is_in_the_repository() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import pin_nimbus_record as script

    bodies = {c: record.changeset_bytes(c) for c in record.COLLECTIONS}
    assert script.build_pinned(bodies, record.chain_bytes(), record.pinned()["read_date"]) == record.pinned()
