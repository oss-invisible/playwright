"""What the STUN test of the fixed ports owes of the numbers its pairs are bound at: one of its own on each ADDRESS.

Each pair asks the system for port 0 on its own socket, IPv4 and IPv6 alike, so the system may give the same number to the two families (run 51175029401: the test asked for six distinct numbers and read five), and the
lab itself binds 3478 on both on purpose (``_dualstack_services.Services``, one key ``stun_<port>``). The assertion of that test is taken from its source and run here on numbers made up for the two cases.
"""
from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, List, Tuple

import pytest

pytestmark = pytest.mark.unit

STUN_TEST = Path(__file__).resolve().parent / "test_the_stun_of_the_dualstack_lab_answers_at_the_fixed_ports_of_the_catalogue.py"
NAME = "test_the_services_bind_the_pairs_of_the_plan_publish_one_key_for_each_port_and_answer_on_each_with_the_address_the_request_came_from"


def run_the_assertion(numbers: List[Tuple[str, int]]) -> None:
    source = STUN_TEST.read_text(encoding="utf-8")
    function = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == NAME)
    found = [node for node in ast.walk(function) if isinstance(node, ast.Assert) and "len(numbers)" in (ast.get_source_segment(source, node) or "")]
    assert len(found) == 1, "one assertion on how many numbers there are, found %d" % len(found)
    scope: Any = {"numbers": numbers}
    exec(compile(ast.Module(body=[found[0]], type_ignores=[]), str(STUN_TEST), "exec"), scope)


def test_the_same_number_on_the_two_addresses_is_accepted_and_twice_on_one_address_is_not() -> None:
    run_the_assertion([("127.0.0.1", 40000), ("::1", 40000), ("127.0.0.1", 40001), ("::1", 40002)])
    with pytest.raises(AssertionError):
        run_the_assertion([("127.0.0.1", 40000), ("127.0.0.1", 40000)])
