"""Every e2e that asks for the resolver trap and runs in a part (or in the sandbox step) as the runner user is run AGAIN as root, with the trap required (no browser here).

The resolver trap is a counting resolver that /etc/resolv.conf is pointed at, and only root can do that (tests/_leaks.py:170-179, `_trap_capability`). The rows of the parts
(``wrapper.e2e.suite.linux.N``) and the sandbox step run as the runner user, where the gate's `INVPW_REQUIRE_TRAP=1` is not set: the `trap` fixture (tests/conftest.py) yields
None, the assertions on the machine's resolver are skipped without a word, and a test whose whole point is "the machine's resolver was not asked" goes green having asked nothing.
The rows keep these tests (the judge against main refuses a test that leaves a row: ci_verdict.py `against_main`), so they are run once more where the trap can run:

* the root step of part 1 of e2e.yml (the one of ``wrapper.e2e.udp.exit``, `INVPW_REQUIRE_TRAP=1` already in its sudo environment): the DoH, realness and resolver-race tests,
  and the sandbox node (which also stays in the sandbox step, where no trap can be made);
* the root step of the leg 4 of the matrix (`e2e (linux, resolver trap)`, which runs no part and has no row): the tests of the context rows (``wrapper.e2e.context.egress`` and
  ``wrapper.e2e.context.sink``), among them the turn-name file, whose row is in part 1: the step of the leg takes it, as the plan says. It was the last step of part 3 and is a leg
  of its own since tests/test_the_resolver_trap_e2e_run_in_a_leg_of_their_own.py.

Each of those steps has `TRAP_NODES` (node ids, a folded block of its env), `TRAP_TESTS` (the exact count, parameters included) and a junit of its own, and refuses anything
but exactly that many tests, all passed. This test holds them together, reading the files as text and the rows from the list:

* the list is DERIVED, not written by hand: the test functions of the files of EVERY e2e row of Linux (each row with marker e2e and os linux, read by `ci_verdict.effective_rows`)
  that take a `trap` parameter, or use ``ResolverTrap`` or ``_trap_policy``, or take a fixture or call a helper that does, found by the AST in their own file, in the file they
  import it from (a module of tests/) or in tests/conftest.py (the realness tests take the module fixture `observed`, which starts the trap);
* the search reads the whole tree of a module (`ast.walk`), not only its top level: an import inside the body of a function or of a class, or in a `try` or an `if`, is followed like
  one at the top (the module it names is in the closure and a fixture or helper reached through it is classified), and an alias of a trap name made there is known. A name that is
  bound more than once (a `def` at the top and a nested one, two imports of one name) counts as asking if ANY of its bindings asks: which one a call means depends on the scope, and
  the search does not resolve scopes, so it takes the reading that never loses a request (the cost is at most a test run again as root that did not need it, never one missed). What
  counts as a test of a file, and what makes a module "classified as asking", stay the functions of its top level, so a trap named only inside a method stays RED as before.
  A class is RED too when a method of it asks for the trap through what it reaches (an import anywhere in the file, a `def`, conftest, `module.name`), with the same reading of `asks`: a
  method is not a test this search follows, so a trap that only a method reaches would be missed in silence;
* a file that names the trap in a form the search does not know how to classify is RED with its name, never ignored: a method of a class, an async function, the fixture asked by
  its name (`usefixtures("trap")`, `getfixturevalue("trap")`, a `getfixturevalue` with a name that is not a literal), an autouse fixture that asks (in the file or in
  tests/conftest.py), a star import of something that asks. A new form is a line of the search, with its known-bad input here;
* a module of the closure of those files (the files, and every module of tests/, scripts/ and src/ that they import, transitively, conftest included) that NAMES the trap in its text
  (`ResolverTrap`, `_trap_policy`, `resolver_trap`, `INVPW_REQUIRE_TRAP`, or a parameter called `trap`) and in which the search classifies nothing as asking for one is RED, unless it is
  in ``TEXT_EXCEPTIONS`` with its reason; an entry of that list that is not in that situation any more is red too. An optional parameter (`trap=None`) is not a request. The search follows
  `from m import f`, `from .m import f`, `from . import m` and `import m` with `m.f()`; a name that says trap imported from outside this checkout, and an imported autouse fixture that
  asks, are red;
* every derived test that a row of a part or the sandbox row holds is in exactly one step, and the steps hold nothing else; a derived test that no part and no sandbox row holds
  (only a root row of the candidate runs it: with the retail Firefox as control, or in a lab of its own) is named in ``NOT_IN_THE_PARTS`` with its reason, and a stale entry is red;
* each step runs them under `sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR INVPW_REQUIRE_TRAP=1`, with no rerun plugin, a junit of its own that the junit upload keeps, and a
  judge that reads that junit and refuses failures, errors, skips and any count but `TRAP_TESTS`, with nothing forgiven after it (`|| true` after the judge);
* the count of each step is the number of tests its nodes collect (a collection, no browser).

Windows: the trap does not exist there (tests/_leaks.py:172-173: "the resolver trap needs Linux"), so nothing runs again: its rows run these tests once.

Known-bad inputs: a derived test that no step runs, a node of a step that is not derived, a node in two steps, a stale or wrong entry of ``NOT_IN_THE_PARTS``, a step with no
INVPW_REQUIRE_TRAP, no sudo, a rerun plugin, a judge forgiven with `|| true` or that does not read the junit of its step, a junit that the upload does not keep, a count that is not
the collection; the AST on a test that takes the trap, one that reaches it through a fixture or a helper (of its file, imported, or of conftest), and one that does not ask for it; each
form of the trap that the search cannot classify (a class method, an async test, the fixture asked by name, a dynamic `getfixturevalue`, an autouse fixture, a star import). The green case is the state of the repository.
"""
from __future__ import annotations

