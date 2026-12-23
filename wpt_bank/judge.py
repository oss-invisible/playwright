"""The one verdict of the web-platform-tests bank: joins the jobs and compares, sub-test by sub-test, the outcomes of ours with those of retail Firefox.

The reference is retail Firefox on Windows, for the Windows jobs and for the Linux jobs too: ours on Linux declares Windows.
A page of not_comparable.tsv for windows is one the Windows runner cannot answer (no sound device, camera, GL...): Linux compares
it with the Linux retail. One listed for linux is not compared on Linux either.

`judge.py <reports> <out> [--base <commit>] [--release]` is red when:

- a pass that had to run is missing;
- a page gives nothing in the retail of its job and muted.tsv does not list it, or muted.tsv lists a page that the folders do not hold;
- an outcome differs between the two sides and differences.tsv does not list it, lists other outcomes, or lists one that no longer differs (remove the line);
- a line names a class that classes.tsv does not hold, or, on a release, a class that is still open;
- a page listed for windows in not_comparable.tsv is neither judged on Linux nor listed for linux;
- a line of unstable.tsv holds one outcome only or MISSING, its times do not count those outcomes over the passes of a study, or it names
  a sub-test of differences.tsv; or the table is for another suite or retail, or does not name its study;
- against <base>, on the same suite and retail, differences.tsv, muted.tsv, not_comparable.tsv or unstable.tsv gained a line, or a line of unstable.tsv
  an outcome: the lists may only shorten.

unstable.tsv holds the sub-tests whose outcome retail itself does not settle, with the outcomes retail gave in a study of repeated runs
and how often each: there ours is not red as long as every outcome it gives is one of those of retail. Nothing of ours enters the table;
a sub-test that retail settles and ours does not is a difference. `judge.py <reports> <out> --study <run id>` writes it from the reports
of a study.

<out> gets the lists as this round would write them (what to copy when a line has to go), every difference with its messages, and the durations.
"""
from __future__ import annotations

import collections
import json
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
# the test server hands out ports of its own, and some sub-tests carry them in their name
PORT = re.compile(r"(\bport |:)\d{4,5}\b")

GUARD_S = {None: 30.0, "long": 90.0}  # seconds of silence after which a page has no result


def guard(test: dict, retail_seconds: dict) -> float:
    """How long a page may stay silent. Retail answers first: a page that kept it busy gets twice that time on either side."""
    return max(GUARD_S[test["timeout"]], 2 * retail_seconds.get(test["url"], 0.0))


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
    return {
        "unstable_header": unstable_head[0] if unstable_head else "",
        "study": next((line for line in unstable_head[1:] if re.fullmatch(r"# study \d+", line)), ""),
        "unstable": {(system, url, name): (retail, counts) for system, url, name, retail, counts in unstable},
        "header": muted_head[0] if muted_head else "",
        "muted": {(system, url): reason for system, url, reason in muted},
        "differences": {(system, url, name): (ours, retail, cls) for system, url, name, ours, retail, cls in table(read("differences.tsv"))[1]},
        "not_comparable": {(system, url): reason for system, url, reason in table(read("not_comparable.tsv"))[1]},
        "classes": {row[0]: row for row in table(read("classes.tsv"))[1]},
    }


def gather(source: pathlib.Path) -> dict:
    """What the jobs wrote: the pages of each, and every result by (system, url) and (side, pass)."""
    got = {"pages": {}, "results": collections.defaultdict(dict), "again": set(), "muted": set(), "suite": set(), "retail": set(), "systems": set(), "left_out": {}}
    for path in sorted(source.rglob("list-*.json")):
        listing = json.loads(path.read_text(encoding="utf-8"))
        system = listing["system"]
        got["systems"].add(system)
        got["suite"].add(listing["suite"])
        got["retail"].add(listing["retail"])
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


def compare(got: dict, lists: dict) -> tuple:
    """(differences with their messages, the pages that gave nothing in the retail of their job, the pages judged, the missing passes)"""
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
                differences[system, url, name] = (ours, retail, clean(sides["ours"][0][1]), clean(sides["retail"][0][1]))
    return differences, mute, judged, missing


def admitted(lists: dict, key: tuple, ours: str) -> bool:
    """True if retail itself does not settle the sub-test and gave every outcome ours gives here."""
    found = lists["unstable"].get(key)
    return found is not None and set(ours.split("/")) <= set(found[0].split("/"))


def counted(times: str, outcomes_of_retail: set) -> bool:
    """True if `times` ("FAIL:4/11 PASS:7/11") counts each admitted outcome at least once, over the passes of a study."""
    found = [re.fullmatch(r"(\w+):([1-9]\d*)/(\d+)", part) for part in times.split()]
    return (all(found) and {m[1] for m in found} == outcomes_of_retail and len(found) == len(outcomes_of_retail)
            and all(int(m[3]) == STUDY_PASSES for m in found) and sum(int(m[2]) for m in found) <= STUDY_PASSES)


