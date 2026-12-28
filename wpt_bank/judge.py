"""The one verdict of the web-platform-tests bank: joins the jobs and compares, sub-test by sub-test, the outcomes of ours with those of retail Firefox.

The reference is retail Firefox on Windows, for the Windows jobs and for the Linux jobs too: ours on Linux declares Windows.
A page of not_comparable.tsv for windows is one the Windows runner cannot answer (no sound device, camera, GL...): Linux compares
it with the Linux retail. One listed for linux is not compared on Linux either.
Against Windows retail a Linux sub-test is compared by what the page reads; how often it fails is compared with the Linux retail of
the same job (as_the_runner): a test that both fail now and then on those machines is not a difference.

The pages of frequency.tsv are judged by how often, not by which outcomes: each runs FREQUENCY_PASSES (100) times per arm and system,
alternating in the same job (split over jobs, the same number per arm in each, the counts summed), on Linux too. The arms are retail of
the same machines, ours, and the published version (the latest wrapper of the package index with its engine); a round without the
published arm is red, never judged on the other two. A sub-test differs from retail when the times of one outcome differ between the
sides: Fisher's exact test, two-sided, p < FREQUENCY_P (1e-4). Ours is farther from retail than the published version when the two do
not give an outcome as often (two-sided, p < WORSE_P) and the share of ours is farther from retail's than the published one, in either
direction: ours that fails less often than retail and than the published version is farther too. known-frequency.tsv holds the differences that
are proven and have a defect number: system, page, sub-test, defect, outcome, the counts of ours, retail and the published version and
the runs they come from. A sub-test is red if ours is farther from retail than the published version, whether it differs from retail or not. A sub-test that
differs from retail is besides
- red if ours and retail each give one outcome every time;
- red if it has no line and p < NEW_P (2e-7);
- else written, never red: under its line, or in unknown-frequency.json as "to list" (p between NEW_P and FREQUENCY_P, no line).
A line whose counts today reject the ones it records (exact test of the odds ratio of ours against retail, p < ROW_P) while ours is
today not different from retail is written in unknown-frequency.json as "line to look at", never red.
What it sees with 99% probability over 100 passes per arm: farther than the published version, when that one is as retail, from ours
21 / 36 / 88% of failures for a retail at 0 / 10 / 50%, and at most 12 / 79% for a retail at 50 / 100%; different from retail without a
line from ours 33 / 59 / 95% for a retail at 0 / 10 / 50%. Between FREQUENCY_P and these a
difference is only written. To see smaller ones, `judge.py --sum <artifacts> <artifacts> ...` adds the counts of several rounds of one
suite, retail and runner images and applies the same rules.
The measure is this suite, in every round of web-tests; that a difference is red where no line declares it is
stock-test: tests/test_wpt_bank_judge.py::test_a_page_of_frequencies_far_from_retail_without_a_line_is_red_though_the_published_version_has_it

The first round shares its pages among as many jobs per system as their addresses ask (`judge.py --parts <MANIFEST.json> <outputs>`,
the job `plan` of web-tests-part.yml): an address that answers takes ADDRESS_S, a page of muted.tsv that the round runs is silent until its
guard in each side that runs it, and a job is given PART_S of them, so that the list growing adds jobs and never a longer one.

A page that is not in frequency.tsv and turns up unstable in a round is not judged on the pass or few that found it. A difference that
no list explains and whose outcomes are mixed on a side (ours or retail gave more than one over its passes) puts its page, with the
system where it was mixed, in the list of the second round (`judge.py --settle-list <reports> <file>`), at most SETTLE_PAGES (40)
pages: with more the reds stay as they are. The second round runs those pages alone, each on its system only (on the other it may be
muted or not comparable), the way the pages of frequency.tsv run (FREQUENCY_PASSES per side and system, alternating, shared among
as many jobs as the seconds of the first round ask, SECOND_JOBS_MIN to SECOND_JOBS_MAX per system; a page that does not fit the most is
red by its name and not run), against the retail
of the same machines) and the verdict (`--settled <reports of the second round>`) judges those sub-tests, and the others of those pages
that differences.tsv does not list, on that second sample ONLY, never added to the first, which was chosen for being red. It is red if a
pass is missing. A sub-test differs from retail if ours fails more often than retail (one-sided Fisher, p < SIGNIFICANT) or if one
outcome does not come as often in the two (two-sided, p < FREQUENCY_P), and such a difference is red or written as above (the smaller
of the two p). settled.tsv holds the counts of the three arms. A difference with one
outcome on each side is red at once: it is not settled by a second round, except on a page that is there because retail gave
nothing in its first pass (below).
stock-test: tests/test_wpt_bank_judge.py::test_the_second_round_is_judged_against_the_published_version_too

A page that gives nothing in the retail pass that leads it and that muted.tsv does not list has one pass of proof too: it goes in the
same list (with its Linux page when that one is judged against the silent Windows retail), and the second round compares (harness)
NO_RESULT and TIMEOUT as any outcome. It is red as giving nothing only if retail gives nothing in all of its passes there.
When retail answers there, the verdict of that page is the one of the second round: what its first pass differed in, in whatever
shape, is judged again, but for the sub-tests differences.tsv lists. Without all the passes of retail the reds of the first round stay.
The reference of a page stays its own: on a Linux page judged against Windows retail a difference of the first pass also stays red
unless in the second round ours gives an outcome Windows retail gave, and no other outcome than those the Linux retail gives there,
or unless the second round is red on that page itself.
stock-test: tests/test_wpt_bank_judge.py::test_a_silent_linux_page_keeps_what_ours_does_not_give_as_windows_retail
stock-test: tests/test_wpt_bank_judge.py::test_a_page_silent_in_the_first_round_is_judged_on_the_second_in_whatever_it_differed

`judge.py <reports> <out> [--base <commit>] [--release] [--settled <reports>]` is red when:

- a page of frequency.tsv lacks one of its passes of one arm, or one of its sub-tests differs in frequency and is red as above;
- the list of the second round is not empty and one of its pages lacks a pass in it, or ours fails or differs in it as above;

- a pass that had to run is missing;
- a page gives nothing in the retail of its job (and, when it ran in the second round, in all its passes there) and muted.tsv does not list it, or muted.tsv lists a page that the folders do not hold;
- an outcome differs between the two sides and differences.tsv does not list it, lists other outcomes, or lists one that no longer differs (remove the line);
- a line names a class that classes.tsv does not hold, or, on a release, a class that is still open;
- a page listed for windows in not_comparable.tsv is neither judged on Linux nor listed for linux;
- a line of unstable.tsv gives retail one outcome only over its studies or MISSING, its times do not count outcomes over the passes of a study,
  or it names a sub-test of differences.tsv;
- a line of unstable.tsv comes from a study that the table does not name, or from a study of another suite, retail build or runner image;
- in one of its studies, or over the sum of its studies of one suite and retail build, ours fails the sub-test of a line of unstable.tsv
  more often than retail (Fisher, p < 0.001);
- against <base>, on the same suite and retail, differences.tsv, muted.tsv or not_comparable.tsv gained a line: those lists may only shorten;
- against <base>, on the same suite and retail, unstable.tsv gained a sub-test without its proof, studies in which retail does not always
  give one outcome, or a sub-test gained an outcome of retail that no study new to it counts.

unstable.tsv holds the sub-tests whose outcome retail itself does not settle, one line per study of repeated runs, with how often each
outcome came in retail and in ours in that study: there ours is not red as long as every outcome it gives is one that retail gave in
one of the studies. Only retail's outcomes admit; ours are counted so that a sub-test ours fails more often is refused as a defect. A
sub-test that retail settles and ours does not is a difference. `judge.py --studies <out> <run id>=<artifacts> ...` writes the table.

<out> gets the lists as this round would write them (what to copy when a line has to go), every difference with its messages, and the durations.
"""
from __future__ import annotations

import collections
import configparser
import json
import math
import os
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SYSTEMS = ("linux", "windows")

