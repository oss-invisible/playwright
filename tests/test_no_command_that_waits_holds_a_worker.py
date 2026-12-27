"""No command that can wait is answered on a transport worker: every `Dispatcher.AT_ONCE` entry reaches no wait.

The transport's workers are few (`InProcessTransport.WORKERS`, `RemoteEndpoint.WORKERS`) and a command that waits can wait for another command
of the same client (issue #592: a navigation waits for the `Route.continue` that is queued behind it). So the default of a protocol method is
to answer LATER, from a thread of the server's pool (`Dispatcher.answers_later`), and the methods that answer on the worker are the short list
`AT_ONCE`, each with its reason. This file is the audit of that list, kept by the code: for every `Dispatcher` of the package, the closure of the
handler of every entry (the methods of `self` it calls, the methods of the objects it names, the functions and classes of the package's `_juggler`
modules it calls) must reach none of:

  - `time.sleep`, any `.wait(`, `Deadline(`, `self._timeout(` (a wait with a timeout of the caller), `answer_dialog` (the pause of a dialog);
  - any use of the core's `lifecycle`, `injected` or `actions` (they wait for the engine and for the page) except the entries of `ALLOWED_CORE`,
    which can only shrink: each names a call of the core that is bookkeeping or one engine command, and an entry nothing reaches is a failure.

The list itself only shrinks too: `tests/gates/at_once_entries.json` is the exact set of (class, method) pairs of every `AT_ONCE`, each with its reason. A pair
the code has and the baseline lacks is red ("needs the pm"), and so is a pair the baseline has and the code no longer has. The baseline can be edited together
with the code, so the comparison with main's copy of it (the judge is read from main) is `test_the_working_clone_has_main_to_compare_the_debt.py`.

The entries are not the only code a worker runs: what takes a message off the queue and hands it to `Server.handle` runs on it too, before the
`Deferred` exists (issue: the exit of a served browser was measured there, through the proxy). The same walk runs on those paths (`WORKER_PATHS`),
and they reach no wait but the turn of the messages sent with no reply.

Static, so it runs without a browser; the same walk is run on small planted classes, which must be red, so a walk that sees nothing is red too.
"""
from __future__ import annotations

import ast
import inspect
import json
import os
import time  # noqa: F401 - the planted handlers below call it
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

import pytest

from invisible_playwright._juggler import dispatcher as dispatcher_module
from invisible_playwright._juggler import remote  # noqa: F401 - its dispatchers are part of the audit
from invisible_playwright._juggler import server as server_module
from invisible_playwright._juggler import transport as transport_module
from invisible_playwright._juggler.dispatcher import Dispatcher

pytestmark = pytest.mark.unit

AT_ONCE_BASELINE = Path(__file__).resolve().parent / "gates" / "at_once_entries.json"

#: The calls into the core's lifecycle / injected / actions that an AT_ONCE handler may reach, with why. SHRINK-ONLY: the ceiling below only goes down.
ALLOWED_CORE: Dict[str, str] = {
    "lifecycle.went_to": "records, under the lifecycle's own lock, where a navigation's request went: bookkeeping",
    "lifecycle.listen": "records what a holder listens for and writes Page.setListenedEvents if the union changed, without waiting",
    "lifecycle.context_listens": "records, under the lifecycle's own lock, what the context listens for: bookkeeping",
}
ALLOWED_CORE_CEILING = 3
ANSWERED_BY_THE_PARENT_ALONE_CEILING = 11
WRITTEN_WITHOUT_WAITING_CEILING = 2

#: The engine commands an AT_ONCE handler may send and wait for: Juggler answers each from the parent process alone, never after
#: `_contentMux` (the page's process, which a dialog or a held request stops). Read in the Juggler of firefox-77,
#: `juggler/protocol/BrowserHandler.js` (BH), `juggler/protocol/PageHandler.js` (PH) and `juggler/TargetRegistry.js` (TR). SHRINK-ONLY.
ANSWERED_BY_THE_PARENT_ALONE: Dict[str, str] = {
    # PH:1203 -> the page's network observer, in the parent.
    "Network.resumeInterceptedRequest": "releases a held request in the parent's network observer",
    # PH:1207
    "Network.abortInterceptedRequest": "releases a held request in the parent's network observer",
    # PH:1211
    "Network.fulfillInterceptedRequest": "releases a held request in the parent's network observer",
    # PH:1196
    "Network.setRequestInterception": "switches the parent's network observer",
    # BH:214
    "Browser.setRequestInterception": "sets a flag of the context",
    # BH:323, TR:2065
    "Browser.setCookies": "the parent's cookie service",
    # BH:331, TR:2114
    "Browser.getCookies": "the parent's cookie service",
    # BH:327, TR:2110
    "Browser.clearCookies": "the parent's cookie service",
    # BH:179, TR:2028
    "Browser.resetPermissions": "the parent's permission manager",
    # BH:238, TR:1979 (setForceOffline writes the browsing contexts)
    "Browser.setOnlineOverride": "writes forceOffline on the browsing contexts, in the parent",
    # PH:1233, TR:1305-1324 (writes the browsing context)
    "Page.setEmulatedMedia": "writes the media overrides on the browsing context, in the parent",
}

