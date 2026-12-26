"""Every parameter and every event of the Playwright protocol is decided, and the decision is true (no browser here).

``tests/data/playwright_protocol.json`` is what a client can send: ``scripts/extract_playwright_protocol.py`` writes it
from the spec of the Playwright tags it names. ``_juggler/params.py`` is what this server does with it. These tests hold
the table to the protocol and to the code of the handlers: a parameter a new Playwright adds is red here until somebody
decides it, one the table calls served is named by the code that serves it, an ignored one has one of three reasons, and
every event is either sent or declared with why not.

Known-bad input: a parameter taken out of its group, a handler that stops reading a served one, an event declared sent
that no code sends. Each is red with its name.
"""
from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path

import pytest

from invisible_playwright._juggler import dispatcher, params, perimeter, remote, server, slow_mo_commands, variants
from invisible_playwright._juggler.dispatcher import ProtocolException, Server
from invisible_playwright._pw._repo_version import version as CLIENT_VERSION

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
JUGGLER = Path(params.__file__).parent


def _script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


coverage = _script("check_field_coverage")
extract = _script("extract_playwright_protocol")
PROTOCOL = json.loads((ROOT / "tests" / "data" / "playwright_protocol.json").read_text(encoding="utf-8"))


def _by_type(section):
    """``{"Type": {"name": entry}}`` from the ``"Type.name": entry`` of the extract."""
    found = {}
    for key, entry in PROTOCOL[section].items():
        type_, name = key.split(".", 1)
        found.setdefault(type_, {})[name] = entry
    return found


# --------------------------------------------------------------- the protocol


def test_the_extract_is_the_one_the_script_wrote():
    assert extract.content_sha256(PROTOCOL) == PROTOCOL["content_sha256"], (
        "tests/data/playwright_protocol.json was changed by hand: rebuild it with scripts/extract_playwright_protocol.py")


def test_the_extract_has_the_version_of_the_client_this_package_ships():
    assert CLIENT_VERSION in PROTOCOL["versions"], (
        "the client is %s and the extract has %s: add the new version with scripts/extract_playwright_protocol.py"
        % (CLIENT_VERSION, sorted(PROTOCOL["versions"])))


def test_the_extract_expands_mixins_inheritance_arrays_and_events():
    doc = {
        "Base": {"type": "interface", "commands": {"shut": {}}, "events": {"gone": None}},
        "Shape": {"type": "mixin", "properties": {"selector": "string", "strict": "boolean?"}},
        "Thing": {"type": "interface", "extends": "Base", "commands": {"press": {"parameters": {
            "$mixin": "Shape",
            "viewport": {"type": "object?", "properties": {"width": "int"}},
            "files": {"type": "array?", "items": {"type": "object", "properties": {"name": "string"}}},
        }}}},
    }
    found = extract.extract({"9.0.0": doc})
    assert sorted(found["commands"]) == ["Base.shut", "Thing.press", "Thing.shut"]
    assert sorted(found["commands"]["Thing.press"]["params"]) == [
        "files", "files[].name", "selector", "strict", "viewport", "viewport.width"]
    assert sorted(found["events"]) == ["Base.gone", "Thing.gone"]


# --------------------------------------------------- the table and the protocol


def test_every_command_of_the_protocol_is_decided_once():
    served = {(type_, method) for type_, commands in params.COMMANDS.items() for method in commands}
    refused = {(type_, method) for type_, methods in params.NOT_SERVED.items() for method in methods.split()}
    protocol = {tuple(key.split(".", 1)) for key in PROTOCOL["commands"]}
    assert not served & refused, "both decided and not served: %s" % sorted(served & refused)
    assert protocol - served - refused == set(), "nobody has decided about these commands"
    assert (served | refused) - protocol == set(), "decided, and no version of the protocol has them"


