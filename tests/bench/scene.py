"""A scene is one file of ``scenes/``. It names:

  ``PAGE``    the page, with a ``<style>``; ``__SELF__`` is its own address, ``__OTHER__`` the same server under another site;
  ``INNER``   the page of the frame, when the address says ``inner`` (optional);
  ``POINTS``  where the targets stand, in CSS pixels of the content;
  ``HEAR``    the events heard, ``READ`` the expressions read at each of them;
  ``STEPS``   the gestures, and ``BEFORE`` the gestures made before the recording starts (optional);
  ``MUST``    the events without which the scene proves nothing;
  ``TRIALS``  the trials of each browser on each machine, an even number;
  ``LAYOUT``  the keyboard layout, "us" (default) or "fr";
  ``BREAK``   the family this scene is the negative control of: it also runs in a form of ours broken on purpose.

Steps: ``("phase", ms)`` waits a random part of a period, the same draw for every browser; ``("wait", ms)``;
``("click", id, hold)``, ``("dblclick", id, hold)``, ``("mouseclick", id, hold)`` (the mouse of the client, no aim at an
element), ``("frameclick", id, hold)`` (in the frame); ``("down", code, key)`` and ``("up", code, key)``, the physical key
``code`` for a hand and ``key`` for the client; ``("back",)`` and ``("reload",)``, the buttons of the toolbar for a hand.
"""
from __future__ import annotations

import importlib.util
import json
import os
import random
import time
from pathlib import Path

#: Where the pointer rests before a trial, in CSS pixels of the content: nothing stands there.
REST = (600, 400)
#: The size of the content of every browser.
CONTENT = (1200, 700)
#: The systems and the machines of each that ``bench.yml`` measures on.
SYSTEMS = ("linux", "windows")
MACHINES = 3
#: The words a scene may say.
NAMES = ("PAGE", "INNER", "POINTS", "HEAR", "READ", "STEPS", "BEFORE", "MUST", "TRIALS", "LAYOUT", "BREAK")
#: The blocks the trials of a scene are cut in: one launch of each browser per block.
BLOCKS = 2


def private() -> dict:
    """The questions, scenes and notes of a run, which say what is under study: ``private.json`` of the folder of
    ``BENCH_PRIVATE``, never a file of a public branch."""
    folder = os.environ.get("BENCH_PRIVATE", "")
    path = Path(folder) / "private.json"
    return json.loads(path.read_text("utf-8")) if folder and path.is_file() else {}


def with_private(chosen: dict) -> dict:
    """``arms.json`` with the private part of the run on it; the notes of both."""
    more = private()
    return dict(chosen, **dict(more, notes=chosen.get("notes", []) + more.get("notes", [])))


def load(only=(), hidden=None) -> dict:
    """{name: module}. With a folder of hidden scenes (``hidden``, or ``BENCH_HIDDEN`` in the processes that measure them)
    those are the scenes, each named by its place in the folder: the file names are private too. ``only`` chooses among
    the names; of the hidden scenes it takes those names alone, what a run asks for by name are the others."""
    hidden = os.environ.get("BENCH_HIDDEN", "") if hidden is None else hidden
    if hidden:
        files = [("hidden-%d" % number, path) for number, path in enumerate(sorted(Path(hidden).glob("*.py")), 1)]
        only = [name for name in only if name.startswith("hidden-")]
    else:
        files = [(path.stem, path) for path in sorted((Path(__file__).parent / "scenes").glob("*.py"))]
    missing = sorted(set(only) - {name for name, _ in files})
    assert not missing, "scenes that are not there: %s" % ", ".join(missing)
    files = [(name, path) for name, path in files if not only or name in only]
    out = {}
    for name, path in files:
        spec = importlib.util.spec_from_file_location("bench_scene_" + name.replace("-", "_"), path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        check(name, module)
        out[name] = module
    return out


def check(name: str, module) -> None:
    """A scene written wrong is red here, before anything is measured."""
    unknown = sorted(word for word in vars(module) if word.isupper() and word not in NAMES)
    assert not unknown, "%s: names the bench does not know: %s" % (name, ", ".join(unknown))
    assert set(module.MUST) <= set(module.HEAR), "%s: MUST names events that HEAR does not" % name
    assert all("<style>" in page for page in (module.PAGE, getattr(module, "INNER", "<style>"))), (
        "%s: a page without <style>, where the recorder goes in front" % name)
    assert module.TRIALS % BLOCKS == 0, "%s: TRIALS is not a multiple of %d" % (name, BLOCKS)


def layout(module) -> str:
    return getattr(module, "LAYOUT", "us")


def shard(wanted: dict, index: int, count: int) -> dict:
    """The scenes of one of ``count`` jobs: the longest first, each to the lightest job."""
    jobs, weight = [dict() for _ in range(count)], [0.0] * count
    cost = {name: module.TRIALS * (3 + bool(getattr(module, "BREAK", ""))) for name, module in wanted.items()}
    for name in sorted(wanted, key=lambda one: (-cost[one], one)):
        lightest = weight.index(min(weight))
        jobs[lightest][name] = wanted[name]
        weight[lightest] += cost[name]
    return jobs[index]


def trials(name: str, module, machine: str, block: int):
    """The trials of one block: (number, the draws of its phases)."""
    each = module.TRIALS // BLOCKS
    for number in range(block * each, (block + 1) * each):
        rng = random.Random("%s:%s:%d" % (name, machine, number))
        yield number, [rng.random() for step in module.STEPS if step[0] == "phase"]


def play(steps, draws, gestures) -> None:
    """``gestures`` is the object of a browser with a method for each kind of step."""
    draws = list(draws)
    for step in steps:
        if step[0] == "phase":
            time.sleep(draws.pop(0) * step[1] / 1000.0)
        elif step[0] == "wait":
            time.sleep(step[1] / 1000.0)
        else:
            getattr(gestures, step[0])(*step[1:])