#: The engine commands an AT_ONCE handler may WRITE with `send_async` without waiting for the answer on the worker, wherever Juggler
#: answers them from. SHRINK-ONLY.
WRITTEN_WITHOUT_WAITING: Dict[str, str] = {
    # PH:2635 -> TR:1329 waits for `_contentMux`; the handler does not wait for that answer (a thread of its own does).
    "Page.setInterceptFileChooserDialog": "the file chooser interception: only the write is waited for",
    # BrowserHandler, a method of the parent process: the context's events are written before the next message of the client is read.
    "Browser.setListenedEvents": "what a context listens for: only the write is waited for",
}

#: What a transport's worker runs before a command has its `Deferred`: taking the message, the server's dispatch, the leaving of a client.
#: And what writes the command of a route or a dialog, with what the reader runs when the engine answers it (`AnsweredByTheReader`).
WORKER_PATHS = [
    (remote.RemoteEndpoint, "_work"), (remote.RemoteEndpoint, "_answer"), (remote.RemoteEndpoint, "_dispatch"),
    (server_module.JugglerServer, "handle"),
    (transport_module.InProcessTransport, "_work"), (transport_module.InProcessTransport, "send"),
    (dispatcher_module.AnsweredByTheReader, "begin"),
]

#: The one wait a worker path may reach, by the source line that makes it: a message waits for the ones with no reply sent before it
#: (`transport.Turns`), which are answered at once, so it waits for no command that waits.
TURN_OF_THE_ORDER = "turns.wait(ticket, message)"

#: The methods of this package that send the command their first argument names: the name is judged where they are called.
_WRAPPERS = {"send", "send_async", "_browser_send", "_context_send", "_send"}
_CORE_NAMES = {"lifecycle", "injected", "actions"}
#: What the walk knows about the objects a handler names: `self.page.x()` is a method of a `PageDispatcher`.
_RECEIVERS = {"page": "PageDispatcher", "context": "BrowserContextDispatcher", "browser": "BrowserDispatcher",
              "frame": "FrameDispatcher", "request": "RequestDispatcher", "response": "ResponseDispatcher",
              "server": "JugglerServer"}
_PACKAGE = os.path.dirname(inspect.getsourcefile(server_module))


# ── the walk ────────────────────────────────────────────────────────────────────────────────────────────────────────
_modules: Dict[str, ast.Module] = {}


def _tree(path: str) -> ast.Module:
    if path not in _modules:
        with open(path, encoding="utf-8") as handle:
            _modules[path] = ast.parse(handle.read())
    return _modules[path]


def _package_index() -> Tuple[Dict[str, Tuple[ast.AST, str]], Dict[str, str]]:
    """The functions and classes of the package's own modules by name, and what each module imports from the core's checked modules."""
    index: Dict[str, Tuple[ast.AST, str]] = {}
    core_imports: Dict[str, str] = {}
    for name in sorted(os.listdir(_PACKAGE)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(_PACKAGE, name)
        for node in _tree(path).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                index.setdefault(node.name, (node, path))
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("invisible_core.juggler."):
                last = node.module.rsplit(".", 1)[1]
                if last in _CORE_NAMES or last == "deadline":
                    for alias in node.names:
                        core_imports[alias.asname or alias.name] = last
    return index, core_imports


_INDEX, _CORE_IMPORTS = _package_index()


def _dotted(node: ast.AST) -> Optional[List[str]]:
    parts: List[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return list(reversed(parts))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "super":
        parts.append("super()")
        return list(reversed(parts))
    return None


def _path_of(cls: type) -> str:
    return inspect.getsourcefile(cls) or ""


def _module_level(name: str, path: str) -> Optional[Tuple[ast.AST, str]]:
    """A function or class `name` of the module being walked, else of the package's other modules."""
    if path:
        for node in _tree(path).body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)) and node.name == name:
                return node, path
    return _INDEX.get(name)


