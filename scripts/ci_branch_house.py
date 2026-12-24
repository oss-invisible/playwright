#!/usr/bin/env python3
"""The wheelhouse of a branch round: what `ci_published_set.py install` and `install_candidate` read, made by the round itself.

The gate of the series builds a wheelhouse in its `py-deps` job (`.github/workflows/py-deps.yml`). A round of a branch of this repository has no such job: `py-deps.yml` reads its
resolver from the repository that calls it, and this repository has no `platform/ci/src/`. So the job builds the same house, for the platform it runs on, with the same pip
commands, and the A/B oracles of the round find a control (the published set) and a candidate venv exactly where the gate's jobs find them.

    python scripts/ci_branch_house.py build --house DIR [--core-wheel-dir DIR]

What DIR holds when `build` is green (the shape `ci_published_set.install` and `.install_candidate` read; DIR is `$RUNNER_TEMP/py-deps`, the folder `ci_ab_host.candidate_python` reads):

    lock.txt              a copy, byte for byte, of ci/py-lock/gate.txt (the third-party lock of the gate)
    <third-party>.whl     the wheels of that lock for this platform: pip download --only-binary=:all: --require-hashes --no-deps -r ci/py-lock/gate.txt
    published/            the two wheels of ci/py-lock/published.txt (invisible-core, invisible-playwright as published), the same pip download
    invisible_core-*.whl  exactly ONE wheel of the candidate's core: the one core-from-branch downloaded (`--core-wheel-dir`, when that folder exists), else the one of the index
                          at the version this job installed (`pip download invisible-core==<version> --only-binary=:all: --no-deps`)
    invisible_playwright-*.whl   exactly ONE wheel of the candidate's wrapper: `pip wheel --no-deps` of this checkout

Exit codes: 0 green, 1 red (the finding is printed, with where, what and how), 2 the command could not run.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE_LOCK = ROOT / "ci" / "py-lock" / "gate.txt"
PUBLISHED_LOCK = ROOT / "ci" / "py-lock" / "published.txt"
PUBLISHED_DIR = "published"
CORE = "invisible-core"
WRAPPER = "invisible-playwright"
TAIL_CHARS = 1500


class HouseError(Exception):
    """A finding: the message says where, what and how."""


def _stem(name: str) -> str:
    return name.replace("-", "_").lower() + "-"


def wheels_of(folder: Path, name: str) -> list:
    """The wheels of `name` directly in `folder`, by file name."""
    stem = _stem(name)
    return sorted(p for p in folder.glob("*.whl") if p.name.lower().startswith(stem))


def pip(run, args: list, what: str, cwd: Path | None = None) -> None:
    """THE one place that starts pip: every call of `build` goes through here with the `run` it was given, so a test replaces it and no test starts a process."""
    result = run([sys.executable, "-m", "pip"] + args, capture_output=True, text=True, encoding="utf-8", cwd=str(cwd) if cwd else None, env=dict(os.environ, PYTHONUTF8="1"))
    if result.returncode != 0:
        out = ((result.stdout or "") + (result.stderr or "")).strip()
        raise HouseError("%s failed (pip exit %d). Where: python -m pip %s. How: the output tail is below; a hash that does not match or a file the index does not have for this "
                         "platform is read from it. Rule: the house is built with the gate's lock, offline-installable, from wheels only.\n%s"
                         % (what, result.returncode, " ".join(args), out[-TAIL_CHARS:]))


def installed_core_version() -> str:
    try:
        return metadata.version(CORE)
    except metadata.PackageNotFoundError:
        raise HouseError("%s is not installed in this job, so the version of the candidate's core is not known. Where: the step before this one (core-from-branch and "
                         "`pip install .[dev]`) installs it. How: run this step after both." % CORE)


def take_core(house: Path, core_wheel_dir: Path | None, run, installed_version) -> str:
    """The candidate's core in the house root: the wheel of the branch when core-from-branch left one, else the index's wheel of the installed version. Returns where it came from."""
    if core_wheel_dir is not None and core_wheel_dir.is_dir():
        found = wheels_of(core_wheel_dir, CORE)
        if len(found) != 1:
            raise HouseError("%s holds %d wheel(s) of %s, exactly one is expected (%s). Where: the artifact core-from-branch downloaded. How: the core workflow builds one wheel."
                             % (core_wheel_dir, len(found), CORE, ", ".join(p.name for p in found) or "none"))
        shutil.copy2(found[0], house / found[0].name)
        return "the branch (%s)" % found[0].name
    version = installed_version()
    pip(run, ["download", "--only-binary=:all:", "--no-deps", "-d", str(house), "%s==%s" % (CORE, version)],
        "the download of the candidate's core %s==%s from the index" % (CORE, version))
    return "the index (%s==%s)" % (CORE, version)


def check(house: Path) -> None:
    """The house is what the two installs read: a lock, the two published wheels, one candidate wheel per package."""
    if not (house / "lock.txt").is_file():
        raise HouseError("the house %s has no lock.txt. Where: scripts/ci_branch_house.py build. How: the lock is copied from ci/py-lock/gate.txt." % house)
    published = house / PUBLISHED_DIR
    if not published.is_dir():
        raise HouseError("the house %s has no %s/ folder. Where: pip download -r ci/py-lock/published.txt. How: the two wheels of the published set are kept there." % (house, PUBLISHED_DIR))
    for name in (CORE, WRAPPER):
        in_published = wheels_of(published, name)
        if len(in_published) != 1:
            raise HouseError("%s/ holds %d wheel(s) of %s, exactly one is expected (%s). Where: ci/py-lock/published.txt. How: it names one version of each of the two."
                             % (published, len(in_published), name, ", ".join(p.name for p in in_published) or "none"))
        candidate = wheels_of(house, name)
        if len(candidate) != 1:
            raise HouseError("the house %s holds %d candidate wheel(s) of %s, exactly one is expected (%s). Where: the root of the house, not %s/. How: which wheel is the "
                             "candidate's is never a choice made here." % (house, len(candidate), name, ", ".join(p.name for p in candidate) or "none", PUBLISHED_DIR))


def build(house: Path, core_wheel_dir: Path | None = None, run=subprocess.run, installed_version=installed_core_version,
          gate_lock: Path = GATE_LOCK, published_lock: Path = PUBLISHED_LOCK, root: Path = ROOT) -> None:
    for lock in (gate_lock, published_lock):
        if not lock.is_file():
            raise HouseError("%s does not exist. Where: the checkout of the round. How: ci/py-lock/ holds gate.txt and published.txt (scripts/ci_py_lock.py and "
                             "scripts/ci_published_set.py resolve write them)." % lock)
    house.mkdir(parents=True, exist_ok=True)
    (house / PUBLISHED_DIR).mkdir(exist_ok=True)
    shutil.copyfile(gate_lock, house / "lock.txt")
    wheels_only = ["download", "--only-binary=:all:", "--require-hashes", "--no-deps"]
    pip(run, wheels_only + ["-r", str(gate_lock), "-d", str(house)], "the download of the third-party wheels of the gate's lock")
    pip(run, wheels_only + ["-r", str(published_lock), "-d", str(house / PUBLISHED_DIR)], "the download of the two wheels of the published set")
    source = take_core(house, core_wheel_dir, run, installed_version)
    pip(run, ["wheel", "--no-deps", "--wheel-dir", str(house), "."], "the build of the candidate's wrapper wheel from this checkout", cwd=root)
    check(house)
    print("the house %s is built: lock.txt of the gate, the third-party wheels, published/ with the two wheels of the published set, the candidate's core from %s, "
          "the candidate's wrapper from this checkout" % (house, source))


def main(argv=None, **build_kwargs) -> int:
    """`build_kwargs` are for the tests (the pip that runs, the locks): the command line has none of them."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build", help="build the wheelhouse of a branch round")
    one.add_argument("--house", required=True, type=Path)
    one.add_argument("--core-wheel-dir", type=Path, default=None, help="the folder core-from-branch downloads the core's wheel to; used only when it exists")
    args = parser.parse_args(argv)
    try:
        build(args.house, args.core_wheel_dir, **build_kwargs)
    except HouseError as exc:
        print("RED: %s" % exc)
        return 1
    except OSError as exc:
        print("could not run: %s" % exc)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
