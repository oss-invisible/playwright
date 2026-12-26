"""Playwright's client keeps the wrapper it makes for a handler as an attribute of the handler, and a method of a builtin takes no
attribute: ``page.on("console", seen.append)`` raises AttributeError before the step it was meant to observe. An e2e that runs on
stock Firefox and on ours runs only with an engine, so the handlers are read here from the source of every test file."""
import ast
import pathlib

import pytest
from invisible_playwright._pw._impl._impl_to_api_mapping import ImplToApiMapping

#: The calls of Playwright's client that take a handler, and the methods of list, set, dict and deque a test would hand them.
TAKE_A_HANDLER = {"route", "route_web_socket", "on", "once", "expose_function", "expose_binding"}
OF_A_BUILTIN = {"append", "appendleft", "add", "extend", "update"}


def builtin_handlers(source: str):
    """The line of every call that hands Playwright a method of a builtin collection."""
    return [node.lineno for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in TAKE_A_HANDLER
            and any(isinstance(a, ast.Attribute) and a.attr in OF_A_BUILTIN for a in node.args)]


def test_the_client_refuses_a_method_of_a_list_and_takes_a_function_around_it():
    mapping, seen = ImplToApiMapping(), []
    with pytest.raises(AttributeError, match="_pw_impl_instance_"):
        mapping.wrap_handler(seen.append)
    assert callable(mapping.wrap_handler(lambda told: seen.append(told)))


def test_the_reading_finds_a_method_of_a_list_given_as_a_handler():
    assert builtin_handlers("third.route('**/x', held.append)\npage.on('console', lambda m: seen.append(m))\n") == [1]


def test_no_test_hands_the_client_a_method_of_a_builtin():
    found = ["%s:%d" % (path.name, line) for path in sorted(pathlib.Path(__file__).parent.glob("test_*.py"))
             for line in builtin_handlers(path.read_text(encoding="utf-8"))]
    assert found == [], found