SUBTEST = {0: "PASS", 1: "FAIL", 2: "TIMEOUT", 3: "NOTRUN", 4: "PRECONDITION_FAILED"}
HARNESS = {0: "OK", 1: "ERROR", 2: "TIMEOUT", 3: "PRECONDITION_FAILED"}
STUDY_PASSES = 11  # a study runs a page once and ten times more
SIGNIFICANT = 0.001  # below this, a sub-test that ours fails more often than retail is a defect, not a sub-test retail does not settle
SUCCESS = ("PASS", "OK")
FREQUENCY_PASSES = 100  # per arm and system, of a page of frequency.tsv
FREQUENCY_JOBS = 25  # that share them on each system, four passes each
# The second round shares its pages among as many jobs as their measured seconds ask, per system, so that the step limit of a job holds.
SECOND_JOBS_MIN, SECOND_JOBS_MAX = 20, 50
SECOND_JOB_S = 6 * 60  # seconds of pages a job is given: the second round is what the verdict waits for
SECOND_JOB_LIMIT_S = 20 * 60  # above it at SECOND_JOBS_MAX jobs a page does not fit: the step of the part ends at 25 minutes
# The first round. An address that answers takes retail and ours together 1.7 s: on the 12 400 addresses of run 52178481848 that both
# ran, retail 0.83 s and ours 0.80 s on Linux, 0.89 s and 0.79 s on Windows (retail opens each page in a window).
PART_S = 12 * 60  # seconds of pages a job is given: its step ends at 25 minutes
ADDRESS_S = 1.7
# A page of muted.tsv that the round runs keeps each side that runs it until its guard (GUARD_S): both on Linux, retail alone on Windows,
# where ours runs only the pages retail answers. They run when muted.tsv is for another suite or retail, and ours on Linux in any round.
SILENT_SIDES = {"linux": 2, "windows": 1}
MATRIX_JOBS = 256  # the most jobs GitHub makes of one matrix: the parts of both systems and FREQUENCY_JOBS on each
RUNNERS = {"linux": "ubuntu-24.04", "windows": "windows-latest"}  # the values of the matrix of web-tests-part.yml
# The thresholds of the frequencies. Chance of a red round, on the rates of 11 rounds of runs 51730542747..51750149804 (52 pages, 430
# sub-tests without a line): farther than the published version 0.43%, different without a line 0.46% (with 1e-4 it would be 40%).
# In order: differs from retail | farther from retail than the published version | red without a line | line to look at.
# stock-test: tests/test_wpt_bank_judge.py::test_a_page_of_frequencies_far_from_retail_without_a_line_is_red_though_the_published_version_has_it
FREQUENCY_P, WORSE_P, NEW_P, ROW_P = 1e-4, 5e-4, 2e-7, 1e-3
# The arms of a page judged by how often: retail, ours, and ours as published (the latest version of the package index with its engine).
ARMS = ("ours", "retail", "published")
SETTLE_PAGES = 40  # more pages with mixed outcomes than this are not the chance of an unstable page: the round stays red as it is
# the test server hands out ports of its own, and some sub-tests carry them in their name
PORT = re.compile(r"(\bport |:)\d{4,5}\b")

GUARD_S = {None: 30.0, "long": 90.0}  # seconds of silence after which a page has no result


def guard(test: dict, retail_seconds: dict) -> float:
    """How long a page may stay silent. Retail answers first: a page that kept it busy gets twice that time on either side."""
    return max(GUARD_S[test["timeout"]], 2 * retail_seconds.get(test["url"], 0.0))


def manifest_tests(manifest: dict, folders: list) -> tuple:
    """(testharness tests to run, what is left out) under the folders: a test is {url, timeout}."""
    chosen, left_out = [], {}

    def walk(tree, parts, kind):
        for name, node in sorted(tree.items()):
            path = parts + [name]
            if isinstance(node, dict):
                walk(node, path, kind)
                continue
            where = "/".join(path)
            if not any(where.startswith(folder + "/") for folder in folders):
                continue
            for entry in node[1:]:  # [url, extras]; a reftest has its references between the two
                url, extras = "/" + (entry[0] or where), entry[-1]
                reason = kind if kind != "testharness" else ("testdriver" if extras.get("testdriver") else None)
                if reason:
                    left_out.setdefault(reason, []).append(url)
                else:
                    chosen.append({"url": url, "timeout": extras.get("timeout")})

    for kind, tree in manifest["items"].items():
        if kind != "support":
            walk(tree, [], kind)
    return sorted(chosen, key=lambda test: test["url"]), left_out


def retail_version(executable: str) -> str:
    """The version of the retail build, from its application.ini."""
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(pathlib.Path(executable).resolve().parent / "application.ini", encoding="utf-8")
    return ini["App"]["Version"]


def outcomes(line: dict) -> dict:
    """sub-test name -> (status, message) of one page in one pass."""
    report = line["report"]
    if report is None:
        return {"(harness)": (line["outcome"].split(":")[0], line["outcome"])}
    out = {"(harness)": (HARNESS.get(report["harness"][0], str(report["harness"][0])), report["harness"][1])}
    seen = collections.Counter()
    for name, status, message in report["tests"]:
        name = clean(PORT.sub(r"\1*", name))
        seen[name] += 1
        key = name if seen[name] == 1 else f"{name} #{seen[name]}"
        out[key] = (SUBTEST.get(status, str(status)), message)
    return out


def clean(text: str) -> str:
    return " ".join(str(text).split())[:200].encode("ascii", "backslashreplace").decode()


def answered(result: dict) -> bool:
    """True if a page gave a result: a sub-test other than TIMEOUT and NOTRUN, or a harness that did not run out of time."""
    harness = result["(harness)"][0]
    subtests = [status for name, (status, _) in result.items() if name != "(harness)"]
    return harness not in ("TIMEOUT", "NO_RESULT") or any(status not in ("TIMEOUT", "NOTRUN") for status in subtests)


def table(text: str) -> tuple:
    """(the header lines starting with #, the rows as tuples) of a list; the first other line names the columns."""
    lines = [line for line in text.split("\n") if line]
    head = [line for line in lines if line.startswith("#")]
    return head, [tuple(line.split("\t")) for line in lines if not line.startswith("#")][1:]


def write(path: pathlib.Path, head: list, columns: tuple, rows: list) -> None:
    path.write_bytes("".join(line + "\n" for line in head + ["\t".join(columns)] + ["\t".join(row) for row in sorted(rows)]).encode("ascii"))


def header(suite: str, retail: str) -> str:
    return f"# suite {suite} retail {retail}"


def read_lists(read) -> dict:
    """The lists of the bank; `read(name)` gives the text of one."""
    muted_head, muted = table(read("muted.tsv"))
    unstable_head, unstable = table(read("unstable.tsv"))
    studies, rows, stock = {}, {}, {}
    for line in unstable_head:
        found = re.fullmatch(r"# study (\d+) suite (\S+) retail (\S+) linux (\S+) windows (\S+)", line)
        if found:
            studies[found[1]] = (found[2], found[3], {"linux": found[4], "windows": found[5]})
    for system, url, name, study, retail, ours, linux in unstable:
        if study in rows.setdefault((system, url, name), {}):
            raise ValueError(f"unstable.tsv: two lines of study {study} for {system} {url} {name}")
        rows[system, url, name][study] = (retail, ours)
        if linux != "-":
            stock[system, url, name, study] = linux
    return {
        "studies": studies,
        "unstable": rows,
        "stock": stock,
        "header": muted_head[0] if muted_head else "",
        "muted": {(system, url): reason for system, url, reason in muted},
        "differences": {(system, url, name): (ours, retail, cls) for system, url, name, ours, retail, cls in table(read("differences.tsv"))[1]},
        "not_comparable": {(system, url): reason for system, url, reason in table(read("not_comparable.tsv"))[1]},
        "classes": {row[0]: row for row in table(read("classes.tsv"))[1]},
        "frequency": {row[0] for row in table(read("frequency.tsv") or "url")[1]},
        "known": {row[:3]: row[3:] for row in table(read("known-frequency.tsv") or "system")[1]},
    }