def _class_node(cls: type) -> Optional[ast.ClassDef]:
    path = inspect.getsourcefile(cls)
    if path is None:
        return None
    for node in _tree(path).body:
        if isinstance(node, ast.ClassDef) and node.name == cls.__name__:
            return node
    return None


def _method(cls: type, name: str, after: Optional[type] = None) -> Optional[Tuple[ast.FunctionDef, type]]:
    """`name` as `cls` resolves it (the first class of its MRO, after `after` when given, that defines it)."""
    mro = list(cls.__mro__)
    if after is not None and after in mro:
        mro = mro[mro.index(after) + 1:]
    for klass in mro:
        node = _class_node(klass) if klass.__module__ != "builtins" else None
        if node is None:
            continue
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == name:
                return item, klass
    return None


def _named_class(name: str) -> Optional[type]:
    for module in (server_module, remote, dispatcher_module):
        found = getattr(module, name, None)
        if isinstance(found, type):
            return found
    return None


def reached_waits(cls: type, handler: str, commands: Optional[Set[Tuple[str, Optional[str], str]]] = None) -> Set[str]:
    """Every wait the closure of `cls.handler` reaches, as a short description with where it was found. Every engine command it sends is
    put in `commands` as (how it is sent, its name or None when it is not a literal, where)."""
    found: Set[str] = set()
    seen: Set[Tuple[ast.AST, str]] = set()

    def walk(node: ast.FunctionDef, owner: Optional[type], defining: Optional[type], where: str, path: str) -> None:
        key = (node, owner.__name__ if owner else "")
        if key in seen:
            return
        seen.add(key)
        in_call_chain: Set[ast.AST] = set()
        # A wrapper passes its own parameter on: the name is judged at the call of the wrapper.
        passed_on = {a.arg for a in node.args.args} if node.name in _WRAPPERS else set()
        for call in [n for n in ast.walk(node) if isinstance(n, ast.Call)]:
            chain = _dotted(call.func)
            probe = call.func
            while isinstance(probe, ast.Attribute):
                in_call_chain.add(probe)
                probe = probe.value
            here = "%s:%d" % (where, call.lineno)
            if commands is not None and isinstance(call.func, ast.Attribute) and call.func.attr in _WRAPPERS:
                first = call.args[0] if call.args else None
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    commands.add((call.func.attr, first.value, here))
                elif not (isinstance(first, ast.Name) and first.id in passed_on):
                    commands.add((call.func.attr, None, here))
            if chain is None:
                # `Event().wait()`: the callee is the result of a call, so only its own name is known.
                if isinstance(call.func, ast.Attribute) and call.func.attr == "wait":
                    found.add(".wait( at %s" % here)
                continue
            last = chain[-1]
            if chain == ["time", "sleep"]:
                found.add("time.sleep at %s" % here)
            if last == "wait" and len(chain) > 1:
                found.add(".wait( at %s" % here)
            if last == "Deadline":
                found.add("Deadline( at %s" % here)
            if last == "_timeout":
                found.add("_timeout( at %s" % here)
            if last == "answer_dialog":
                found.add("answer_dialog at %s" % here)
            if last == "egress_ancora_valido":
                found.add("egress_ancora_valido (the exit is measured through the proxy) at %s" % here)
            if last.startswith("op_") and len(chain) > 1 and chain[0] != "super()" and not (
                    chain[0] == "self" and (len(chain) == 2 or chain[-2] in _RECEIVERS)):
                found.add("handler %s run on an object at %s" % (last, here))
            if len(chain) == 1 and chain[0] in _CORE_IMPORTS:
                allowed = "%s.%s" % (_CORE_IMPORTS[chain[0]], chain[0])
                found.add("core %s at %s" % (allowed, here))
            core = [i for i, part in enumerate(chain[:-1]) if part in _CORE_NAMES]
            if core:
                found.add("core %s at %s" % (".".join(chain[core[0]:]), here))
            # what it calls, to walk
            if chain[0] == "self" and len(chain) == 2 and owner is not None:
                target = _method(owner, chain[1])
                if target is not None:
                    walk(target[0], owner, target[1], "%s.%s" % (target[1].__name__, chain[1]), _path_of(target[1]))
            elif chain[0] == "super()" and len(chain) == 2 and owner is not None and defining is not None:
                target = _method(owner, chain[1], after=defining)
                if target is not None:
                    walk(target[0], owner, target[1], "%s.%s" % (target[1].__name__, chain[1]), _path_of(target[1]))
            elif chain[0] == "self" and len(chain) >= 3 and chain[-2] in _RECEIVERS:
                receiver = _named_class(_RECEIVERS[chain[-2]])
                target = _method(receiver, last) if receiver is not None else None
                if target is not None:
                    walk(target[0], receiver, target[1], "%s.%s" % (target[1].__name__, last), _path_of(target[1]))
            elif len(chain) == 1 and _module_level(chain[0], path) is not None:
                node_found, found_path = _module_level(chain[0], path)
                if isinstance(node_found, ast.FunctionDef):
                    walk(node_found, None, None, chain[0], found_path)
                else:
                    klass = _named_class(chain[0])
                    target = _method(klass, "__init__") if klass is not None else None
                    if target is not None:
                        walk(target[0], klass, target[1], "%s.__init__" % chain[0], _path_of(target[1]))
        # A use of the core's objects that is not a call of theirs (handed on, kept in a name) is judged as a whole.
        for attribute in ast.walk(node):
            if isinstance(attribute, ast.Attribute) and attribute.attr in _CORE_NAMES and attribute not in in_call_chain:
                found.add("core %s at %s:%d" % (attribute.attr, where, attribute.lineno))

    start = _method(cls, handler)
    assert start is not None, "%s has no method %s" % (cls.__name__, handler)
    walk(start[0], cls, start[1], "%s.%s" % (start[1].__name__, handler), _path_of(start[1]))
    # A handle's undo is built by the object that makes it and run by `dispose`: the closure of every construction is its closure too.
    if cls.__name__ == "DisposableDispatcher" and handler == "op_dispose":
        for fn in [n for n in ast.walk(_tree(inspect.getsourcefile(server_module))) if isinstance(n, ast.FunctionDef)]:
            if any(isinstance(c, ast.Call) and _dotted(c.func) == ["DisposableDispatcher"] for c in ast.walk(fn)):
                owner_name = _enclosing_class(fn)
                owner_cls = _named_class(owner_name) if owner_name else None
                walk(fn, owner_cls, owner_cls, "%s.%s" % (owner_name, fn.name), inspect.getsourcefile(server_module))
    return found