import ast
import functools
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from test_the_root_e2e_run_in_the_root_step_and_nowhere_else import _matrix_parts, _rows, _steps, ci_verdict, step_part

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / ".github" / "workflows" / "e2e.yml"
REQUIRED = ROOT / "ci" / "required-suites.json"
SANDBOX_ROW = "wrapper.e2e.udp.sandbox"
SANDBOX_NODE = "tests/test_ice_names_by_the_context_proxy_e2e.py::test_a_gateway_without_udp_resolves_the_ice_name_then_ends_in_701"
#: The legs of the matrix that have such a step: the root step of part 1 and the root step of the leg 4 (the resolver trap, no row, no part).
STEP_PARTS = ("1", "4")
#: What the trap asks, by name: the fixture `trap`, and the two names of the test helpers that start one.
TRAP_PARAMETER = "trap"
TRAP_NAMES = frozenset({"ResolverTrap", "_trap_policy"})
#: The words that name the trap in the text of a module, whatever the form: the class, the policy module, the variable of the gate, the snake-case name.
TRAP_WORDS = re.compile(r"ResolverTrap|_trap_policy|resolver_trap|INVPW_REQUIRE_TRAP")
NATIVE_FILE = "tests/test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py"
PRIVATE_RESOLVER_FILE = "tests/test_the_private_resolver_hides_the_trap_from_the_machine_linux_e2e.py"
#: Tests that ask for the trap and are in no row of a part and not in the sandbox row, so only the candidate's root rows run them (with the retail Firefox as control).
NOT_IN_THE_PARTS = {
    NATIVE_FILE:
        "wrapper.e2e.doh_native only (Linux, as root: it rewrites /etc/resolv.conf), with the retail Firefox as control, which the whole-suite rows do not have; "
        "test_the_native_lookup_file_is_held_by_its_root_row_only_and_cannot_pass_in_a_part says what of that this repository can read",
    PRIVATE_RESOLVER_FILE:
        "wrapper.e2e.udp.exit only (Linux, as root): it runs in the root step of part 1 (ROOT_FILES), which is not a line of a part; its probe opens a ResolverTrap inside the private resolver of "
        "scripts/ci_run_in_private_resolver.sh and the test reads the file of the machine around it, so it cannot be a test of a part run as the runner user",
}
#: Modules of the closure of the e2e files of Linux (the files themselves, and every module of tests/, scripts/ and src/ that they import) that name the trap in their text and in which
#: nothing is classified as asking for one, each with the reason. A module that names the trap and is not here is red: the search either does not know its form or the module does not ask.
#: An entry that is no longer in that situation (the module stopped naming the trap, or something in it is now classified as asking) is red too.
TEXT_EXCEPTIONS = {
    "tests/_leaks.py":
        "defines the trap (the class ResolverTrap) and the watcher: it is the thing asked for, and no function of it asks for one",
    "tests/_egress_sink.py":
        "takes a trap from its caller by the optional argument `trap=None` (native_lookup_names, the sink) and reads its questions; it makes none: the tests that make one are its callers, classified",
    "tests/_proxy_lab.py":
        "takes a trap from its caller by the optional argument `trap=None` (DohTripwire) and reads its questions; it makes none: the tests that make one are its callers, classified",
    "tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py":
        "its `_visits` has the optional parameter `trap=None` and none of its own tests passes one; the arm that does is test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py, which imports `_visits` and asks for the trap itself",
}


# ------------------------------------------------------------------------------------------------ the derivation
def _callee(call):
    return getattr(call.func, "attr", getattr(call.func, "id", ""))


def _params(node):
    a = node.args
    return a.posonlyargs + a.args + a.kwonlyargs


def _required_params(node):
    """The parameters of a function that have no default: an optional parameter is not a request."""
    a = node.args
    positional = a.posonlyargs + a.args
    required = positional[:len(positional) - len(a.defaults)] if a.defaults else positional
    return required + [p for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is None]