def gather(source: pathlib.Path) -> dict:
    """What the jobs wrote: the pages of each, and every result by (system, url) and (side, pass)."""
    got = {"pages": {}, "results": collections.defaultdict(dict), "again": set(), "muted": set(), "suite": set(), "retail": set(), "systems": set(),
           "images": collections.defaultdict(set), "published": set(), "left_out": {}, "seconds": collections.defaultdict(lambda: collections.defaultdict(list))}
    for path in sorted(source.rglob("list-*.json")):
        listing = json.loads(path.read_text(encoding="utf-8"))
        system = listing["system"]
        got["systems"].add(system)
        got["suite"].add(listing["suite"])
        got["retail"].add(listing["retail"])
        got["images"][system].add(listing.get("image", ""))
        if listing.get("published"):
            got["published"].add(listing["published"])
        got["muted"].update((system, url) for url in listing["muted"])
        got["pages"].update({(system, url): listing["repeats"] for url in listing["tests"]})
        got["left_out"] = listing["left_out"]
    for path in sorted(source.rglob("again-*.json")):
        found = json.loads(path.read_text(encoding="utf-8"))
        got["again"].update((found["system"], url) for url in found["tests"])
    for path in sorted(source.rglob("results-*.jsonl")):
        for text in path.read_text(encoding="utf-8").splitlines():
            line = json.loads(text)
            got["results"][(line["system"], line["url"])][(line["side"], line["pass"])] = outcomes(line)
            got["seconds"][line["system"], line["url"]][line["side"]].append(line["seconds"])
    return got


def skipped(lists: dict, system: str, current: bool) -> tuple:
    """(the pages a job of <system> does not run at all, the pages it does not ask its retail). <current>: muted.tsv is for this round."""
    muted = {s: {url for where, url in lists["muted"] if where == s and current} for s in SYSTEMS}
    unfit = {s: {url for where, url in lists["not_comparable"] if where == s} for s in SYSTEMS}
    if system == "windows":
        return muted["windows"] | unfit["windows"], muted["windows"] | unfit["windows"]
    # Linux follows the reference: Windows retail, or its own where the Windows runner cannot answer
    nothing = (muted["linux"] & (muted["windows"] | unfit["windows"])) | unfit["linux"]
    return nothing, nothing | muted["linux"]


def pages_of(text):
    """The pages a file names, one a line: the variant of a page may hold spaces."""
    return [line for line in text.splitlines() if line]


def borrows(url: str, lists: dict, muted: set) -> bool:
    """True if the Linux page is judged against Windows retail: the Windows runner can answer it (no line of not_comparable.tsv)
    and its retail does (no line of muted.tsv, as <muted> of (system, url) holds them). Otherwise Linux retail is the reference."""
    return ("windows", url) not in lists["not_comparable"] and ("windows", url) not in muted


def gives_the_reference(ours: dict, windows: dict, linux: dict) -> bool:
    """True if ours gives an outcome Windows retail gives, and every other outcome of ours is one the Linux retail of the same job gives
    too (never MISSING). Each argument counts the statuses of one sub-test."""
    others = ours.keys() - windows.keys()
    return bool((ours.keys() & windows.keys()) - {"MISSING"}) and "MISSING" not in others and others <= linux.keys()


def as_the_runner(ours: list, windows: list, linux: list) -> bool:
    """True if a sub-test of a borrowed Linux page that differs from Windows retail is the runner's doing: ours gives what Windows
    retail gives, every other outcome of ours is one the Linux retail of the same job gives too (never MISSING), and ours fails no
    larger share of its passes than the Linux retail does: no exact test can tell anything apart over the few passes of a round.
    Each argument holds the (status, message) of the sub-test in each pass, <linux> only of the passes that gave a result and held it."""
    mine, reference, stock = (collections.Counter(status for status, _ in passes) for passes in (ours, windows, linux))
    if not linux or not gives_the_reference(mine, reference, stock):
        return False
    return sum(n for status, n in mine.items() if status not in SUCCESS) * len(linux) <= sum(n for status, n in stock.items() if status not in SUCCESS) * len(ours)


def failures(passes: list) -> str:
    """"failed/passes" of one sub-test over the passes of one side, with the first message of a failure."""
    failed = [message for status, message in passes if status not in SUCCESS]
    return f"{len(failed)}/{len(passes)}" + (f" ({clean(failed[0])})" if failed else "")


def compare(got: dict, lists: dict, shared: list = None) -> tuple:
    """(differences with their messages, the pages that gave nothing in the retail of their job, the pages judged, the missing passes).
    <shared> gets one line, with the counts, for each sub-test that differs from Windows retail and is accepted as the runner's."""
    differences, mute, judged, missing = {}, {}, set(), []
    for (system, url), repeats in sorted(got["pages"].items()):
        results = got["results"].get((system, url), {})
        first = results.get(("retail", 0))
        if first is not None and not answered(first):
            mute[system, url] = "no result" if first["(harness)"][0] == "NO_RESULT" else "times out"
        numbers = range(1 + repeats) if (system, url) in got["again"] else range(1)
        borrowed = system == "linux" and borrows(url, lists, got["muted"])
        if borrowed:
            there = got["results"].get(("windows", url), {})
            reference = [result for (side, _), result in sorted(there.items()) if side == "retail"]
            if reference and not answered(reference[0]):
                continue  # Windows retail gives nothing: red until muted.tsv says so, then Linux retail is the reference
            if not reference:
                missing.append(f"{system} {url}: Windows retail did not run")
                continue
            lost = [("ours", n) for n in numbers if ("ours", n) not in results]
        else:
            if (system, url) in mute or (first is None and (system, url) in got["muted"]):
                continue
            if first is None:
                missing.append(f"{system} {url}: retail did not run")
                continue
            lost = [(side, n) for side in ("ours", "retail") for n in numbers if (side, n) not in results]
        if lost:
            missing.append(f"{system} {url}: missing {lost}")
            continue
        judged.add((system, url))
        passes = {"ours": [results["ours", n] for n in numbers], "retail": reference if borrowed else [results["retail", n] for n in numbers]}
        for name in sorted({name for side in passes.values() for result in side for name in result}):
            sides = {side: [result.get(name, ("MISSING", "")) for result in found] for side, found in passes.items()}
            ours, retail = ("/".join(sorted({status for status, _ in sides[side]})) for side in ("ours", "retail"))
            if ours != retail:
                if borrowed and (system, url, name) not in lists["differences"]:
                    here = [results["retail", n].get(name, ("MISSING", "")) for n in numbers if ("retail", n) in results and answered(results["retail", n]) and name in results["retail", n]]
                    if as_the_runner(sides["ours"], sides["retail"], here):
                        if shared is not None:
                            shared.append(f"{system} {url} {name}: ours failed {failures(sides['ours'])}, Linux retail {failures(here)}, Windows retail {retail}")
                        continue
                differences[system, url, name] = (ours, retail, clean(sides["ours"][0][1]), clean(sides["retail"][0][1]))
    return differences, mute, judged, missing


def tally(times: str) -> dict:
    """outcome -> times of "FAIL:4/11 PASS:7/11", None when it is not a count of the passes of a study."""
    found = [re.fullmatch(r"(\w+):([1-9]\d*)/(\d+)", part) for part in times.split()]
    if not found or not all(found) or any(int(m[3]) != STUDY_PASSES for m in found):
        return None
    counts = {m[1]: int(m[2]) for m in found}
    return counts if len(counts) == len(found) and sum(counts.values()) <= STUDY_PASSES else None


def retail_outcomes(by_study: dict) -> set:
    """The outcomes retail gave for one sub-test, over all its studies."""
    return {status for retail, _ in by_study.values() for status in tally(retail) or ()}


