"""The judge of the two looks: what several machines read of a page on several browsers, as equal, in doubt or red.

    python scripts/ci_two_looks.py first   --config ci/two-looks.json --readings DIR [--branch ci/two-looks.json]
    python scripts/ci_two_looks.py verdict --config ci/two-looks.json --readings DIR [--branch ci/two-looks.json]

``DIR`` holds the files the measuring test writes, one per machine (``tests/test_the_times_of_a_long_page_e2e.py``): the loads of each browser, each with its readings. A CASE is a system and an
arm of the page (``linux/same-page``). The config names, for each case and each reading, what the CANDIDATE is compared with (the REFERENCES ``published``, ``retail`` and ``bare``), and for each how the
candidate is expected to follow it (``fixed`` ms plus ``share`` of the reference), the NOISE between machines, the MARGIN of an identical copy, the run that ESTIMATED them and the runs, others than
that one, the choice of ``fixed`` and ``share`` was VERIFIED against. All is judged on the machine that read it: a reading of a browser there is the mean of the middle half of its loads, and the deviation of a machine is the
candidate over the expected one, ``fixed + share x reference``, minus 1 (with ``"kind": "ms"``, the candidate minus the expected one, in ms: for a reading that is 0 on both). The deviation judged is
the mean of the machines'.

``fixed`` is 0 where the candidate is a share of the reference on every machine; it is over 0 where part of a time does not grow with the speed of the machine, so that a slow one and a fast one
read the same deviation.

A deviation against ``published`` counts when the candidate is SLOWER; against ``retail``, whose expected value is what is declared to differ, in either direction: grown, or gone.

AGAINST ITS OWN ENGINE. ``bare`` is the engine of the candidate started without the client, with the preferences and the environment the client gives it: what stands between the two is what our
client costs a page, declared as nothing (``share`` 1, ``fixed`` 0). It is read on the long page alone: the small pages of the new window have none, and there retail counts on both systems. It counts, in either direction, on Linux, in a round whose engine, the first number of the candidate's core on every record, is
``bare_from_engine`` of the file of main or newer. There it takes the place of retail, which is not part of the verdict: a retail Linux draws on another clock of the frames than an engine
that draws as on Windows, so what stands between them is not what the client costs. On Windows retail judges and the engine alone does not: the reading is printed, to say whose a cost is, and it
gives no red and takes no equal away. No site has our engine without the client to compare with, so a page cannot read what stands between the two; what it can read is what stands from retail. In a
round of an older engine the reading is printed on both systems and gives no verdict. A round whose records do not name one engine is red. The file of a branch says nothing about this reference.

TWO TIMES ARE EQUAL WITHIN THE MARGIN OR UNDER A STEP OF THE PAGE'S CLOCK. A page reads these times in steps of 1 ms (``STEP_MS``), so there is nothing for it to read in a difference smaller than
that: whatever its share of the time, the candidate and what is expected of it are equal when they stand by less than a step on the mean of the machines. The rule is one for every time, also for one a
cross-origin isolated page reads in finer steps (the page of a thousand nodes): under 1 ms or under the margin, two times are equal. ``told_apart`` is the one place of the rule: the tests that compare
two times with a margin ask it too. A whole time beside retail Firefox has a wider rule of its own, the next paragraph.

A WHOLE TIME BESIDE RETAIL IS EQUAL AT ``RETAIL_MS`` OR ``RETAIL_SHARE``. Against retail Firefox no page can tell what a visitor's own machine adds to a whole time, and no anti-bot looks at the millisecond:
two whole times are equal when they are at most 10 ms apart or at most 10% apart, the two limits included (compared rounded to 9 decimals). A whole time is one read against ``retail`` or ``retail-raw``, not
of ``kind`` ms, and not one of ``PIECES``, the pieces a page repeats as often as it wants. For it the limit never goes under 10% and the difference has to be over 10 ms; the margin and the noise of the file
widen it when they are larger. EQUAL asks the same beside retail. Nothing else moves: the published package, the engine without the client, the identical copy and the pieces stay at their margin and the
step of 1 ms, and so do the judges with a file of their own (the response bodies, tracking, a frame of another site, the start of a video): stricter than this rule, on purpose.

AGAINST RETAIL, WHAT THE RUN AND THE MACHINE ADD IS TAKEN AWAY. The published package reads the same page on the same machine in the same minutes. What it stands there from what was declared of
it is not the change: the run as a whole stands apart from the run that estimated the numbers, by the same amount on all its machines, so more machines do not average it out. So the deviation
against ``retail`` is the candidate over its expected value, DIVIDED by the published package over ITS expected value, minus 1 (an entry of ``kind`` ms is not divided). The candidate is expected
as the file of main says, or of the branch where it tightens. The published package is expected as the file said WHEN IT WAS PUBLISHED: ``ci/two-looks.json`` at the tag ``v<version>`` of the
version the records name. A reading of ``NOT_NETTED`` is judged as it reads, the candidate over its expected value: the published package 79.67.0 itself stands from retail there, and
netting by it would let the same pass in the candidate. So a difference a change closed on main and no package has yet reads 0, and so does one main has since declared larger. 79.67.0 was published before the file
(``BEFORE_THE_FILE``). A record with no version, or a tag that is neither here nor given by origin: red. A reading that file declared nothing of is expected as the candidate is, and a line says so.
When the published package itself stands from what was declared of it by more than the margin, a line says by how much; that is no red, and no line is printed for ``NOT_NETTED``.

A COMPARISON THAT IS PRINTED. An entry against ``retail`` with ``printed`` gives no verdict, on no look and on no line: the round prints how far the candidate stands, why (``why``), the run that
showed it (``run``) and the reading judged against retail in its place (``instead``). For a time that reads what is not the engine: the same text measured with other fonts. The comparison with the
published package is judged as before. Only retail is printed, only with all three said, and only beside another reading of the same case that retail judges; the file of main says it, never the
file of a branch.

ON THE LINE OF A RELEASE (the workflow says it, ``LINE_OF_A_RELEASE`` is ``true``) the netted row is not enough: the package of the release is about to be published, and a declared difference that is
no longer true passes there, since the published package carries the same. So there an entry against ``retail`` with ``between_runs`` is judged a second time as it reads (``retail-raw``: the
candidate over its expected value, minus 1, either direction, nothing taken away), in doubt beyond the larger of ``doubt`` x sqrt(between_runs^2 + noise^2 / machines) and the margin, red the same
way with ``red``. ``between_runs`` is how far the mean of a run stands from one run to the next: over the runs of ``between_runs_from``, the sample deviation of the mean of the published package
over what is declared of it (the same binary in every run, so what moves is the run; the run that estimated the numbers reads 0 by construction), rounded up to 0.001, with the noise of the
machines not taken off it. In any other round the row does not exist. The declared differences are the ones this round reads:
stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers

EQUAL, what closes a defect, is another question than red, with its own numbers. Red wants the certainty of a difference, so a true 7% may stay green; equal wants the certainty that there is none:
the candidate beside retail AS THEY READ (no share declared, nothing netted; on Linux beside ``bare`` in a round that counts it) stands under ``EQUAL_SHARE`` or under a step of the page's clock (beside retail a whole time:
at most ``RETAIL_SHARE`` or ``RETAIL_MS``), on the mean of the machines. On the machines of the first look alone the whole 95% interval of that mean has to be under it for yes; when the whole interval is over it the answer is no at once; a
case with a reading in between takes the second look, which says it on the mean of all its machines. It changes no outcome of a round, but the second look it asks for is checked as any other.

FIRST LOOK, ``copies`` machines per case: a reading is in doubt when its deviation is beyond the larger of ``doubt`` x noise / sqrt(copies) and the margin. ``first`` writes the machines of the
second look (``more`` of each case with a doubt, or with a reading the first look can say neither equal nor apart) as ``more=`` on ``GITHUB_OUTPUT``. In doubt, red, or a
broken bench is only ever two times a step or more apart. SECOND LOOK, on those machines, with the published package a second time (``published_bis``): ``verdict`` judges
each reading in doubt on all the machines, red beyond the larger of ``red`` x noise / sqrt(copies + more) and the margin; and if the second copy stands from the first one by more than the margin on
the mean of the machines of the second look, the bench is broken and nothing it read can be trusted: red.

THE ENGINE OF THE CORE AND THE BINARY THAT READ. The engine of a round decides which readings count, so it is asked of the binary too: each record names the version of the candidate's
``application.ini`` (``binary``), which is Firefox's and not the engine's, and ``firefox_of_engine`` of the file of main says which Firefox each engine a number counts from is built from. On every
machine the engine of the core and the Firefox of the binary stand on the same side of each of them; a record with no version of the binary, or an engine with no Firefox said for it: red.

A READING THAT CAME WITH AN ENGINE. The numbers of main are read by the rounds of every branch, and a reading can be of a test that only the line of the next engine has: ``readings_from_engine`` of the
file of main names it with that engine. In a round of an older one it is not asked for and gives no verdict, a line says so for each case that has it, and its testcase of the junit is skipped. From
that engine on it is judged as any other, so a machine that did not read it is red. The file of a branch cannot move the engine.

A ROUND MAY ONLY TIGHTEN. ``--config`` is the file of main, so that a branch does not judge itself; a change that closes a difference would then be red by the numbers it replaces. With ``--branch``,
the file of the commit, an entry against ``retail`` takes its ``share`` and ``fixed`` from there when they declare less of a difference: same ``kind``, ``noise`` and ``margin``, and on every
machine of the first look an expected value between what retail reads there and the one main expects (never a difference on the other side). Every other difference of that file is ignored.

A round that COULD NOT SEE a declared difference disappear says so: for an entry against ``retail`` that declares one, when a candidate that read what retail reads on the machines of the first
look would stand within the limit of the verdict (a slow machine under an entry with ``fixed``, or a difference smaller than the margin) or under a step from it (at most ``RETAIL_MS`` for a whole time). That line is no red and changes no outcome.

THE JUNIT. With ``--junit <folder>``, ``verdict`` writes ``<folder>/result-two-looks-<system>/two-looks.xml``: a testcase per case and reading, under the node of the reading test with the case as
parameter, the reading in its property ``reading``. It fails when a reference of the reading is red, when one that the file of main or of the commit declares was not judged (main does not have it
yet, or a machine is not there): a reading nobody judged is not a pass. A ``red:`` line about one reading of one case (the bench broken on it, a value of it missing or with no ratio) fails that
testcase and no other; any other ``red:`` line is about the round (a machine missing, read twice or not asked for, a file that is no reading, a version nobody can name) and fails every testcase.
The exit code is the same with or without it.

A reading whose comparison with retail is printed says it on its testcase, green or not (the property ``retail_printed``, with the reason, the run and the reading judged instead).
Each testcase says how many machines read its case in each look (the properties ``first_look_machines`` and ``second_look_machines``), and each reading judged says what EQUAL asks: ``equal``
(yes or no; no on a round with a ``red:`` line about itself, and on a reading with one of its own), ``deviation`` (the mean, in percent), ``deviation_ms`` (the mean difference) and ``machines`` (on how many).

A margin over ``EQUAL_SHARE`` is kept only where it is the step of the clock itself: ``longest_gap`` of the new window on Windows, 0.06, because on a gap of 17 ms 5.9% is 1 ms.

A machine that is missing, read twice or not asked for, a browser with fewer loads than ``rounds``, a reading that is not a number: red. Nothing is printed but the entries taken from the branch,
equal, doubt, red, the differences the round could not see disappear, the two lines of AGAINST RETAIL, the line that says the round is the one of a release, the readings against its own engine that
a round only reads and what is missing. Only a red reading says more on its line: how far it stands from the expected value, the limit it passed,
the rule and what to do.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree

#: The reading test. A testcase of ``--junit`` carries its node, the case as parameter, so that a row of the registry names it.
MEASURED = "tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers"
CANDIDATE = "candidate"
COPY = "published_bis"
#: The candidate's engine started without the client, with the client's preferences and environment (the module's AGAINST ITS OWN ENGINE).
BARE = "bare"
REFERENCES = ("published", "retail", BARE)
#: What an entry of the config can say of a reading against a reference; the last two are of a share against retail (the module's ON THE LINE OF A RELEASE).
FIELDS = ("kind", "share", "fixed", "noise", "margin", "estimated", "verified", "between_runs", "between_runs_from", "printed")
#: What the workflow sets to ``true`` on the line of a release, and the row that judges retail there as it reads.
LINE = "LINE_OF_A_RELEASE"
#: The key of the config that names the readings which count from an engine, each with it.
SINCE = "readings_from_engine"
#: The key of the config that says, for each engine a number counts from, the Firefox it is built from: what the version of a binary is compared with.
FIREFOX = "firefox_of_engine"
RAW = "retail-raw"
#: The readings the published package is never taken away from (the module's AGAINST RETAIL).
NOT_NETTED = ("scripts_load", "scripts_load_listening", "nodes_made", "nodes_layout", "stroke_new", "stroke_same",
              "still_nodes_made", "still_nodes_layout", "still_script", "still_system_nodes_layout", "frame_dom_content_loaded", "frame_load")
#: One step of the clock a page reads a time with, in ms: ``privacy.resistFingerprinting.reduceTimerPrecision.microseconds`` is 1000 (modules/libpref/init/StaticPrefList.yaml), and a page that
#: does not resist fingerprinting is clamped to it (``TimerResolution``, toolkit/components/resistfingerprinting/nsRFPService.cpp).
STEP_MS = 1.0
#: Under this share of the reference, or under a step of the page's clock, two times are EQUAL, which is what closes a defect (the module's EQUAL).
EQUAL_SHARE = 0.05
#: Against retail Firefox two WHOLE times are equal when they are at most this far apart, in ms or as a share of the expected one (the module's A WHOLE TIME BESIDE RETAIL).
RETAIL_MS = 10.0
RETAIL_SHARE = 0.10
#: The readings that are not a whole time: a piece a page repeats as often as it wants.
PIECES = ("stroke_new", "stroke_same", "still_script")
#: The two-sided 95% points of Student's t by degrees of freedom, from 1; beyond the last one, the last one.
T_95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228)
#: The config in the tree of a commit, and the key of a record that holds what its published package was published with: (version, cases).
CONFIG_PATH = "ci/two-looks.json"
THEN = "published_with"
#: A version published before the file -> the commit with the first one of main. Its entry goes once a later version is the published one.
BEFORE_THE_FILE = {"79.67.0": "8b5ea9778d87924de250b5d24c8aadcaba647224"}
#: (case, look, machine) -> the record of that machine.
Records = Dict[Tuple[str, str, int], Dict[str, Any]]


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _run(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _not_printable(reference: str, said: Any, readings: Dict[str, Any]) -> List[str]:
    """What is wrong in the ``printed`` of an entry (the module's A COMPARISON THAT IS PRINTED)."""
    if reference != "retail":
        return ["only a comparison with retail is printed"]
    if not (isinstance(said, dict) and set(said) == {"why", "run", "instead"} and isinstance(said["why"], str) and said["why"].strip() and _run(said["run"])
            and isinstance(said["instead"], str)):
        return ["printed does not say why, with which run, and which reading is judged instead"]
    other = (readings.get(said["instead"]) or {}).get("retail")
    if not other or "printed" in other:
        return ["%s, said to be judged instead, is not judged against retail" % said["instead"]]
    return []


def check_config(config: Dict[str, Any]) -> List[str]:
    """What is wrong in the config."""
    out = []
    for name in ("copies", "more", "rounds"):
        if not (isinstance(config.get(name), int) and config[name] > 0):
            out.append("config: %s is not a positive whole number" % name)
    for name in ("doubt", "red"):
        if not (_number(config.get(name)) and config[name] > 0):
            out.append("config: %s is not a positive number" % name)
    if not config.get("cases"):
        out.append("config: no case")
    elif any(BARE in (references or {}) for readings in config["cases"].values() for references in (readings or {}).values()) and not _run(config.get("bare_from_engine")):
        out.append("config: bare_from_engine is not a positive whole number")
    since = config.get(SINCE, {})
    if not (isinstance(since, dict) and all(map(_run, since.values()))):
        out.append("config: %s does not give each reading a positive whole number" % SINCE)
    firefox = config.get(FIREFOX, {})
    if not (isinstance(firefox, dict) and all(re.fullmatch(r"\d+", engine) and _run(version) for engine, version in firefox.items())):
        out.append("config: %s does not give each engine a positive whole number" % FIREFOX)
    for case, readings in (config.get("cases") or {}).items():
        if not readings:
            out.append("config: %s has no reading" % case)
        for reading, references in readings.items():
            if not references or set(references) - set(REFERENCES):
                out.append("config: %s %s is compared with %s, not with some of %s" % (case, reading, sorted(references), ", ".join(REFERENCES)))
                continue
            for reference, entry in references.items():
                where = "config: %s %s against %s" % (case, reading, reference)
                if entry.get("kind", "ratio") not in ("ratio", "ms"):
                    out.append("%s: kind is neither ratio nor ms" % where)
                for name in sorted(set(entry) - set(FIELDS)):
                    out.append("%s: %s is not a field of an entry" % (where, name))
                if "printed" in entry:
                    out += ["%s: %s" % (where, wrong) for wrong in _not_printable(reference, entry["printed"], readings)]
                if not (_number(entry.get("share")) and entry["share"] > 0):
                    out.append("%s: share is not a number over 0" % where)
                for name in ("noise", "margin"):
                    if not (_number(entry.get(name)) and entry[name] >= 0):
                        out.append("%s: %s is not a number from 0 up" % (where, name))
                if not _number(entry.get("fixed")):
                    out.append("%s: fixed is not a number" % where)
                if not _run(entry.get("estimated")):
                    out.append("%s: no run that estimated it" % where)
                verified = entry.get("verified")
                if not (isinstance(verified, list) and verified and all(map(_run, verified))):
                    out.append("%s: no run that verified it" % where)
                elif entry.get("estimated") in verified:
                    out.append("%s: verified against the run that estimated it" % where)
                if ("between_runs" in entry) != ("between_runs_from" in entry):
                    out.append("%s: between_runs and between_runs_from go together" % where)
                elif "between_runs" in entry:
                    runs = entry["between_runs_from"]
                    if reference != "retail" or entry.get("kind", "ratio") != "ratio":
                        out.append("%s: between_runs is of a share against retail" % where)
                    if not (_number(entry["between_runs"]) and entry["between_runs"] >= 0):
                        out.append("%s: between_runs is not a number from 0 up" % where)
                    if not (isinstance(runs, list) and len(runs) > 1 and all(map(_run, runs))):
                        out.append("%s: between_runs_from names no two runs" % where)
    return out


def read_records(directory: Path) -> Tuple[Records, List[str]]:
    records: Records = {}
    problems: List[str] = []
    for path in sorted(directory.rglob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            key = ("%s/%s" % (record["system"], record["case"]), str(record["look"]), int(record["machine"]))
            record["arms"].items()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            problems.append("%s is not a reading of a machine (%s)" % (path.name, type(exc).__name__))
            continue
        if key in records:
            problems.append("%s, %s look, machine %d is read twice" % key)
        records[key] = record
    return records, problems


def _git(*args: str) -> Optional[str]:
    """What ``git`` prints in this directory, None when it fails."""
    done = subprocess.run(["git", *args], capture_output=True, encoding="utf-8", errors="replace")
    return done.stdout if done.returncode == 0 else None


def _brought(name: str, refspec: str) -> bool:
    """Whether the commit ``name`` is here, after asking origin for it alone when it is not."""
    if _git("cat-file", "-e", name + "^{commit}") is None:
        subprocess.run([sys.executable, "scripts/ci_git_network.py", "git", "fetch", "--no-tags", "--depth=1", "origin", refspec], check=False)
    return _git("cat-file", "-e", name + "^{commit}") is not None


def published_with(version: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """The cases of the config ``version`` of the package was published with, or None and why they cannot be had."""
    tag = "refs/tags/v" + version
    if not _brought(tag, "%s:%s" % (tag, tag)):
        return None, "the tag v%s is not here and origin did not give it" % version
    text = _git("show", "%s:%s" % (tag, CONFIG_PATH))
    first = BEFORE_THE_FILE.get(version)
    if text is None and first and _brought(first, first):
        text = _git("show", "%s:%s" % (first, CONFIG_PATH))
    try:
        cases = json.loads(text)["cases"]
        cases.items()
    except (ValueError, KeyError, TypeError, AttributeError):
        return None, "no %s can be read for v%s" % (CONFIG_PATH, version)
    return cases, ""


def of_publication(records: Records) -> List[str]:
    """Gives each record what its published package was published with, from the version the record names; what cannot be had is a problem."""
    problems: List[str] = []
    found: Dict[str, Optional[Dict[str, Any]]] = {}
    for key, record in records.items():
        try:
            version = record["versions"]["published"]["wrapper"]
        except (KeyError, TypeError):
            version = None
        if not (isinstance(version, str) and re.fullmatch(r"\d+\.\d+\.\d+", version)):
            problems.append("%s, %s look, machine %d names no version of the published package" % key)
            continue
        if version not in found:
            found[version], why = published_with(version)
            if why:
                problems.append("the published package %s: %s" % (version, why))
        if found[version] is not None:
            record[THEN] = (version, found[version])
    return problems


def middle_mean(values: List[float]) -> float:
    """The mean of the middle half of ``values``."""
    ordered = sorted(values)
    cut = len(ordered) // 4
    middle = ordered[cut:len(ordered) - cut]
    return sum(middle) / len(middle)


def _read(record: Dict[str, Any], browser: str, reading: str, rounds: int) -> Optional[float]:
    """The value of ``reading`` on ``browser`` of one machine, None when the loads are not all there."""
    loads = record["arms"].get(browser)
    if not isinstance(loads, list) or len(loads) < rounds:
        return None
    values = [load.get(reading) if isinstance(load, dict) else None for load in loads]
    if not all(_number(value) for value in values):
        return None
    return middle_mean(values)


def _expected(entry: Dict[str, Any], theirs: float) -> float:
    return entry["fixed"] + entry["share"] * theirs


def _then(record: Dict[str, Any], reading: str) -> Optional[Dict[str, Any]]:
    """The entry against retail the published package of this machine was published with, None when it had none."""
    try:
        entry = record[THEN][1]["%s/%s" % (record["system"], record["case"])][reading]["retail"]
        if entry.get("kind", "ratio") == "ratio" and _number(entry["share"]) and _number(entry["fixed"]):
            return entry
    except (KeyError, TypeError, AttributeError):
        pass
    return None


def _published_over_its_own(record: Dict[str, Any], reading: str, entry: Dict[str, Any], theirs: float, rounds: int, at: str, problems: List[str]) -> Optional[float]:
    """What the published package reads on this machine over what was expected of it when it was published (the module's AGAINST RETAIL)."""
    if THEN not in record:
        return None                                                  # of_publication has said why
    mine = _read(record, "published", reading, rounds)
    expected = _expected(_then(record, reading) or entry, theirs)
    if mine is None:
        problems.append("%s: %s is missing on published" % (at, reading))
    elif mine <= 0 or expected <= 0:
        problems.append("%s: %s reads %s on published, no ratio" % (at, reading, mine))
    else:
        return mine / expected
    return None


def _tighter(machines: List[Dict[str, Any]], reading: str, entry: Dict[str, Any], other: Dict[str, Any], rounds: int) -> bool:
    """Whether ``other`` declares less of a difference from retail than ``entry``, and nothing else (the module's A ROUND MAY ONLY TIGHTEN)."""
    if (other.get("kind", "ratio"), other["noise"], other["margin"]) != (entry.get("kind", "ratio"), entry["noise"], entry["margin"]):
        return False
    if (other["share"], other["fixed"]) == (entry["share"], entry["fixed"]):
        return False
    reads = [_read(record, "retail", reading, rounds) for record in machines]
    if not reads or None in reads:
        return False
    return all(min(theirs, _expected(entry, theirs)) <= _expected(other, theirs) <= max(theirs, _expected(entry, theirs)) for theirs in reads)


def tightened(config: Dict[str, Any], path: Path, records: Records) -> Tuple[Dict[str, Any], List[str]]:
    """``config``, the numbers of main, with the entries against retail that the file of the branch at ``path`` tightens, and a line for each. A file that cannot judge gives none."""
    try:
        branch = json.loads(path.read_text(encoding="utf-8"))
        wrong = check_config(branch)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        wrong = [type(exc).__name__]
    if wrong:
        return config, ["the numbers of the branch are not read: %s" % wrong[0]]
    out = json.loads(json.dumps(config))
    taken = []
    for case, readings in out["cases"].items():
        machines = [records[(case, "first", machine)] for machine in range(1, out["copies"] + 1) if (case, "first", machine) in records]
        for reading, references in readings.items():
            entry = references.get("retail")
            other = branch["cases"].get(case, {}).get(reading, {}).get("retail")
            if entry and other and _tighter(machines, reading, entry, other, out["rounds"]):
                taken.append("%s %s against retail: taken from the branch (share %s, fixed %s; main has share %s, fixed %s)"
                             % (case, reading, other["share"], other["fixed"], entry["share"], entry["fixed"]))
                references["retail"] = dict(entry, share=other["share"], fixed=other["fixed"])
    return out, taken


class _OfReading(str):
    """A ``red:`` line about one reading of one case (the bench broken on it, a value of it missing): the junit fails that testcase with it and no other. A line of any other kind takes the
    trust away from the round and fails every testcase."""

    def __new__(cls, case: str, reading: str, line: str) -> "_OfReading":
        out = super().__new__(cls, line)
        out.of = (case, reading)
        return out


def told_apart(difference_ms: float) -> bool:
    """Whether a page can tell apart two times ``difference_ms`` from each other (the module's TWO TIMES ARE EQUAL)."""
    return abs(difference_ms) >= STEP_MS


def _apart(differences: List[float]) -> bool:
    """``told_apart`` of the mean of the machines' differences."""
    return told_apart(sum(differences) / len(differences))


def _whole(reading: str, entry: Dict[str, Any], reference: str) -> bool:
    """Whether what is compared is a whole time beside retail Firefox (the module's A WHOLE TIME BESIDE RETAIL)."""
    return reference in ("retail", RAW) and entry.get("kind") != "ms" and reading not in PIECES


def _exact(value: float) -> float:
    """A value as the limits of a whole time compare it: 110 over 100 is a tenth, not a tenth and a bit of a float."""
    return round(value, 9)


def _deviations(records: List[Dict[str, Any]], browser: str, against: str, reading: str, entry: Dict[str, Any], rounds: int, where: str, problems: List[str],
                differences: Optional[List[float]] = None) -> List[float]:
    """How far ``browser`` stands on each machine from what ``entry`` expects of it beside ``against``: a share of the expected time (against retail, with what the published package stands
    there taken away), or with ``kind`` ms a time. ``differences`` takes the same distances in ms."""
    out = []
    differences = [] if differences is None else differences
    read_on = "retail" if against == RAW else against                # the row of the line reads retail and takes nothing away
    for record in records:
        mine, theirs = _read(record, browser, reading, rounds), _read(record, read_on, reading, rounds)
        at = "%s %s, %s look, machine %d" % (where, reading, record["look"], record["machine"])
        if mine is None or theirs is None:
            problems.append("%s: %s is missing on %s" % (at, reading, browser if mine is None else read_on))
        else:
            expected = _expected(entry, theirs)
            if entry.get("kind") == "ms":
                out.append(mine - expected)
                differences.append(mine - expected)
            elif theirs <= 0 or expected <= 0:
                problems.append("%s: %s reads %s on %s, no ratio" % (at, reading, theirs, against))
            elif against != "retail" or reading in NOT_NETTED:
                out.append(mine / expected - 1)
                differences.append(mine - expected)
            else:
                base = _published_over_its_own(record, reading, entry, theirs, rounds, at, problems)
                if base is not None:
                    out.append(mine / expected / base - 1)
                    differences.append(mine - expected * base)
    return out


def on_the_line() -> bool:
    """Whether this round is the one of the line of a release."""
    return os.environ.get(LINE) == "true"


def engine_of(records: Records) -> Tuple[Optional[int], str]:
    """The engine of the round, the first number of the candidate's core on every record; None and why when the records do not name one."""
    found = set()
    for key, record in records.items():
        try:
            version = record["versions"][CANDIDATE]["core"]
        except (KeyError, TypeError):
            version = None
        if not (isinstance(version, str) and re.match(r"\d+\.", version)):
            return None, "%s, %s look, machine %d names no version of the candidate's core" % key
        found.add(int(version.split(".")[0]))
    if len(found) > 1:
        return None, "the machines of the round name cores of more than one engine: %s" % ", ".join(map(str, sorted(found)))
    return (found.pop() if found else None), ""


def of_one_engine(config: Dict[str, Any], records: Records, engine: int) -> List[str]:
    """What is wrong between the engine the core of the candidate says and the binary that read: the module's THE ENGINE OF THE CORE AND THE BINARY THAT READ."""
    counted = sorted(set(config.get(SINCE, {}).values()) | ({config["bare_from_engine"]} if "bare_from_engine" in config else set()))
    firefox = config.get(FIREFOX, {})
    unsaid = [first for first in counted if str(first) not in firefox]
    if unsaid:
        return ["config: %s does not say which Firefox engine %s is built from" % (FIREFOX, ", ".join(map(str, unsaid)))]
    out: List[str] = []
    for key, record in sorted(records.items()):
        try:
            version = record["binary"]["version"]
            major = int(re.match(r"(\d+)\.", version).group(1))
        except (KeyError, TypeError, AttributeError):
            if counted:
                out.append("%s, %s look, machine %d names no version of the candidate's binary" % key)
            continue
        for first in counted:
            said = "the core is of engine %d and the candidate's binary is Firefox %s, while engine %d is built from Firefox %d" % (engine, version, first, firefox[str(first)])
            if (engine >= first) != (major >= firefox[str(first)]) and said not in out:
                out.append(said)
    return out


def not_yet(config: Dict[str, Any], engine: Optional[int]) -> List[str]:
    """The readings a round of ``engine`` does not count: the module's A READING THAT CAME WITH AN ENGINE."""
    return [reading for reading, first in config.get(SINCE, {}).items() if engine is None or engine < first]


def without(config: Dict[str, Any], readings: List[str]) -> Dict[str, Any]:
    """``config`` with none of ``readings`` in any case."""
    return dict(config, cases={case: {reading: references for reading, references in of_case.items() if reading not in readings} for case, of_case in config["cases"].items()})


def no_verdict_yet(config: Dict[str, Any], readings: List[str], engine: int) -> List[str]:
    """A line for each case and reading of ``readings``, which a round of ``engine`` does not count."""
    return ["%s %s: no verdict, the engine of this round is %d, the reading counts from %d" % (case, reading, engine, config[SINCE][reading])
            for case, of_case in config["cases"].items() for reading in of_case if reading in readings]


def _rows(case: str, references: Dict[str, Any], bare: bool) -> List[Tuple[str, Dict[str, Any]]]:
    """The rows a reading is judged by: the references of the config that count in this round and, on the line of a release, retail as it reads."""
    counted = dict(references)
    if bare and BARE in counted and case.startswith("linux/"):                    # the module's AGAINST ITS OWN ENGINE
        counted.pop("retail", None)
    else:
        counted.pop(BARE, None)
    if "printed" in counted.get("retail", {}):                                # the module's A COMPARISON THAT IS PRINTED
        counted.pop("retail")
    out = list(counted.items())
    entry = counted.get("retail")
    if on_the_line() and entry and "between_runs" in entry:
        out.append((RAW, entry))
    return out


def _limit(entry: Dict[str, Any], factor: float, machines: int, reference: str = "", reading: str = "") -> float:
    """``factor`` x the noise between machines / sqrt(machines), with the shift between runs in it for the row of the line, or the margin when larger; of a whole time beside retail, never under
    ``RETAIL_SHARE``."""
    noise = factor * entry["noise"] / math.sqrt(machines)
    if reference == RAW:
        noise = math.hypot(factor * entry["between_runs"], noise)
    return max(noise, entry["margin"], RETAIL_SHARE if _whole(reading, entry, reference) else 0.0)


def _beyond(deviations: List[float], differences: List[float], reading: str, entry: Dict[str, Any], reference: str, factor: float) -> bool:
    """Whether the machines stand from the expected value by more than ``factor`` x their noise / sqrt(machines), than the margin, and by a step of the page's clock or more (a whole time beside
    retail: by more than ``RETAIL_SHARE`` and than ``RETAIL_MS``)."""
    deviation = sum(deviations) / len(deviations)
    limit = _limit(entry, factor, len(deviations), reference, reading)
    if _whole(reading, entry, reference):
        return _exact(abs(deviation)) > limit and _exact(abs(sum(differences) / len(differences))) > RETAIL_MS
    return (deviation if reference == "published" else abs(deviation)) > limit and _apart(differences)


#: Against each reference, what a reading has to do to be green.
RULES = {"published": "the candidate is not slower than the published package", "retail": "the candidate differs from retail only as declared",
         BARE: "our client costs a page nothing beside the same engine without it", RAW: "on the line of a release, what is declared of retail still holds on what this round read"}


def _why(deviations: List[float], entry: Dict[str, Any], reference: str, factor: float, reading: str) -> str:
    """What the line of a red reading says besides red: how far, the limit passed, the rule and what to do."""
    scale, unit = (1, " ms") if entry.get("kind") == "ms" else (100, "%")
    netted = reference == "retail" and reading not in NOT_NETTED and entry.get("kind") != "ms"
    taken = ", with what the published package stands from its declaration there taken away" if netted else ""
    if reference == RAW:
        taken = " as they read"
    return ("%+.1f%s from the expected value on %d machines%s, beyond the limit of %.1f%s. Rule: %s. To correct: compare the loads of the browsers in the artifacts two-looks-* of the run and find what "
            "this change does on the path of a load; a difference that is meant is declared in ci/two-looks.json on main (from a branch the judge takes only an entry that declares less)."
            % (sum(deviations) / len(deviations) * scale, unit, len(deviations), taken, _limit(entry, factor, len(deviations), reference, reading) * scale, unit, RULES[reference]))


def _machines(records: Records, case: str, look: str, wanted: range, problems: List[str]) -> Optional[List[Dict[str, Any]]]:
    missing = [machine for machine in wanted if (case, look, machine) not in records]
    if missing:
        problems.append("%s: measure not finished, the %s look has no reading of machine %s" % (case, look, ", ".join(map(str, missing))))
        return None
    return [records[(case, look, machine)] for machine in wanted]


def first_look(config: Dict[str, Any], records: Records, problems: List[str], bare: bool) -> Dict[Tuple[str, str, str], bool]:
    """(case, reading, reference) -> in doubt, on the machines of the first look. A case that is not all there is left out, with its problem."""
    out: Dict[Tuple[str, str, str], bool] = {}
    for case, readings in config["cases"].items():
        machines = _machines(records, case, "first", range(1, config["copies"] + 1), problems)
        if machines is None:
            continue
        for reading, references in readings.items():
            for reference, entry in _rows(case, references, bare):
                differences: List[float] = []
                lines: List[str] = []
                values = _deviations(machines, CANDIDATE, reference, reading, entry, config["rounds"], "%s against %s" % (case, reference), lines, differences)
                problems += [_OfReading(case, reading, line) for line in lines]
                if len(values) == len(machines):
                    out[(case, reading, reference)] = _beyond(values, differences, reading, entry, reference, config["doubt"])
    return out


def _compared_with(case: str, references: Dict[str, Any], bare: bool) -> Optional[str]:
    """What a reading is said EQUAL to: retail, or on Linux the engine without the client in a round that counts it."""
    rows = dict(_rows(case, references, bare))
    if case.startswith("linux/") and BARE in rows:
        return BARE
    return "retail" if "retail" in rows else None


def _half_interval(values: List[float]) -> float:
    """Half the 95% interval of the mean of ``values``; one value alone says nothing of its spread."""
    if len(values) < 2:
        return math.inf
    return T_95[min(len(values) - 1, len(T_95)) - 1] * statistics.stdev(values) / math.sqrt(len(values))


def _equality(machines: List[Dict[str, Any]], reading: str, against: str, rounds: int, first_look_alone: bool, whole: bool) -> Optional[Tuple[Optional[str], float, float]]:
    """The candidate beside ``against`` as they read (the module's EQUAL): ("yes", "no" or, when the first look cannot say, None; the mean deviation; the mean difference in ms). None: a machine
    has no reading of the two."""
    times: List[float] = []
    shares: List[float] = []
    for record in machines:
        ours = _read(record, CANDIDATE, reading, rounds)
        theirs = _read(record, against, reading, rounds)
        if ours is None or theirs is None:
            return None
        times.append(ours - theirs)
        shares.append(0.0 if ours == theirs else ours / theirs - 1 if theirs > 0 else 1.0)
    share, ms = sum(shares) / len(shares), sum(times) / len(times)
    wide_share, wide_ms = (_half_interval(shares), _half_interval(times)) if first_look_alone else (0.0, 0.0)
    most_ms, most_share = abs(ms) + wide_ms, abs(share) + wide_share
    least_ms, least_share = max(abs(ms) - wide_ms, 0.0), abs(share) - wide_share
    if whole:
        yes = _exact(most_ms) <= RETAIL_MS or _exact(most_share) <= RETAIL_SHARE
        no = _exact(least_ms) > RETAIL_MS and _exact(least_share) > RETAIL_SHARE
    else:
        yes = not told_apart(most_ms) or most_share < EQUAL_SHARE
        no = told_apart(least_ms) and least_share >= EQUAL_SHARE
    return "yes" if yes else "no" if no else None, share, ms


def equalities(config: Dict[str, Any], records: Records, again: List[str], bare: bool) -> Dict[Tuple[str, str], Tuple[str, int, Optional[Tuple[Optional[str], float, float]]]]:
    """(case, reading) -> (the reference it is said equal to, the machines read, what they say of it): the machines of the first look, and of both for a case of ``again``."""
    out = {}
    for case, readings in config["cases"].items():
        looks = [("first", range(1, config["copies"] + 1))] + ([("second", second_machines(config))] if case in again else [])
        machines = [records[(case, look, machine)] for look, wanted in looks for machine in wanted if (case, look, machine) in records]
        for reading, references in readings.items():
            against = _compared_with(case, references, bare)
            if machines and against:
                whole = _whole(reading, references[against], against)
                out[(case, reading)] = (against, len(machines), _equality(machines, reading, against, config["rounds"], case not in again, whole))
    return out


def undecided(config: Dict[str, Any], records: Records, bare: bool) -> List[Tuple[str, str, str]]:
    """(case, reading, reference) the whole first look can say neither equal nor apart: its case takes the second look."""
    return [(case, reading, against) for (case, reading), (against, machines, said) in sorted(equalities(config, records, [], bare).items())
            if machines == config["copies"] and said and said[0] is None]


def second_machines(config: Dict[str, Any]) -> range:
    return range(config["copies"] + 1, config["copies"] + config["more"] + 1)


def doubted(found: Dict[Tuple[str, str, str], bool]) -> List[str]:
    """The cases with a reading in doubt: the ones that take a second look."""
    return sorted({case for (case, _, _), doubt in found.items() if doubt})


def second_look(config: Dict[str, Any], records: Records, found: Dict[Tuple[str, str, str], bool], again: List[str], problems: List[str],
                why: Dict[Tuple[str, str, str], str], bare: bool) -> Dict[Tuple[str, str, str], Optional[bool]]:
    """(case, reading, reference) -> red. A reading the first look found equal is not red; one in doubt is judged on the machines of both looks, and is None, neither equal nor red, when
    a machine of the second look left no reading (a job cut at its limit). ``why`` takes what each red one says."""
    red: Dict[Tuple[str, str, str], Optional[bool]] = {key: False for key in found}
    for case in again:
        more = _machines(records, case, "second", second_machines(config), problems)
        if more is None:
            red.update({key: None for key, doubt in found.items() if doubt and key[0] == case})
            continue
        both = [records[(case, "first", machine)] for machine in range(1, config["copies"] + 1)] + more
        for reading, references in config["cases"][case].items():
            lines: List[str] = []
            if "published" in references:                              # the identical copy, on every reading of the case
                entry = dict(references["published"], fixed=0, share=1)      # a copy is expected to read what the other one reads
                apart: List[float] = []
                copies = _deviations(more, COPY, "published", reading, entry, config["rounds"], "%s, the identical copy" % case, lines, apart)
                if len(copies) == len(more):
                    if abs(sum(copies) / len(copies)) > entry["margin"] and _apart(apart):
                        lines.append("%s %s: the bench is broken, two copies of the published package stand apart by more than the margin" % (case, reading))
            for reference, entry in _rows(case, references, bare):
                if found.get((case, reading, reference)):
                    differences: List[float] = []
                    values = _deviations(both, CANDIDATE, reference, reading, entry, config["rounds"], "%s against %s" % (case, reference), lines, differences)
                    if len(values) == len(both):
                        red[(case, reading, reference)] = _beyond(values, differences, reading, entry, reference, config["red"])
                        if red[(case, reading, reference)]:
                            why[(case, reading, reference)] = _why(values, entry, reference, config["red"], reading)
            problems += [_OfReading(case, reading, line) for line in lines]
    return red


def unseen(config: Dict[str, Any], records: Records, bare: bool) -> List[str]:
    """A line for each declared difference from retail that this round could not see disappear (the module's paragraph on it)."""
    out = []
    for case, readings in config["cases"].items():
        machines = [records[(case, "first", machine)] for machine in range(1, config["copies"] + 1) if (case, "first", machine) in records]
        for reading, references in readings.items():
            entry = dict(_rows(case, references, bare)).get("retail")
            if not machines or not entry or (entry["share"], entry["fixed"]) == (1, 0):
                continue
            apart: List[float] = []
            gone = _deviations(machines, "retail", "retail", reading, entry, config["rounds"], case, [], apart)     # a candidate that reads what retail reads
            if len(gone) != len(machines):
                continue
            away = sum(gone) / len(gone)
            limit = max(_limit(entry, config["doubt"], config["copies"], "retail", reading), _limit(entry, config["red"], config["copies"] + config["more"], "retail", reading))
            whole = _whole(reading, entry, "retail")
            inside = (_exact(abs(away)) if whole else abs(away)) <= limit
            near = _exact(abs(sum(apart) / len(apart))) <= RETAIL_MS if whole else not _apart(apart)
            if inside or near:
                theirs = sum(_read(record, "retail", reading, config["rounds"]) for record in machines) / len(machines)
                scale, unit = (1, " ms") if entry.get("kind") == "ms" else (100, "%")
                closer = "at most %.0f ms from it" % RETAIL_MS if whole else "under a step of the page's clock from it"
                within = "within the limit of %.1f%s" % (limit * scale, unit) if inside else closer
                # stock-test: tests/test_the_times_of_a_long_page_e2e.py::test_the_times_of_a_long_page_are_read_on_the_three_browsers
                out.append("%s %s against retail: this round cannot see the declared difference disappear (retail reads %.1f ms, declared %.1f ms: a candidate at the time of retail would stand "
                           "%+.1f%s from it, %s)" % (case, reading, theirs, _expected(entry, theirs), away * scale, unit, within))
    return out


def of_the_published(config: Dict[str, Any], records: Records, bare: bool) -> List[str]:
    """The two lines of AGAINST RETAIL in the module, on the machines of the first look: what the published package declared nothing of, and where it stands from what it declared."""
    out = []
    for case, readings in config["cases"].items():
        machines = [records[(case, "first", machine)] for machine in range(1, config["copies"] + 1) if (case, "first", machine) in records]
        machines = [record for record in machines if THEN in record]
        for reading, references in readings.items():
            entry = dict(_rows(case, references, bare)).get("retail")
            if not machines or not entry or entry.get("kind") == "ms" or reading in NOT_NETTED:
                continue
            version = machines[0][THEN][0]
            if any(_then(record, reading) is None for record in machines):
                out.append("%s %s against retail: the published package %s was published with nothing declared for it, it is expected as the candidate is" % (case, reading, version))
            stands = []
            for record in machines:
                theirs = _read(record, "retail", reading, config["rounds"])
                if theirs is not None and theirs > 0:
                    over = _published_over_its_own(record, reading, entry, theirs, config["rounds"], case, [])
                    if over is not None:
                        stands.append(over - 1)
            if stands and abs(sum(stands) / len(stands)) > entry["margin"]:
                out.append("%s %s against retail: the published package %s stands %+.1f%% from what was declared of it on %d machines, more than the margin of %.1f%%"
                           % (case, reading, version, sum(stands) / len(stands) * 100, len(stands), entry["margin"] * 100))
    return out


def only_read(config: Dict[str, Any], records: Records, engine: int) -> List[str]:
    """A line for each reading of the candidate against its own engine that this round prints and does not judge, on the machines of the first look: every one in a round of an older engine,
    the ones of Windows in any other."""
    out = []
    for case, readings in config["cases"].items():
        machines = [records[(case, "first", machine)] for machine in range(1, config["copies"] + 1) if (case, "first", machine) in records]
        for reading, references in readings.items():
            entry = references.get(BARE)
            if not machines or not entry:
                continue
            older = engine < config["bare_from_engine"]
            if not older and case.startswith("linux/"):                     # judged there, not only read
                continue
            values = _deviations(machines, CANDIDATE, BARE, reading, entry, config["rounds"], case, [])
            if len(values) != len(machines):
                out.append("%s %s against %s: not read on every machine, no verdict" % (case, reading, BARE))
                continue
            scale, unit = (1, " ms") if entry.get("kind") == "ms" else (100, "%")
            reason = ("the engine of this round is %d, the reference counts from %d" % (engine, config["bare_from_engine"]) if older
                      else "on Windows retail judges, and this says whose a cost is")
            out.append("%s %s against %s: %+.1f%s from the expected value on %d machines, no verdict: %s"
                       % (case, reading, BARE, sum(values) / len(values) * scale, unit, len(values), reason))
    return out


def printed_alone(config: Dict[str, Any], records: Records) -> List[str]:
    """A line for each comparison with retail that this round prints and does not judge, on the machines of the first look, with the reason, the run and the reading judged instead."""
    out = []
    for case, readings in config["cases"].items():
        machines = [records[(case, "first", machine)] for machine in range(1, config["copies"] + 1) if (case, "first", machine) in records]
        for reading, references in readings.items():
            entry = references.get("retail", {})
            if "printed" not in entry:
                continue
            said = entry["printed"]
            values = _deviations(machines, CANDIDATE, "retail", reading, entry, config["rounds"], case, [])
            if not machines or len(values) != len(machines):
                out.append("%s %s against retail: not read on every machine, no verdict" % (case, reading))
                continue
            scale, unit = (1, " ms") if entry.get("kind") == "ms" else (100, "%")
            out.append("%s %s against retail: %+.1f%s from the expected value on %d machines, no verdict: %s (run %d); %s is judged against retail in its place"
                       % (case, reading, sum(values) / len(values) * scale, unit, len(values), said["why"], said["run"], said["instead"]))
    return out


def _unasked(config: Dict[str, Any], records: Records, cases_again: List[str]) -> List[str]:
    """The readings nobody asked for: a case the config does not have, a machine out of its look, a second look of a case with no doubt."""
    asked = {(case, "first", machine) for case in config["cases"] for machine in range(1, config["copies"] + 1)}
    asked |= {(case, "second", machine) for case in cases_again for machine in second_machines(config)}
    return ["%s, %s look, machine %d was not asked for" % key for key in sorted(set(records) - asked)]


def _declared(config: Dict[str, Any], bare: bool) -> List[Tuple[str, str, str]]:
    """(case, reading, reference) of every row ``config`` judges in this round."""
    return [(case, reading, reference) for case, readings in config["cases"].items() for reading, references in readings.items() for reference, _ in _rows(case, references, bare)]


def write_junit(folder: Path, config: Dict[str, Any], branch: Optional[Path], judged: Dict[Tuple[str, str, str], bool], why: Dict[Tuple[str, str, str], str],
                problems: List[str], bare: bool, later: List[str], records: Records, equal: Dict[Tuple[str, str], Tuple[str, int, Optional[Tuple[Optional[str], float, float]]]]) -> None:
    """``folder``/result-two-looks-<system>/two-looks.xml of each system: the JUNIT in the module."""
    broken = [line for line in problems if not isinstance(line, _OfReading)]
    declared = set(_declared(config, bare))
    if branch is not None:
        try:
            theirs = json.loads(branch.read_text(encoding="utf-8"))
            wrong = check_config(theirs)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            wrong = [type(exc).__name__]
        if wrong:
            broken.append("the numbers of the commit are not read, so what they declare is not known: %s" % wrong[0])
        else:
            declared |= set(_declared(theirs, bare))
    module, function = MEASURED.split("::")
    classname = module[:-len(".py")].replace("/", ".")
    suites: Dict[str, List[Tuple[str, str, List[str], str]]] = {}
    for case, reading in sorted({(case, reading) for case, reading, _ in declared}):
        said = []
        skipped = "no verdict: the reading counts from engine %d, and the round is of an older one" % config[SINCE][reading] if reading in later and not broken else ""
        for key in sorted(key for key in declared if key[:2] == (case, reading) and reading not in later):
            if key not in judged:
                said.append("not judged against %s: the numbers of main do not have it, or a machine that reads it is not there" % key[2])
            elif judged[key]:
                said.append("red against %s, %s" % (key[2], why.get(key, "")))
        own = [line for line in problems if isinstance(line, _OfReading) and line.of == (case, reading)]
        system, page = case.split("/")
        suites.setdefault(system, []).append(("%s[%s]" % (function, page), "%s %s" % (case, reading), said + own + broken, skipped))
    for system, cases in suites.items():
        suite = ElementTree.Element("testsuite", name="two-looks", tests=str(len(cases)), failures=str(sum(1 for _, _, said, _ in cases if said)),
                                    skipped=str(sum(1 for _, _, _, skipped in cases if skipped)))
        for name, reading, said, skipped in cases:
            testcase = ElementTree.SubElement(suite, "testcase", classname=classname, name=name)
            properties = ElementTree.SubElement(testcase, "properties")
            ElementTree.SubElement(properties, "property", name="reading", value=reading)
            of_case, of_reading = reading.split()
            printed = config["cases"].get(of_case, {}).get(of_reading, {}).get("retail", {}).get("printed")
            if printed:                                              # the module's A COMPARISON THAT IS PRINTED: a green testcase says it too
                ElementTree.SubElement(properties, "property", name="retail_printed",
                                       value="no verdict: %s (run %d); %s is judged against retail in its place" % (printed["why"], printed["run"], printed["instead"]))
            for look in ("first", "second"):
                machines = sum(1 for key in records if key[:2] == (reading.split()[0], look))
                ElementTree.SubElement(properties, "property", name="%s_look_machines" % look, value=str(machines))
            asked_equal = equal.get(tuple(reading.split()))
            if asked_equal:
                _, machines, found = asked_equal
                # A testcase that fails is never said equal. ``said`` is all that fails THIS one: its reds, its own broken bench or missing value, the faults of the round.
                said_equal = [("equal", "yes" if found and found[0] == "yes" and not said else "no")]
                if found:
                    said_equal += [("deviation", "%+.1f" % (found[1] * 100)), ("deviation_ms", "%+.2f" % found[2]), ("machines", str(machines))]
                for key, value in said_equal:
                    ElementTree.SubElement(properties, "property", name=key, value=value)
            if said:
                ElementTree.SubElement(testcase, "failure", message="%s: %s" % (reading, "; ".join(said)))
            elif skipped:
                ElementTree.SubElement(testcase, "skipped", message="%s: %s" % (reading, skipped))
        target = folder / ("result-two-looks-%s" % system)
        target.mkdir(parents=True, exist_ok=True)
        ElementTree.ElementTree(suite).write(target / "two-looks.xml", encoding="utf-8", xml_declaration=True)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="The judge of the two looks.")
    parser.add_argument("look", choices=("first", "verdict"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--readings", type=Path, required=True)
    parser.add_argument("--branch", type=Path, help="the config of the commit: what it tightens against retail is taken")
    parser.add_argument("--junit", type=Path, help="verdict only: the folder of the junit, a testcase per reading")
    args = parser.parse_args(argv)
    if args.junit and args.look != "verdict":
        parser.error("--junit is of the verdict: the first look judges nothing")
    config = json.loads(args.config.read_text(encoding="utf-8"))
    problems = check_config(config)
    if problems:
        print("\n".join(problems))
        return 1
    records, problems = read_records(args.readings)
    problems += of_publication(records)
    if args.branch:
        config, taken = tightened(config, args.branch, records)
        for line in taken:
            print(line)
    engine, unnamed = engine_of(records) if "bare_from_engine" in config or SINCE in config else (None, "")
    if unnamed:
        problems.append(unnamed)
    if engine is not None:
        problems += of_one_engine(config, records, engine)
    bare = engine is not None and "bare_from_engine" in config and engine >= config["bare_from_engine"]
    later = not_yet(config, engine)
    whole, config = config, without(config, later)                  # the junit names them too, skipped
    found = first_look(config, records, problems, bare)
    why: Dict[Tuple[str, str, str], str] = {}
    open_to_the_second = undecided(config, records, bare)
    again = sorted(set(doubted(found)) | {case for case, _, _ in open_to_the_second})
    if args.look == "first":
        judged, bad = found, "doubt"
        problems += _unasked(config, records, [])
        for key in open_to_the_second:
            print("%s %s against %s: the first look cannot say whether it is equal, it takes the second" % key)
        more = [{"system": case.split("/")[0], "case": case.split("/")[1], "machine": machine} for case in again for machine in second_machines(config)]
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as handle:
                handle.write("more=%s\n" % json.dumps(more, separators=(",", ":")))
    else:
        judged, bad = second_look(config, records, found, again, problems, why, bare), "red"
        problems += _unasked(config, records, again)
    if any(reference == RAW for _, _, reference in judged):
        print("this is the line of a release: retail is judged as it reads too (%s)" % RAW)
    for key, is_bad in sorted(judged.items()):
        said = "in doubt, measure not finished" if is_bad is None else bad if is_bad else "equal"
        print("%s %s against %s: %s%s" % (*key, said, ", " + why[key] if key in why else ""))
    lines = unseen(config, records, bare) + of_the_published(config, records, bare) + printed_alone(config, records)
    if engine is not None and "bare_from_engine" in config:
        lines += only_read(config, records, engine)
    if engine is not None:
        lines += no_verdict_yet(whole, later, engine)
    for line in lines:
        print(line)
    for problem in problems:
        print("red: %s" % problem)
    if args.junit:
        write_junit(args.junit, whole, args.branch, judged, why, problems, bare, later, records, equalities(config, records, again, bare))
    return 1 if problems or (args.look == "verdict" and any(judged.values())) else 0


if __name__ == "__main__":
    sys.exit(main())