def test_every_parameter_of_a_served_command_is_in_one_group():
    wrong = []
    for type_, commands in params.COMMANDS.items():
        for method, command in commands.items():
            paths = command.paths()
            wanted = set(PROTOCOL["commands"]["%s.%s" % (type_, method)]["params"])
            twice = sorted({path for path in paths if paths.count(path) > 1})
            missing, extra = sorted(wanted - set(paths)), sorted(set(paths) - wanted)
            if twice or missing or extra:
                wrong.append("%s.%s: not decided %s, not in the protocol %s, twice %s"
                             % (type_, method, missing, extra, twice))
    assert not wrong, "\n".join(wrong)


def test_a_handle_command_is_decided_as_the_object_that_answers_it():
    """A ``JSHandle`` is answered by an ``ElementHandle``, so the gate reads the entry of that type."""
    for method, command in params.COMMANDS["JSHandle"].items():
        assert params.COMMANDS["ElementHandle"][method] == command, method


def test_what_is_ours_is_not_in_the_protocol():
    for type_, commands in params.COMMANDS.items():
        for method, command in commands.items():
            there = set(PROTOCOL["commands"]["%s.%s" % (type_, method)]["params"])
            assert not set(command.own) & there, "%s.%s: %s is in the protocol" % (type_, method, command.own)
            assert not set(command.wire) & there, "%s.%s: %s is in the protocol" % (type_, method, list(command.wire))
            assert set(command.wire.values()) <= set(params.WIRE_REASONS), "%s.%s" % (type_, method)
    for type_, methods in params.OWN_COMMANDS.items():
        for method in methods.split():
            assert "%s.%s" % (type_, method) not in PROTOCOL["commands"], "%s.%s is in the protocol" % (type_, method)


# ---------------------------------------------------- the table and the server


def _dispatchers():
    def below(cls):
        for sub in cls.__subclasses__():
            yield sub
            yield from below(sub)
    return [cls for cls in below(dispatcher.Dispatcher)
            if cls.__module__.startswith("invisible_playwright._juggler.")]


def test_every_method_the_server_answers_is_decided():
    undecided = []
    for cls in _dispatchers():
        if issubclass(cls, server.RefusingDispatcher):
            continue
        for method in cls.METHODS:
            places = [method in params.COMMANDS.get(cls.TYPE, {}),
                      method in params.NOT_SERVED.get(cls.TYPE, "").split(),
                      method in params.OWN_COMMANDS.get(cls.TYPE, "").split()]
            if places.count(True) != 1:
                undecided.append("%s.%s (%s)" % (cls.TYPE, method, cls.__name__))
    assert not undecided, "not in exactly one of COMMANDS, NOT_SERVED, OWN_COMMANDS: %s" % undecided


#: A parameter whose name the handler puts together: the path, and the piece of the name it writes.
COMPUTED_NAMES = {
    ("Frame", "dragAndDrop", "sourcePosition"): "Position",
    ("Frame", "dragAndDrop", "targetPosition"): "Position",
}

#: An object parameter the handler hands on or refuses whole, and what happens to the names inside it.
PASSED_WHOLE = {
    "proxy": "the core reads it (`parse_proxy`, `own_proxy_context`)",
    "geolocation": "it goes to `Browser.setGeolocationOverride` as it comes",
    "recordVideo": "the whole of it is refused",
    "options[]": "the core reads each choice (`invisible_core` actions)",
    "payloads[]": "`stage_upload` writes each file",
    "mask[]": "a mask is refused whole",
}

#: Calls that move to another dispatcher with the same message.
_MOVES_TO = {"frame": "FrameDispatcher", "page": "PageDispatcher", "context": "BrowserContextDispatcher",
             "browser": "BrowserDispatcher"}