class Modules:
    """The modules of this checkout that a test file can reach (tests/, scripts/, src/), read as text and cached."""

    def __init__(self, roots=None, sources=None, base=None):
        """Either the folders to look in (a list, the first is the folder of the tests), or `sources` {file name: text} (the known-bad inputs: no file is read)."""
        self.roots, self.sources, self.base, self.cache = [Path(r) for r in (roots or [])], sources, base, {}

    def read(self, path):
        return self.sources[path] if self.sources is not None else Path(path).read_text(encoding="utf-8")

    def path_of(self, module):
        """The file of a module of this checkout, or None (the standard library, a package of another repository)."""
        parts = module.replace(".", "/")
        if self.sources is not None:
            return next((c for c in (parts + ".py", parts + "/__init__.py") if c in self.sources), None)
        for root in self.roots:
            for candidate in (root / (parts + ".py"), root / parts / "__init__.py"):
                if candidate.is_file():
                    return candidate.as_posix()
        return None

    def display(self, path):
        if self.base is not None:
            try:
                return Path(path).resolve().relative_to(Path(self.base).resolve()).as_posix()
            except ValueError:
                pass
        return Path(path).name if self.sources is not None else "/".join(Path(path).parts[-2:])

    def info(self, path):
        """The functions and the imports of the module at `path`, read from its whole tree.

        `funcs` are the functions of the top level (the tests of the file, and what "classified as asking" counts); `defs` are every `def` of the tree by name (top level, nested, methods),
        a list per name; `imports` and `modules` hold every import of the tree, a list of bindings per local name. A name with several bindings is read by all of them (see `asks`).
        """
        path = str(path) if self.sources is not None else Path(path).as_posix()
        if path in self.cache:
            return self.cache[path]
        tree = ast.parse(self.read(path))
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        defs, imports, modules, trap_names, stars, outside = {}, {}, {}, set(), [], []
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef):
                defs.setdefault(n.name, []).append(n)
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                for a in n.names:
                    if a.name == "*":
                        stars.append(base)
                    elif base in TRAP_NAMES or a.name in TRAP_NAMES:
                        trap_names.add(a.asname or a.name)
                    elif n.level > 0 and not base and self.path_of(a.name):       # from . import module
                        modules.setdefault(a.asname or a.name, []).append(a.name)
                    elif base and self.path_of(base):                             # from module import name, and from .module import name
                        imports.setdefault(a.asname or a.name, []).append((base, a.name))
                    elif self.path_of(base + "." + a.name if base else a.name):   # from package import module
                        modules.setdefault(a.asname or a.name, []).append((base + "." + a.name) if base else a.name)
                    elif "trap" in a.name.lower():
                        outside.append((base, a.name))
            elif isinstance(n, ast.Import):
                for a in n.names:
                    if a.name in TRAP_NAMES:
                        trap_names.add(a.asname or a.name)
                    elif self.path_of(a.name):
                        modules.setdefault(a.asname or a.name.split(".")[0], []).append(a.name)
        info = dict(path=path, tree=tree, funcs=funcs, defs=defs, imports=imports, modules=modules, trap_names=trap_names, stars=stars, outside=outside, memo={})
        self.cache[path] = info
        return info

    def direct(self, info, node):
        """Does the code of `node` name the trap in a form that asks for one: a required parameter `trap` (of the node or of anything inside it), or one of its names."""
        for n in ast.walk(node):
            if isinstance(n, ast.Name) and (n.id in TRAP_NAMES or n.id in info["trap_names"]):
                return True
            if isinstance(n, ast.Attribute) and n.attr in TRAP_NAMES:
                return True
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and TRAP_PARAMETER in {p.arg for p in _required_params(n)}:
                return True
        return False

    def asks(self, path, name, stack=()):
        """Does the function `name` of the module at `path` ask for the trap: directly, or through a fixture or helper of its module, of conftest, imported by name, or reached as `module.name`.

        A name can be bound more than once in a module (a `def` at the top and another inside a function or a class, an import and a `def`). Which binding a call means depends on the scope, and
        this search does not resolve scopes, so the name asks if ANY of its bindings asks: the reading that never loses a request. conftest is looked at only for a name the module does not bind."""
        info = self.info(path)
        key = (info["path"], name)
        if key in stack:
            return False
        if name in info["memo"]:
            return info["memo"][name]
        found = any(self.node_asks(path, info, key, node, stack) for node in info["defs"].get(name, []))
        info["memo"][name] = found
        return found

    def node_asks(self, path, info, key, node, stack=()):
        """Does this one `def` ask for the trap: directly, or through what it reaches (the reading of `asks`, for one binding)?"""
        if self.direct(info, node):
            return True
        params = {a.arg for a in _params(node)}
        used = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
        for other in sorted((params | used) - {node.name}):
            found, bound = False, False
            if other in info["defs"]:
                bound = True
                found = self.asks(path, other, stack + (key,))
            if not found and other in info["imports"]:
                bound = True
                found = any(self.asks(self.path_of(module), original, stack + (key,)) for module, original in info["imports"][other])
            if not found and not bound and other != TRAP_PARAMETER and self.path_of("conftest") and self.path_of("conftest") != info["path"]:
                found = other in self.info(self.path_of("conftest"))["defs"] and self.asks(self.path_of("conftest"), other, stack + (key,))
            if found:
                return True
        for n in ast.walk(node):          # `import module` then `module.name(...)`
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in info["modules"]:
                for module in info["modules"][n.value.id]:
                    target = self.path_of(module)
                    if target and n.attr in self.info(target)["defs"] and self.asks(target, n.attr, stack + (key,)):
                        return True
        return False

    def asks_name(self, path, name):
        """Does the name, as the module at `path` sees it (its own function, an imported one, or one of conftest), ask for the trap?"""
        info = self.info(path)
        if name in info["defs"] or name in info["imports"]:
            return (name in info["defs"] and self.asks(path, name)) or any(self.asks(self.path_of(module), original) for module, original in info["imports"].get(name, []))
        conftest = self.path_of("conftest")
        return bool(conftest and conftest != info["path"] and name in self.info(conftest)["defs"] and self.asks(conftest, name))

    def tests_that_ask(self, path):
        info = self.info(path)
        return sorted(n for n in info["funcs"] if n.startswith("test") and self.asks(path, n))

    def any_asks(self, path):
        return any(self.asks(path, n) for n in self.info(path)["funcs"])

    def autouse(self, node):
        return any(isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "fixture"
                   and any(k.arg == "autouse" and isinstance(k.value, ast.Constant) and k.value.value is True for k in d.keywords) for d in node.decorator_list)

    def unclassified(self, path):
        """The forms in which the module names the trap that no search here follows: each a reason that names the file."""
        info = self.info(path)
        out, where = [], self.display(info["path"])
        for n in ast.walk(info["tree"]):
            if isinstance(n, ast.AsyncFunctionDef) and self.direct(info, n):
                out.append("%s: the async function %s names the trap" % (where, n.name))
            if isinstance(n, ast.ClassDef) and self.direct(info, n):
                out.append("%s: the class %s names the trap (a method is not a test this search follows)" % (where, n.name))
            elif isinstance(n, ast.ClassDef) and any(self.node_asks(info["path"], info, (info["path"], n.name + "." + m.name), m) for m in ast.walk(n) if isinstance(m, ast.FunctionDef)):
                out.append("%s: a method of the class %s asks for the trap through what it reaches (a method is not a test this search follows)" % (where, n.name))
            if isinstance(n, ast.Call) and _callee(n) in ("getfixturevalue", "usefixtures"):
                literals = [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if TRAP_PARAMETER in literals:
                    out.append("%s: %s('trap') asks for the fixture by its name" % (where, _callee(n)))
                if _callee(n) == "usefixtures":
                    for fixture in literals:
                        if self.asks_name(info["path"], fixture):
                            out.append("%s: usefixtures(%r) names a fixture that asks for the trap" % (where, fixture))
                if _callee(n) == "getfixturevalue" and not (n.args and isinstance(n.args[0], ast.Constant)):
                    out.append("%s: getfixturevalue with a name that is not a literal" % where)
            if isinstance(n, ast.FunctionDef) and self.autouse(n) and self.asks(info["path"], n.name):
                out.append("%s: the autouse fixture %s asks for the trap, so every test of its reach does" % (where, n.name))
        for alias, bindings in sorted(info["imports"].items()):       # an autouse fixture that is imported is active in this module
            for module, original in bindings:
                if any(self.autouse(node) for node in self.info(self.path_of(module))["defs"].get(original, [])) and self.asks(self.path_of(module), original):
                    out.append("%s: the autouse fixture %s, imported from %s, asks for the trap, so every test here does" % (where, alias, module))
        for module in info["stars"]:
            other = self.path_of(module)
            if other and self.any_asks(other):
                out.append("%s: `from %s import *` brings in something that asks for the trap" % (where, module))
        for module, name in info["outside"]:
            out.append("%s: `%s` is imported from %s, outside this checkout, and its name says trap: not read" % (where, name, module or "."))
        return sorted(set(out))

    def names_the_trap(self, path):
        """Does the module name the trap anywhere in its text: a word of TRAP_WORDS, or a parameter called `trap`?"""
        info = self.info(path)
        return bool(TRAP_WORDS.search(self.read(info["path"]))) or any(isinstance(n, ast.arg) and n.arg == TRAP_PARAMETER for n in ast.walk(info["tree"]))

    def classified_as_asking(self, path, watched):
        return bool(self.tests_that_ask(path)) if watched else self.any_asks(path)

    def closure(self, files):
        """The files and, transitively, every module of this checkout that they import (and tests/conftest.py): [path]."""
        seen, todo = {}, [Path(f).as_posix() for f in files] + [p for p in [self.path_of("conftest")] if p]
        while todo:
            path = todo.pop()
            if path in seen:
                continue
            info = self.info(path)
            seen[path] = info
            for bindings in info["imports"].values():
                todo += [self.path_of(module) for module, _name in bindings]
            todo += [self.path_of(m) for names in info["modules"].values() for m in names] + [self.path_of(m) for m in info["stars"] if self.path_of(m)]
        return sorted(seen)

    def named_but_not_asking(self, files):
        """The modules of the closure of `files` that name the trap in their text and that nothing classifies as asking for it: [display path]."""
        watched = {Path(f).as_posix() for f in files}
        return sorted(self.display(p) for p in self.closure(files) if self.names_the_trap(p) and not self.classified_as_asking(p, p in watched))


def linux_e2e_files(rows: dict) -> list[str]:
    """The files named by the rows with marker e2e that run on Linux, every one of them (a node entry names its file)."""
    return sorted({entry.split("::", 1)[0] for row in rows.values() if row.get("marker") == "e2e" and "linux" in row["os"] for entry in row["tests"]})


def derived_nodes(rows: dict, modules: "Modules") -> list[str]:
    return sorted("%s::%s" % (f, name) for f in linux_e2e_files(rows) for name in modules.tests_that_ask(ROOT / f))


def unclassified_forms(rows: dict, modules: "Modules") -> list[str]:
    paths = [ROOT / f for f in linux_e2e_files(rows)] + [ROOT / "tests" / "conftest.py"]
    return sorted({reason for path in paths for reason in modules.unclassified(path)})


def named_modules(rows: dict, modules: "Modules") -> list[str]:
    """The modules of the closure of the e2e files of Linux that name the trap and that nothing classifies as asking for it."""
    return modules.named_but_not_asking([ROOT / f for f in linux_e2e_files(rows)])


def _holds(row_entry: str, node: str) -> bool:
    """Does an entry of a row (a file or a `file::test`) hold the test `file::test`?"""
    return node.split("::", 1)[0] == row_entry.split("::", 1)[0] and ("::" not in row_entry or row_entry == node)


def _covers(entry: str, node: str) -> bool:
    return node.split("::", 1)[0] == entry if "::" not in entry else node == entry


# ------------------------------------------------------------------------------------------------ the steps
def trap_steps(text: str) -> list[dict]:
    """Every step of e2e.yml that has a TRAP_NODES block in its env: name, body, nodes in the order written, the declared count, the part it is held to."""
    found = []
    for name, body in _steps(text):
        block = re.search(r"^ +TRAP_NODES: >-\n((?: {12}\S.*\n)+)", body, re.M)
        if block:
            count = re.search(r'^ +TRAP_TESTS: "(\d+)"$', body, re.M)
            found.append(dict(name=name, body=body, nodes=" ".join(block.group(1).split()).split(), count=int(count.group(1)) if count else None, part=step_part(body)))
    return found


def count_problems(label: str, declared, collected: int) -> list[str]:
    if declared != collected:
        return ["%s: TRAP_TESTS says %s and its nodes collect %d tests: change TRAP_TESTS in e2e.yml together with the list" % (label, declared, collected)]
    return []


def step_problems(step: dict, text: str) -> list[str]:
    name, body, out = step["name"], step["body"], []
    if step["nodes"] != sorted(set(step["nodes"])):
        out.append("%s: TRAP_NODES is not sorted and unique" % name)
    if step["count"] is None:
        out.append("%s: no TRAP_TESTS" % name)
    runs = [ln for ln in body.split("\n") if "python -m pytest $TRAP_NODES" in ln]
    if len(runs) != 1:
        return out + ["%s: runs $TRAP_NODES %d times, expected 1" % (name, len(runs))]
    command = runs[0]
    for need in ("sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR INVPW_REQUIRE_TRAP=1", "-m e2e", "-o addopts=", "-o junit_family=xunit2", "-p no:rerunfailures", '--junitxml="$TRAP_JUNIT"'):
        if need not in command:
            out.append("%s: the run lacks `%s`" % (name, need))
    if re.search(r"--reruns|-p rerunfailures|(?<![\w-])-n\s+\S", command):
        out.append("%s: the run has a rerun plugin or workers" % name)
    junit = re.search(r'TRAP_JUNIT="\$\{RUNNER_TEMP\}/([\w.-]+\.xml)"', body)
    judge = re.search(r"python - <<'PY'(.*?)\n +PY\n", body, re.S)
    if not junit or not judge:
        return out + ["%s: it has no TRAP_JUNIT in ${RUNNER_TEMP} or no judge (`python - <<'PY'`)" % name]
    if junit.group(1) not in judge.group(1) or "TRAP_TESTS" not in judge.group(1) or not all('counts["%s"]' % k in judge.group(1) for k in ("failures", "errors", "skipped")):
        out.append("%s: the judge does not read %s, TRAP_TESTS, and refuse failures, errors and skips" % (name, junit.group(1)))
    if re.search(r"python - <<'PY'.*\|\|\s*true", body) or re.search(r"\n +PY\n.*\|\|\s*true", body):
        out.append("%s: something after the judge is forgiven with `|| true`" % name)
    upload = text.split("Upload the junit of the run", 1)[1].split("- name:", 1)[0]
    if junit.group(1) not in upload:
        out.append("%s: the junit upload of the Linux parts does not keep %s" % (name, junit.group(1)))
    return out


def problems(steps: list[dict], text: str, derived: list[str], rows: dict, parts: dict, absent: dict, unclassified: list[str], named_only: list[str], exceptions: dict) -> list[str]:
    """-> why the steps are not the derived list, or are not run as they must (empty if they are). `rows` is {id: row}, `parts` {part: entries} of the rows of the Linux parts."""
    out: list[str] = list(unclassified)
    for module in named_only:
        if module not in exceptions:
            out.append("%s names the trap in its text and nothing in it is classified as asking for one: teach the search its form, or list it in TEXT_EXCEPTIONS with the reason" % module)
    for module in sorted(exceptions):
        if module not in named_only:
            out.append("%s is in TEXT_EXCEPTIONS and is not in that situation any more (it stopped naming the trap, or something in it is classified as asking for one): take it out" % module)
    sandbox = rows[SANDBOX_ROW]["tests"]
    held = [n for n in derived if any(_holds(e, n) for entries in parts.values() for e in entries) or any(_holds(e, n) for e in sandbox)]
    for node in derived:
        if node not in held and not any(_covers(e, node) for e in absent):
            out.append("%s asks for the resolver trap and no part, no sandbox row and no step runs it with the trap (name it in NOT_IN_THE_PARTS with the reason, or fix the rows)" % node)
    for entry in sorted(absent):
        mine = [n for n in derived if _covers(entry, n)]
        if not mine:
            out.append("%s is in NOT_IN_THE_PARTS and no test of it asks for the trap any more: take it out of the list" % entry)
        if any(n in held for n in mine):
            out.append("%s is in NOT_IN_THE_PARTS and a part or the sandbox row holds it: its tests go in a step" % entry)
    if sorted(s["part"] for s in steps) != sorted(STEP_PARTS) or not set(s["part"] for s in steps) <= set(_matrix_parts(text)):
        out.append("the steps with a TRAP_NODES are held to legs %s, expected %s" % (sorted(s["part"] for s in steps), list(STEP_PARTS)))
    every = [n for s in steps for n in s["nodes"]]
    for node in sorted({n for n in every if every.count(n) > 1}):
        out.append("%s is in more than one step" % node)
    for node in sorted(set(held) - set(every)):
        out.append("%s asks for the resolver trap, runs in a part as the runner user and is in no root step with the trap required" % node)
    for node in sorted(set(every) - set(held)):
        out.append("%s is in a root step and is not a test that asks for the trap and is held by a part or the sandbox row" % node)
    for step in steps:
        out += step_problems(step, text)
    return out


def _rows_by_id() -> dict:
    return {r["id"]: r for r in ci_verdict.effective_rows(REQUIRED)}


@functools.lru_cache(maxsize=None)
def _scan():
    """(derived, unclassified) of every e2e file of Linux: parsed once for the whole module."""
    rows, modules = _rows_by_id(), Modules(roots=[ROOT / "tests", ROOT / "scripts", ROOT / "src"], base=ROOT)
    return derived_nodes(rows, modules), unclassified_forms(rows, modules), named_modules(rows, modules)


def derived_trap_nodes() -> list[str]:
    """Every test of the e2e files of Linux that asks for the resolver trap, as `file::test`: the derivation, for the tests that need to know it."""
    return list(_scan()[0])


def _state(**over):
    text = WORKFLOW.read_text(encoding="utf-8")
    derived, unclassified, named_only = _scan()
    state = dict(steps=trap_steps(text), text=text, derived=list(derived), rows=_rows_by_id(), parts=_rows(), absent=NOT_IN_THE_PARTS, unclassified=list(unclassified),
                 named_only=list(named_only), exceptions=TEXT_EXCEPTIONS)
    state.update(over)
    return state


def _bad(**over):
    return problems(**_state(**over))


def _mutated(step: dict, old: str, new: str) -> dict:
    """The workflow with `old` replaced by `new` in the body of `step`, read again: the `steps` and `text` of a state."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert old in step["body"], "the mutation did not apply: this test is stale (%r)" % old
    text = text.replace(step["body"], step["body"].replace(old, new, 1), 1)
    return dict(steps=trap_steps(text), text=text)


def test_every_test_that_asks_for_the_trap_runs_again_as_root_with_the_trap_required():
    state = _state()
    assert len(state["steps"]) == 2 and problems(**state) == []


def test_the_count_of_each_step_is_the_number_of_tests_its_nodes_collect():
    """A collection with no browser, as tests/test_the_e2e_suite_is_accounted_for.py does for the whole directory: the parameters of each node count."""
    for step in _state()["steps"]:
        done = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts=", "-m", "e2e", *step["nodes"]],
                              cwd=ROOT, capture_output=True, text=True, timeout=300)
        assert done.returncode == 0, "the collection failed: " + done.stdout[-1500:] + done.stderr[-500:]
        collected = [ln for ln in done.stdout.splitlines() if "::" in ln]
        assert count_problems(step["name"], step["count"], len(collected)) == []


def test_the_entries_left_out_are_a_reason_and_a_file_that_exists():
    for entry, why in NOT_IN_THE_PARTS.items():
        assert entry.startswith("tests/") and entry.endswith(".py") and "::" not in entry and why.strip() and (ROOT / entry).is_file(), entry


def test_the_native_lookup_file_is_held_by_its_root_row_only_and_cannot_pass_in_a_part():
    """What this repository can read of why `NOT_IN_THE_PARTS` may name the native lookup file: its row is a root row of Linux and holds nothing else; no row of a part, no sandbox row
    and no workflow of this repository names the file (so no job of the wrapper runs it, as the runner user or as root); and where the trap cannot run its fixture fails (where the gate
    requires the trap) or SKIPS, and a skip is red in every required row, so a part would be red, not green, if it held the file.

    What it cannot read: that the leg of the candidate that runs the row `wrapper.e2e.doh_native` is a root leg with INVPW_REQUIRE_TRAP=1. That is in the gate of the engine's
    repository (its matrix says `root: true` for the suite, written by hand, and its root leg runs pytest under `sudo -H -E env ... INVPW_REQUIRE_TRAP=1`), and nothing here reads
    `needs_root` to start a run: the field is a declaration the judge validates. The test binds the declaration and the file; the leg stays a fact of the other repository."""
    rows = _rows_by_id()
    row = rows["wrapper.e2e.doh_native"]
    assert row["os"] == ["linux"] and row["needs_root"] == ["linux"] and row["exact"] is True and row["marker"] == "e2e" and row["tests"] == [NATIVE_FILE]
    holders = sorted(rid for rid, r in rows.items() if any(e.split("::", 1)[0] == NATIVE_FILE for e in r["tests"]))
    assert holders == ["wrapper.e2e.doh_native"], holders
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        assert NATIVE_FILE not in workflow.read_text(encoding="utf-8"), "%s names the native lookup file" % workflow.name
    fixture = next(n for n in ast.parse((ROOT / NATIVE_FILE).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef) and n.name == "native_resolver")
    calls = {ast.unparse(c.func) for c in ast.walk(fixture) if isinstance(c, ast.Call)}
    assert {"ResolverTrap", "_trap_policy.failure", "pytest.fail", "pytest.skip"} <= calls, calls


def test_a_sandbox_node_that_asks_for_the_trap_stays_in_the_sandbox_step_and_is_also_run_as_root():
    text = WORKFLOW.read_text(encoding="utf-8")
    sandbox_step = next(body for name, body in _steps(text) if "sandbox e2e" in name)
    assert SANDBOX_NODE in re.search(r"^ +SANDBOX_NODES: (.*)$", sandbox_step, re.M).group(1).split()
    assert SANDBOX_NODE in _rows_by_id()[SANDBOX_ROW]["tests"]
    assert any(SANDBOX_NODE in step["nodes"] for step in trap_steps(text))


_SOURCE = '''
import pytest
from _leaks import ResolverTrap
import _trap_policy

@pytest.fixture(scope="module")
def observed(request):
    trap = _start()
    return trap

def _start():
    return ResolverTrap()

def _helper(x):
    return _start()

def _quiet(x):
    return 1

def test_takes_the_fixture(trap): pass
def test_uses_the_class(): ResolverTrap()
def test_uses_the_policy(): _trap_policy.failure(None, True)
def test_through_a_fixture(observed): pass
def test_through_a_helper(): _helper(1)
def test_does_not_ask(pages): _quiet(1)
def helper_that_is_not_a_test(trap): pass
'''


def test_the_derivation_finds_a_trap_taken_used_or_reached_and_leaves_the_rest():
    modules = Modules(sources={"m.py": _SOURCE})
    assert modules.tests_that_ask("m.py") == ["test_takes_the_fixture", "test_through_a_fixture", "test_through_a_helper", "test_uses_the_class", "test_uses_the_policy"]
    assert modules.unclassified("m.py") == []


# The fake sources with a decorator, here and in _FORMS, _FORMS_BASE and the conftest below, are written as the lines they are (textwrap.dedent), each decorator at the
# start of its line, so that each reads as the file it stands for.
def test_a_fixture_or_a_helper_imported_from_another_module_or_from_conftest_is_followed():
    sources = {
        "base.py": textwrap.dedent("""\
            import pytest
            from _leaks import ResolverTrap

            @pytest.fixture
            def lab():
                return ResolverTrap()

            def check(x):
                return ResolverTrap
            """),
        "conftest.py": textwrap.dedent("""\
            import pytest

            @pytest.fixture
            def lab2(trap):
                return trap
            """),
        "user.py": "from base import lab, check as verify\nfrom elsewhere import lab3\n\ndef test_imported_fixture(lab): pass\ndef test_imported_helper(): verify(1)\n"
                   "def test_conftest_fixture(lab2): pass\ndef test_a_fixture_nobody_here_defines(lab3): pass\ndef test_plain(): pass\n",
    }
    modules = Modules(sources=sources)
    assert modules.tests_that_ask("user.py") == ["test_conftest_fixture", "test_imported_fixture", "test_imported_helper"]
    assert modules.unclassified("user.py") == []


_FORMS = {
    "a method of a class": "class TestIt:\n    def test_it(self, trap):\n        pass\n",
    "an async test": "async def test_it(trap):\n    pass\n",
    "the fixture asked by name with usefixtures": textwrap.dedent("""\
        import pytest

        @pytest.mark.usefixtures('trap')
        def test_it(): pass
        """),
    "the fixture asked by name with getfixturevalue": "def test_it(request):\n    request.getfixturevalue('trap')\n",
    "a getfixturevalue with a name that is not a literal": "def test_it(request, which):\n    request.getfixturevalue(which)\n",
    "an autouse fixture that asks": textwrap.dedent("""\
        import pytest

        @pytest.fixture(autouse=True)
        def everywhere(trap):
            yield trap

        def test_it(): pass
        """),
    "a star import of something that asks": "from base import *\n\ndef test_it(): pass\n",
    "a usefixtures of a fixture that asks, imported": textwrap.dedent("""\
        import pytest
        from base import lab

        @pytest.mark.usefixtures('lab')
        def test_it(): pass
        """),
    "an autouse fixture that asks, imported": "from base import everywhere\n\ndef test_it(): pass\n",
    "a name that says trap, imported from outside this checkout": "from elsewhere import resolver_trap\n\ndef test_it(): pass\n",
}
_FORMS_BASE = textwrap.dedent("""\
    import pytest
    from _leaks import ResolverTrap

    @pytest.fixture(autouse=True)
    def everywhere():
        return ResolverTrap()

    @pytest.fixture
    def lab():
        return ResolverTrap()
    """)


def test_a_form_of_the_trap_that_the_search_cannot_classify_is_red_with_the_name_of_its_file():
    for form, source in _FORMS.items():
        found = Modules(sources={"user.py": source, "base.py": _FORMS_BASE}).unclassified("user.py")
        assert found and all(reason.startswith("user.py: ") for reason in found), (form, found)
    conftest = textwrap.dedent("""\
        import pytest

        @pytest.fixture(autouse=True)
        def everywhere(trap):
            yield trap
        """)
    assert any("conftest.py" in reason for reason in Modules(sources={"conftest.py": conftest}).unclassified("conftest.py"))
    # and the workflow is red with it: the reasons are what `problems` starts from
    assert any("tests/user.py: " in p for p in _bad(unclassified=["tests/user.py: the async function test_it names the trap"]))


def test_a_module_that_names_the_trap_and_that_nothing_classifies_as_asking_is_red_unless_it_is_listed_and_a_stale_entry_is_red():
    sources = {
        "lab.py": "class Lab:\n    def __init__(self, trap=None):\n        self.trap = trap\n",
        "doc.py": '"""This helper is used where ResolverTrap runs."""\n\ndef helper():\n    return 1\n',
        "deep.py": "def deeper():\n    return 'INVPW_REQUIRE_TRAP'\n",
        "mid.py": "import deep\n\ndef middle():\n    return deep.deeper()\n",
        "test_a.py": '"""A test file that speaks of resolver_trap and asks for nothing."""\nfrom lab import Lab\nimport doc\nimport mid\n\ndef test_it():\n    Lab()\n    doc.helper()\n    mid.middle()\n',
        "test_b.py": "from lab import Lab\n\ndef test_it(trap):\n    Lab(trap)\n",
    }
    modules = Modules(sources=sources)
    assert modules.named_but_not_asking(["test_a.py"]) == ["deep.py", "doc.py", "lab.py", "test_a.py"]      # the closure is transitive: deep.py is reached through mid.py
    assert modules.named_but_not_asking(["test_b.py"]) == ["lab.py"]                                      # the test that asks is classified; the helper it imports is not
    base = _state()
    assert any("tests/new_helper.py names the trap in its text" in p for p in _bad(named_only=sorted(set(base["named_only"]) | {"tests/new_helper.py"})))
    assert not any("new_helper" in p for p in _bad(named_only=sorted(set(base["named_only"]) | {"tests/new_helper.py"}), exceptions=dict(TEXT_EXCEPTIONS, **{"tests/new_helper.py": "x"})))
    assert any("tests/test_doh_through_the_proxy_e2e.py is in TEXT_EXCEPTIONS and is not in that situation" in p
               for p in _bad(exceptions=dict(TEXT_EXCEPTIONS, **{"tests/test_doh_through_the_proxy_e2e.py": "x"})))      # it asks: it is classified
    assert any("tests/_leaks.py is in TEXT_EXCEPTIONS and is not in that situation" in p for p in _bad(named_only=[m for m in base["named_only"] if m != "tests/_leaks.py"]))      # it stopped naming the trap
    assert set(TEXT_EXCEPTIONS) == set(base["named_only"]), "the modules that name the trap and are not classified as asking are exactly the listed ones"


def test_the_forms_of_import_that_reach_a_module_of_the_checkout_are_followed():
    sources = {
        "base.py": "from _leaks import ResolverTrap\n\ndef check(x):\n    return ResolverTrap\n\ndef quiet(x):\n    return 1\n",
        "by_attribute.py": "import base\n\ndef test_it():\n    base.check(1)\n\ndef test_quiet():\n    base.quiet(1)\n",
        "by_alias.py": "import base as b\n\ndef test_it():\n    b.check(1)\n",
        "relative_name.py": "from .base import check\n\ndef test_it():\n    check(1)\n",
        "relative_module.py": "from . import base\n\ndef test_it():\n    base.check(1)\n",
    }
    modules = Modules(sources=sources)
    assert modules.tests_that_ask("by_attribute.py") == ["test_it"]
    assert modules.tests_that_ask("by_alias.py") == ["test_it"]
    assert modules.tests_that_ask("relative_name.py") == ["test_it"]
    assert modules.tests_that_ask("relative_module.py") == ["test_it"]
    assert all(modules.unclassified(f) == [] for f in sources)


_NESTED_BASE = textwrap.dedent("""\
    import pytest
    from _leaks import ResolverTrap

    @pytest.fixture
    def lab():
        return ResolverTrap()

    def check(x):
        return ResolverTrap

    def quiet(x):
        return 1
    """)


def test_an_import_inside_a_try_a_function_a_class_or_an_if_is_followed_like_one_at_the_top():
    sources = {
        "base.py": _NESTED_BASE,
        "in_try.py": textwrap.dedent("""\
            try:
                from base import lab
            except ImportError:
                lab = None

            def test_it(lab): pass
            """),
        "in_if.py": textwrap.dedent("""\
            if True:
                from base import check

            def test_it(): check(1)
            """),
        "in_function.py": textwrap.dedent("""\
            def test_it():
                from base import check
                check(1)

            def test_quiet():
                from base import quiet
                quiet(1)
            """),
        "module_in_function.py": textwrap.dedent("""\
            def test_it():
                import base
                base.check(1)

            def test_quiet():
                import base
                base.quiet(1)
            """),
        "in_class.py": textwrap.dedent("""\
            class Helper:
                def use(self):
                    from base import check
                    return check(1)

            def test_it(): Helper().use()
            """),
    }
    modules = Modules(sources=sources)
    assert modules.tests_that_ask("in_try.py") == ["test_it"]
    assert modules.tests_that_ask("in_if.py") == ["test_it"]
    assert modules.tests_that_ask("in_function.py") == ["test_it"]                    # the one that imports the quiet helper is not derived
    assert modules.tests_that_ask("module_in_function.py") == ["test_it"]
    assert modules.tests_that_ask("in_class.py") == []                                 # a call through an object (`Helper().use()`) names no function: it is not followed, and it is RED
    assert modules.unclassified("in_class.py") == ["in_class.py: a method of the class Helper asks for the trap through what it reaches (a method is not a test this search follows)"]
    for name in ("in_try.py", "in_if.py", "in_function.py", "module_in_function.py", "in_class.py"):
        assert "base.py" in modules.closure([name]), name                              # the module an import names is in the closure wherever the import is
    assert modules.named_but_not_asking(["in_function.py"]) == []


def test_an_alias_of_the_trap_made_inside_a_function_is_known():
    sources = {
        "aliased.py": textwrap.dedent("""\
            def test_it():
                from _leaks import ResolverTrap as Counter
                Counter()

            def test_quiet():
                from _leaks import something as Counter2
                Counter2()
            """),
        "module_alias.py": textwrap.dedent("""\
            def test_it():
                import _leaks as leaks
                from _leaks import _trap_policy as policy
                policy.failure(None, True)
            """),
    }
    modules = Modules(sources=sources)
    assert modules.tests_that_ask("aliased.py") == ["test_it"]
    assert modules.tests_that_ask("module_alias.py") == ["test_it"]


def test_a_name_bound_twice_asks_if_any_of_its_bindings_asks_and_the_red_forms_stay_red():
    sources = {
        "nested_asks.py": textwrap.dedent("""\
            def helper():
                return 1

            def factory():
                def helper(trap):
                    return trap
                return helper

            def test_it(): helper()
            """),
        "top_asks.py": textwrap.dedent("""\
            def helper(trap):
                return trap

            def factory():
                def helper():
                    return 1
                return helper

            def test_it(): helper()
            """),
        "neither.py": textwrap.dedent("""\
            def helper():
                return 1

            def factory():
                def helper():
                    return 2
                return helper

            def test_it(): helper()
            """),
        "method.py": textwrap.dedent("""\
            class TestIt:
                def test_it(self, trap):
                    pass
            """),
    }
    modules = Modules(sources=sources)
    assert modules.tests_that_ask("nested_asks.py") == ["test_it"]
    assert modules.tests_that_ask("top_asks.py") == ["test_it"]
    assert modules.tests_that_ask("neither.py") == []
    assert modules.tests_that_ask("method.py") == []                                    # a method is not a test of the file: it is not derived ...
    assert modules.unclassified("method.py") == ["method.py: the class TestIt names the trap (a method is not a test this search follows)"]      # ... and it is RED
    assert modules.named_but_not_asking(["method.py"]) == ["method.py"]


def test_the_derivation_on_the_files_finds_the_tests_the_steps_were_written_for():
    derived = _scan()[0]
    assert _scan()[1] == [], "a form of the trap that no search here follows: %s" % _scan()[1]
    for node in ("tests/test_doh_through_the_proxy_e2e.py::test_names_resolve_through_doh_by_the_proxy",
                 "tests/test_doh_through_the_proxy_e2e.py::test_a_session_without_a_proxy_resolves_with_the_system_resolver",      # ResolverTrap, no parameter
                 "tests/test_realness_behind_a_declared_exit_e2e.py::test_a_site_sees_the_declared_exit_and_nothing_reaches_it_past_the_gateway",      # through `observed`
                 SANDBOX_NODE,
                 "tests/test_nothing_leaves_but_the_proxy_e2e.py::test_a_kind_of_page_work_leaves_only_through_the_proxy_of_its_context",
                 "tests/test_a_turn_name_over_tcp_goes_through_the_proxy_of_the_context_e2e.py::test_a_turn_server_named_over_tcp_is_resolved_by_the_doh_through_the_proxy_of_the_context"):
        assert node in derived, node
    assert "tests/test_realness_behind_a_declared_exit_e2e.py::test_the_exits_are_distinct_places" not in derived      # no browser, no trap


# --- known-bad inputs -------------------------------------------------------------------------------------------------------------------------
def test_a_derived_test_that_no_step_runs_and_a_node_that_is_not_derived_are_refused():
    steps = _state()["steps"]
    node = steps[1]["nodes"][0]
    cut = _mutated(steps[1], "            " + node + "\n", "")
    assert any(node in p and "is in no root step" in p for p in _bad(**cut))
    extra = "tests/test_realness_behind_a_declared_exit_e2e.py::test_the_exits_are_distinct_places"
    more = _mutated(steps[0], "          TRAP_TESTS:", "            " + extra + "\n          TRAP_TESTS:")
    assert any(extra in p and "is in a root step and is not" in p for p in _bad(**more))


def test_a_node_in_two_steps_is_refused():
    steps = _state()["steps"]
    node = steps[0]["nodes"][0]
    twice = _mutated(steps[1], "          TRAP_TESTS:", "            " + node + "\n          TRAP_TESTS:")
    assert any(node in p and "more than one step" in p for p in _bad(**twice))


def test_a_stale_or_a_wrong_entry_of_the_list_left_out_is_refused():
    assert any("no test of it asks for the trap any more" in p for p in _bad(absent=dict(NOT_IN_THE_PARTS, **{"tests/test_a_proxy_that_cannot_carry_udp_leaks_nothing_direct_e2e.py": "x"})))
    assert any("a part or the sandbox row holds it" in p for p in _bad(absent=dict(NOT_IN_THE_PARTS, **{"tests/test_nothing_leaves_but_the_proxy_e2e.py": "x"})))
    assert any("asks for the resolver trap and no part" in p for p in _bad(absent={}))


def test_a_step_with_no_required_trap_no_sudo_or_a_rerun_plugin_is_refused():
    mutations = (
        ("INVPW_REQUIRE_TRAP=1 ", "", "lacks `sudo -H -E env"),
        ("sudo -H -E env -u PYTEST_ADDOPTS -u XDG_RUNTIME_DIR", "env -u PYTEST_ADDOPTS", "lacks `sudo -H -E env"),
        ('-p no:rerunfailures -rs --junitxml="$TRAP_JUNIT"', '-p no:cacheprovider --reruns 2 -rs --junitxml="$TRAP_JUNIT"', "rerun plugin or workers"),
        ("python -m pytest $TRAP_NODES -m e2e", "python -m pytest $TRAP_NODES", "lacks `-m e2e`"),
    )
    for index in (0, 1):
        step = _state()["steps"][index]
        line = next(ln for ln in step["body"].split("\n") if "python -m pytest $TRAP_NODES" in ln)
        for old, new, expected in mutations:
            assert old in line, old
            assert any(expected in p for p in _bad(**_mutated(step, line, line.replace(old, new, 1)))), (index, old)


def test_a_judge_that_is_forgiven_or_does_not_read_its_junit_and_an_upload_that_does_not_keep_it_are_refused():
    step = _state()["steps"][1]
    forgiven = _mutated(step, "          PY\n", "          PY\n          true || true\n")
    assert any("forgiven with `|| true`" in p for p in _bad(**forgiven))
    blind = _mutated(step, '"root-trap-context-e2e.xml"', '"root-e2e.xml"')
    assert any("the judge does not read root-trap-context-e2e.xml" in p for p in _bad(**blind))
    text = WORKFLOW.read_text(encoding="utf-8")
    cut = text.replace("            ${{ runner.temp }}/root-trap-context-e2e.xml\n", "", 1)
    assert cut != text
    assert any("does not keep root-trap-context-e2e.xml" in p for p in _bad(text=cut, steps=trap_steps(cut)))


def test_a_count_that_is_not_the_collection_is_refused():
    assert count_problems("a step", 49, 49) == []
    assert any("TRAP_TESTS says 48 and its nodes collect 49" in p for p in count_problems("a step", 48, 49))
    assert any("TRAP_TESTS says None" in p for p in count_problems("a step", None, 49))
