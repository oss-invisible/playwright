"""The rows a change adds to the registry are proved on GitHub: each test must fail on the code before its fix.

The proof itself is the checker of the core's main (`ci_regressions.py prove`, read from there and never from this branch). This script prepares what it
needs in this repository and says what it cannot prove:

* ``plan``: does a system need the engine? Only when the change adds at least one browser test (a test of a suite whose marker is ``e2e``) that can be proved on it.
  With no such row the job ends with the unit tests and installs no engine.
  ``plan`` also says whether a system needs Playwright's own Firefox next to ours: a browser row of a suite with ``stock_firefox``.
* ``run``: each row that can be proved here (browser and unit) first runs on the code of the change, in the environment of the proof, and has to pass: a row
  that fails or is skipped there is red, or a test that lacks something of this job would fail on the old code for that reason and count as proved. Then the
  registry without the rows that cannot be proved here goes to the checker; each removed row is named with its reason, and the last line holds the two counts.

A row cannot be proved on a system when every browser suite of that system that holds its test needs what this job does not have: root (``needs_root``), the
browser sandbox of a normal user (``needs_userns``) or the dual-stack lab (the suites ``wrapper.e2e.dualstack.*``). The suite decides, never a list written by
hand. Every other row is proved, and a row that does not fail, is skipped or errors on the old code is red (the rules of the checker).

An heir (a row whose ``replaced.old`` is a row of main that the branch no longer holds) never leaves the proof in silence: the row of main it stands for would
go with it. One that this system cannot run is named with the system of this run that proves it, on a ``JUDGE`` line, and is red when there is none. One whose
fix is in another repository is proved by no run (that repository's registry does not hold it), so it is red unless it only gives main's test a new name.

tests.yml splits the proof in two rounds (``--rows``): ``browserless`` proves in the short check the rows that open no browser, with no engine, and
``browser`` proves in the full round the ones that do and names the ones that cannot be proved here. Every new row belongs to one of the two, never to none.
Without the option one round proves them all.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
OSES = ("linux", "windows")
ROWS = ("", "browserless", "browser")  # which rows a round proves: all of them, those that open no browser, those that do
DUALSTACK_PREFIX = "wrapper.e2e.dualstack."


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


def holds(entry: str, test: str) -> bool:
    """Does the entry of a suite (a folder, a file or a node id) hold the row's test?"""
    file, sep, _ = test.partition("::")
    bare = test.split("[", 1)[0]
    if "::" in entry:
        return entry in (test, bare) or entry.startswith(bare + "[") or (not sep and entry.split("::", 1)[0] == file)
    return entry == file or (not entry.endswith(".py") and file.startswith(entry.rstrip("/") + "/"))


def browser_suites(test: str, suites: list[dict], os_name: str) -> list[dict]:
    """The suites with the marker ``e2e`` that run on `os_name` and hold `test`."""
    return [s for s in suites
            if s.get("marker") == "e2e" and os_name in s.get("os", []) and any(holds(e, test) for e in s.get("tests", []))]


def missing_here(suite: dict, os_name: str) -> str | None:
    """What the suite needs on `os_name` that this job does not have, or None."""
    if suite["id"].startswith(DUALSTACK_PREFIX):
        return "the dual-stack lab"
    if os_name in (suite.get("needs_root") or []):
        return "root"
    if suite.get("needs_userns"):
        return "the browser sandbox of a normal user"
    return None


def wants_stock(engine: list[dict], suites: list[dict], os_name: str) -> bool:
    """Does a browser row of this system sit in a suite that puts Playwright's own Firefox next to ours (``stock_firefox``: true, or the systems)?"""
    return any(s.get("stock_firefox") is True or os_name in (s.get("stock_firefox") or [])
               for row in engine for s in browser_suites(row["test"], suites, os_name))