def _enclosing_class(fn: ast.FunctionDef) -> Optional[str]:
    for node in _tree(inspect.getsourcefile(server_module)).body:
        if isinstance(node, ast.ClassDef) and any(item is fn for item in node.body):
            return node.name
    return None


def _core_key(found: str) -> str:
    return found.split(" at ", 1)[0][len("core "):]


def sinks_of(cls: type, handler: str, allowed: Optional[Set[str]] = None) -> List[str]:
    """What `cls.handler` reaches that no AT_ONCE handler may, past the allowed calls of the core."""
    allowed = set(ALLOWED_CORE) if allowed is None else allowed
    out = []
    for found in sorted(reached_waits(cls, handler)):
        if found.startswith("core "):
            key = _core_key(found)
            if key in allowed or ".".join(key.split(".")[:2]) in allowed:
                continue
        out.append(found)
    return out


def worker_sinks(cls: type, path: str) -> List[str]:
    """What `cls.path`, run by a transport worker, reaches that holds it: every sink of an AT_ONCE handler but the turn of the order."""
    out = []
    for found in sinks_of(cls, path):
        if found.startswith(".wait( at "):
            where, line = found[len(".wait( at "):].rsplit(":", 1)
            klass_name, method = where.split(".", 1)
            owner = _method(cls, method) if klass_name == cls.__name__ else None
            if owner is not None:
                with open(_path_of(owner[1]), encoding="utf-8") as handle:
                    if TURN_OF_THE_ORDER in handle.read().splitlines()[int(line) - 1]:
                        continue
        out.append(found)
    return out


def engine_commands(cls: type, handler: str) -> Set[Tuple[str, Optional[str], str]]:
    commands: Set[Tuple[str, Optional[str], str]] = set()
    reached_waits(cls, handler, commands)
    return commands


def unlisted_commands(cls: type, handler: str) -> List[str]:
    """The engine commands `cls.handler` sends that neither closed list lets through."""
    out = []
    for how, name, where in engine_commands(cls, handler):
        if name is None:
            out.append("a command whose name is not a literal (%s at %s)" % (how, where))
        elif name not in ANSWERED_BY_THE_PARENT_ALONE and not (how == "send_async" and name in WRITTEN_WITHOUT_WAITING):
            out.append("%s (%s at %s)" % (name, how, where))
    return sorted(out)


