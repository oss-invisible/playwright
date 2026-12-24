"""An e2e reads from the core's ``LaunchPlan`` only what the plan holds.

``build_launch_plan`` writes the prefs into the profile and returns no copy of them, so ``plan.prefs`` in an e2e is an
AttributeError that only the gate of a release reaches. The names are read from the core's dataclass, never typed here."""
from __future__ import annotations

import ast
import dataclasses
from pathlib import Path

from invisible_core.launch import LaunchPlan

TESTS = Path(__file__).resolve().parent


def reads_of_a_plan(source: str):
    """``(line, attribute)`` of every attribute read on a name that a function assigns from ``build_launch_plan(...)``."""
    found = []
    for function in ast.walk(ast.parse(source)):
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        plans = {target.id for node in ast.walk(function) if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)
                 and getattr(node.value.func, "id", getattr(node.value.func, "attr", "")) == "build_launch_plan"
                 for target in node.targets if isinstance(target, ast.Name)}
        found.extend((node.lineno, node.attr) for node in ast.walk(function)
                     if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in plans)
    return found


def test_the_reading_finds_what_a_test_reads_from_a_plan():
    source = "def test_a():\n    plan = launch.build_launch_plan(1)\n    use(plan.env, plan.prefs)\n"
    assert sorted(reads_of_a_plan(source)) == [(3, "env"), (3, "prefs")]


def test_no_test_reads_from_a_launch_plan_a_field_it_does_not_have():
    held = {field.name for field in dataclasses.fields(LaunchPlan)}
    wrong = ["%s:%d reads plan.%s" % (path.name, line, name) for path in sorted(TESTS.glob("test_*.py"))
             for line, name in reads_of_a_plan(path.read_text(encoding="utf-8"))
             if name not in held and not hasattr(LaunchPlan, name)]
    assert wrong == []