def wants_retail(engine: list[dict], suites: list[dict], os_name: str) -> bool:
    """Does a browser row of this system sit in a suite that installs the retail Firefox reference (``needs_retail``: true, or the systems)?"""
    return any(s.get("needs_retail") is True or os_name in (s.get("needs_retail") or [])
               for row in engine for s in browser_suites(row["test"], suites, os_name))


def not_set_up(test: str, suites: list[dict], os_name: str) -> str:
    """What the suites of the row declare that this job does not set up, and where it is added; empty when they declare none of it."""
    found = ["suite %s declares %s" % (s["id"], key) for s in browser_suites(test, suites, os_name) for key, declared in (
        ("runner_image", os_name in (s.get("runner_image") or {})),
        ("location_service", s.get("location_service") is True or os_name in (s.get("location_service") or [])),
        ("extra_steps", bool(s.get("extra_steps")))) if declared]
    if not found:
        return "compare the job with the suite's job in .github/workflows/tests.yml or e2e.yml"
    return ("%s, which this job does not set up: add it to .github/workflows/regressions-prove.yml, or an exemption to missing_here() in "
            "scripts/ci_regressions_prove.py" % ", ".join(found))


def passes_on_the_change(row: dict, root: Path, junit: Path, timeout: float) -> str | None:
    """None when the row's test ran and passed on the code of the change, else what happened."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    env.pop("PYTHONPATH", None)
    if (root / "src").is_dir():
        env["PYTHONPATH"] = str(root.resolve() / "src")
    test = row["test"][len("tree:"):] if row["test"].startswith("tree:") else row["test"]
    if test.startswith("node:"):
        return "this job does not run a node: row on the code of the change"
    cmd = [sys.executable, "-m", "pytest", test, "-q", "-p", "no:cacheprovider", "-o", "addopts=", "--rootdir", str(root.resolve()),
           "--junit-xml", str(junit)]
    try:
        done = subprocess.run(cmd, cwd=str(root), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return "it did not finish in %d seconds" % timeout
    tail = " | ".join([line.strip() for line in (done.stdout + "\n" + done.stderr).splitlines() if line.strip()][-2:])
    cases = list(ET.parse(junit).getroot().iter("testcase")) if junit.is_file() else []
    if done.returncode != 0 or not cases:
        return "pytest exit %d: %s" % (done.returncode, tail)
    if any(case.find("skipped") is not None for case in cases):
        return "it is skipped: %s" % tail
    return None


def split(rows: list[dict], suites: list[dict], os_name: str, repo: str) -> tuple[list[tuple[dict, str]], list[dict], list[dict]]:
    """(the rows that cannot be proved here, with the reason; the browser rows that need the engine; every row that is proved here) among the new rows of a
    system."""
    refused: list[tuple[dict, str]] = []
    engine: list[dict] = []
    provable: list[dict] = []
    for row in rows:
        test, fix = row.get("test"), row.get("fix")
        if not isinstance(test, str) or os_name not in row.get("os", []) or "::" not in test and not test.endswith(".py"):
            continue
        if test.startswith(("gtest:", "xpcshell:", "compile:")):
            continue  # the checker proves these from the red run they name, not by running code here
        if not isinstance(fix, str) or fix.partition("@")[0].lower() != repo.lower():
            continue  # proved by the pull request of the repository that holds the fix
        holding = browser_suites(test, suites, os_name)
        if not holding:
            provable.append(row)  # not a browser test on this system: the unit environment proves it
            continue
        needs = [(s["id"], missing_here(s, os_name)) for s in holding]
        if all(why for _, why in needs):
            refused.append((row, "needs %s (suite %s)" % (needs[0][1], needs[0][0])))
        else:
            engine.append(row)
            provable.append(row)
    return refused, engine, provable


def of_round(rows: str, refused: list[tuple[dict, str]], engine: list[dict], provable: list[dict]):
    """What the round `rows` judges of a system's new rows: (the ones to name as not provable, the browser ones, the ones to prove, the tests it leaves to
    the other round)."""
    others = [row for row in provable if row not in engine]
    if rows == "browserless":
        return [], [], others, {row["test"] for row in engine} | {row["test"] for row, _ in refused}
    if rows == "browser":
        return refused, engine, engine, {row["test"] for row in others}
    return refused, engine, provable, set()


def heirs_of_main(rows: list[dict], main_rows: list[dict]) -> dict[str, str]:
    """{test of an heir: test of the row of main it stands for}: its ``replaced.old`` is a row of main that the branch no longer holds."""
    gone = {row.get("test") for row in main_rows} - {row.get("test") for row in rows}
    return {row["test"]: row["replaced"]["old"] for row in rows
            if isinstance(row.get("test"), str) and isinstance(row.get("replaced"), dict) and row["replaced"].get("old") in gone}


def proved_on(row: dict, suites: list[dict], os_name: str, repo: str) -> list[str]:
    """The systems of this workflow other than `os_name` that run the row, each with the round that does it."""
    found = []
    for other in OSES:
        _, engine, provable = split([row], suites, other, repo)
        if other != os_name and provable:
            found.append("%s (the %s rows)" % (other, "browser" if engine else "browserless"))
    return found


def this_run() -> str:
    """The URL of the GitHub run of this job; "this run" outside GitHub."""
    server, repo, run_id = (os.environ.get(name, "") for name in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    return "%s/%s/actions/runs/%s" % (server, repo, run_id) if server and repo and run_id else "this run"


def heirs_not_run_here(rows: list[dict], refused: list[tuple[dict, str]], suites: list[dict], core, args) -> int:
    """Says where every heir of a row of main that this system does not run is proved; returns how many no run proves."""
    main_rows, _ = core.load_registry(str(args.main_registry))
    heirs = heirs_of_main(rows, main_rows or [])
    why_refused = {row["test"]: why for row, why in refused}
    unproved = 0
    for row in rows:
        test = row.get("test")
        if test not in heirs or args.os_name not in row.get("os", []):
            continue
        overturned = row["replaced"].get("overturned")
        if test in why_refused:
            elsewhere = proved_on(row, suites, args.os_name, args.repo)
            if elsewhere:
                print("JUDGE %s: it stands for %s (a row of main) and is not run on %s (%s); it is proved on %s of %s%s"
                      % (test, heirs[test], args.os_name, why_refused[test], ", ".join(elsewhere), this_run(),
                         "; overturned: %s" % overturned if overturned else ""), flush=True)
                continue
            why = "%s on %s, and no other system of this workflow runs it" % (why_refused[test], args.os_name)
            how = "keep the row of main, or give the heir a test that a job of this workflow can run"
        # a gtest:, xpcshell: or compile: row names the run that proves it, and the checker reads that run
        elif (str(row.get("fix", "")).partition("@")[0].lower() != args.repo.lower() and not test.startswith(("gtest:", "xpcshell:", "compile:"))
                and (overturned or core._same_test(args.root, heirs[test], test) is not True)):
            why = "its fix is not a commit of %s, and it does not say what the row of main says" % args.repo
            how = ("keep the row of main, rename its test without changing it, or overturn its rule with a commit of this repository as `fix`")
        else:
            continue
        print("FAIL %s: it stands for %s, a row of main, and nothing proves it: %s. The row of main would leave without a proof. Fix: %s."
              % (test, heirs[test], why, how), flush=True)
        unproved += 1
    return unproved


def _inputs(args):
    core = _load("core_regressions", args.checker)
    verdict = _load("ci_verdict", HERE / "ci_verdict.py")
    rows, problems = core.load_registry(str(args.registry))
    if rows is None:
        raise SystemExit("FAIL %s: %s" % (args.registry, "; ".join(problems)))
    if not args.main_registry.is_file():
        raise SystemExit("FAIL there is no registry of the base to compare with (%s): the rows this change adds are not known. Fix: the base branch of the "
                         "change must hold ci/regressions.json and be fetched by the job." % args.main_registry)
    fresh, problems = core.new_rows(rows, str(args.main_registry))
    if problems:
        raise SystemExit("FAIL %s: %s" % (args.main_registry, "; ".join(problems)))
    return rows, fresh, verdict.effective_rows(str(args.suites)), core


def plan(args) -> int:
    _, fresh, suites, _ = _inputs(args)
    for os_name in OSES:
        engine = of_round(args.rows, *split(fresh, suites, os_name, args.repo))[1]
        lines = ["engine_%s=%s" % (os_name, "true" if engine else "false"),
                 "stock_%s=%s" % (os_name, "true" if wants_stock(engine, suites, os_name) else "false"),
                 "retail_%s=%s" % (os_name, "true" if wants_retail(engine, suites, os_name) else "false")]
        print("\n".join(lines))
        for row in engine:
            print("  %s: %s" % (os_name, row["test"]))
        if args.output:
            with open(args.output, "a", encoding="utf-8") as out:
                out.write("\n".join(lines) + "\n")
    return 0


def run(args, call=subprocess.run) -> int:
    rows, fresh, suites, core = _inputs(args)
    of_system = split(fresh, suites, args.os_name, args.repo)
    refused, _, provable, left = of_round(args.rows, *of_system)
    gone = {row["test"] for row, _ in refused} | left
    work = Path(tempfile.mkdtemp(prefix="prove-rows-"))
    # every refused row of the system, not only this round's: a round that leaves one to the other one says it too
    broken = heirs_not_run_here(rows, of_system[0], suites, core, args)
    for number, row in enumerate(provable):
        why = passes_on_the_change(row, args.root, work / ("change-%d.xml" % number), core.PROVE_TIMEOUT)
        if why:
            print("FAIL %s: the test does not pass even on the code of the change in this job: a preparation is missing, and a failure on the old code would "
                  "prove nothing (%s). Fix: %s" % (row["test"], why, not_set_up(row["test"], suites, args.os_name)), flush=True)
            gone.add(row["test"])
            broken += 1
    registry = work / "regressions.json"
    registry.write_text(json.dumps([r for r in rows if r.get("test") not in gone], indent=1), encoding="utf-8")
    junit = args.junit or work / "prove.xml"
    for row, why in refused:
        print("NOT PROVABLE HERE %s: %s" % (row["test"], why), flush=True)
    done = call([sys.executable, str(args.checker), "prove", "--registry", str(registry), "--main-registry", str(args.main_registry),
                 "--repo", args.repo, "--root", str(args.root), "--os", args.os_name, "--junit", str(junit)])
    proved = 0
    if Path(junit).is_file():
        proved = sum(1 for case in ET.parse(junit).getroot().iter("testcase") if case.find("failure") is None)
    print("proved %d, not provable here %d" % (proved, len(refused)), flush=True)
    return done.returncode or (1 if broken else 0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    for name in ("plan", "run"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--checker", type=Path, required=True, help="ci_regressions.py of the core's main, with ci_skips.py next to it")
        cmd.add_argument("--registry", type=Path, default=Path("ci/regressions.json"))
        cmd.add_argument("--main-registry", type=Path, required=True)
        cmd.add_argument("--suites", type=Path, default=Path("ci/required-suites.json"))
        cmd.add_argument("--repo", required=True)
        cmd.add_argument("--rows", choices=ROWS, default="")
        if name == "plan":
            cmd.add_argument("--output", default=os.environ.get("GITHUB_OUTPUT"))
        else:
            cmd.add_argument("--os", dest="os_name", required=True, choices=OSES)
            cmd.add_argument("--root", type=Path, default=Path("."))
            cmd.add_argument("--junit", type=Path, default=None)
    args = parser.parse_args(argv)
    return plan(args) if args.mode == "plan" else run(args)


if __name__ == "__main__":
    sys.exit(main())