def _juggler_dispatchers() -> List[type]:
    seen: List[type] = []

    def collect(cls: type) -> None:
        for sub in cls.__subclasses__():
            if sub.__module__.startswith("invisible_playwright._juggler") and sub not in seen:
                seen.append(sub)
            collect(sub)
    collect(Dispatcher)
    return seen


def _written_handlers() -> List[Tuple[type, str]]:
    """(class, handler) of what a worker runs for a command: the AT_ONCE ones, and the answers of a route, which it writes (`SENT_AT_ONCE`)."""
    return ([(cls, handler) for cls, _m, handler, _r in _entries() if handler]
            + [(server_module.RouteDispatcher, server_module.RouteDispatcher.METHODS[m]) for m in server_module.RouteDispatcher.SENT_AT_ONCE])


def _entries() -> List[Tuple[type, str, str, str]]:
    """(class, protocol method, handler, reason) of every AT_ONCE entry of every dispatcher of the package."""
    out = []
    for cls in _juggler_dispatchers():
        for method, reason in cls.__dict__.get("AT_ONCE", {}).items():
            out.append((cls, method, cls.METHODS.get(method, ""), reason))
    return out


# ── the audit ───────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_audit_sees_the_dispatchers_of_the_package():
    names = {cls.__name__ for cls in _juggler_dispatchers()}
    assert {"RouteDispatcher", "FrameDispatcher", "PageDispatcher", "BrowserContextDispatcher", "BrowserDispatcher"} <= names, \
        "the audit found only these dispatchers: %s" % sorted(names)
    assert len(_written_handlers()) >= 40, "the audit found %d handlers a worker runs: the lists were lost or the walk cannot find them" % len(_written_handlers())


def test_every_at_once_entry_is_a_method_of_its_type_with_a_reason():
    problems = []
    for cls, method, handler, reason in _entries():
        if not handler:
            problems.append("%s.AT_ONCE names %r, which is not in its METHODS" % (cls.__name__, method))
        if not reason.strip():
            problems.append("%s.AT_ONCE[%r] has no reason" % (cls.__name__, method))
    assert not problems, "\n".join(problems)


def test_no_at_once_handler_reaches_a_wait():
    found = {}
    for cls, handler in _written_handlers():
        sinks = sinks_of(cls, handler)
        if sinks:
            found["%s.%s" % (cls.__name__, handler)] = sinks
    assert not found, (
        "these commands are answered on a transport worker and can wait, against the rule of #592 that a command that waits holds no worker; "
        "take them out of AT_ONCE (they then answer later) or make them not wait:\n"
        + "\n".join("  %s reaches %s" % (name, "; ".join(sinks)) for name, sinks in sorted(found.items())))


def test_no_path_a_worker_runs_before_the_deferred_reaches_a_wait():
    found = {}
    for cls, path in WORKER_PATHS:
        sinks = worker_sinks(cls, path)
        if sinks:
            found["%s.%s" % (cls.__name__, path)] = sinks
    assert not found, (
        "a transport worker runs these before the command has its Deferred, and there is only a handful of workers: a wait there holds the "
        "commands that would release it (#592); move it into the work of the Deferred (`PREPARE`, `Server.later`):\n"
        + "\n".join("  %s reaches %s" % (name, "; ".join(sinks)) for name, sinks in sorted(found.items())))


def test_every_engine_command_of_an_at_once_handler_is_answered_by_the_parent_alone():
    found = {}
    for cls, handler in _written_handlers():
        unlisted = unlisted_commands(cls, handler)
        if unlisted:
            found["%s.%s" % (cls.__name__, handler)] = unlisted
    assert not found, (
        "these commands are answered on a transport worker and send the engine a command that is not known to be answered by the parent "
        "process alone, against the rule of #592 that a command that waits holds no worker; read in Juggler whether the command waits for "
        "`_contentMux` (the page's process): if it does, take the entry out of AT_ONCE; if not, add it to ANSWERED_BY_THE_PARENT_ALONE "
        "with its file and line:\n" + "\n".join("  %s sends %s" % (name, "; ".join(c)) for name, c in sorted(found.items())))