class _Reader:
    """The names the code of an operation can read, from its own body outwards: `check_field_coverage.reachable`, plus
    inherited methods, the dispatcher of another object handed the message, and a class built from it."""

    def __init__(self):
        self.trees = {module.__name__.rsplit(".", 1)[-1]: ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
                      for module in (server, remote)}
        self.nodes = {name: node for tree in self.trees.values() for name, node in coverage._classes(tree).items()}
        self.scopes = {name: coverage._Scope(name, tree) for name, tree in self.trees.items()}
        self.tables = {name: {target.id: node.value for node in tree.body if isinstance(node, ast.Assign)
                              for target in node.targets if isinstance(target, ast.Name)}
                       for name, tree in self.trees.items()}
        self.modules = coverage._Modules()
        self.classes = {cls.__name__: cls for cls in _dispatchers()}

    def members(self, cls):
        methods, attributes = {}, {}
        for klass in reversed(cls.__mro__):
            node = self.nodes.get(klass.__name__)
            if node is not None:
                home = klass.__module__.rsplit(".", 1)[-1]
                methods.update({name: (body, home) for name, body in coverage._methods(node).items()})
                attributes.update(coverage._attributes(node))
        return methods, attributes

    def names(self, cls, op):
        names, seen, frontier = set(), set(), []

        def method(klass, name):
            methods, _ = self.members(klass)
            if name in methods and (klass.__name__, name) not in seen:
                seen.add((klass.__name__, name))
                body, home = methods[name]
                frontier.append((body, home, klass))

        method(cls, op)
        while frontier:
            body, home, klass = frontier.pop()
            names |= coverage._constants(body)
            methods, attributes = self.members(klass) if klass else ({}, {})
            for node in ast.walk(body):
                if (klass and isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                        and node.value.id == "self"):
                    if node.attr in methods:
                        method(klass, node.attr)
                    elif node.attr in attributes:
                        names |= coverage._constants(attributes[node.attr])
                elif isinstance(node, ast.Name) and node.id in self.tables.get(home, {}):
                    names |= coverage._constants(self.tables[home][node.id])
                if not isinstance(node, ast.Call):
                    continue
                passes_params = any(isinstance(n, ast.Name) and n.id == "params"
                                    for argument in [*node.args, *(keyword.value for keyword in node.keywords)]
                                    for n in ast.walk(argument))
                func = node.func
                if isinstance(func, ast.Attribute):
                    on = func.value
                    on = on.attr if isinstance(on, ast.Attribute) else on.id if isinstance(on, ast.Name) else None
                    if on in _MOVES_TO and passes_params:
                        method(self.classes[_MOVES_TO[on]], func.attr)
                elif isinstance(func, ast.Name):
                    if passes_params and func.id in self.nodes:
                        names |= coverage._constants(self.nodes[func.id])
                    scope = self.scopes.get(home) or self.modules.get(home)
                    if scope is None:
                        continue
                    target_home, target = home, scope.functions.get(func.id)
                    if target is None and func.id in scope.imports:
                        target_home, original = scope.imports[func.id]
                        other = self.scopes.get(target_home) or self.modules.get(target_home)
                        target = other.functions.get(original) if other else None
                    if target is not None and (target_home, target.name) not in seen:
                        seen.add((target_home, target.name))
                        frontier.append((target, target_home, None))
        return names

    def context_options(self):
        """The keys `server.py` reads from the options a context was made with, which it keeps."""
        found = set()
        for node in ast.walk(self.trees["server"]):
            key, holder = None, None
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get"
                    and node.args):
                key, holder = node.args[0], node.func.value
            elif isinstance(node, ast.Subscript):
                key, holder = node.slice, node.value
            name = holder.attr if isinstance(holder, ast.Attribute) else getattr(holder, "id", None)
            if name == "options" and isinstance(key, ast.Constant):
                found.add(key.value)
        return found


