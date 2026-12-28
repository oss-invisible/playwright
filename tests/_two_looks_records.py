"""Readings of machines made by hand, for the unit tests of the judge of the two looks (``scripts/ci_two_looks.py``): the files the reading test writes, the two looks in the order the workflow
runs them, and whether the judge ends red. The judge reads what the published package was published with from git: the readings name version ``VERSION``, and ``look`` runs it in a repository of
its own whose tag of that version holds the config of the test (or ``published``)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_two_looks as judge  # noqa: E402

#: The browsers of one machine and what each reads: name -> reading -> ms.
Arms = Mapping[str, Mapping[str, Any]]
#: The version of the published package the readings made by hand name.
VERSION = "1.0.0"
#: The core of the candidate they name, whose first number is the engine of the round: the one of the rounds of main.
CORE = "79.93.0"


def firefox_of(core: str) -> str:
    """The Firefox version the candidate's binary carries in its application.ini when it is the one of that core: the engine 79 is built from Firefox 159, the 80 from 162."""
    return "162.0.2" if int(core.split(".")[0]) >= 80 else "159.0"


def git(folder: Path, *args: str) -> str:
    """``git`` in ``folder``, on no repository but the one there, and what it prints."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args], cwd=folder, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def commit(repo: Path, cfg: Optional[Dict[str, Any]], version: Optional[str] = None) -> str:
    """A commit of the repository at ``repo`` with ``cfg`` as its ci/two-looks.json (None: without that file), tagged ``v<version>`` when named: its sha."""
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        git(repo, "init", "-q")
    target = repo / "ci" / "two-looks.json"
    if cfg is None:
        target.unlink(missing_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(cfg), encoding="utf-8")
    git(repo, "add", "-A")
    sha = git(repo, "commit-tree", git(repo, "write-tree"), "-m", "numbers")
    if version:
        git(repo, "update-ref", "refs/tags/v" + version, sha)
    return sha


def entry(share: float, noise: float, margin: float, **more: Any) -> Dict[str, Any]:
    return dict({"share": share, "fixed": 0, "noise": noise, "margin": margin, "estimated": 1, "verified": [2]}, **more)


def config(cases: Dict[str, Any], rounds: int = 4) -> Dict[str, Any]:
    return {"copies": 3, "more": 10, "rounds": rounds, "doubt": 1.5, "red": 3.7, "cases": cases}


def declared(case: str, *readings: str) -> Dict[str, Any]:
    """The config of the repo, on one case and, when named, on some of its readings only."""
    whole = json.loads((ROOT / "ci" / "two-looks.json").read_text(encoding="utf-8"))
    kept = {name: value for name, value in whole["cases"][case].items() if not readings or name in readings}
    return dict(whole, rounds=4, cases={case: kept})


def as_declared(cfg: Dict[str, Any], case: str, name: str, retail_ms: float) -> float:
    """What the published package reads beside a retail of ``retail_ms`` when it stands from it as declared: the candidate is then judged on its own reading alone."""
    entry = cfg["cases"][case][name]["retail"]
    return entry["fixed"] + entry["share"] * retail_ms


def write(folder: Path, case: str, look: str, machine: int, arms: Arms, loads: int, version: Optional[str] = VERSION, core: Optional[str] = CORE,
          binary: Optional[str] = "") -> Path:
    """``binary`` is the version of the candidate's binary: empty, the one of ``core``; None, a record that does not say."""
    system, page = case.split("/")
    record = {"system": system, "case": page, "look": look, "machine": machine, "arms": {name: [dict(values) for _ in range(loads)] for name, values in arms.items()}}
    if version:
        record["versions"] = {"published": {"wrapper": version}}
    if core:
        record.setdefault("versions", {})["candidate"] = {"core": core}
    if binary == "":
        binary = firefox_of(core) if core else None
    if binary:
        record["binary"] = {"version": binary, "build_id": "20260101000000"}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("times-%s-%s-%s-%d.json" % (system, page, look, machine))
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def look(name: str, folder: Path, cfg: Dict[str, Any], branch: Any = None, published: Any = None, line: bool = False, junit: Optional[Path] = None) -> int:
    """The judge, ``first`` or ``verdict``, on the readings of ``folder``/readings; ``branch`` is what the file of the commit holds (a text as it is, else as JSON), ``published`` what the
    file held when the published package was published (``cfg`` when not said). A repository a test made at ``folder``/repo is taken as it is. ``line`` is whether the
    workflow says that the round is the one of the line of a release, whatever the job that runs the test is on; ``junit`` is the folder of ``--junit``."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    args = [name, "--config", str(path), "--readings", str(folder / "readings")]
    if branch is not None:
        of_the_branch = folder / "branch.json"
        of_the_branch.write_text(branch if isinstance(branch, str) else json.dumps(branch), encoding="utf-8")
        args += ["--branch", str(of_the_branch)]
    if junit is not None:
        args += ["--junit", str(junit)]
    repo = folder / "repo"
    if not (repo / ".git").exists():
        commit(repo, cfg if published is None else published, VERSION)
    with pytest.MonkeyPatch.context() as patch:
        for variable in [variable for variable in os.environ if variable.startswith("GIT_")]:
            patch.delenv(variable)
        patch.setenv(judge.LINE, "true" if line else "false")
        patch.chdir(repo)
        return judge.main(args)


def asked(output: Path):
    """The machines of the second look the first one wrote on GITHUB_OUTPUT."""
    return json.loads(output.read_text(encoding="utf-8").split("more=", 1)[1].splitlines()[0])


def red_of(folder: Path, monkeypatch, cfg: Dict[str, Any], arms_of: Callable[[int], Arms], branch: Any = None, published: Any = None, line: bool = False,
           core: Optional[str] = CORE) -> bool:
    """The two looks as the workflow runs them, with ``arms_of(machine)`` read on each machine and the published package read twice alike (unless the arms say what the second copy read): whether the verdict is red."""
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    for case in cfg["cases"]:
        for machine in range(1, cfg["copies"] + 1):
            write(folder / "readings", case, "first", machine, arms_of(machine), cfg["rounds"], core=core)
    assert look("first", folder, cfg, branch, published, line) == 0
    for ask in asked(output):
        arms = dict(arms_of(ask["machine"]))
        if "published" in arms:
            arms.setdefault("published_bis", arms["published"])
        write(folder / "readings", "%s/%s" % (ask["system"], ask["case"]), "second", ask["machine"], arms, cfg["rounds"], core=core)
    return look("verdict", folder, cfg, branch, published, line) == 1