def test_each_engine_command_let_through_is_still_sent_and_has_a_reason():
    sent = {(how, name) for cls, handler in _written_handlers() for how, name, _where in engine_commands(cls, handler)}
    unused = sorted(set(ANSWERED_BY_THE_PARENT_ALONE) - {name for _how, name in sent})
    unused += sorted(set(WRITTEN_WITHOUT_WAITING) - {name for how, name in sent if how == "send_async"})
    assert not unused, "no AT_ONCE handler sends these commands any more, remove them from the closed lists: %s" % unused
    assert all(why.strip() for why in [*ANSWERED_BY_THE_PARENT_ALONE.values(), *WRITTEN_WITHOUT_WAITING.values()])
    for name, entries, ceiling in (("ANSWERED_BY_THE_PARENT_ALONE", ANSWERED_BY_THE_PARENT_ALONE, ANSWERED_BY_THE_PARENT_ALONE_CEILING),
                                   ("WRITTEN_WITHOUT_WAITING", WRITTEN_WITHOUT_WAITING, WRITTEN_WITHOUT_WAITING_CEILING)):
        assert len(entries) <= ceiling, "%s has %d entries and can only shrink (ceiling %d): %s" % (name, len(entries), ceiling, sorted(entries))


def test_the_allowed_calls_of_the_core_only_shrink_and_each_is_still_used():
    assert len(ALLOWED_CORE) <= ALLOWED_CORE_CEILING, \
        "ALLOWED_CORE has %d entries and can only shrink (ceiling %d): %s" % (len(ALLOWED_CORE), ALLOWED_CORE_CEILING, sorted(ALLOWED_CORE))
    assert all(why.strip() for why in ALLOWED_CORE.values()), "an allowed call of the core has no reason"
    used: Set[str] = set()
    for cls, handler in _written_handlers():
        used |= {_core_key(f) for f in reached_waits(cls, handler) if f.startswith("core ")}
    unused = sorted(key for key in ALLOWED_CORE if not any(u == key or u.startswith(key + ".") for u in used))
    assert not unused, "no AT_ONCE handler reaches these allowed calls any more, remove them from ALLOWED_CORE: %s" % unused


def test_the_route_commands_are_written_by_the_worker_that_takes_them():
    """The commands that release a held request are the ones every waiting navigation depends on: the worker writes them, never a thread of
    the pool, and in the client's order (tests/test_an_answer_leaves_before_the_close_sent_after_it.py shows the write and the unwaited reply)."""
    route = server_module.RouteDispatcher
    assert set(route.SENT_AT_ONCE) == {"abort", "continue", "fulfill", "redirectNavigationRequest"} == set(route.METHODS), \
        "Route.SENT_AT_ONCE is %s" % sorted(route.SENT_AT_ONCE)
    assert set(route.SENT_AT_ONCE) <= dispatcher_module.ORDERED_METHODS and all(why.strip() for why in route.SENT_AT_ONCE.values())


def test_everything_that_can_wait_answers_later_and_what_is_not_a_method_is_refused_at_once():
    """The default: a method of METHODS that is not in AT_ONCE answers later; a method the type does not have is not deferred."""
    page = server_module.PageDispatcher.__new__(server_module.PageDispatcher)
    frame = server_module.FrameDispatcher.__new__(server_module.FrameDispatcher)
    route = server_module.RouteDispatcher.__new__(server_module.RouteDispatcher)
    for obj, method, later in ((frame, "goto", True), (frame, "click", True), (frame, "evaluateExpression", True),
                               (page, "close", True), (page, "reload", True), (page, "screenshot", True),
                               (page, "setViewportSize", True), (page, "emulateMedia", False), (route, "continue", True), (route, "noSuchMethod", False)):
        assert obj.answers_later(method, {}) is later, "%s.%s: answers_later is %s, expected %s" % (
            obj.TYPE, method, obj.answers_later(method, {}), later)
    for cls in _juggler_dispatchers():
        if cls.__dict__.get("METHODS") and cls.TYPE not in ("Unknown",):
            obj = cls.__new__(cls)
            for method in cls.METHODS:
                assert obj.answers_later(method, {}) is (method not in cls.AT_ONCE), \
                    "%s.%s: answers_later disagrees with AT_ONCE" % (cls.__name__, method)


def no_reply_answered_later(classes: List[type]) -> List[str]:
    """Every method sent with no reply that a type has and does not answer on the worker. The transport starts the next message of a
    connection when the handler returns (`transport.Turns`): a handler run later would let that message overtake it, and there is no reply
    to post."""
    return sorted("%s.%s" % (cls.__name__, method) for cls in classes for method in cls.METHODS
                  if method in dispatcher_module.NO_REPLY_METHODS and method not in cls.AT_ONCE)