def admitted(lists: dict, key: tuple, ours: str) -> bool:
    """True if retail itself does not settle the sub-test and gave, in one of the studies, every outcome ours gives here."""
    found = lists["unstable"].get(key)
    return found is not None and set(ours.split("/")) <= retail_outcomes(found)


def fisher(ours_failed: int, ours: int, retail_failed: int, retail: int) -> float:
    """One-sided exact test: the chance that ours fails at least this often if both fail at the same rate."""
    failed = ours_failed + retail_failed
    ways = sum(math.comb(ours, k) * math.comb(retail, failed - k) for k in range(ours_failed, min(ours, failed) + 1))
    return ways / math.comb(ours + retail, failed)


def worse(retail: dict, ours: dict) -> float:
    """The p of the study in which ours fails more often than retail, 1.0 when it does not."""
    ours_total, retail_total = sum(ours.values()), sum(retail.values())
    ours_failed = sum(n for status, n in ours.items() if status not in SUCCESS)
    retail_failed = sum(n for status, n in retail.items() if status not in SUCCESS)
    if not ours_total or not retail_total or ours_failed * retail_total <= retail_failed * ours_total:
        return 1.0
    return fisher(ours_failed, ours_total, retail_failed, retail_total)


def apart(stock: dict, ours: dict) -> float:
    """The p that ours and the retail of the same runner fail at different rates, whichever of the two fails more often."""
    return min(worse(stock, ours), worse(ours, stock))


def over_studies(counted: list):
    """(p, how, ours, reference) for the sum of several studies of one sub-test, one suite and one retail build, <counted> being
    (retail, ours, Linux retail) per study: a difference too small for one study shows in their sum. Three sums, the first that is
    too unlikely is the red: the studies that count the Linux retail of the runner against it, in either direction; the studies
    that do not against retail; and all of them, each against its own reference."""
    borrowed = [(stock, ours) for _, ours, stock in counted if stock]
    plain = [(retail, ours) for retail, ours, stock in counted if not stock]
    every = [(stock or retail, ours) for retail, ours, stock in counted]
    often = "ours fails more often than retail"
    for part, test, how in ((borrowed, apart, "ours and the Linux retail of the runner do not fail as often"), (plain, worse, often), (every, worse, often)):
        if len(part) < 2:
            continue
        reference, ours = (sum(map(collections.Counter, column), collections.Counter()) for column in zip(*part))
        p = test(reference, ours)
        if p < SIGNIFICANT:
            yield p, how, ours, reference
            return


def two_sided(ours: int, ours_total: int, retail: int, retail_total: int) -> float:
    """Fisher's exact test, two-sided: the chance of a split at least as unlikely as this one if both sides have the same rate."""
    hits, total = ours + retail, ours_total + retail_total
    ways = [math.comb(ours_total, k) * math.comb(retail_total, hits - k) for k in range(max(0, hits - retail_total), min(ours_total, hits) + 1)]
    seen = math.comb(ours_total, ours) * math.comb(retail_total, retail)
    return sum(way for way in ways if way <= seen) / math.comb(total, hits)


def frequency_counts(lists: dict, got: dict) -> tuple:
    """((system, url, sub-test) -> (times of each outcome in ours, in retail, in the published version), the pages that lack passes)
    for the pages of frequency.tsv."""
    counts, missing = {}, []
    for system in sorted(got["systems"]):
        for url in sorted(lists.get("frequency", ())):
            results = got["results"].get((system, url), {})
            sides = {side: [results[side, n] for n in range(FREQUENCY_PASSES) if (side, n) in results] for side in ARMS}
            if any(len(found) != FREQUENCY_PASSES for found in sides.values()):
                missing.append("{} {}: {} passes of ours, {} of retail and {} of the published version, not {} each".format(
                    system, url, len(sides["ours"]), len(sides["retail"]), len(sides["published"]), FREQUENCY_PASSES))
                continue
            for name in sorted({name for found in sides.values() for result in found for name in result}):
                counts[system, url, name] = tuple(collections.Counter(result.get(name, ("MISSING", ""))[0] for result in sides[side]) for side in ARMS)
    return counts, missing


def farther(ours: dict, retail: dict, published: dict) -> tuple:
    """(p, outcome) for the outcome in which ours is farther from retail than the published version: ours and the published version do
    not give it as often (two-sided, p < WORSE_P) and the share of ours is farther from the share of retail than the published one, in
    either direction (ours failing less often than both counts too). (1.0, None) when there is none."""
    mine, stock, before = (sum(side.values()) for side in (ours, retail, published))
    found = [(two_sided(ours[status], mine, published[status], before), status) for status in set(ours) | set(published) | set(retail)
             if abs(ours[status] * stock - retail[status] * mine) * before > abs(published[status] * stock - retail[status] * before) * mine]
    return min((pair for pair in found if pair[0] < WORSE_P), default=(1.0, None))


def odds_rejected(ours: int, ours_total: int, retail: int, retail_total: int, recorded: tuple) -> bool:
    """True if these counts reject the odds ratio of ours against retail that <recorded> (ours, its passes, retail, its passes) gives:
    exact test conditional on the failures of both (noncentral hypergeometric), one-sided towards equality, p < ROW_P."""
    a, n, b, m = recorded
    ratio = math.log((a + 0.5) / (n - a + 0.5)) - math.log((b + 0.5) / (m - b + 0.5))
    hits = ours + retail
    support = range(max(0, hits - retail_total), min(ours_total, hits) + 1)
    logs = {k: math.log(math.comb(ours_total, k)) + math.log(math.comb(retail_total, hits - k)) + k * ratio for k in support}
    top = max(logs.values())
    ways = {k: math.exp(value - top) for k, value in logs.items()}
    tail = sum(way for k, way in ways.items() if (k <= ours if ratio > 0 else k >= ours))
    return tail / sum(ways.values()) < ROW_P


def frequency_judged(counts: dict, rows: dict, second: bool = False) -> tuple:
    """(the reds, the differences written under their line, the entries of unknown-frequency.json) of the sub-tests judged by how often;
    <rows> are the lines of known-frequency.tsv. A sub-test differs from retail when one outcome does not come as often in ours as in
    retail (two-sided), or, on a page of the second round, when ours fails more often than retail. The rules: the head of this file.
    stock-test: tests/test_wpt_bank_judge.py::test_a_page_of_frequencies_far_from_retail_without_a_line_is_red_though_the_published_version_has_it"""
    reds, known, unknown = [], [], []
    for key, (ours, retail, published) in sorted(counts.items()):
        totals = sum(ours.values()), sum(retail.values())
        p, status = min((two_sided(ours[status], totals[0], retail[status], totals[1]), status) for status in set(ours) | set(retail))
        more = worse(retail, ours) if second else 1.0
        line = rows.get(key)
        entry = lambda why, status, p: {"why": why, "system": key[0], "page": key[1], "subtest": key[2], "outcome": status, "p": p,  # noqa: E731
                                        "ours": f"{ours[status]}/{totals[0]}", "retail": f"{retail[status]}/{totals[1]}",
                                        "published": f"{published[status]}/{sum(published.values())}"}
        differs = p < FREQUENCY_P or more < SIGNIFICANT
        p = min(p, more) if differs else p
        text = "{}: {} comes {} of {} times in ours and {} of {} in retail (p {:.2g})".format(
            " ".join(key), status, ours[status], totals[0], retail[status], totals[1], p)
        if differs and len(+ours) == 1 and len(+retail) == 1 and set(+ours) != set(+retail):
            reds.append(text + ", every time")
            continue
        against, moved = farther(ours, retail, published)
        if moved:
            reds.append("{}: ours is farther from retail than the published version: {} comes {} of {} times in ours, {} of {} in the published "
                        "version and {} of {} in retail (p {:.2g})".format(" ".join(key), moved, ours[moved], totals[0], published[moved],
                                                                           sum(published.values()), retail[moved], totals[1], against))
        elif not differs:
            if line:
                outcome = line[1]
                recorded = tuple(int(n) for side in line[2:4] for n in side.split("/"))
                if odds_rejected(ours[outcome], totals[0], retail[outcome], totals[1], recorded):
                    unknown.append(entry("line to look at", outcome, p))
        elif line:
            found = entry("known", status, p)
            known.append((*key, line[0], status, found["ours"], found["retail"], found["published"], f"{p:.2g}"))
        elif p < NEW_P:
            reds.append("{}, published {} of {}, and known-frequency.tsv has no line for it".format(text, published[status], sum(published.values())))
        else:
            unknown.append(entry("to list", status, p))
    return reds, known, unknown


