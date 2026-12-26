"""The one verdict of the official suite, and which sides a round has to run.

`plan <base>` prints `sides=[...]`: the stock side runs only when the version of this package, the commit of the suite or one of the lists
differs from <base>. `judge <reports> <out> [--stock] [--base <commit>] [--release]` reads `r-<side>-<os>-<part>/part.json` and is red when:

- a test of stock.tsv did not run on the wrapper, or a test ran that stock.tsv does not hold;
- a test does not end here as it ends on the stock client and differences.tsv does not list it, or it is listed and now does (remove the line);
- a listed test of a refused feature fails with a message that does not name it (groups.tsv). The message of the call is read; the one of the
  teardown only when the call ended in a timeout;
- a test of a group of class `race` (a race whose cause is proven, fixed by an engine or a change not yet in use) fails with another
  message of the call; it alone may also end as on stock, its line stays until the fix is in use, and a release cannot carry it, unless the
  group says in `fixed_by` which newer engine fixes it (`firefox-<n>`);
- a test of a group of class `engine` (something only the engine can do, not a race) ends the same way every time: it is red when it ends
  as on stock, and it takes `fixed_by` as a race does;
- on that engine or a newer one a line of such a group is red, in every round: the fix is in use;
- the message of a group accepts two failures with nothing in common (`.*`);
- a group says `fixed_by` and is not a race or an engine gap with a message and a source;
- with --stock, the fresh outcomes of stock are not those of stock.tsv. The stock side is there to justify a red of ours: a test that
  stock.tsv holds as passed, that failed or ended in error on stock this time and that either passes on the wrapper or fails or
  ends in error there with its line in differences.tsv is printed and is not red;
- against <base>, on the same commit of the suite, stock.tsv lost a test, or differences.tsv gained a line that is not a difference decided
  now: its group has to be new in groups.tsv, closed (open `no`), not a race, name the whole message of the failure, and give as source what
  retail Firefox does, `retail: <study repository> <file>.md, <value>`; or it is a race that a newer engine fixes: a new group of class
  `race` with `fixed_by` above the engine of the round, the whole message of the failure, as source the proof of the cause,
  `proof: <owner>/<repo>/actions/runs/<id>, <file>:<line>`, and one test only; a new group of class `engine` comes in the same way;
- the version of this package differs from <base> (or --release) and a line of differences.tsv belongs to a group still open.

The engine of a round is the first number of this package, or that of the candidate `ci/engine-candidate.json` points at when it is newer.

One ending is declared and counts as passed, on both sides: the page errors test of the suite receiving every error in order except the
last ones, which the browser, the stock one included, can deliver after the answer of the evaluate that raised them.
"""
import csv
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SYSTEMS = ("linux", "windows")
LISTS = ("SHA", "differences.tsv", "groups.tsv", "stock.tsv")
# How many tests of one system may be read as "stock failed this time" in one run. With more, the stock side is what broke and the run compares
# nothing. The most seen in the 64 branch runs with a verdict from 23 December, once the notes existed: 1 on linux (run 51400527787), 1 on
# windows (run 51343695078). The number only goes down.
MOST_STOCK_ALONE_FAILED = {"linux": 1, "windows": 1}

#: plugin_log writes a test that failed in its call and then in its teardown as "<call> | teardown: <teardown>".
TEARDOWN = " | teardown: "
#: A call that only says it waited too long: what the client refused can be named by the teardown alone (an event listener raises, the call
#: waits for the event, the close raises the refusal again). "load not reached" is the text of the client before F178z, which says
#: "Timeout Nms exceeded" as stock does: that branch goes when the suite no longer runs a core that writes the old text.
WAITED = r"load not reached in \d+s|Timeout \d+ms exceeded"