def test_a_served_parameter_is_read_by_its_handler():
    reader = _Reader()
    of_variants = coverage._constants(ast.parse(Path(variants.__file__).read_text(encoding="utf-8")))
    unread, used = [], set()
    for type_, commands in params.COMMANDS.items():
        answered_as = "ElementHandle" if type_ == "JSHandle" else type_
        for method, command in commands.items():
            asked = command.served + command.by_handler
            owners = [cls for cls in reader.classes.values() if cls.TYPE == answered_as and method in cls.METHODS]
            if not owners:
                if asked and type_ != "Root":
                    unread.append("%s.%s: parameters are served and no dispatcher answers it" % (type_, method))
                continue
            names = set().union(*(reader.names(cls, cls.METHODS[method]) for cls in owners))
            if method in ("newContext", "launchPersistentContext"):
                names |= reader.context_options()
            for path in asked:
                known = names | (of_variants if path in command.by_handler else set())
                if path.split(".")[-1].replace("[]", "") in known:
                    continue
                parts = path.split(".")
                whole = next((above for above in (".".join(parts[:n]) for n in range(1, len(parts)))
                              if above in PASSED_WHOLE and above.split(".")[-1].replace("[]", "") in known), None)
                computed = COMPUTED_NAMES.get((type_, method, path))
                if whole is not None:
                    used.add(whole)
                elif computed is not None and computed in known:
                    used.add((type_, method, path))
                else:
                    unread.append("%s.%s: %s" % (type_, method, path))
    assert not unread, "served, and no code of the handler names them:\n" + "\n".join(unread)
    stale = sorted(map(str, (set(PASSED_WHOLE) | set(COMPUTED_NAMES)) - used))
    assert not stale, "listed as read another way, and not needed: %s" % stale


def test_an_ignored_parameter_says_why():
    for type_, commands in params.COMMANDS.items():
        for method, command in commands.items():
            for path, why in command.ignored.items():
                assert why in params.IGNORED_REASONS, "%s.%s %s: %r" % (type_, method, path, why)
            for path, page in command.difference.items():
                assert (ROOT / page).is_file(), "%s.%s %s: no page %s" % (type_, method, path, page)
            for path, refuse in command.refusals.items():
                if refuse.sentence is not None:
                    assert refuse.sentence in perimeter.REFUSED_PARAMETERS, "%s.%s %s" % (type_, method, path)


# --------------------------------------------------------------------- events


def _emitted():
    """Every event name the server's code passes to ``emit``."""
    def names(node):
        if isinstance(node, ast.IfExp):
            return names(node.body) | names(node.orelse)
        return {node.value} if isinstance(node, ast.Constant) and isinstance(node.value, str) else set()

    found = set()
    for path in JUGGLER.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "emit"
                    and node.args):
                found |= names(node.args[0])
    return found - {"__adopt__"}


def test_every_event_of_the_protocol_is_sent_or_declared():
    sent = ["%s.%s" % (type_, event) for type_, events in params.EVENTS.items() for event in events.split()]
    not_sent = [event for events in params.EVENTS_NOT_SENT.values() for event in events.split()]
    declared = sent + not_sent
    assert sorted(declared) == sorted(set(declared)), "declared twice"
    assert set(PROTOCOL["events"]) - set(declared) == set(), "nobody has decided about these events"
    assert set(declared) - set(PROTOCOL["events"]) == set(), "declared, and no version of the protocol has them"


def test_what_is_declared_sent_is_emitted_and_nothing_else_is():
    declared = {event for events in params.EVENTS.values() for event in events.split()}
    assert _emitted() == declared


# ------------------------------------------------------------------- the gate