def test_every_method_sent_with_no_reply_is_answered_on_the_worker():
    with_one = [cls for cls in _juggler_dispatchers() if set(cls.__dict__.get("METHODS", {})) & dispatcher_module.NO_REPLY_METHODS]
    assert with_one, "no dispatcher has a method sent with no reply: the set or the audit was lost"
    late = no_reply_answered_later(with_one)
    assert late == [], (
        "these methods are sent with no reply and would answer later, against the rule that a message with no reply is answered on the worker "
        "(NO_REPLY_METHODS); add each to the AT_ONCE of its dispatcher: %s" % late)


def test_a_method_sent_with_no_reply_left_out_of_at_once_is_found():
    class Forgot(Dispatcher):
        METHODS = {"updateSubscription": "op_update"}

    assert no_reply_answered_later([Forgot]) == ["Forgot.updateSubscription"]


def current_pairs() -> FrozenSet[str]:
    """`Class.method` of every AT_ONCE entry of every dispatcher of the package."""
    return frozenset("%s.%s" % (cls.__name__, method) for cls, method, _handler, _reason in _entries())


def baseline_entries(document: Optional[dict] = None) -> Dict[str, str]:
    """`Class.method` -> reason, from the committed baseline (or from `document`, a planted one)."""
    if document is None:
        document = json.loads(AT_ONCE_BASELINE.read_text(encoding="utf-8"))
    return dict(document["entries"])


def baseline_problems(current: FrozenSet[str], baseline: Dict[str, str]) -> List[str]:
    out = ["%s is in AT_ONCE and not in the baseline: a new AT_ONCE entry needs the pm: add it to tests/gates/at_once_entries.json with its reason" % pair
           for pair in sorted(current - set(baseline))]
    out += ["%s is in the baseline and no longer in AT_ONCE: remove it from the baseline: the list only shrinks" % pair
            for pair in sorted(set(baseline) - current)]
    out += ["%s has no reason in the baseline" % pair for pair, why in sorted(baseline.items()) if not why.strip()]
    return out


def test_the_at_once_list_is_exactly_its_committed_baseline_with_a_reason_each():
    problems = baseline_problems(current_pairs(), baseline_entries())
    assert not problems, "\n".join(problems)


def test_a_new_at_once_entry_the_baseline_lacks_is_refused():
    baseline = baseline_entries()
    problems = baseline_problems(frozenset(baseline) | {"PageDispatcher.planted"}, baseline)
    assert problems == ["PageDispatcher.planted is in AT_ONCE and not in the baseline: a new AT_ONCE entry needs the pm: add it to "
                        "tests/gates/at_once_entries.json with its reason"], problems


def test_a_baseline_entry_the_code_no_longer_has_is_refused_and_so_is_one_with_no_reason():
    baseline = baseline_entries()
    gone = sorted(baseline)[0]
    problems = baseline_problems(frozenset(baseline) - {gone}, baseline)
    assert problems == ["%s is in the baseline and no longer in AT_ONCE: remove it from the baseline: the list only shrinks" % gone], problems
    problems = baseline_problems(frozenset(baseline), dict(baseline, **{gone: " "}))
    assert problems == ["%s has no reason in the baseline" % gone], problems


# ── the walk is not blind: planted waits are found ──────────────────────────────────────────────────────────────────
class _Planted(Dispatcher):
    TYPE = "Planted"
    METHODS = {"clean": "op_clean", "nap": "op_nap", "park": "op_park", "bounded": "op_bounded", "dialog": "op_dialog",
               "deep": "op_deep", "core": "op_core", "late": "op_late", "go": "op_go", "resize": "op_resize",
               "unnamed": "op_unnamed", "waited": "op_waited", "written": "op_written", "measure": "op_measure",
               "other": "op_other"}
    AT_ONCE = {name: "planted" for name in METHODS}

    def op_clean(self, params):
        return {"ok": True}

    def op_nap(self, params):
        time.sleep(1)

    def op_park(self, params):
        self.event.wait()

    def op_bounded(self, params):
        deadline = Deadline(5)  # noqa: F821
        return deadline

    def op_dialog(self, params):
        self.page.answer_dialog("Page.handleDialog", {})

    def op_deep(self, params):
        return self._helper()

    def _helper(self):
        return _planted_function()

    def op_core(self, params):
        return self.injected.evaluate_in_caller("main", "1")

    def op_measure(self, params):
        return _session.egress_ancora_valido(None, None)  # noqa: F821

    def op_other(self, params):
        context = params["context"]
        context.op_close({})

    def op_late(self, params):
        return self._timeout(params)

    def op_go(self, params):
        return self.lifecycle.goto("u")

    def op_resize(self, params):
        self.page.send("Page.setViewportSize", params)

    def op_unnamed(self, params):
        self.conn.send(params["command"], {})

    def op_waited(self, params):
        self.conn.send("Page.setInterceptFileChooserDialog", {})

    def op_written(self, params):
        self.conn.send_async("Page.setInterceptFileChooserDialog", {})


