"""Runs one part of the upstream suite on one side, one pytest process per file, so a crashed process loses one file and not the part."""
import argparse
import hashlib
import importlib.metadata
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
FILE_LIMIT_S = 900


def test_files(suite: pathlib.Path):
    found = []
    for tree in ("sync", "async"):
        found += sorted((suite / "tests" / tree).rglob("test_*.py"))
    return [path.relative_to(suite).as_posix() for path in found]


def part_of(name: str, parts: int) -> int:
    """The part of a file: a fixed function of its name."""
    return int(hashlib.sha256(name.encode()).hexdigest(), 16) % parts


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
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    extra = []
    if args.side == "ours":
        env["PYTHONPATH"] = os.pathsep.join([str(HERE), str(HERE / "shim")])
        extra = ["-p", "plugin_ours"]
    elif importlib.metadata.version("playwright") != "1.61.0":
        print("the stock side needs playwright 1.61.0, found " + importlib.metadata.version("playwright"))
        return 1
    names = [name for name in test_files(suite) if part_of(name, args.parts) == args.part]
    if not names:
        print("no test file in this part: the suite was not checked out")
        return 1
    codes = []
    for name in names:
        report = out / (name.replace("/", "__")[:-3] + ".xml")
        command = [sys.executable, "-m", "pytest", name, "--browser", "firefox", "--timeout", "90", "-p", "no:rerunfailures",
                   "--junitxml", str(report), *extra]
        print("::group::" + name, flush=True)
        try:
            code = subprocess.run(command, cwd=suite, env=env, timeout=FILE_LIMIT_S).returncode
        except subprocess.TimeoutExpired:
            code = "limit"
        print("::endgroup::", flush=True)
        print(f"{name}\t{code}", flush=True)
        codes.append(f"{name}\t{code}\t{int(report.exists())}")
    (out / "files.tsv").write_text("\n".join(codes) + "\n", encoding="utf-8")
    # A census: red tests are the data. Red only when the harness itself did not work (no report at all).
    return 0 if any(out.glob("*.xml")) else 1


if __name__ == "__main__":
    sys.exit(main())
