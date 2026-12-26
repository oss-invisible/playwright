"""Readings of machines made by hand, for the unit tests of the judge of the two looks (``scripts/ci_two_looks.py``): the files the reading test writes, the two looks in the order the workflow
runs them, and whether the judge ends red."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Mapping

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ci_two_looks as judge  # noqa: E402

#: The browsers of one machine and what each reads: name -> reading -> ms.
Arms = Mapping[str, Mapping[str, Any]]


def entry(share: float, noise: float, margin: float, **more: Any) -> Dict[str, Any]:
    return dict({"share": share, "fixed": 0, "noise": noise, "margin": margin, "estimated": 1, "verified": [2]}, **more)


def config(cases: Dict[str, Any], rounds: int = 4) -> Dict[str, Any]:
    return {"copies": 3, "more": 10, "rounds": rounds, "doubt": 1.5, "red": 3.7, "cases": cases}


def declared(case: str, *readings: str) -> Dict[str, Any]:
    """The config of the repo, on one case and, when named, on some of its readings only."""
    whole = json.loads((ROOT / "ci" / "two-looks.json").read_text(encoding="utf-8"))
    kept = {name: value for name, value in whole["cases"][case].items() if not readings or name in readings}
    return dict(whole, rounds=4, cases={case: kept})


def write(folder: Path, case: str, look: str, machine: int, arms: Arms, loads: int) -> Path:
    system, page = case.split("/")
    record = {"system": system, "case": page, "look": look, "machine": machine, "arms": {name: [dict(values) for _ in range(loads)] for name, values in arms.items()}}
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("times-%s-%s-%s-%d.json" % (system, page, look, machine))
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def look(name: str, folder: Path, cfg: Dict[str, Any], branch: Any = None) -> int:
    """The judge, ``first`` or ``verdict``, on the readings of ``folder``/readings; ``branch`` is what the file of the commit holds (a text as it is, else as JSON)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "config.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    args = [name, "--config", str(path), "--readings", str(folder / "readings")]
    if branch is not None:
        of_the_branch = folder / "branch.json"
        of_the_branch.write_text(branch if isinstance(branch, str) else json.dumps(branch), encoding="utf-8")
        args += ["--branch", str(of_the_branch)]
    return judge.main(args)


def asked(output: Path):
    """The machines of the second look the first one wrote on GITHUB_OUTPUT."""
    return json.loads(output.read_text(encoding="utf-8").split("more=", 1)[1].splitlines()[0])


def red_of(folder: Path, monkeypatch, cfg: Dict[str, Any], arms_of: Callable[[int], Arms], branch: Any = None) -> bool:
    """The two looks as the workflow runs them, with ``arms_of(machine)`` read on each machine and the published package read twice alike: whether the verdict is red."""
    folder.mkdir(parents=True, exist_ok=True)
    output = folder / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    for case in cfg["cases"]:
        for machine in range(1, cfg["copies"] + 1):
            write(folder / "readings", case, "first", machine, arms_of(machine), cfg["rounds"])
    assert look("first", folder, cfg, branch) == 0
    for ask in asked(output):
        arms = dict(arms_of(ask["machine"]))
        if "published" in arms:
            arms["published_bis"] = arms["published"]
        write(folder / "readings", "%s/%s" % (ask["system"], ask["case"]), "second", ask["machine"], arms, cfg["rounds"])
    return look("verdict", folder, cfg, branch) == 1