@pytest.mark.parametrize("type_,method,sent", [
    ("Frame", "click", {"selector": "a", "someFieldOfTheFuture": 1}),
    ("Frame", "click", {"selector": "a", "scroll": "none"}),
    ("Frame", "title", {"someFieldOfTheFuture": "x"}),
    ("ElementHandle", "hover", {"scroll": "none"}),
    ("Browser", "newContext", {"isMobile": True}),
    ("Browser", "newContext", {"clientCertificates": [{"origin": "https://a"}]}),
    ("BrowserType", "launch", {"channel": "chrome"}),
    ("Route", "fulfill", {"fetchResponseUid": "x"}),
], ids=["unknown", "a-value", "on-a-command-with-none", "declared-value", "declared", "a-list", "launch", "route"])
def test_what_is_not_served_is_refused(type_, method, sent):
    why = params.refusal(type_, method, sent)
    assert why, "served in silence: %s" % sent
    with pytest.raises(ProtocolException):
        params.check(type_, method, sent)


@pytest.mark.parametrize("type_,method,sent", [
    ("Frame", "click", {"selector": "a", "scroll": "auto", "timeout": 5, "someFieldOfTheFuture": None}),
    ("Frame", "title", {"timeout": 5}),
    ("Browser", "newContext", {"isMobile": False, "contrast": "more",
                               "httpCredentials": {"username": "u", "password": "p", "send": "always"}}),
    ("Page", "mouseMove", {"x": 1, "y": 2, "humanise": False}),
    ("Frame", "registerSelectorEngine", {"anything": 1}),
    ("BrowserType", "launch", {"headless": True, "slowMo": 0.0}),
    ("BrowserType", "launchPersistentContext", {"userDataDir": "p", "slowMo": 250.0}),
], ids=["what-asks-nothing", "timeout", "the-values-served-anyway", "ours", "a-command-of-ours", "no-slow-motion", "slow-motion"])
def test_what_is_served_passes(type_, method, sent):
    assert params.refusal(type_, method, sent) is None


def test_the_versions_the_table_names_are_the_ones_of_the_extract():
    assert [version.rsplit(".", 1)[0] for version in sorted(PROTOCOL["versions"])] == list(params.PROTOCOL_VERSIONS)


def test_a_parameter_of_no_served_version_says_which_versions_are_served():
    assert params.refusal("Frame", "click", {"selector": "a", "someFieldOfTheFuture": 1}) == (
        "Frame.click: this package serves the protocol of Playwright 1.61 and 1.62 and does not know "
        "`someFieldOfTheFuture`. The call is refused rather than run without it.")


def test_slow_mo_holds_the_commands_the_protocol_flags_and_no_other():
    flagged = {tuple(name.split(".", 1)): entry for name, entry in PROTOCOL["commands"].items() if "slowMo" in entry["flags"]}
    assert flagged, "the extract carries no flags"
    assert slow_mo_commands.SLOW_MO_COMMANDS == set(flagged), (
        "_juggler/slow_mo_commands.py is not the one of the extract: rebuild both with scripts/extract_playwright_protocol.py")
    # one list serves both clients: a command one of them delays, the other delays too
    assert [name for name, entry in flagged.items() if entry["flags"]["slowMo"] != entry["versions"]] == []
    assert extract.slow_mo_module(PROTOCOL["commands"]) == (JUGGLER / "slow_mo_commands.py").read_text(encoding="utf-8")


def test_a_folder_for_traces_asks_for_nothing_while_tracing_is_refused():
    assert params.refusal("BrowserType", "launch", {"tracesDir": "traces"}) is None


def test_the_server_refuses_before_the_handler_runs(monkeypatch):
    seen = []
    monkeypatch.setattr(server.FrameDispatcher, "op_title", lambda self, sent: seen.append(sent) or {})
    frame = server.FrameDispatcher.__new__(server.FrameDispatcher)
    switch = Server()
    frame.server, frame.guid, frame.parent, frame.disposed = switch, "frame@1", None, False
    frame.page = None
    switch.register(frame)
    with pytest.raises(ProtocolException, match="someFieldOfTheFuture"):
        switch.handle({"guid": "frame@1", "method": "title", "params": {"someFieldOfTheFuture": 1}})
    assert seen == []
    switch.handle({"guid": "frame@1", "method": "title", "params": {}})
    assert len(seen) == 1
