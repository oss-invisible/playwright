"""The log of a lab's server is read up to its last whole record: the end of the file while the server is writing is not a record yet (``read_jsonl``, ``JsonLog``).

No server and no browser: the files are written as the server writes them, one JSON object and its newline.

The probe reads the log of the lab's sites at every visit (``log_mark``, ``quic_reading``) from its own process, while the server, in another process, writes it; a reading that falls between the text of
a record and its newline sees a last line cut short, which is a record still being written and not a defect of the log (in the candidate run 50482067959 the cell ours / proxy-socks5-both-v4 fell with
a ``JSONDecodeError`` on such a line). A whole line that is not JSON stays an error.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

import pytest

import _dualstack_lab as lab

pytestmark = pytest.mark.unit

FIRST: Dict[str, object] = {"seq": 1, "site": "a.example"}
SECOND: Dict[str, object] = {"seq": 2, "site": "b.example"}
THIRD: Dict[str, object] = {"seq": 3, "site": "c.example", "note": "a record with a longer text so that the cut falls inside it"}


def line(record: Dict[str, object]) -> str:
    return json.dumps(record, sort_keys=True) + "\n"


def seen(path: Path) -> List[Dict[str, object]]:
    return lab.read_jsonl(path)


def test_a_log_whose_last_record_is_still_being_written_gives_the_whole_records_before_it(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    cut = line(THIRD)[:20]
    path.write_text(line(FIRST) + line(SECOND) + cut, encoding="utf-8")
    assert seen(path) == [FIRST, SECOND], f"a log with two whole records and the start of a third without its newline ({cut!r}) gave {seen(path)!r}, not the two whole records"


def test_the_record_that_was_being_written_is_seen_whole_by_the_next_reading(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    text = line(THIRD)
    path.write_text(line(FIRST) + line(SECOND) + text[:20], encoding="utf-8")
    assert seen(path) == [FIRST, SECOND], f"the reading in the middle of the third record gave {seen(path)!r}"
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(text[20:])
    assert seen(path) == [FIRST, SECOND, THIRD], f"the reading after the third record was completed with its newline gave {seen(path)!r}, not the three records"


def test_a_log_cut_at_every_byte_of_its_last_record_gives_the_two_whole_records_until_the_newline(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    text = line(THIRD)
    for size in range(len(text)):
        path.write_text(line(FIRST) + line(SECOND) + text[:size], encoding="utf-8")
        assert seen(path) == [FIRST, SECOND], f"a third record cut after {size} of {len(text)} characters gave {seen(path)!r}, not the two whole records"
    path.write_text(line(FIRST) + line(SECOND) + text, encoding="utf-8")
    assert seen(path) == [FIRST, SECOND, THIRD], f"the third record with its newline gave {seen(path)!r}, not the three records"


def test_a_log_that_has_only_the_start_of_its_first_record_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    path.write_text(line(FIRST)[:5], encoding="utf-8")
    assert seen(path) == [], f"a log with only the start of its first record gave {seen(path)!r}, not no record"


def test_a_whole_line_that_is_not_json_is_still_an_error(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    path.write_text(line(FIRST) + "{not json}\n" + line(THIRD), encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        seen(path)


def test_a_whole_last_line_that_is_not_json_is_still_an_error(tmp_path: Path) -> None:
    path = tmp_path / "sites.jsonl"
    path.write_text(line(FIRST) + "{not json}\n", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        seen(path)


def test_a_log_that_is_not_there_has_no_record(tmp_path: Path) -> None:
    assert seen(tmp_path / "missing.jsonl") == [], "a file that does not exist gave records"