def table(text: str):
    lines = [line for line in text.splitlines() if line and not line.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t", quoting=csv.QUOTE_NONE))


def read_stock(text: str) -> dict:
    """{(system, test): outcome}"""
    return {(system, row["test"]): row[system] for row in table(text) for system in SYSTEMS if row[system] != "-"}


def read_differences(text: str) -> dict:
    """{(system, test): group}"""
    rows = table(text)
    out = {(row["system"], row["test"]): row["group"] for row in rows}
    if len(out) != len(rows):
        raise ValueError("differences.tsv lists a test twice for one system")
    return out


def read_groups(text: str) -> dict:
    return {row["group"]: row for row in table(text)}


FIXED_BY = re.compile(r"firefox-(\d+)")


def engine_in_use() -> int:
    """The number of the engine of the round: the first of this package, or of the candidate this line points at."""
    engine = int(version_of((ROOT / "pyproject.toml").read_text(encoding="utf-8")).split(".")[0])
    pointer = ROOT / "ci" / "engine-candidate.json"
    if pointer.exists():
        engine = max(engine, int(FIXED_BY.match(json.loads(pointer.read_text(encoding="utf-8"))["seal_tag"]).group(1)))
    return engine


# The classes of the groups a newer engine fixes: they take `fixed_by`, and a new line of theirs takes the proof of the cause.
FIXABLE = ("race", "engine")


def fixing_engine(group: dict):
    """The engine that fixes this group; None when the group does not say it, or says it where it cannot."""
    said = FIXED_BY.fullmatch(group.get("fixed_by") or "")
    if said and group.get("class") in FIXABLE and group.get("message") not in (None, "", "-") and group.get("source"):
        return int(said.group(1))
    return None


def read_reports(root) -> tuple:
    """({(side, system): {test: (outcome, message)}}, the files that are broken)"""
    results, broken = {}, []
    for folder in sorted(pathlib.Path(root).glob("r-*")):
        _, side, system, _part = folder.name.split("-")
        report = folder / "part.json"
        if not report.exists():
            broken.append(f"{folder.name}: no part.json")
            continue
        data = json.loads(report.read_text(encoding="utf-8"))
        results.setdefault((side, system), {}).update({test: tuple(value) for test, value in data["tests"].items()})
        broken += [f"{folder.name}: {name}: {why}" for name, why in sorted(data["broken"].items())]
    return results, broken


def stock_alone_failed(recorded, fresh, ours, listed) -> bool:
    """stock.tsv says stock passes the test and this time it failed it or ended in error. The stock side only justifies a red of ours, so it
    is not ours to answer for when we pass the test, or when we fail it (or end in error) and its line in differences.tsv already says so."""
    return recorded == "passed" and fresh in ("failed", "error") and (ours == "passed" or (listed and ours in ("failed", "error")))


LATE_ERRORS_TESTS = tuple(f"tests.{api}.test_page_event_pageerror::test_page_errors_should_work[firefox]" for api in ("async", "sync"))


# Two failure messages with nothing in common: a `message` of groups.tsv that takes both names no failure.
UNRELATED = ("zq 0", "AssertionError: kx")


def named(group, message: str) -> bool:
    """Whether the message is the one of the group: a decided difference states the whole message, the others a part of it. It is the
    message of the call; a race is never named by its teardown."""
    source = group.get("source", "")
    find = re.fullmatch if RETAIL_SOURCE.match(source) or RACE_PROOF.match(source) else re.search
    call, _, teardown = message.partition(TEARDOWN)
    if find(group["message"], call) is not None:
        return True
    return group.get("class") not in FIXABLE and bool(re.search(WAITED, call)) and find(group["message"], teardown) is not None


def accepts_any_failure(group) -> bool:
    """Read as `named` reads it: an empty message, `.` or `^` take any failure where only a part has to match."""
    return group.get("message", "-") != "-" and all(named(group, sentence) for sentence in UNRELATED)


def only_the_last_errors_are_missing(message: str) -> bool:
    """The exact message plugin_log writes, from the whole list the test received, when the last errors had not arrived."""
    return re.fullmatch(r"late page errors: error\d+ to error\d+ of 301, in order, the last ones had not arrived", message) is not None


def settle(results, notes) -> None:
    for (side, system), tests in sorted(results.items()):
        for test in LATE_ERRORS_TESTS:
            outcome, message = tests.get(test, ("missing", ""))
            if outcome == "failed" and only_the_last_errors_are_missing(message):
                tests[test] = ("passed", "")
                notes.append(f"{system} {test}: {side} received every error but the last ones (declared, counts as passed)")


def judge(stock, differences, groups, results, broken, fresh_stock=False, release=False, notes=None, engine=None) -> list:
    reds = [f"broken: {line}" for line in broken]
    reds += [f"group {name}: fixed_by names the engine that fixes a race or an engine gap: it takes that class, a message, a source and firefox-<n>"
             for name, group in sorted(groups.items()) if group.get("fixed_by") and fixing_engine(group) is None]
    reds += [f"group {name}: its message accepts any failure, it has to name the failure it stands for"
             for name, group in sorted(groups.items()) if accepts_any_failure(group)]
    engine = engine_in_use() if engine is None else engine
    for key, group in sorted(differences.items()):
        fixer = fixing_engine(groups[group]) if group in groups else None
        if group not in groups:
            reds.append(f"{key}: group {group} is not in groups.tsv")
        elif fixer is not None and fixer <= engine:
            reds.append(f"{key}: group {group} is fixed by firefox-{fixer} and the engine in use is firefox-{engine}: remove its line")
        elif release and groups[group]["open"] == "yes" and fixer is None:
            reds.append(f"{key}: group {group} is still open, a release cannot carry it")
        if group in groups and groups[group].get("class") == "race" and groups[group]["message"] == "-":
            reds.append(f"{key}: group {group} is a race and names no message, it would accept any failure")
        if key not in stock:
            reds.append(f"{key}: listed in differences.tsv and not in stock.tsv")
    for system in SYSTEMS:
        ours = results.get(("ours", system), {})
        for (name_system, test), expected in sorted(stock.items()):
            if name_system != system:
                continue
            if test not in ours:
                reds.append(f"{system} {test}: did not run on the wrapper")
                continue
            outcome, message = ours[test]
            group = differences.get((system, test))
            if group is None:
                if outcome != expected:
                    reds.append(f"{system} {test}: {outcome}, stock {expected}, not listed: {message}")
            elif outcome == expected:
                if groups.get(group, {}).get("class") != "race":
                    reds.append(f"{system} {test}: {outcome} as stock: remove its line from differences.tsv")
            elif group in groups and groups[group]["message"] != "-" and not named(groups[group], message):
                reds.append(f"{system} {test}: listed as {group} and the message does not name the refused feature: {message}")
        reds += [f"{system} {test}: ran and is not in stock.tsv" for test in sorted(ours) if (system, test) not in stock]
        if fresh_stock:
            fresh = results.get(("stock", system), {})
            alone = []
            for test in sorted({t for s, t in stock if s == system} | set(fresh)):
                was, now = stock.get((system, test)), fresh.get(test, ("missing",))[0]
                if stock_alone_failed(was, now, ours.get(test, ("missing",))[0], (system, test) in differences):
                    alone.append(test)
                    if notes is not None:
                        notes.append(f"{system} {test}: stock failed this time and the wrapper does not depend on it (not red)")
                elif was != now:
                    reds.append(f"{system} {test}: stock.tsv says {was}, stock gave {now}")
            if len(alone) > MOST_STOCK_ALONE_FAILED[system]:
                reds.append(f"{system}: stock failed this time {len(alone)} tests, more than the {MOST_STOCK_ALONE_FAILED[system]} ever seen, "
                            f"so the comparison proves nothing: {', '.join(alone[:20])}")
    return reds


RETAIL_SOURCE = re.compile(r"retail: \S+ \S+\.md, .*\S")


RACE_PROOF = re.compile(r"proof: [\w.-]+/[\w.-]+/actions/runs/\d+(?:/job/\d+)?, [\w./-]+:\d+.*")


def not_a_proven_race(name: str, group, tests: int, engine: int):
    """Why a new line of a race does not come in; None when it does."""
    fixer = fixing_engine(group)
    if fixer is None or fixer <= engine:
        return f"group {name} is a {group['class']} that no engine newer than firefox-{engine} fixes (fixed_by)"
    if not RACE_PROOF.match(group["source"]):
        return f"group {name} does not give the proof of the cause (proof: <owner>/<repo>/actions/runs/<id>, <file>:<line>)"
    if tests != 1:
        return f"group {name} is a new {group['class']} with {tests} tests: one group for one test"
    return None


def not_a_decided_difference(name: str, base_groups, groups, tests: int, engine: int):
    """Why the group of a new line does not let it in; None when it does."""
    if name in base_groups:
        return f"group {name} is not new: the list may only shorten"
    group = groups.get(name)
    if group is None:
        return f"group {name} is not in groups.tsv"
    if group["class"] not in FIXABLE and group["open"] != "no":
        return f"group {name} is not closed: a new line states a decided difference, not an open one or a race"
    if group["message"] in ("", "-"):
        return f"group {name} names no message"
    if group["class"] in FIXABLE:
        return not_a_proven_race(name, group, tests, engine)
    if not RETAIL_SOURCE.match(group["source"]):
        return f"group {name} does not say what retail does (retail: <study repository> <file>.md, <value>)"
    return None


def shortened(base_stock, stock, base_differences, differences, base_groups, groups, engine=None) -> list:
    engine = engine_in_use() if engine is None else engine
    reds = []
    for key in sorted(differences):
        name = differences[key]
        what = "a new line of differences.tsv"
        if key in base_differences:
            # A line of the base is judged again when its group became a race: the key is old, the difference it declares is not.
            was_fixable = base_differences[key] == name and (base_groups.get(name) or {}).get("class") in FIXABLE
            if was_fixable or (groups.get(name) or {}).get("class") not in FIXABLE:
                continue
            what = "a line of differences.tsv moved to " + ("a race" if groups[name]["class"] == "race" else "an engine gap")
        tests = {test for (_system, test), group in differences.items() if group == name}
        why = not_a_decided_difference(name, base_groups, groups, len(tests), engine)
        if why:
            reds.append(f"{key}: {what}: {why}")
    reds += [f"{key}: stock.tsv lost this test" for key in sorted(set(base_stock) - set(stock))]
    return reds


def proposed(out: pathlib.Path, stock, differences, results, fresh_stock) -> None:
    """The two lists as this round would write them: what to copy when a line has to go or stock has to be read again."""
    if fresh_stock:
        fresh = {(system, test): value[0] for (side, system), tests in results.items() if side == "stock" for test, value in tests.items()}
        for (system, test), now in fresh.items():
            ours = results.get(("ours", system), {}).get(test, ("missing",))[0]
            if stock_alone_failed(stock.get((system, test)), now, ours, (system, test) in differences):
                fresh[(system, test)] = stock[(system, test)]
        stock = fresh
    now = {}
    for (system, test), expected in stock.items():
        value = results.get(("ours", system), {}).get(test)
        if value is not None and value[0] != expected:
            now[(system, test)] = differences.get((system, test), "F178z")
    out.mkdir(parents=True, exist_ok=True)
    head = (HERE / "stock.tsv").read_text(encoding="utf-8").splitlines()[0]
    names = sorted({test for _, test in stock})
    rows = [head, "test\tlinux\twindows"] + ["\t".join([t, stock.get(("linux", t), "-"), stock.get(("windows", t), "-")]) for t in names]
    (out / "stock.tsv").write_bytes(("\n".join(rows) + "\n").encode())
    rows = ["test\tsystem\tgroup"] + [f"{test}\t{system}\t{now[(system, test)]}" for system, test in sorted(now, key=lambda k: (k[1], k[0]))]
    (out / "differences.tsv").write_bytes(("\n".join(rows) + "\n").encode())


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


def at(base: str, path: str):
    """The file at <base>, None when <base> does not hold it. A <base> that cannot be read is an error, never "no file"."""
    if git("cat-file", "-e", base + "^{commit}").returncode:
        raise SystemExit(f"the base commit {base} is not in this checkout")
    got = git("show", f"{base}:{path}")
    return got.stdout if got.returncode == 0 else None


def version_of(pyproject: str) -> str:
    return re.search(r'(?m)^version = "([^"]+)"', pyproject).group(1)


def stock_needed(base: str) -> bool:
    for name in LISTS:
        if at(base, f"official_suite/{name}") != (HERE / name).read_text(encoding="utf-8"):
            return True
    return raises_the_version(base)


def raises_the_version(base: str) -> bool:
    """A change that raises the number of the package is a release: an open group stays only if a newer engine fixes it."""
    return version_of(at(base, "pyproject.toml")) != version_of((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def main(argv) -> int:
    if argv[0] == "plan":
        print("sides=" + json.dumps(["ours", "stock"] if stock_needed(argv[1]) else ["ours"]))
        return 0
    reports, out = argv[1], pathlib.Path(argv[2])
    flags = argv[3:]
    fresh = "--stock" in flags
    release = "--release" in flags or ("--base" in flags and raises_the_version(flags[flags.index("--base") + 1]))
    stock = read_stock((HERE / "stock.tsv").read_text(encoding="utf-8"))
    differences = read_differences((HERE / "differences.tsv").read_text(encoding="utf-8"))
    groups = read_groups((HERE / "groups.tsv").read_text(encoding="utf-8"))
    results, broken = read_reports(reports)
    notes = []
    settle(results, notes)
    reds = judge(stock, differences, groups, results, broken, fresh, release, notes)
    if "--base" in flags:
        base = flags[flags.index("--base") + 1]
        pinned = at(base, "official_suite/SHA")
        if pinned is None and "--lists-required" in flags:
            reds.append(f"the base commit {base} holds no official_suite lists, so nothing says they only shortened")
        if pinned == (HERE / "SHA").read_text(encoding="utf-8"):
            reds += shortened(read_stock(at(base, "official_suite/stock.tsv")), stock,
                              read_differences(at(base, "official_suite/differences.tsv")), differences,
                              read_groups(at(base, "official_suite/groups.tsv")), groups)
    # A message can hold half a surrogate pair (a test about lone surrogates), and no file or console takes one.
    reds, notes = ([line.encode("utf-8", "backslashreplace").decode() for line in lines] for lines in (reds, notes))
    proposed(out, stock, differences, results, fresh)
    (out / "red.txt").write_text("".join(line + "\n" for line in reds), encoding="utf-8")
    print(f"{len(stock)} tests expected, {len(differences)} listed differences, {len(reds)} red")
    print("\n".join(notes + reds[:200]))
    return 1 if reds else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