def mixed(lists: dict, differences: dict) -> set:
    """The differences that no list explains and in which a side gave more than one outcome: what the second round can settle."""
    return {key for key, (ours, retail, *_) in differences.items()
            if key not in lists["differences"] and not admitted(lists, key, ours) and ("/" in ours or "/" in retail)}


def unheard(lists: dict, got: dict) -> set:
    """The (system, url) that one silent pass of retail leaves unjudged and muted.tsv does not list, with the Linux page that is judged
    against a silent Windows retail: the second round asks retail again."""
    pages = {key for key in compare(got, lists)[1] if key not in lists["muted"]}
    return pages | {("linux", url) for system, url in pages if system == "windows" and ("linux", url) in got["pages"] and borrows(url, lists, got["muted"])}


def settle_pages(lists: dict, differences: dict, silent: set = frozenset()) -> list:
    """The (system, url) of the second round, none when they name more than SETTLE_PAGES pages. A page runs again only on the
    system where it was mixed: on the other one it may be muted or not comparable."""
    keys = sorted({key[:2] for key in mixed(lists, differences)} | silent)
    return keys if len({url for _, url in keys}) <= SETTLE_PAGES else []


def page_seconds(got: dict, key: tuple) -> float:
    """The seconds that the passes of both sides of one page of the second round take, from those of the first round; a side that did
    not run takes what the other took."""
    means = {side: sum(found) / len(found) for side, found in got.get("seconds", {}).get(key, {}).items() if found}
    # The published version takes the time of ours.
    return FREQUENCY_PASSES * sum(means.get(side, means.get(other, GUARD_S[None])) for side, other in (("ours", "retail"), ("retail", "ours"), ("ours", "retail")))


def second_jobs(got: dict, pages: list) -> tuple:
    """(system -> the jobs of the second round, the (system, url) that do not fit SECOND_JOBS_MAX jobs, with the seconds of each)."""
    jobs, slow = {}, {}
    for system in sorted({where for where, _ in pages}):
        costs = {key: page_seconds(got, key) for key in pages if key[0] == system}
        while costs and sum(costs.values()) > SECOND_JOBS_MAX * SECOND_JOB_LIMIT_S:
            longest = max(costs, key=lambda key: (costs[key], key))
            slow[longest] = costs.pop(longest)
        jobs[system] = min(SECOND_JOBS_MAX, max(SECOND_JOBS_MIN, math.ceil(sum(costs.values()) / SECOND_JOB_S))) if costs else 0
    return jobs, slow


def silent_seconds(lists: dict, tests: list, system: str, current: bool) -> dict:
    """url -> the seconds of a page of muted.tsv of <system> that the round runs: each side that runs it waits until its guard."""
    unasked = skipped(lists, system, current)[1]
    silent = {url for where, url in lists["muted"] if where == system}
    return {test["url"]: GUARD_S[test["timeout"]] * (1 if test["url"] in unasked else SILENT_SIDES[system]) for test in tests if test["url"] in silent}


def parts(lists: dict, tests: list, system: str, current: bool) -> int:
    """The jobs of the first round of <system> (web-tests-part.yml): the seconds of the addresses it runs over PART_S. <current>: muted.tsv
    is for this round."""
    unrun = skipped(lists, system, current)[0] | lists["frequency"]
    silent = silent_seconds(lists, tests, system, current)
    seconds = sum(silent.get(test["url"], ADDRESS_S) for test in tests if test["url"] not in unrun)
    return max(1, math.ceil(seconds / PART_S))


def matrix(jobs: dict, shard) -> tuple:
    """(the shards of the matrix of web-tests-part.yml, those a system does not have) for <jobs> per system; <shard>(n) is the name of one."""
    most = max(jobs.values(), default=0)
    exclude = [{"os": RUNNERS[system], "shard": shard(n)} for system in SYSTEMS for n in range(jobs.get(system, 0), most)]
    return [shard(n) for n in range(most)], exclude


def first_round(lists: dict, tests: list, current: bool) -> tuple:
    """(system -> its jobs, the shards, the excluded ones) of the first round; an error when one matrix cannot hold them."""
    counts = {system: parts(lists, tests, system, current) for system in SYSTEMS}
    total = sum(counts.values()) + len(SYSTEMS) * FREQUENCY_JOBS
    if total > MATRIX_JOBS:
        raise SystemExit(f"the first round asks {total} jobs {counts} and one matrix holds {MATRIX_JOBS}: give each system a matrix of its own")
    return (counts, *matrix(counts, int))


