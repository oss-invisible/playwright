"""Runs one part of the upstream suite on one side, one pytest process per file.

When the process ends before its session does (a test that kills it, or FILE_LIMIT_S), the test that was running is recorded as failed
and the file is started again for the tests that have not run. No test runs twice.
"""
import argparse
import importlib.metadata
import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
FILE_LIMIT_S = 900
STOCK_VERSION = "1.61.0"


def test_files(suite: pathlib.Path):
    found = []
    for tree in ("sync", "async"):
        found += sorted((suite / "tests" / tree).rglob("test_*.py"))
    return [path.relative_to(suite).as_posix() for path in found]


def durations() -> dict:
    """Seconds of each file as last measured. It only balances the parts: no verdict reads it."""
    lines = (HERE / "durations.tsv").read_text(encoding="utf-8").splitlines()
    return {name: int(seconds) for name, seconds in (line.split("\t") for line in lines)}


def split(names, parts: int, seconds: dict):
    """The files of each part: longest first, each to the lightest part. The same list in every job."""
    usual = sum(seconds.values()) // max(len(seconds), 1)
    out, load = [[] for _ in range(parts)], [0] * parts
    for name in sorted(names, key=lambda n: (-seconds.get(n, usual), n)):
        lightest = load.index(min(load))
        out[lightest].append(name)
        load[lightest] += seconds.get(name, usual)
    return out


def without_tokens(environ) -> dict:
    return {k: v for k, v in environ.items() if k.upper() not in ("GITHUB_TOKEN", "GH_TOKEN")}


def test_name(nodeid: str) -> str:
    """The name of a test as a junit report writes it: the module and classes with dots, `::`, the test."""
    path, *rest = nodeid.split("::")
    return ".".join([path[:-3].replace("/", ".")] + rest[:-1]) + "::" + rest[-1]


def read_log(path: pathlib.Path):
    records = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                records.append(json.loads(line))
            except ValueError:
                pass  # the line a killed process was writing
    return records


def run_file(name, command, suite, env, out: pathlib.Path):
    """(`{test: (outcome, message)}` of the file, None or why the file is broken)."""
    log = out / (name.replace("/", "__")[:-3] + ".jsonl")
    skip = log.with_suffix(".skip")
    env = dict(env, OFFICIAL_LOG=str(log), OFFICIAL_SKIP=str(skip))
    results, ran = {}, []
    while True:
        log.unlink(missing_ok=True)
        try:
            code = subprocess.run(command, cwd=suite, env=env, timeout=FILE_LIMIT_S).returncode
        except subprocess.TimeoutExpired:
            code = "limit"
        records = read_log(log)
        running, new = None, 0
        for record in records:
            if "start" in record:
                running = record["start"]
            elif "end" in record:
                results[test_name(record["end"])] = (record["outcome"], record["message"])
                ran.append(record["end"])
                running, new = None, new + 1
        errors = [r for r in records if "collect_error" in r]
        if errors:
            return results, "collection failed: " + " ".join(errors[0]["message"].split())
        if any("done" in r for r in records):
            return results, None if code in (0, 1, 5) else f"exit {code}"
        if running is not None:
            results[test_name(running)] = ("failed", f"the process ended during this test (exit {code})")
            ran.append(running)
            new += 1
        if not new:
            return results, f"the process ended with no test run (exit {code})"
        skip.write_text(json.dumps(ran), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--side", choices=("stock", "ours"), required=True)
    parser.add_argument("--part", type=int, required=True)
    parser.add_argument("--parts", type=int, required=True)
    parser.add_argument("--suite", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    suite = pathlib.Path(args.suite).resolve()
    out = pathlib.Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    # The downloaded tests get no token of the job: it is there for the engine download, which the round did before.
    env = dict(without_tokens(os.environ), PYTHONUNBUFFERED="1", PYTHONPATH=str(HERE))
    extra = ["-p", "plugin_log", "-p", "plugin_ports"]
    if args.side == "ours":
        env["PYTHONPATH"] = os.pathsep.join([str(HERE), str(HERE / "shim")])
        extra += ["-p", "plugin_ours", "-p", "plugin_trace"]      # the trace of a test that fails
    elif importlib.metadata.version("playwright") != STOCK_VERSION:
        print(f"the stock side needs playwright {STOCK_VERSION}, found " + importlib.metadata.version("playwright"))
        return 1
    names = split(test_files(suite), args.parts, durations())[args.part]
    if not names:
        print("no test file in this part: the suite was not checked out")
        return 1
    tests, broken = {}, {}
    for name in names:
        command = [sys.executable, "-m", "pytest", name, "--browser", "firefox", "--timeout", "90", "-p", "no:rerunfailures", *extra]
        print("::group::" + name, flush=True)
        results, why = run_file(name, command, suite, env, out)
        print("::endgroup::", flush=True)
        tests.update(results)
        if why:
            broken[name] = why
            print(f"{name}: {why}", flush=True)
    (out / "part.json").write_text(json.dumps({"tests": tests, "broken": broken}), encoding="utf-8")
    # Red tests are not red here: the verdict is judge.py's, over every part.
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