def _planted_function():
    import threading
    threading.Event().wait(3)


@pytest.mark.parametrize("handler, sink", [
    ("op_nap", "time.sleep"), ("op_park", ".wait("), ("op_bounded", "Deadline("), ("op_dialog", "answer_dialog"),
    ("op_deep", ".wait("), ("op_core", "core injected.evaluate_in_caller"), ("op_late", "_timeout("),
    ("op_go", "core lifecycle.goto"), ("op_measure", "egress_ancora_valido"), ("op_other", "handler op_close")])
def test_a_planted_wait_in_an_at_once_handler_is_found(handler, sink):
    planted = sinks_of(_Planted, handler)
    assert any(found.startswith(sink) for found in planted), "the walk found %r in %s, expected %s" % (planted, handler, sink)


@pytest.mark.parametrize("handler, command", [
    ("op_resize", "Page.setViewportSize"), ("op_unnamed", "a command whose name is not a literal"),
    ("op_waited", "Page.setInterceptFileChooserDialog")])
def test_a_planted_command_that_waits_for_the_page_is_found(handler, command):
    planted = unlisted_commands(_Planted, handler)
    assert len(planted) == 1 and planted[0].startswith(command), "the walk found %r in %s, expected %s" % (planted, handler, command)


def test_a_command_written_without_waiting_is_let_through():
    assert unlisted_commands(_Planted, "op_written") == []


def test_a_planted_handler_with_no_wait_is_clean():
    assert sinks_of(_Planted, "op_clean") == [], "a handler that waits for nothing was reported: %s" % sinks_of(_Planted, "op_clean")


class _Allowed(Dispatcher):
    TYPE = "Allowed"
    METHODS = {"a": "op_a", "b": "op_b"}

    def op_a(self, params):
        self.page.lifecycle.went_to("x")

    def op_b(self, params):
        self.page.injected.evaluate_in_caller("main", "1")


def test_the_allowed_calls_of_the_core_are_let_through_and_nothing_else_of_it():
    assert sinks_of(_Allowed, "op_a") == [], "an allowed call of the core was reported: %s" % sinks_of(_Allowed, "op_a")
    assert sinks_of(_Allowed, "op_b"), "a call of the core that is not allowed was let through"


# ── SENT_AT_ONCE: written by the worker, answered later ─────────────────────────────────────────────────────────────
def test_what_a_worker_writes_for_a_command_answered_later_reaches_no_wait():
    """`send_now` of a `SENT_AT_ONCE` method runs on the transport's worker: it writes its command and waits for nothing."""
    named = {(cls, method) for cls in _juggler_dispatchers() for method in cls.__dict__.get("SENT_AT_ONCE", {})}
    assert {"%s.%s" % (cls.__name__, method) for cls, method in named} == {"PageDispatcher.close"} | {
        "RouteDispatcher.%s" % method for method in ("abort", "continue", "fulfill", "redirectNavigationRequest")} | {
        "DialogDispatcher.%s" % method for method in ("accept", "dismiss")}, (
        "SENT_AT_ONCE is %s: a new entry needs the pm and its commands here" % sorted(named, key=str))
    dialog = server_module.DialogDispatcher
    assert set(dialog.SENT_AT_ONCE) == set(dialog.METHODS) and not dialog.AT_ONCE and set(dialog.SENT_AT_ONCE) <= dispatcher_module.ORDERED_METHODS
    assert all(why.strip() for why in dialog.SENT_AT_ONCE.values())
    assert sinks_of(dialog, "send_now") == [], "the worker waits while it writes Page.handleDialog: %s" % sinks_of(dialog, "send_now")
    sent = {(how, name) for how, name, _where in engine_commands(dialog, "send_now")}
    assert sent == {("send_async", "Page.handleDialog")}, "what the worker writes for a dialog is %s" % sorted(sent, key=str)
    page = server_module.PageDispatcher
    assert "close" in page.METHODS and "close" not in page.AT_ONCE and page.SENT_AT_ONCE["close"].strip()
    assert sinks_of(page, "send_now") == [], "the worker waits while it writes Page.close: %s" % sinks_of(page, "send_now")
    sent = {(how, name) for how, name, _where in engine_commands(page, "send_now")}
    assert sent == {("send_async", "Page.close")}, "what the worker writes for close is %s" % sorted(sent, key=str)