def passes_of(job: int, jobs: int) -> range:
    """The passes of job <job> of <jobs>: each of the FREQUENCY_PASSES falls to one job."""
    return range(job * FREQUENCY_PASSES // jobs, (job + 1) * FREQUENCY_PASSES // jobs)


def settle_urls(text: str, system: str) -> list:
    """The pages that the list of the second round names for <system>, from its lines "system<TAB>url"."""
    return [url for where, url in (line.split("\t", 1) for line in pages_of(text)) if where == system]


def settled_on_windows(got: dict, settled: dict, url: str, name: str) -> bool:
    """True if in the second round ours gives on a borrowed Linux page what Windows retail gave in the first (gives_the_reference; the Linux
    retail is that of the second round), over the passes of the second round that answered: how often a pass is silent, and how often the sub-test
    fails, the second round judges against that Linux retail."""
    windows = collections.Counter(result.get(name, ("MISSING", ""))[0] for (side, _), result in got["results"]["windows", url].items() if side == "retail")
    ours, linux = (collections.Counter(result.get(name, ("MISSING", ""))[0] for (side, _), result in settled["results"]["linux", url].items() if side == arm and answered(result))
                   for arm in ("ours", "retail"))
    return gives_the_reference(ours, windows, linux)


def settle(lists: dict, got: dict, differences: dict, settled: dict, known: list = None, unknown: list = None) -> tuple:
    """(the reds of the second round, the counts of each sub-test it judged, the differences of the first round it replaces, the pages
    silent in the first round that retail answered in it)"""
    silent = unheard(lists, got)
    pages = set(settle_pages(lists, differences, silent))
    if not pages or settled is None:
        return [], [], set(), set()
    slow = second_jobs(got, sorted(pages))[1]
    pages -= set(slow)
    reds = ["{} {}: too slow for the second round, {:.0f} s for its {} passes and {} jobs of {} s of pages hold less: not run".format(
        *key, seconds, len(ARMS) * FREQUENCY_PASSES, SECOND_JOBS_MAX, SECOND_JOB_LIMIT_S) for key, seconds in sorted(slow.items())]
    if not pages:
        return reds, [], set(), set()
    replaced = {key for key in mixed(lists, differences) if key[:2] in pages}
    if (settled["suite"] or settled["retail"]) and (settled["suite"], settled["retail"]) != (got["suite"], got["retail"]):
        reds.append("the second round is not of the suite and retail of the first: {} {}".format(sorted(settled["suite"]), sorted(settled["retail"])))
    counts, lacking = {}, []
    for system in sorted({where for where, _ in pages}):
        found, missed = frequency_counts({"frequency": {url for where, url in pages if where == system}}, {**settled, "systems": {system}})
        counts.update(found)
        lacking += missed
    judged, mute = set(), set()
    for key in silent & pages:
        passes = [result for (side, _), result in settled["results"].get(key, {}).items() if side == "retail"]
        if len(passes) == FREQUENCY_PASSES:
            (judged if any(map(answered, passes)) else mute).add(key)
    counts = {key: value for key, value in counts.items() if key not in lists["differences"] and key[:2] not in mute}
    found, already, apart_ = frequency_judged(counts, lists.get("known", {}), second=True)
    # A page retail was silent on went there for that: whatever its one pass differed in, mixed or not, the second round says it again.
    # The reference of a borrowed Linux page stays Windows retail: its difference stays red unless ours gives that outcome, or
    # the second round reds the page itself.
    red = {tuple(line.split(" ", 2)[:2]) for line in found}
    replaced |= {(system, url, name) for system, url, name in differences
                 if (system, url) in judged and (system, url, name) not in lists["differences"]
                 and ((system, url) in red or system != "linux" or not borrows(url, lists, got["muted"]) or settled_on_windows(got, settled, url, name))}
    reds += [f"missing in the second round: {line}" for line in lacking]
    reds += ["second round, " + line for line in found]
    if known is not None:
        known += already
    if unknown is not None:
        unknown += apart_
    written = lambda found: " ".join(f"{status}:{found[status]}" for status in sorted(found))  # noqa: E731
    return reds, [(*key, written(ours), written(retail), written(published)) for key, (ours, retail, published) in sorted(counts.items())], replaced, judged


def summed(lists: dict, rounds: list) -> list:
    """The reds of the frequency pages over the sum of several rounds (gathered results)."""
    builds = {(tuple(sorted(got["suite"])), tuple(sorted(got["retail"])), tuple(sorted((s, tuple(sorted(i))) for s, i in got["images"].items()))) for got in rounds}
    if len(builds) != 1:
        return ["the rounds are not of one suite, retail and runner images: {}".format(sorted(builds))]
    counts, reds = {}, []
    for got in rounds:
        found, missing = frequency_counts(lists, got)
        reds += [f"missing: {line}" for line in missing]
        for key, arms in found.items():
            before = counts.get(key, tuple(collections.Counter() for _ in ARMS))
            counts[key] = tuple(old + new for old, new in zip(before, arms))
    return reds + frequency_judged(counts, lists.get("known", {}))[0]


def failed_of(counts: dict) -> str:
    return "{} of {}".format(sum(n for status, n in counts.items() if status not in SUCCESS), sum(counts.values()))


def unstable_reds(lists: dict, got: dict) -> list:
    """The reds of unstable.tsv: every line comes from a study of the retail build and the runner image of this round, retail did not
    settle its sub-test, and ours does not fail it more often than retail did in that study. A Linux page judged against Windows retail
    takes its outcomes from it, but how often each comes depends on the speed of the machine: a line that counts the Linux retail of the
    same runner and study is compared with that frequency instead."""
    reds = []
    for key, by_study in sorted(lists["unstable"].items()):
        name = " ".join(key)
        outcomes_of_retail = retail_outcomes(by_study)
        if len(outcomes_of_retail) < 2:
            reds.append("{}: unstable.tsv gives retail one outcome only, {}".format(name, "/".join(sorted(outcomes_of_retail)) or "none"))
        if "MISSING" in outcomes_of_retail:
            reds.append("{}: unstable.tsv admits MISSING, which is not an outcome of retail".format(name))
        if key in lists["differences"]:
            reds.append("{}: listed in differences.tsv and in unstable.tsv".format(name))
        together = collections.defaultdict(list)
        for study, (retail, ours) in sorted(by_study.items()):
            if study not in lists["studies"]:
                reds.append("{}: unstable.tsv does not name its study {}: a header line '# study <run id> suite <sha> retail <version> linux <image> windows <image>'".format(name, study))
                continue
            suite, version, images = lists["studies"][study]
            where = "windows" if key[0] == "linux" and borrows(key[1], lists, got["muted"]) else key[0]
            if header(suite, version) != header(min(got["suite"]), min(got["retail"])):
                reds.append("{}: study {} is of '{}', this round is '{}': study the pages again".format(
                    name, study, header(suite, version), header(min(got["suite"]), min(got["retail"]))))
            for system in sorted({key[0], where} & got["systems"]):
                if got["images"].get(system) != {images[system]}:
                    reds.append("{}: study {} ran on the {} image {}, this round on {}: study the pages again".format(
                        name, study, system, images[system], "/".join(sorted(got["images"].get(system, {""})))))
            linux = lists.get("stock", {}).get((*key, study))
            counts = tally(retail), tally(ours)
            if None not in counts:
                together[suite, version].append((*counts, tally(linux) or {} if linux is not None and where != key[0] else {}))
            if linux is not None and (where == key[0] or sum((tally(linux) or {}).values()) != STUDY_PASSES):
                reds.append("{}: unstable.tsv counts '{}' for the Linux retail of study {}: the column is for all the {} passes of a Linux page judged against Windows retail".format(
                    name, linux, study, STUDY_PASSES))
            elif None in counts:
                reds.append("{}: unstable.tsv counts '{}' and '{}', not the times of retail and ours over {} passes".format(name, retail, ours, STUDY_PASSES))
            elif linux is not None:
                if apart(tally(linux), counts[1]) < SIGNIFICANT:
                    reds.append("{}: in study {} ours and the Linux retail of the runner do not fail as often, {} against {} (p {:.2g}): not unstable".format(
                        name, study, ours, linux, apart(tally(linux), counts[1])))
            elif worse(*counts) < SIGNIFICANT:
                reds.append("{}: in study {} ours fails more often than retail, {} against {} (p {:.2g}): a defect, not unstable".format(
                    name, study, ours, retail, worse(*counts)))
        for counted in together.values():
            reds += ["{}: over its studies {}, failed {} against {} (p {:.2g}): not unstable".format(name, how, failed_of(ours), failed_of(reference), p)
                     for p, how, ours, reference in over_studies(counted) if p < SIGNIFICANT]
    return reds


def judge(lists: dict, got: dict, release: bool = False, shared: list = None, settled: dict = None, counted: list = None, known: list = None,
          unknown: list = None) -> tuple:
    """(the reds, the differences, the pages that gave nothing); <settled> is the second round, <counted> takes its counts, <known> the
    differences of frequency written under their line, <unknown> the entries of unknown-frequency.json"""
    differences, mute, judged, missing = compare(got, lists, shared)
    reds = [f"missing: {line}" for line in missing]
    if len(got["suite"]) != 1 or len(got["retail"]) != 1:
        return reds + ["the jobs do not name one suite and one retail: {} {}".format(sorted(got["suite"]), sorted(got["retail"]))], differences, mute
    now = header(*got["suite"], *got["retail"])
    if lists["header"] != now:
        reds.append("muted.tsv is for '{}', this round is '{}': copy the lists of the verdict".format(lists["header"], now))
    second, rows, replaced, again = settle(lists, got, differences, settled, known, unknown)
    mute = {key: reason for key, reason in mute.items() if key not in again}
    judged |= again
    reds += ["{} {}: gives nothing in retail and muted.tsv does not list it".format(*key) for key in sorted(mute) if key not in lists["muted"]]
    reds += ["{} {}: listed in muted.tsv and not among the tests".format(*key) for key in sorted(lists["muted"]) if key[0] in got["systems"] and key not in got["muted"] and key not in mute]
    reds += second
    if counted is not None:
        counted += rows
    for key, (ours, retail, *messages) in sorted(differences.items()):
        listed = lists["differences"].get(key)
        if admitted(lists, key, ours) or key in replaced:
            continue
        if listed is None:
            reds.append("{}: ours {}, retail {}, not listed: {} | {}".format(" ".join(key), ours, retail, *messages))
        elif listed[:2] != (ours, retail):
            reds.append("{}: listed as {}/{}, now ours {}, retail {}".format(" ".join(key), listed[0], listed[1], ours, retail))
    for key, (_, _, cls) in sorted(lists["differences"].items()):
        if cls not in lists["classes"]:
            reds.append("{}: class {} is not in classes.tsv".format(" ".join(key), cls))
        elif release and lists["classes"][cls][2] == "yes":
            reds.append("{}: class {} is still open, a release cannot carry it".format(" ".join(key), cls))
        if key[0] in got["systems"] and key not in differences and key[:2] not in again:
            reds.append("{}: no longer differs: remove its line from differences.tsv".format(" ".join(key)))
    reds += unstable_reds(lists, got)
    counts, lacking = frequency_counts(lists, got)
    found, already, apart_ = frequency_judged(counts, lists.get("known", {}))
    reds += [f"missing: {line}" for line in lacking] + found
    if known is not None:
        known += already
    if unknown is not None:
        unknown += apart_
    versions = got.get("published", set())
    if len(versions) > 1:
        reds.append("the jobs do not run one published version: {}".format(sorted(versions)))
    if "linux" in got["systems"]:
        reds += [f"{url}: listed for windows in not_comparable.tsv and not judged on Linux" for system, url in sorted(lists["not_comparable"])
                 if system == "windows" and ("linux", url) not in judged and ("linux", url) not in lists["not_comparable"]]
    reds += [f"{url}: listed for linux in not_comparable.tsv and not for windows, and Linux is judged against Windows retail"
             for system, url in sorted(lists["not_comparable"]) if system == "linux" and ("windows", url) not in lists["not_comparable"]]
    return reds, differences, mute


def shortened(base: dict, lists: dict) -> list:
    """The reds for lines the base did not hold, when the base is for the same suite and retail."""
    if base["header"] != lists["header"]:
        return []
    names = ["differences", "muted", "not_comparable"] + (["frequency"] if base.get("frequency") else [])
    reds = [f"{key}: a new line of {name}.tsv: the list may only shorten" for name in names for key in sorted(set(lists[name]) - set(base[name]))]
    if base["studies"]:
        # a line of unstable.tsv carries its proof, the run of the study and the times retail gave each outcome in it
        for key, by_study in sorted(lists["unstable"].items()):
            held = base["unstable"].get(key)
            if held is None:
                if len(retail_outcomes(by_study)) < 2:
                    reds.append(f"{key}: a new line of unstable.tsv without its proof, studies in which retail does not always give one outcome")
                continue
            counted = retail_outcomes({study: row for study, row in by_study.items() if study not in held})
            if not retail_outcomes(by_study) <= retail_outcomes(held) | counted:
                reds.append(f"{key}: a new outcome in its lines of unstable.tsv that no new study counts")
        reds += [f"{key}: its frequency moved to the Linux retail in unstable.tsv: the list may only shorten"
                 for key in sorted({line[:3] for line in lists.get("stock", {})} - {line[:3] for line in base.get("stock", {})}) if key in base["unstable"]]
    return reds


def studied(lists: dict, studies: list) -> tuple:
    """The rows of unstable.tsv that several studies give, <studies> as (run id, gathered results): every sub-test for which retail gave more
    than one outcome over them, one row per study with the times each outcome came in retail and in ours; Windows retail for a Linux page
    that is judged against it. And the lines saying what was left out: pages whose sides did not run all the passes, and sub-tests that ours
    fails more often than retail in one study (a defect). Retail: a pass without a result tells nothing and an absent sub-test is not an
    outcome. Ours: both count, so that a hang of ours is a failure of ours. For a Linux page judged against Windows retail that
    unstable.tsv already holds, the frequency is compared with the Linux retail of the study (the last column, "-" otherwise)."""
    found, notes = collections.defaultdict(dict), []
    builds = {study: (min(got["suite"]), min(got["retail"])) for study, got in studies}
    listed = {key[:2] for key in lists["unstable"]}
    for study, got in studies:
        for system, url in sorted(got["pages"]):
            where = "windows" if system == "linux" and borrows(url, lists, got["muted"]) else system
            sides = {side: [result for (s, _), result in sorted(got["results"].get((at_, url), {}).items()) if s == side]
                     for side, at_ in (("retail", where), ("ours", system))}
            if any(len(results) != STUDY_PASSES for results in sides.values()):
                notes.append(f"study {study} {system} {url}: {len(sides['retail'])} passes of retail, {len(sides['ours'])} of ours")
                continue
            stock = []
            if where != system and (system, url) in listed:
                own = [result for (side, _), result in sorted(got["results"].get((system, url), {}).items()) if side == "retail"]
                stock = [result for result in own if answered(result)] if len(own) == STUDY_PASSES else []
            retail = [result for result in sides["retail"] if answered(result)]
            for name in sorted({name for result in retail for name in result}):
                ours = collections.Counter(
                    result["(harness)"][0] if not answered(result) else result.get(name, ("MISSING", ""))[0] for result in sides["ours"])
                of_stock = collections.Counter(result[name][0] for result in stock if name in result)
                found[system, url, name][study] = (collections.Counter(result[name][0] for result in retail if name in result), ours,
                                                  of_stock if sum(of_stock.values()) == STUDY_PASSES else collections.Counter())  # a few passes cannot show a difference
    rows = []
    for key, by_study in sorted(found.items()):
        if len({status for retail, _, _ in by_study.values() for status in retail}) < 2:
            continue
        found_p = {study: (apart(stock, ours), "not as often as the Linux retail of the runner") if stock else (worse(retail, ours), "more often than retail")
                   for study, (retail, ours, stock) in by_study.items()}
        bad = [(how, study, p) for study, (p, how) in sorted(found_p.items()) if p < SIGNIFICANT]
        if bad:
            notes.append("{}: not admitted, ours fails {} in study {} (p {:.2g}): a defect".format(" ".join(key), *bad[0]))
            continue
        together = collections.defaultdict(list)
        for study, counted in sorted(by_study.items()):
            together[builds[study]].append(counted)
        summed = [(how, ours, reference, p) for counted in together.values() for p, how, ours, reference in over_studies(counted) if p < SIGNIFICANT]
        if summed:
            how, ours, reference, p = summed[0]
            notes.append("{}: not admitted, over its studies {}, failed {} against {} (p {:.2g}): a defect".format(
                " ".join(key), how, failed_of(ours), failed_of(reference), p))
            continue
        written_as = lambda counts: " ".join(f"{status}:{counts[status]}/{STUDY_PASSES}" for status in sorted(counts))  # noqa: E731
        rows += [(*key, study, written_as(retail), written_as(ours), written_as(stock) or "-") for study, (retail, ours, stock) in sorted(by_study.items())]
    return rows, notes


def study(out: pathlib.Path, lists: dict, asked: list) -> int:
    """`judge.py --studies <out> <run id>=<folder of its artifacts>[=linux:<image>,windows:<image>] ...` writes <out>/unstable.tsv.
    The images are the ones the jobs recorded; they are given here only for a run older than that record."""
    studies, heads = [], []
    for text in asked:
        run_id, folder, *images = text.split("=")
        got = gather(pathlib.Path(folder))
        given = dict(part.split(":") for part in images[0].split(",")) if images else {}
        named = {system: "/".join(sorted(got["images"].get(system, set()) - {""})) or given.get(system, "") for system in SYSTEMS}
        if len(got["suite"]) != 1 or len(got["retail"]) != 1 or not all(named.values()):
            print("study {}: one suite {}, one retail {} and one image per system {} are wanted".format(
                run_id, sorted(got["suite"]), sorted(got["retail"]), named))
            return 1
        studies.append((run_id, got))
        heads.append("# study {} suite {} retail {} linux {} windows {}".format(run_id, min(got["suite"]), min(got["retail"]), named["linux"], named["windows"]))
    rows, notes = studied(lists, studies)
    out.mkdir(parents=True, exist_ok=True)
    write(out / "unstable.tsv", heads, ("system", "url", "subtest", "study", "retail", "ours", "linux_retail"), rows)
    print("\n".join(notes + [f"{len({row[:3] for row in rows})} sub-tests that retail does not settle"]))
    return 0


def proposed(out: pathlib.Path, lists: dict, got: dict, differences: dict, mute: dict) -> None:
    """The lists as this round would write them, every difference with its messages, and the durations."""
    now = header(min(got["suite"]), min(got["retail"]))
    muted = {key: reason for key, reason in lists["muted"].items() if lists["header"] == now and (key[0] not in got["systems"] or key in got["muted"])}
    muted.update(mute)
    write(out / "muted.tsv", [now], ("system", "url", "reason"), [(*key, reason) for key, reason in muted.items()])
    rows = {key: value for key, value in lists["differences"].items() if key[0] not in got["systems"]}
    rows.update({key: (value[0], value[1], lists["differences"].get(key, ("", "", "?"))[2]) for key, value in differences.items() if not admitted(lists, key, value[0])})
    write(out / "differences.tsv", [], ("system", "url", "subtest", "ours", "retail", "class"), [(*key, *value) for key, value in rows.items()])
    write(out / "messages.tsv", [], ("system", "url", "subtest", "ours", "retail", "ours message", "retail message"), [(*key, *value) for key, value in differences.items()])


def write_durations(source: pathlib.Path, target: pathlib.Path) -> None:
    """The seconds of the pages that take a second or more, per system: the next durations.json."""
    seconds: dict = collections.defaultdict(lambda: collections.defaultdict(list))
    for path in sorted(source.rglob("results-*.jsonl")):
        for text in path.read_text(encoding="utf-8").splitlines():
            line = json.loads(text)
            seconds[line["system"]][line["url"]].append(line["seconds"])
    found = {system: {url: round(sum(v) / len(v), 1) for url, v in sorted(pages.items()) if sum(v) / len(v) >= 1} for system, pages in seconds.items()}
    target.write_text(json.dumps(found, indent=0) + "\n", encoding="utf-8")


def git(*args):
    return subprocess.run(["git", *args], check=False, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def at(base: str, path: str):
    """The file at <base>, None when <base> does not hold it. A <base> that cannot be read is an error, never "no file"."""
    if git("cat-file", "-e", base + "^{commit}").returncode:
        raise SystemExit(f"the base commit {base} is not in this checkout")
    got = git("show", f"{base}:{path}")
    return got.stdout if got.returncode == 0 else None


def version_of(pyproject: str) -> str:
    return re.search(r'(?m)^version = "([^"]+)"', pyproject).group(1)


def main(argv) -> int:
    if argv[:1] == ["--sum"]:
        reds = summed(read_lists(lambda name: (HERE / name).read_text(encoding="utf-8")), [gather(pathlib.Path(source)) for source in argv[1:]])
        print("\n".join(reds) or "no frequency differs over the rounds")
        return 1 if reds else 0
    if argv[:1] == ["--settle-list"]:
        lists = read_lists(lambda name: (HERE / name).read_text(encoding="utf-8"))
        got = gather(pathlib.Path(argv[1]))
        pages = settle_pages(lists, compare(got, lists)[0], unheard(lists, got)) if got["pages"] else []
        jobs, slow = second_jobs(got, pages)
        lines = ["\t".join(key) for key in pages if key not in slow]
        pathlib.Path(argv[2]).write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")
        print("\n".join([f"{len(lines)} pages for the second round, one for each system, jobs {jobs}", *lines]))
        for key, seconds in sorted(slow.items()):
            print("too slow for the second round, the verdict will be red: {} {} {:.0f} s".format(*key, seconds))
        if len(argv) > 3:  # the outputs of the step: how many pages, and the matrix of web-tests-part.yml
            shards, exclude = matrix(jobs, "f{}".format)
            with open(argv[3], "a", encoding="utf-8", newline="\n") as outputs:
                outputs.write("pages={}\njobs={}\nshards={}\nexclude={}\n".format(
                    len(lines), json.dumps({system: jobs.get(system, 0) for system in SYSTEMS}), json.dumps(shards), json.dumps(exclude)))
        return 0
    if argv[:1] == ["--parts"]:  # <MANIFEST.json> <the outputs of the step>: the jobs of the first round; INVPW_RETAIL_FIREFOX names the retail
        import folders  # beside this file

        lists = read_lists(lambda name: (HERE / name).read_text(encoding="utf-8"))
        tests = manifest_tests(json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8")), folders.run_folders())[0]
        suite = (HERE / "SHA").read_text(encoding="utf-8").strip()
        current = lists["header"] == header(suite, retail_version(os.environ["INVPW_RETAIL_FIREFOX"]))
        counts, shards, exclude = first_round(lists, tests, current)
        print(f"{len(tests)} tests in the folders, muted.tsv {'is' if current else 'is NOT'} for this suite and retail: {counts} jobs")
        with open(argv[2], "a", encoding="utf-8", newline="\n") as outputs:
            outputs.write("counts={}\nshards={}\nexclude={}\n".format(json.dumps(counts), json.dumps(shards), json.dumps(exclude)))
        return 0
    if argv[:1] == ["--studies"]:
        return study(pathlib.Path(argv[1]), read_lists(lambda name: (HERE / name).read_text(encoding="utf-8")), argv[2:])
    source, out, flags = pathlib.Path(argv[0]), pathlib.Path(argv[1]), argv[2:]
    base = flags[flags.index("--base") + 1] if "--base" in flags else None
    release = "--release" in flags or (base is not None and version_of(at(base, "pyproject.toml")) != version_of((ROOT / "pyproject.toml").read_text(encoding="utf-8")))
    lists = read_lists(lambda name: (HERE / name).read_text(encoding="utf-8"))
    got = gather(source)
    if not got["pages"]:
        print("no job wrote its list of pages")
        return 1
    shared, counted, known, unknown = [], [], [], []
    settled = gather(pathlib.Path(flags[flags.index("--settled") + 1])) if "--settled" in flags else None
    reds, differences, mute = judge(lists, got, release, shared, settled, counted, known, unknown)
    if base is not None and at(base, "wpt_bank/muted.tsv") is not None:
        reds += shortened(read_lists(lambda name: at(base, "wpt_bank/" + name) or ""), lists)
    out.mkdir(parents=True, exist_ok=True)
    replaced = settle(lists, got, differences, settled)[2]
    proposed(out, lists, got, {key: value for key, value in differences.items() if key not in replaced}, mute)
    write(out / "settled.tsv", [], ("system", "url", "subtest", "ours", "retail", "published"), counted)
    write(out / "known-frequency.tsv", [], ("system", "url", "subtest", "defect", "outcome", "ours", "retail", "published", "p"), known)
    (out / "unknown-frequency.json").write_text(json.dumps(unknown, indent=1) + "\n", encoding="utf-8")
    write_durations(source, out / "durations.json")
    times = sorted(json.loads(p.read_text(encoding="utf-8"))["seconds"] for p in source.rglob("time-*.json"))
    head = [
        f"pages {len(got['pages'])}, pages that give nothing in retail {len(mute)}, differences {len(differences)}, listed {len(lists['differences'])}, red {len(reds)}",
        "left out (not run): " + ", ".join(f"{kind} {len(urls)}" for kind, urls in sorted(got["left_out"].items())),
        f"jobs finished {len(times)}, seconds per job {times}",
        f"pages settled by the second round, one for each system, {len(settle_pages(lists, differences, unheard(lists, got))) if settled is not None else 0}, sub-tests counted in settled.tsv {len(counted)}",
        f"accepted as the Linux retail of the job (not red) {len(shared)}",
        *shared,
        f"sub-tests under a line of known-frequency.tsv (not red) {len(known)}",
        *("{} {} {}: {} {} ours {}, retail {}, published {} (p {})".format(*row) for row in known),
        *(line for why in ("to list", "line to look at")
          for found in [[e for e in unknown if e["why"] == why]]
          for line in ["frequencies, {} (not red, unknown-frequency.json) {}".format(why, len(found)),
                       *("{system} {page} {subtest}: {outcome} ours {ours}, retail {retail}, published {published} (p {p:.2g})".format(**e) for e in found)]),
    ]
    (out / "summary.txt").write_text("\n".join(head + reds) + "\n", encoding="utf-8")
    print("\n".join(head + reds[:200]))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