def judge(lists: dict, got: dict, release: bool = False) -> tuple:
    """(the reds, the differences, the pages that gave nothing)"""
    differences, mute, judged, missing = compare(got, lists)
    reds = [f"missing: {line}" for line in missing]
    if len(got["suite"]) != 1 or len(got["retail"]) != 1:
        return reds + ["the jobs do not name one suite and one retail: {} {}".format(sorted(got["suite"]), sorted(got["retail"]))], differences, mute
    now = header(*got["suite"], *got["retail"])
    if lists["header"] != now:
        reds.append("muted.tsv is for '{}', this round is '{}': copy the lists of the verdict".format(lists["header"], now))
    reds += ["{} {}: gives nothing in retail and muted.tsv does not list it".format(*key) for key in sorted(mute) if key not in lists["muted"]]
    reds += ["{} {}: listed in muted.tsv and not among the tests".format(*key) for key in sorted(lists["muted"]) if key[0] in got["systems"] and key not in got["muted"] and key not in mute]
    for key, (ours, retail, *messages) in sorted(differences.items()):
        listed = lists["differences"].get(key)
        if admitted(lists, key, ours):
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
        if key[0] in got["systems"] and key not in differences:
            reds.append("{}: no longer differs: remove its line from differences.tsv".format(" ".join(key)))
    if lists["unstable"] and lists["unstable_header"] != now:
        reds.append("unstable.tsv is for '{}', this round is '{}': study the pages again".format(lists["unstable_header"], now))
    if lists["unstable"] and not lists["study"]:
        reds.append("unstable.tsv does not name its study: its second line is '# study <run id>'")
    for key, (retail, times) in sorted(lists["unstable"].items()):
        outcomes_of_retail = set(retail.split("/"))
        if len(outcomes_of_retail) < 2:
            reds.append("{}: unstable.tsv gives retail one outcome only, {}".format(" ".join(key), retail))
        if "MISSING" in outcomes_of_retail:
            reds.append("{}: unstable.tsv admits MISSING, which is not an outcome of retail".format(" ".join(key)))
        if not counted(times, outcomes_of_retail):
            reds.append("{}: unstable.tsv counts '{}', not the times of {} over {} passes".format(" ".join(key), times, retail, STUDY_PASSES))
        if key in lists["differences"]:
            reds.append("{}: listed in differences.tsv and in unstable.tsv".format(" ".join(key)))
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
    names = ["differences", "muted", "not_comparable"] + (["unstable"] if base["unstable_header"] else [])
    reds = [f"{key}: a new line of {name}.tsv: the list may only shorten" for name in names for key in sorted(set(lists[name]) - set(base[name]))]
    if base["unstable_header"]:
        reds += [f"{key}: a new outcome in its line of unstable.tsv: the list may only shorten" for key, (retail, _) in sorted(lists["unstable"].items())
                 if key in base["unstable"] and not set(retail.split("/")) <= set(base["unstable"][key][0].split("/"))]
    return reds


def studied(lists: dict, got: dict) -> tuple:
    """The rows of unstable.tsv a study gives: every sub-test with more than one outcome in retail, Windows retail for a Linux page
    that is judged against it, with the times each outcome came; and the pages left out because their retail did not run all the passes.
    A pass where retail gave no result tells nothing, and a sub-test that is absent is not an outcome."""
    rows, short = [], []
    for system, url in sorted(got["pages"]):
        where = "windows" if system == "linux" and borrows(url, lists, got["muted"]) else system
        found = [result for (side, _), result in sorted(got["results"].get((where, url), {}).items()) if side == "retail"]
        if len(found) != STUDY_PASSES:
            short.append(f"{system} {url}: {len(found)} passes of retail")
            continue
        found = [result for result in found if answered(result)]
        for name in sorted({name for result in found for name in result}):
            seen = collections.Counter(result[name][0] for result in found if name in result)
            if len(seen) > 1:
                rows.append((system, url, name, "/".join(sorted(seen)), " ".join(f"{status}:{seen[status]}/{STUDY_PASSES}" for status in sorted(seen))))
    return rows, short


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
    source, out, flags = pathlib.Path(argv[0]), pathlib.Path(argv[1]), argv[2:]
    base = flags[flags.index("--base") + 1] if "--base" in flags else None
    release = "--release" in flags or (base is not None and version_of(at(base, "pyproject.toml")) != version_of((ROOT / "pyproject.toml").read_text(encoding="utf-8")))
    lists = read_lists(lambda name: (HERE / name).read_text(encoding="utf-8"))
    got = gather(source)
    if not got["pages"]:
        print("no job wrote its list of pages")
        return 1
    if "--study" in flags:
        if len(got["suite"]) != 1 or len(got["retail"]) != 1:
            print("the jobs do not name one suite and one retail: {} {}".format(sorted(got["suite"]), sorted(got["retail"])))
            return 1
        out.mkdir(parents=True, exist_ok=True)
        rows, short = studied(lists, got)
        write(out / "unstable.tsv", [header(min(got["suite"]), min(got["retail"])), "# study " + flags[flags.index("--study") + 1]],
              ("system", "url", "subtest", "retail", "times"), rows)
        print("\n".join(short + [f"{len(rows)} sub-tests that retail does not settle"]))
        return 0
    reds, differences, mute = judge(lists, got, release)
    if base is not None and at(base, "wpt_bank/muted.tsv") is not None:
        reds += shortened(read_lists(lambda name: at(base, "wpt_bank/" + name) or ""), lists)
    out.mkdir(parents=True, exist_ok=True)
    proposed(out, lists, got, differences, mute)
    write_durations(source, out / "durations.json")
    times = sorted(json.loads(p.read_text(encoding="utf-8"))["seconds"] for p in source.rglob("time-*.json"))
    head = [
        f"pages {len(got['pages'])}, pages that give nothing in retail {len(mute)}, differences {len(differences)}, listed {len(lists['differences'])}, red {len(reds)}",
        "left out (not run): " + ", ".join(f"{kind} {len(urls)}" for kind, urls in sorted(got["left_out"].items())),
        f"jobs finished {len(times)}, seconds per job {times}",
    ]
    (out / "summary.txt").write_text("\n".join(head + reds) + "\n", encoding="utf-8")
    print("\n".join(head + reds[:200]))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
