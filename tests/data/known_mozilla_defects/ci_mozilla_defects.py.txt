#!/usr/bin/env python3
"""CI known Mozilla defects - the list of crashes and readings a test may meet and the matcher that reads it (stdlib only, Python >= 3.11).

A crash that comes from a defect of Mozilla's own Firefox (one the stock browser has too) is not fixed by a patch of ours (see the
engine's rule on Mozilla defects); the tests that meet it still have to say so by name and not by a threshold, a skip or a rerun.
That is this file's job. Each repository that judges crashes keeps a list (the core and the wrapper: ci/mozilla-defects.json; the series:
tools/mozilla-defects.json), a JSON array with one row per known defect. The matcher is shared: every repository reads it from the
core's main, so the judge is never the branch being judged (the way scripts/ci_regressions.py is read).

THE RULE, as a question every verdict asks of every crash:

    Does the crash match exactly an entry of ci/mozilla-defects.json (D<n>, bug, signature: process type, thread or frame, exit phase),
    and does the entry hold for the Firefox version of the engine under test?

A row:

    {"id": "D<n>", "bug": "<https://bugzilla.mozilla.org/show_bug.cgi?id=N, or empty until the bug is filed>",
     "firefox": {"from": "<major.minor>", "to": "<major.minor or major.*>"},
     "signature": {"process": "<parent|tab|gpu|rdd|socket|utility|backgroundtask|...>", "phase": "startup|run|exit" or a list of them,
                   "thread": "<thread name, optional>", "frames": ["<top frame>", "..."], "reason": "<optional>"},
     "seen": "<owner>/<repo>/actions/runs/<digits>[/job/<digits>]", "why": "<one line>"}

A row is a crash (`signature`, above), a reading (`reading`, below) or a count (`counted`, further down): exactly one of the three. Every other
field and every rule of the file (unique ids, the bug, `seen`, `why`, the range, a range that must contain the engine) holds for all of them.

A third form, a count (`counted`), is for a difference that no test run meets one case at a time: the retail Firefox has it too, and how often
was counted. A counted row excuses nothing: neither `match` nor `match-reading` reads it, and it has no signature and no reading. It is the
record that the defect is retail's. The `counted` of a row:

    {"leaf": "<the thing read, one line>",
     "retail": [{"times": <how often the retail Firefox hit it>, "of": <the tries>, "run": "<owner>/<repo>/actions/runs/<digits>[/job/<digits>]"}]}

`retail` is a non-empty list; `times` and `of` are whole numbers with 1 <= times <= of: a count of zero is not a count of the defect.

THE RULE OF THE READINGS, as a question every verdict asks of every difference a page can read:

    Does the difference match exactly a reading of ci/mozilla-defects.json (D<n>, bug, leaf, the value read and the other side's value, the
    log lines consecutive on one thread of that launch), and does the entry hold for the Firefox version of the engine under test?

A reading is a difference of VALUE that a page reads (not a crash), excused only when the browser log of that same launch carries the
Mozilla code path that makes it. The `reading` of a row:

    {"leaf": "<the thing read, one line>", "read": <any JSON: the value read when the defect hits>,
     "instead_of": <any JSON: the value the other side reads, different from `read` in canonical JSON>,
     "thread_lines": ["<log line>", "..."]}

`thread_lines` is a non-empty list of log lines that must appear CONSECUTIVE, in this order, on one thread of the launch. The reading
record `R` is the one record a judge builds from its evidence:

    {"leaf": "...", "read": <JSON>, "other": <JSON>, "threads": {"<thread>": ["<log line>", "..."]}}

The thread is the text between the brackets of an MOZ_LOG line (for example `Child 76384: MediaPDecoder #3`) and a log line is the text after
`]: `. EXACT means exactly that: the leaf is equal, `read` equals R's `read` and `instead_of` equals R's `other` (canonical JSON, sort_keys:
1 is not true), and the row's `thread_lines` is a contiguous run, string for string, of the lines of at least ONE thread of R. No regular
expression, no substring, no case folding. A reading excuses ONLY that difference: the same value of another leaf, or the same leaf
without the lines (or with another line between them), stays red. A crash row never matches a reading and a reading row never matches a crash.

    ci_mozilla_defects.py match-reading --file F --engine-version V --reading R.json
        the reading record R against the reading rows of F that hold for V. Exit 0 and one line `MATCHED D<n> (<bug or 'not filed'>): <why>`.
        Exit 1 and `no known defect matches: the difference stays red` with the record printed.

`frames` is optional: an ordered prefix of the top frames of the crashing thread. `reason` is optional: the MOZ_CRASH text, the signal or
the NTSTATUS. A signature must declare `process`, `phase` and at least one of `thread` or `frames`. Ids are unique. `firefox` is the range
of Firefox releases the row was seen on and still holds for, both ends included: `from` is a major.minor, `to` is a major.minor or
`<major>.*` (every minor of that major). The engine under test is a version string such as 159.0 or 159.0.1; only major.minor decides.

The crash record `C` is the one record a judge builds from its evidence:

    {"process": "...", "phase": "...", "thread": "...", "frames": ["<top frame first>", "..."], "reason": "..."}

EXACT means exactly that: every field the row's signature declares is equal to the crash's field (frames: the row's list equals the first
len(row frames) frames of the crash, in order, so a crash with fewer frames than the row misses). No regular expression, no wildcard, no
case folding, no substring. A field the row does not declare is not compared. A row whose range does not contain the engine cannot match.

    ci_mozilla_defects.py check --file F --engine-version V
        the schema of every row (a crash or a reading), every id once, and every row's range contains V. A row whose range does not contain V is RED: the port
        that moved the engine to V re-justifies the row for this version (a new range and a new `seen`) or drops it.
    ci_mozilla_defects.py match --file F --engine-version V --crash C.json
        the crash record C against the rows of F that hold for V. Exit 0 and one line `MATCHED D<n> (<bug or 'not filed'>): <why>`, which
        the caller prints and counts. Exit 1 and `no known defect matches: the crash stays red` with the record printed.

Exit codes: 0 ok (or matched); 1 red (a problem in the file, or no match); 2 the checker cannot run (a file that cannot be read or is
not JSON, a version that is not major.minor[.patch], a crash record that is not a record) - the caller treats 2 as red, never as a pass;
3 usage. Every problem prints one line:

    FAIL <where>: <what>. Fix: <how>. Rule: <the rule, short>

where the line is about a reading (a problem of a row's `reading` field, a reading record that is not a record or has no match, a cannot-run of
`match-reading`) the rule is READING_RULE, and for a crash and for what both forms share (id, bug, range, missing fields, mixed or formless row) it is
SHORT_RULE.

A Python API for the callers in other repositories (they import this file by path, from the core's main): `load(path)`,
`problems(rows, version, name=...)`, `match(rows, version, crash) -> row | None` and
`verdict(rows, version, crashes, measurements_complete) -> (red, lines)`, and for the readings `match_reading(rows, version, reading) ->
row | None` and `verdict_readings(rows, version, readings, name=...) -> (red, lines)`. `load`, the version parsing and a record that is not a
record raise `CannotRun`.

THE VERDICT RULE (`verdict`). A match excuses ONLY the crash itself. The test's own assertions still have to pass, and every measurement
must be present, compared and equal; a crash that cost a measurement (a visit that has no result, a dump that was not written) stays red
as a missing result, even when the defect matched. So the verdict is RED when any crash has no match; RED when `measurements_complete`
is False (even if every crash matched: the line names the defect that matched and says what is missing is the caller's to print); RED
when the file has any problem (including a range that does not contain the engine). Otherwise it is not red and has one line per matched
crash, naming its D<n>. Never a skip, never a threshold, never a rerun.

THE VERDICT OF THE READINGS (`verdict_readings`). Red when the file has any problem, and red when any reading has no match (or is not a
record); never a skip, a threshold or a rerun. A matched reading has one MATCHED line, and at the end one line per matched id, `COUNT D<n>:
<k> case(s)`: several cases of one defect are counted, not red.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

RULE = ("Does the crash match exactly an entry of ci/mozilla-defects.json (D<n>, bug, signature: process type, thread or frame, "
        "exit phase), and does the entry hold for the Firefox version of the engine under test?")
SHORT_RULE = "known Mozilla defect, exact match and range (ci/mozilla-defects.json)"
DEFAULT_NAME = "ci/mozilla-defects.json"

PHASES = ("startup", "run", "exit")
READING_RULE = ("Does the difference match exactly a reading of ci/mozilla-defects.json (D<n>, bug, leaf, the value read and the other "
                "side's value, the log lines consecutive on one thread of that launch), and does the entry hold for the Firefox version of "
                "the engine under test?")
ROW_KEYS = {"id", "bug", "firefox", "seen", "why"}
FORM_KEYS = ("signature", "reading", "counted")
COUNTED_KEYS = {"leaf", "retail"}
COUNT_KEYS = {"times", "of", "run"}
READING_KEYS = {"leaf", "read", "instead_of", "thread_lines"}
READING_RECORD_KEYS = {"leaf", "read", "other", "threads"}
SIGNATURE_KEYS = {"process", "phase", "thread", "frames", "reason"}
CRASH_KEYS = {"process", "phase", "thread", "frames", "reason"}
_ID = re.compile(r"^D\d+$")
_BUG = re.compile(r"^https://bugzilla\.mozilla\.org/show_bug\.cgi\?id=\d+$")
_RUN = re.compile(r"^[\w.-]+/[\w.-]+/actions/runs/\d+(/job/\d+)?$")
_VERSION = re.compile(r"^(\d+)\.(\d+)(\.\d+)*$")
_FROM = re.compile(r"^(\d+)\.(\d+)$")
_TO = re.compile(r"^(\d+)\.(\d+|\*)$")
_ANY_MINOR = 10 ** 9


class CannotRun(Exception):
    """The checker cannot run (exit 2): unreadable file, not JSON, a bad version string or a bad crash record."""


def _line(where: str, what: str, fix: str, rule: str = SHORT_RULE) -> str:
    return "FAIL %s: %s. Fix: %s. Rule: %s" % (where, what, fix, rule)


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\n" not in value


def parse_version(version: object) -> tuple[int, int]:
    """major.minor of an engine version such as 159.0 or 159.0.1; CannotRun for anything else."""
    m = _VERSION.match(version) if isinstance(version, str) else None
    if not m:
        raise CannotRun("the engine version %r is not major.minor[.patch] (such as 159.0 or 159.0.1)" % (version,))
    return int(m.group(1)), int(m.group(2))


def load(path: "str | Path") -> list:
    """The rows of a defects file; CannotRun when it cannot be read or is not JSON. Not being an array is a schema problem, not here."""
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise CannotRun("the file %s cannot be read (%s)" % (path, exc)) from exc
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise CannotRun("the file %s is not JSON (%s)" % (path, exc)) from exc


def _range(row: object) -> "tuple[tuple[int, int], tuple[int, int]] | None":
    """((from major, minor), (to major, minor or _ANY_MINOR)) of a well-formed range, else None."""
    rng = row.get("firefox") if isinstance(row, dict) else None
    if not isinstance(rng, dict):
        return None
    lo, hi = rng.get("from"), rng.get("to")
    ml = _FROM.match(lo) if isinstance(lo, str) else None
    mh = _TO.match(hi) if isinstance(hi, str) else None
    if not ml or not mh:
        return None
    low = (int(ml.group(1)), int(ml.group(2)))
    high = (int(mh.group(1)), _ANY_MINOR if mh.group(2) == "*" else int(mh.group(2)))
    return (low, high) if low <= high else None


def _where(name: str, row: object, index: int) -> str:
    rid = row.get("id") if isinstance(row, dict) else None
    if isinstance(rid, str) and _ID.match(rid):
        return "%s row %s" % (name, rid)
    return "%s row #%d" % (name, index)


def _row_problems(row: object, where: str) -> list[str]:
    if not isinstance(row, dict):
        return [_line(where, "the row is not an object", "write the row as a JSON object with the fields of the format")]
    out: list[str] = []
    for key in sorted(set(row) - ROW_KEYS - set(FORM_KEYS)):
        out.append(_line(where, "unknown field %r" % key,
                         "remove it; the format has only %s" % ", ".join(sorted(ROW_KEYS) + list(FORM_KEYS))))
    for key in sorted(ROW_KEYS - set(row)):
        out.append(_line(where, "field %r is missing" % key, "add it (`bug` may be an empty string until the bug is filed)"))
    if "signature" in row and "reading" in row:
        out.append(_line(where, "a row is a crash (signature) or a reading (reading), never both",
                         "split it in two rows, one with its own D<n> for the crash and one for the reading"))
    elif "counted" in row and ("signature" in row or "reading" in row):
        out.append(_line(where, "a counted row has no signature and no reading: a count excuses nothing",
                         "split it in two rows, each with its own D<n>"))
    elif not set(FORM_KEYS) & set(row):
        out.append(_line(where, "field 'signature' is missing: a row is a crash (signature) or a reading (reading)",
                         "add the signature of the crash or the reading of the difference"))
    if "id" in row and not (isinstance(row["id"], str) and _ID.match(row["id"])):
        out.append(_line(where, "field 'id' is not D<n> (%r)" % (row["id"],), "write it as D followed by digits, such as D31"))
    if "bug" in row and not (row["bug"] == "" or (isinstance(row["bug"], str) and _BUG.match(row["bug"]))):
        out.append(_line(where, "field 'bug' is neither empty nor a Bugzilla URL (%r)" % (row["bug"],),
                         "write https://bugzilla.mozilla.org/show_bug.cgi?id=<digits>, or an empty string until the bug is filed"))
    if "seen" in row and not (isinstance(row["seen"], str) and _RUN.match(row["seen"])):
        out.append(_line(where, "field 'seen' is not a run (%r)" % (row["seen"],),
                         "write <owner>/<repo>/actions/runs/<digits>[/job/<digits>]"))
    if "why" in row and not _text(row["why"]):
        out.append(_line(where, "field 'why' is empty or not one line", "write why this crash is Mozilla's in one line"))
    if "firefox" in row and _range(row) is None:
        out.append(_line(where, "field 'firefox' is not {\"from\": \"<major.minor>\", \"to\": \"<major.minor or major.*>\"} with from <= to (%r)"
                         % (row["firefox"],), "write the range of Firefox releases, both ends included, such as 159.0 to 159.*"))
    if "signature" in row:
        out.extend(_signature_problems(row["signature"], where))
    if "reading" in row:
        out.extend(_reading_problems(row["reading"], where))
    if "counted" in row:
        out.extend(_counted_problems(row["counted"], where))
    return out


def _count_ok(count: object) -> bool:
    """One count of the retail Firefox: the defect hit `times` of `of` tries in the run."""
    return (isinstance(count, dict) and set(count) == COUNT_KEYS and type(count["times"]) is int and type(count["of"]) is int
            and 1 <= count["times"] <= count["of"] and isinstance(count["run"], str) and bool(_RUN.match(count["run"])))


def _counted_problems(counted: object, where: str) -> list[str]:
    if not isinstance(counted, dict) or set(counted) != COUNTED_KEYS:
        return [_line(where, "field 'counted' is not an object with %s and no other field" % " and ".join(sorted(COUNTED_KEYS)),
                      "write {\"leaf\": ..., \"retail\": [{\"times\": ..., \"of\": ..., \"run\": ...}]}")]
    out: list[str] = []
    if not _text(counted["leaf"]):
        out.append(_line(where, "counted field 'leaf' is empty or not one line", "write the thing a page reads"))
    retail = counted["retail"]
    if not (isinstance(retail, list) and retail and all(_count_ok(count) for count in retail)):
        out.append(_line(where, "counted field 'retail' is not a non-empty list of {times, of, run} with 1 <= times <= of (%r)" % (retail,),
                         "write what the retail Firefox did in each run: times of of, and the run as <owner>/<repo>/actions/runs/<digits>"))
    return out


def _canon(value: object) -> "str | None":
    """The canonical JSON of a value (sorted keys, so 1 is not true and 1 is not 1.0); None when it is not JSON."""
    try:
        return json.dumps(value, sort_keys=True)
    except (TypeError, ValueError):
        return None


def _lines_ok(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all(_text(v) for v in value)


def _reading_problems(rd: object, where: str) -> list[str]:
    if not isinstance(rd, dict):
        return [_line(where, "field 'reading' is not an object",
                      "write {\"leaf\": ..., \"read\": ..., \"instead_of\": ..., \"thread_lines\": [...]}", READING_RULE)]
    out: list[str] = []
    for key in sorted(set(rd) - READING_KEYS):
        out.append(_line(where, "unknown reading field %r" % key, "remove it; a reading has only %s" % ", ".join(sorted(READING_KEYS)), READING_RULE))
    for key in sorted(READING_KEYS - set(rd)):
        out.append(_line(where, "reading field %r is missing" % key, "declare it: a reading names the leaf, both values and the log lines", READING_RULE))
    if "leaf" in rd and not _text(rd["leaf"]):
        out.append(_line(where, "reading field 'leaf' is empty or not one line", "write the thing a page reads, such as a preference or a property", READING_RULE))
    if "thread_lines" in rd and not _lines_ok(rd["thread_lines"]):
        out.append(_line(where, "reading field 'thread_lines' is not a non-empty list of one-line texts",
                         "write the log lines that must be consecutive on one thread, in order, one string each", READING_RULE))
    canon = {key: _canon(rd[key]) for key in ("read", "instead_of") if key in rd}
    for key, text in canon.items():
        if text is None:
            out.append(_line(where, "reading field %r is not a JSON value" % key, "write the value as JSON", READING_RULE))
    if len(canon) == 2 and None not in canon.values() and canon["read"] == canon["instead_of"]:
        out.append(_line(where, "reading fields 'read' and 'instead_of' are the same JSON value",
                         "a reading is a difference: write the two different values the two sides read", READING_RULE))
    return out


def _signature_problems(sig: object, where: str) -> list[str]:
    if not isinstance(sig, dict):
        return [_line(where, "field 'signature' is not an object", "write {\"process\": ..., \"phase\": ..., \"thread\": ... or \"frames\": ...}")]
    out: list[str] = []
    for key in sorted(set(sig) - SIGNATURE_KEYS):
        out.append(_line(where, "unknown signature field %r" % key,
                         "remove it; a signature has only %s" % ", ".join(sorted(SIGNATURE_KEYS))))
    for key in ("process", "phase"):
        if key not in sig:
            out.append(_line(where, "signature field %r is missing" % key, "declare it: a signature names the process type and the phase"))
    if "thread" not in sig and "frames" not in sig:
        out.append(_line(where, "the signature declares neither 'thread' nor 'frames'",
                         "declare the crashing thread's name or the top frames (an ordered prefix): the process and the phase alone match too much"))
    if "process" in sig and not _text(sig["process"]):
        out.append(_line(where, "signature field 'process' is empty or not one line", "write the process type, such as parent or gpu"))
    if "phase" in sig and not _phase_ok(sig["phase"]):
        out.append(_line(where, "signature field 'phase' is %r" % (sig["phase"],),
                         "use one of %s, or a list of two or more of them with no repeat (a process that ends by itself, such as a background task, "
                         "can die at its own exit while the browser is in any phase)" % ", ".join(PHASES)))
    for key in ("thread", "reason"):
        if key in sig and not _text(sig[key]):
            out.append(_line(where, "signature field %r is empty or not one line" % key, "write the exact text, or remove the field"))
    if "frames" in sig and not (isinstance(sig["frames"], list) and sig["frames"] and all(_text(f) for f in sig["frames"])):
        out.append(_line(where, "signature field 'frames' is not a non-empty list of frame names",
                         "write the top frames of the crashing thread, top first, one string each"))
    return out


def problems(rows: object, version: str, name: str = DEFAULT_NAME) -> list[str]:
    """Every problem of the file for the engine `version`: schema, duplicate ids, and a range that does not contain the engine."""
    ver = parse_version(version)
    if not isinstance(rows, list):
        return [_line(name, "the file is not a JSON array of rows", "write the file as an array, [] when no defect is known")]
    out: list[str] = []
    seen_ids: dict[str, int] = {}
    for index, row in enumerate(rows):
        where = _where(name, row, index)
        out.extend(_row_problems(row, where))
        rid = row.get("id") if isinstance(row, dict) else None
        if isinstance(rid, str) and _ID.match(rid):
            if rid in seen_ids:
                out.append(_line(where, "the id %s is also row #%d" % (rid, seen_ids[rid]),
                                 "give every defect its own D<n>; one row per defect"))
            else:
                seen_ids[rid] = index
        rng = _range(row)
        if rng is not None and not rng[0] <= ver <= rng[1]:
            out.append(_line(where, "its range %s to %s does not contain the engine under test (%s)"
                             % (row["firefox"]["from"], row["firefox"]["to"], version),
                             "the port re-justifies the row for this version (a new range and a new `seen`) or drops it"))
    return out


def _crash_problem(crash: object) -> "str | None":
    if not isinstance(crash, dict):
        return "the crash record is not an object"
    extra = sorted(set(crash) - CRASH_KEYS)
    if extra:
        return "the crash record has unknown fields %s" % ", ".join(extra)
    for key in ("process", "phase"):
        if not isinstance(crash.get(key), str):
            return "the crash record has no string %r" % key
    for key in ("thread", "reason"):
        if key in crash and not isinstance(crash[key], str):
            return "the crash record field %r is not a string" % key
    frames = crash.get("frames", [])
    if not (isinstance(frames, list) and all(isinstance(f, str) for f in frames)):
        return "the crash record field 'frames' is not a list of strings"
    return None


def _phase_ok(phase: object) -> bool:
    """A phase of a signature: one of PHASES, or a list of two or more distinct ones."""
    if isinstance(phase, str):
        return phase in PHASES
    return isinstance(phase, list) and len(phase) >= 2 and len(set(phase)) == len(phase) and all(isinstance(p, str) and p in PHASES for p in phase)


def _equal(row: dict, crash: dict) -> bool:
    sig = row["signature"]
    for key in ("process", "thread", "reason"):
        if key in sig and sig[key] != crash.get(key):
            return False
    phases = sig["phase"] if isinstance(sig["phase"], list) else [sig["phase"]]
    if crash.get("phase") not in phases:
        return False
    if "frames" in sig:
        frames = crash.get("frames", [])
        if frames[:len(sig["frames"])] != sig["frames"]:
            return False
    return True


def match(rows: object, version: str, crash: object) -> "dict | None":
    """The first row that holds for `version` and whose signature equals the crash field by field; None otherwise. CannotRun on a bad record."""
    ver = parse_version(version)
    bad = _crash_problem(crash)
    if bad:
        raise CannotRun(bad)
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or _row_problems(row, "x") or "signature" not in row:
            continue  # a malformed row never matches (`problems` is what says so), and a reading row is never a crash
        rng = _range(row)
        if rng is None or not rng[0] <= ver <= rng[1]:
            continue
        if _equal(row, crash):
            return row
    return None


def _reading_record_problem(reading: object) -> "str | None":
    if not isinstance(reading, dict):
        return "the reading record is not an object"
    for key in sorted(set(reading) - READING_RECORD_KEYS):
        return "the reading record has unknown field %r" % key
    for key in sorted(READING_RECORD_KEYS - set(reading)):
        return "the reading record has no field %r" % key
    if not isinstance(reading["leaf"], str):
        return "the reading record field 'leaf' is not a string"
    for key in ("read", "other"):
        if _canon(reading[key]) is None:
            return "the reading record field %r is not a JSON value" % key
    threads = reading["threads"]
    if not isinstance(threads, dict):
        return "the reading record field 'threads' is not an object"
    for thread, lines in threads.items():
        if not (isinstance(thread, str) and thread):
            return "the reading record has a thread whose name is not a non-empty string"
        if not (isinstance(lines, list) and all(isinstance(line, str) for line in lines)):
            return "the reading record thread %r is not a list of strings" % thread
    return None


def _contiguous(lines: list, wanted: list) -> bool:
    size = len(wanted)
    return any(lines[i:i + size] == wanted for i in range(len(lines) - size + 1))


def match_reading(rows: object, version: str, reading: object) -> "dict | None":
    """The first reading row that holds for `version` and equals the record: same leaf, same `read` and `instead_of` (canonical JSON), and its
    `thread_lines` a contiguous run, string for string, of the lines of at least one thread. None otherwise. CannotRun on a bad record."""
    ver = parse_version(version)
    bad = _reading_record_problem(reading)
    if bad:
        raise CannotRun(bad)
    if not isinstance(rows, list):
        return None
    for row in rows:
        if not isinstance(row, dict) or _row_problems(row, "x") or "reading" not in row:
            continue  # a malformed row never matches, and a crash row is never a reading
        rng = _range(row)
        if rng is None or not rng[0] <= ver <= rng[1]:
            continue
        rd = row["reading"]
        if rd["leaf"] != reading["leaf"] or _canon(rd["read"]) != _canon(reading["read"]) or _canon(rd["instead_of"]) != _canon(reading["other"]):
            continue
        if any(_contiguous(lines, rd["thread_lines"]) for lines in reading["threads"].values()):
            return row
    return None


def _matched_line(row: dict) -> str:
    return "MATCHED %s (%s): %s" % (row["id"], row["bug"] or "not filed", row["why"])


def verdict(rows: object, version: str, crashes: list, measurements_complete: bool,
            name: str = DEFAULT_NAME) -> "tuple[bool, list[str]]":
    """(red, lines) of a test that met `crashes` (the crash records it found, possibly none).

    A match excuses only the crash itself. Red when any crash has no match; red when `measurements_complete` is False even if every crash
    matched; red when the file has any problem. Otherwise not red, with one MATCHED line per matched crash. No skip, no threshold, no rerun."""
    lines = problems(rows, version, name)
    red = bool(lines)
    matched: list[dict] = []
    for index, crash in enumerate(crashes):
        where = "crash #%d" % index
        try:
            row = match(rows, version, crash)
        except CannotRun as exc:
            lines.append(_line(where, "%s" % exc, "build the record {process, phase, thread, frames, reason} from the crash evidence"))
            red = True
            continue
        if row is None:
            lines.append(_line(where, "no known defect matches: the crash stays red (%s)" % json.dumps(crash, sort_keys=True),
                               "fix the product, or declare the crash as a Mozilla defect with its bug and an exact signature in %s" % name))
            red = True
        else:
            matched.append(row)
            lines.append(_matched_line(row))
    if not measurements_complete:
        red = True
        names = ", ".join(r["id"] for r in matched)
        what = ("the crash matched %s, which excuses the crash only, and a measurement is missing" % names
                if matched else "a measurement is missing")
        lines.append(_line("measurements", what,
                           "a missing result stays red: the test's own assertions and every measurement must still pass; the caller "
                           "prints which measurement is missing"))
    return red, lines


def _reading_summary(reading: dict) -> str:
    """The record without the log, plus how many lines each thread has."""
    kept = {key: reading[key] for key in ("leaf", "read", "other")}
    kept["thread_line_counts"] = {thread: len(lines) for thread, lines in reading["threads"].items()}
    return json.dumps(kept, sort_keys=True)


def verdict_readings(rows: object, version: str, readings: list, name: str = DEFAULT_NAME) -> "tuple[bool, list[str]]":
    """(red, lines) of a test that met `readings` (the reading records it measured, possibly none).

    Red when the file has any problem and red when any reading has no match (a reading that is not a record included). A matched reading has
    one MATCHED line; at the end one `COUNT D<n>: <k> case(s)` line per matched id. No skip, no threshold, no rerun."""
    lines = problems(rows, version, name)
    red = bool(lines)
    counts: dict[str, int] = {}
    for index, reading in enumerate(readings):
        where = "reading #%d" % index
        try:
            row = match_reading(rows, version, reading)
        except CannotRun as exc:
            lines.append(_line(where, "%s" % exc, "build the record {leaf, read, other, threads} from the measurement and the browser log", READING_RULE))
            red = True
            continue
        if row is None:
            lines.append(_line(where, "no known defect matches: the difference stays red (%s)" % _reading_summary(reading),
                               "fix the product, or declare the difference as a Mozilla defect with its bug, its values and its log lines in %s" % name,
                               READING_RULE))
            red = True
        else:
            counts[row["id"]] = counts.get(row["id"], 0) + 1
            lines.append(_matched_line(row))
    for rid, count in counts.items():
        lines.append("COUNT %s: %d case(s)" % (rid, count))
    return red, lines


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # usage is exit 3, as the rule of exit codes says
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise SystemExit(3)


def _build_parser() -> argparse.ArgumentParser:
    ap = _Parser(prog="ci_mozilla_defects.py", description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="mode", required=True, parser_class=_Parser)
    for mode in ("check", "match", "match-reading"):
        p = sub.add_parser(mode)
        p.add_argument("--file", required=True)
        p.add_argument("--engine-version", required=True)
        if mode == "match":
            p.add_argument("--crash", required=True)
        if mode == "match-reading":
            p.add_argument("--reading", required=True)
    return ap


def main(argv: "list[str] | None" = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        rows = load(args.file)
        version = args.engine_version
        parse_version(version)
        found = problems(rows, version, str(args.file))
        if args.mode == "check":
            for line in found:
                print(line)
            if found:
                return 1
            print("OK ci_mozilla_defects check: %d known defect(s), every range contains the engine %s" % (len(rows), version))
            return 0
        what = "reading" if args.mode == "match-reading" else "crash"
        path = args.reading if args.mode == "match-reading" else args.crash
        try:
            record = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise CannotRun("the %s record %s cannot be read as JSON (%s)" % (what, path, exc)) from exc
        matcher = match_reading if what == "reading" else match
        row = matcher(rows, version, record) if not found else None
        for line in found:
            print(line)
        if row is None:
            print("no known defect matches: the %s stays red" % ("difference" if what == "reading" else "crash"))
            print(json.dumps(record, sort_keys=True))
            return 1
        print(_matched_line(row))
        return 0
    except CannotRun as exc:
        print(_line("ci_mozilla_defects", "cannot run: %s" % exc,
                    "give a readable JSON file, an engine version such as 159.0 and a crash or reading record",
                    READING_RULE if getattr(args, "mode", "") == "match-reading" else SHORT_RULE))
        return 2


if __name__ == "__main__":
    sys.exit(main())
