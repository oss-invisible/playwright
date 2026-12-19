#!/usr/bin/env python3
"""Expand the GitHub Actions workflows of a repository into a canonical, diffable description of what each job runs.

A restructuring of the workflows (a copied setup becomes a composite action, copied jobs become one job with a matrix, a copied block becomes a reusable
workflow) must not change what any job executes. This tool makes that provable: the description taken BEFORE and AFTER is compared, and the comparison is
empty when nothing that runs changed. When the tool cannot prove that two things run the same, the comparison reports a difference; it never reports
"equal" for two descriptions that GitHub runs differently.

    python scripts/ci_expand_workflows.py --root <repo dir> [--workflow <file.yml> ...] --out <file.json>
    python scripts/ci_expand_workflows.py --compare <before.json> <after.json>      (exit 0 equal, 1 different, 2 unreadable)

What is expanded, in place, until nothing local is left:

* a step that ``uses: ./.github/actions/<name>`` (a local composite action) becomes the steps of that action's ``runs.steps``, every ``inputs.<x>`` replaced by
  the value of ``with:`` of the caller, or the default of the input; nested local actions are expanded too. What the calling step says is folded onto
  every step it becomes, as GitHub applies it to the call as a whole:
  - ``if``: with no ``if`` on the call, an inner ``if`` that holds a status function (``always()``, ``failure()``, ``cancelled()``, ``success()``) becomes
    ``success() && (<inner>)``, because the call itself has an implicit ``success()``. With an ``if`` on the call that holds no status function, the
    two are joined with ``&&`` (an inner status function: ``(success() && (<call>)) && (<inner>)``). With an ``if`` on the call that holds a status
    function, the first inner step without ``if`` gets it as it is, an inner step that says the same (and does not use ``success()``/``failure()``, which
    mean something else inside an action) gets it as it is, and every other inner step gets ``(<call>) && <success inside the action>``, a marker that no
    step of a job can have, followed by ``&& (<inner>)`` when it has an ``if``; an inner status function that differs is ``(<call>) && (<inner>)``;
  - ``continue-on-error`` and ``timeout-minutes``: carried onto the inner step when the action has exactly one step and the step has none of its own;
    otherwise every inner step gets ``<of the call: VALUE>`` (``<of the call: VALUE>; own: X`` when the inner step has its own value);
  - ``env``: merged into the ``env`` of every inner step, the inner step winning;
* a job that ``uses: ./.github/workflows/<file>.yml`` (a local reusable workflow) is kept as its own entry (its ``with``, ``needs``, ``if``, permissions) and
  followed by the jobs of the called workflow, named ``<caller job> / <called job>``, with every ``inputs.<x>`` replaced as above;
* a job with a literal ``strategy.matrix`` becomes one entry per combination (``include`` and ``exclude`` as GitHub reads them), named
  ``<job> (<key>=<value>, ...)`` with the keys sorted, every ``matrix.<x>`` replaced by the value. A matrix that is not a literal (``fromJSON(...)``) is NOT
  expanded: the job is kept once and carries ``"matrix": "dynamic: <expression>"``.

What each ``run`` step records, because it changes what runs:

* ``shell`` and ``working-directory`` as they are in force. A step written in a workflow job takes its own value, else ``defaults.run`` of the job, else of
  the workflow, else for the shell the default of the runner: ``bash -e {0}`` when ``runs-on`` is a literal that starts with ``ubuntu``, ``ubicloud`` or
  ``macos``, ``pwsh`` when it starts with ``windows``, else the marker ``<runner default>``. An explicit ``shell: bash`` is another command line than the
  default. A step that comes from a composite action has only its own values (``defaults.run`` does not apply there); a ``run`` step of an action without
  ``shell`` adds a note ``composite-run-without-shell``. ``defaults.run.shell`` and ``defaults.run.working-directory`` are then removed from the job entry;
* the script, compared exactly: only the line ending form, trailing blanks at the end of each line and trailing newlines at the end of the script are
  not part of it. A comment line and a blank line are part of it (inside a here-document they are data).

References ``steps.<id>`` (``steps['<id>']`` too) are scoped as GitHub scopes them, and written by position. The steps of a job are numbered from 1 in the
expanded list; a reference becomes ``steps.#<n>``, where n is the step that defines the id in the scope of the reference (a job sees its own steps, an action
call sees the steps of that call). The id of a step that calls an action stands for the call: ``steps.<call id>.outputs.<name>`` is replaced by the
``outputs.<name>.value`` expression of the action, resolved inside the call; ``steps.<call id>.outcome`` and ``.conclusion`` become ``steps.#<first>-#<last>``
(``steps.#<n>`` for one step). A reference that finds nothing in its scope (an id that is not defined before the reference, an output the action does not
declare) is written ``steps.<unresolved:id>`` and adds a note ``unresolved-step-reference``. The ids themselves are not compared: the positions carry them.

Not expanded, never guessed: a remote reusable workflow (``owner/repo/.github/workflows/x.yml@ref``), a remote action, a local reference whose file is not
there. They stay as the ``uses`` they are, and the ones that hide what a job runs are listed under ``unexpanded``, with the other notes: ``dynamic-matrix``,
``remote-reusable-workflow``, ``missing-local-action``, ``missing-local-workflow``, ``local-action-is-not-composite``, ``unresolved-step-reference``,
``composite-run-without-shell`` and ``secrets-in-composite-action`` (the ``secrets`` context does not exist inside a composite action). A reference
``inputs.<x>`` of a workflow that is not called, or an input that nobody gave and that has no default, stays as text; so does every ``${{ ... }}`` that is
not ``inputs.*``, ``matrix.*`` or ``steps.*``.

The workflow ``name``, ``run-name``, ``on`` and ``concurrency`` are recorded and compared.

The comparison ignores what changes nothing that runs: the ``name`` and the ``id`` of a step, the form of an ``if`` (``${{ x }}`` or ``x``), the order of keys,
the line ending form and trailing blanks of a script. It reports every other difference as the job, the position of the step and what changed.
"""
from __future__ import annotations

import argparse
import copy
import difflib
import itertools
import json
import re
import sys
from pathlib import Path

import yaml

LOCAL_ACTION = re.compile(r"^\./\.github/actions/([^/@\s]+)/?$")
LOCAL_WORKFLOW = re.compile(r"^\./\.github/workflows/([^/@\s]+\.ya?ml)$")
SPAN = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
PURE_REF = re.compile(r"^\s*(inputs|matrix)\.([A-Za-z_][\w-]*)\s*$")
BARE_REF = re.compile(r"(?<![\w.\-'\"])(inputs|matrix)\.([A-Za-z_][\w-]*)(?![\w.\-]*\()")
WRAPPED = re.compile(r"^\s*\$\{\{(.*)\}\}\s*$", re.DOTALL)
STEP_ID = re.compile(r"(?<![\w.\-])steps(?:\.([A-Za-z_][\w-]*)|\[\s*(['\"])([\w-]+)\2\s*\])")
OUTPUT_OF = re.compile(r"\.outputs(?:\.([A-Za-z_][\w-]*)|\[\s*(['\"])([\w-]+)\2\s*\])")
RESULT_OF = re.compile(r"\.(outcome|conclusion)(?![\w-])")
STATUS_FUNCTION = re.compile(r"(?<![\w.\-])(?:always|failure|cancelled|success)\s*\(")
SCOPED_STATUS_FUNCTION = re.compile(r"(?<![\w.\-])(?:failure|success)\s*\(")
SECRETS_CONTEXT = re.compile(r"(?<![\w.\-])secrets\s*[.\[]")
SIMPLE_TERM = re.compile(r"^[\w#.\-<>:\[\]'\"]+$")
SUCCESS_INSIDE_ACTION = "<success inside the action>"
RUNNER_DEFAULT = "<runner default>"
MAX_DEPTH = 8


class ExpandError(Exception):
    """The tree cannot be expanded (a cycle, a file that is not a mapping, two jobs with one name)."""


# --------------------------------------------------------------------------------------------------------------------------------------------------
# YAML as GitHub reads it: only true/false are booleans (`on`, `off`, `yes`, `no` are strings), so the key `on:` stays the string "on".
# --------------------------------------------------------------------------------------------------------------------------------------------------
class _Loader(yaml.SafeLoader):
    pass


_Loader.yaml_implicit_resolvers = {
    key: [(tag, rx) for (tag, rx) in rules if tag != "tag:yaml.org,2002:bool"] for key, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"), list("tTfF"))


def load_yaml(path: Path):
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.load(handle, Loader=_Loader)


# --------------------------------------------------------------------------------------------------------------------------------------------------
# Replacing ${{ inputs.x }} and ${{ matrix.x }}
# --------------------------------------------------------------------------------------------------------------------------------------------------
def _text(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    return str(value)


def _literal(value) -> str:
    """The value written as a term of an expression."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, dict)):
        return "fromJSON('" + json.dumps(value, sort_keys=True, separators=(",", ":")).replace("'", "''") + "')"
    value = str(value)
    wrapped = WRAPPED.match(value)
    if wrapped:
        return "(" + wrapped.group(1).strip() + ")"
    return "'" + value.replace("'", "''") + "'"


def _in_expression(expr: str, ctx: dict) -> str:
    def one(match):
        scope, name = match.group(1), match.group(2)
        if name in ctx.get(scope, {}):
            return _literal(ctx[scope][name])
        return match.group(0)

    return BARE_REF.sub(one, expr)


def _subst_string(text: str, ctx: dict, bare: bool):
    pure = PURE_REF.match(WRAPPED.match(text).group(1)) if WRAPPED.match(text) else None
    if pure and pure.group(2) in ctx.get(pure.group(1), {}):
        return copy.deepcopy(ctx[pure.group(1)][pure.group(2)])
    if bare and "${{" not in text:
        return _in_expression(text, ctx)

    def span(match):
        inner = PURE_REF.match(match.group(1))
        if inner and inner.group(2) in ctx.get(inner.group(1), {}):
            return _text(ctx[inner.group(1)][inner.group(2)])
        return "${{" + _in_expression(match.group(1), ctx) + "}}"

    return SPAN.sub(span, text)


def substitute(node, ctx: dict, bare: bool = False):
    """A copy of ``node`` with every known ``inputs.*`` and ``matrix.*`` replaced; ``if`` values are bare expressions."""
    if not any(ctx.values()):
        return copy.deepcopy(node)
    if isinstance(node, str):
        return _subst_string(node, ctx, bare)
    if isinstance(node, list):
        return [substitute(item, ctx) for item in node]
    if isinstance(node, dict):
        return {key: substitute(value, ctx, bare=(key == "if")) for key, value in node.items()}
    return node


# --------------------------------------------------------------------------------------------------------------------------------------------------
# Canonical steps
# --------------------------------------------------------------------------------------------------------------------------------------------------
def clean_script(script: str) -> str:
    """The script as it runs: line endings as LF, no trailing blanks at the end of a line, no trailing newlines at the end of the script. Comment lines and
    blank lines stay (inside a here-document they are data)."""
    lines = [line.rstrip() for line in script.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(lines).rstrip("\n")


def _unwrap_if(value):
    if isinstance(value, str):
        wrapped = WRAPPED.match(value)
        return (wrapped.group(1) if wrapped else value).strip()
    return value


def _condition(value) -> str:
    """The text of an ``if`` as a bare expression."""
    value = _unwrap_if(value)
    return value if isinstance(value, str) else _text(value)


def canonical_step(step: dict) -> dict:
    out = {}
    for key, value in step.items():
        if key == "run" and isinstance(value, str):
            out[key] = clean_script(value)
        elif key == "if":
            out[key] = _condition(value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _folded_if(outer, own, index: int):
    """The ``if`` of an inner step (position ``index`` in its action) under a calling step whose ``if`` is ``outer``; ``None`` for no ``if``."""
    if outer is None:
        if own is not None and STATUS_FUNCTION.search(own):
            return "success() && (%s)" % own
        return own
    if not STATUS_FUNCTION.search(outer):
        if own is None:
            return outer
        if not STATUS_FUNCTION.search(own):
            return "(%s) && (%s)" % (outer, own)
        return "(success() && (%s)) && (%s)" % (outer, own)
    if own is None:
        return outer if index == 0 else "(%s) && %s" % (outer, SUCCESS_INSIDE_ACTION)
    if own == outer and not SCOPED_STATUS_FUNCTION.search(own):
        return outer
    if not STATUS_FUNCTION.search(own):
        return "(%s) && %s && (%s)" % (outer, SUCCESS_INSIDE_ACTION, own)
    return "(%s) && (%s)" % (outer, own)


def _fold_caller(caller: dict, inner: dict, index: int, count: int) -> dict:
    """The step ``inner`` (number ``index`` of ``count``) of a composite action, as it runs under the calling step ``caller``."""
    step = dict(inner)
    outer = _condition(caller["if"]) if "if" in caller else None
    own = _condition(inner["if"]) if "if" in inner else None
    folded = _folded_if(outer, own, index)
    if folded is None:
        step.pop("if", None)
    else:
        step["if"] = folded
    if isinstance(caller.get("env"), dict):
        step["env"] = {**caller["env"], **(step.get("env") or {})}
    for key in ("continue-on-error", "timeout-minutes"):
        if key not in caller:
            continue
        if count == 1 and key not in inner:
            step[key] = caller[key]
        else:
            text = "<of the call: %s>" % _text(caller[key])
            if key in inner:
                text += "; own: %s" % _text(inner[key])
            step[key] = text
    return step


class _Scope:
    """The step ids of one job, or of one call of a composite action: id -> definitions in order (``("step", n)`` or ``("call", first, last, outputs)``)."""

    def __init__(self):
        self.defs = {}

    def define(self, step_id, definition) -> None:
        if isinstance(step_id, str) and step_id:
            self.defs.setdefault(step_id, []).append(definition)


def _runner_shell(runs_on) -> str:
    """The shell a ``run`` step gets from the runner when nothing says otherwise."""
    if isinstance(runs_on, str) and "${{" not in runs_on:
        label = runs_on.strip().lower()
        if label.startswith(("ubuntu", "ubicloud", "macos")):
            return "bash -e {0}"
        if label.startswith("windows"):
            return "pwsh"
    return RUNNER_DEFAULT


# --------------------------------------------------------------------------------------------------------------------------------------------------
# Expansion
# --------------------------------------------------------------------------------------------------------------------------------------------------
class Expander:
    def __init__(self, root: Path):
        self.root = root
        self.unexpanded = set()
        self._actions = {}
        self._workflows = {}

    # ---- notes
    def note(self, workflow: str, job: str, kind: str, detail: str) -> None:
        self.unexpanded.add((workflow, job, kind, detail))

    # ---- files
    def _action(self, name: str):
        if name not in self._actions:
            found = None
            for leaf in ("action.yml", "action.yaml"):
                path = self.root / ".github" / "actions" / name / leaf
                if path.is_file():
                    found = load_yaml(path)
                    break
            self._actions[name] = found
        return self._actions[name]

    def _workflow(self, name: str):
        if name not in self._workflows:
            path = self.root / ".github" / "workflows" / name
            self._workflows[name] = load_yaml(path) if path.is_file() else None
        return self._workflows[name]

    # ---- references steps.<id>
    def _reference(self, step_id: str, rest: str, scope: _Scope, workflow: str, job: str):
        """``(replacement, characters of rest that it consumed)`` for ``steps.<step_id>`` followed by ``rest``, in ``scope``."""
        definitions = scope.defs.get(step_id)
        if not definitions:
            self.note(workflow, job, "unresolved-step-reference", step_id)
            return "steps.<unresolved:%s>" % step_id, 0
        found = definitions[-1]
        if found[0] == "step":
            return "steps.#%d" % found[1], 0
        _, first, last, outputs = found
        output = OUTPUT_OF.match(rest)
        if output:
            name = output.group(1) or output.group(3)
            if name in outputs:
                return outputs[name], output.end()
            self.note(workflow, job, "unresolved-step-reference", "%s.outputs.%s" % (step_id, name))
            return "steps.<unresolved:%s>" % step_id, 0
        result = RESULT_OF.match(rest)
        if result:
            if first is None:
                where = "<empty call>"
            else:
                where = "#%d" % first if first == last else "#%d-#%d" % (first, last)
            return "steps.%s.%s" % (where, result.group(1)), result.end()
        where = "<empty call>" if first is None else "#%d-#%d" % (first, last)
        return "steps.<call %s>" % where, 0

    def _in_expression(self, text: str, scope: _Scope, workflow: str, job: str) -> str:
        out, done = [], 0
        for match in STEP_ID.finditer(text):
            if match.start() < done:
                continue
            replacement, used = self._reference(match.group(1) or match.group(3), text[match.end():], scope, workflow, job)
            out.append(text[done : match.start()])
            out.append(replacement)
            done = match.end() + used
        out.append(text[done:])
        return "".join(out)

    def resolve(self, node, scope: _Scope, workflow: str, job: str, bare: bool = False):
        """A copy of ``node`` with every ``steps.<id>`` written by position, as ``scope`` defines it; ``if`` values are bare expressions."""
        if isinstance(node, str):
            if bare and "${{" not in node:
                return self._in_expression(node, scope, workflow, job)
            return SPAN.sub(lambda m: "${{" + self._in_expression(m.group(1), scope, workflow, job) + "}}", node)
        if isinstance(node, list):
            return [self.resolve(item, scope, workflow, job) for item in node]
        if isinstance(node, dict):
            return {key: self.resolve(value, scope, workflow, job, bare=(key == "if")) for key, value in node.items()}
        return node

    def _output_expression(self, value, scope: _Scope, workflow: str, job: str) -> str:
        """The value of an output of an action, as a term that can stand where ``steps.<call>.outputs.<name>`` stood."""
        if not isinstance(value, str):
            return _literal(value)
        if "${{" not in value:
            return "'" + value.replace("'", "''") + "'"
        resolved = self.resolve(value, scope, workflow, job)
        spans = SPAN.findall(resolved)
        if len(spans) == 1 and not SPAN.sub("", resolved).strip():
            inner = spans[0].strip()
            return inner if SIMPLE_TERM.match(inner) else "(" + inner + ")"
        pieces, args, done = [], [], 0
        for match in SPAN.finditer(resolved):
            pieces.append(resolved[done : match.start()].replace("{", "{{").replace("}", "}}"))
            pieces.append("{%d}" % len(args))
            args.append(match.group(1).strip())
            done = match.end()
        pieces.append(resolved[done:].replace("{", "{{").replace("}", "}}"))
        return "format('%s', %s)" % ("".join(pieces).replace("'", "''"), ", ".join(args))

    # ---- steps
    def _plain(self, step: dict, workflow: str, job: str, scope: _Scope, out: list, stack, base) -> None:
        prepared = self.resolve(canonical_step(step), scope, workflow, job)
        if "run" in prepared:
            if stack:
                if "shell" not in prepared:
                    self.note(workflow, job, "composite-run-without-shell", stack[-1])
            elif base:
                if "shell" not in prepared:
                    prepared["shell"] = base["shell"]
                if "working-directory" not in prepared and base.get("working-directory") is not None:
                    prepared["working-directory"] = base["working-directory"]
        out.append(prepared)
        scope.define(prepared.get("id"), ("step", len(out)))

    def expand_steps(self, steps, workflow: str, job: str, scope: _Scope, out: list, stack=(), base=None) -> None:
        """Append the expanded steps to ``out``. ``stack`` holds the actions being expanded; ``base`` the shell and working directory of a job-level step."""
        for step in steps or []:
            if not isinstance(step, dict):
                raise ExpandError("%s: %s: a step is not a mapping" % (workflow, job))
            uses = step.get("uses")
            match = LOCAL_ACTION.match(uses) if isinstance(uses, str) else None
            if not match:
                self._plain(step, workflow, job, scope, out, stack, base)
                continue
            name = match.group(1)
            action = self._action(name)
            runs = (action or {}).get("runs") if isinstance(action, dict) else None
            if action is None:
                self.note(workflow, job, "missing-local-action", uses)
                self._plain(step, workflow, job, scope, out, stack, base)
                continue
            if not isinstance(runs, dict) or runs.get("using") != "composite" or not isinstance(runs.get("steps"), list):
                self.note(workflow, job, "local-action-is-not-composite", uses)
                self._plain(step, workflow, job, scope, out, stack, base)
                continue
            if name in stack or len(stack) >= MAX_DEPTH:
                raise ExpandError("the local action %s calls itself (%s)" % (name, " -> ".join(stack + (name,))))
            if SECRETS_CONTEXT.search(json.dumps(runs["steps"], sort_keys=True)):
                self.note(workflow, job, "secrets-in-composite-action", name)
            caller = self.resolve(canonical_step(step), scope, workflow, job)
            given = caller.get("with") if isinstance(caller.get("with"), dict) else {}
            inputs = {}
            for key, spec in (action.get("inputs") or {}).items():
                if key in given:
                    inputs[key] = given[key]
                elif isinstance(spec, dict) and "default" in spec:
                    inputs[key] = spec["default"]
            inner = substitute(runs["steps"], {"inputs": inputs})
            folded = [_fold_caller(caller, one, index, len(inner)) for index, one in enumerate(inner)]
            call = _Scope()
            before = len(out)
            self.expand_steps(folded, workflow, job, call, out, stack + (name,), base)
            outputs = {}
            for output, spec in (action.get("outputs") or {}).items():
                value = substitute(spec.get("value"), {"inputs": inputs}) if isinstance(spec, dict) and "value" in spec else ""
                outputs[output] = self._output_expression(value, call, workflow, job)
            first, last = (before + 1, len(out)) if len(out) > before else (None, None)
            scope.define(caller.get("id"), ("call", first, last, outputs))

    # ---- matrix
    @staticmethod
    def _dynamic_expression(matrix):
        """The expression that makes a matrix not literal (a string, or a value that holds ``${{``), or None."""
        if isinstance(matrix, str):
            return matrix.strip()
        if isinstance(matrix, dict):
            for value in matrix.values():
                if isinstance(value, str) and "${{" in value:
                    return value.strip()
                if not isinstance(value, str) and "${{" in json.dumps(value, sort_keys=True):
                    return json.dumps(value, sort_keys=True)
        return None

    @staticmethod
    def _combinations(matrix: dict):
        axes = {key: value if isinstance(value, list) else [value] for key, value in matrix.items() if key not in ("include", "exclude")}
        combos = [dict(zip(axes, picked)) for picked in itertools.product(*axes.values())] if axes else []
        for gone in matrix.get("exclude") or []:
            combos = [c for c in combos if not all(k in c and c[k] == v for k, v in gone.items())]
        original = set(axes)
        for extra in matrix.get("include") or []:
            took = False
            for combo in combos:
                if all(combo[k] == v for k, v in extra.items() if k in original):
                    combo.update(extra)
                    took = True
            if not took:
                combos.append(dict(extra))
        return combos

    @staticmethod
    def _label(combo: dict) -> str:
        return ", ".join("%s=%s" % (key, _text(combo[key])) for key in sorted(combo))

    def expand_matrix(self, name: str, job: dict):
        """Yield ``(name, job, dynamic_expression_or_None)`` for each entry the job stands for."""
        strategy = job.get("strategy")
        if not isinstance(strategy, dict) or "matrix" not in strategy:
            yield name, job, None
            return
        matrix = strategy["matrix"]
        rest = {k: v for k, v in strategy.items() if k != "matrix"}
        base = {k: v for k, v in job.items() if k != "strategy"}
        if rest:
            base["strategy"] = rest
        dynamic = self._dynamic_expression(matrix)
        if dynamic is not None:
            yield name, base, dynamic
            return
        combos = self._combinations(matrix) if isinstance(matrix, dict) else []
        if not combos:
            yield name, base, None
            return
        for combo in combos:
            yield "%s (%s)" % (name, self._label(combo)), substitute(base, {"matrix": combo}), None

    # ---- jobs
    def _entry(self, job: dict, workflow_env, workflow_perm, workflow_defaults, prefix: str) -> dict:
        entry = {k: copy.deepcopy(v) for k, v in job.items() if k != "steps"}
        needs = entry.get("needs")
        if needs is not None:
            needs = [needs] if isinstance(needs, str) else list(needs)
            entry["needs"] = sorted(prefix + n for n in needs)
        if "if" in entry:
            entry["if"] = _unwrap_if(entry["if"])
        if "uses" not in job:
            if workflow_env:
                entry["env"] = {**workflow_env, **(entry.get("env") or {})}
            if workflow_defaults:
                merged = copy.deepcopy(workflow_defaults)
                for key, value in (entry.get("defaults") or {}).items():
                    merged[key] = {**merged.get(key, {}), **value} if isinstance(value, dict) and isinstance(merged.get(key), dict) else value
                entry["defaults"] = merged
        if "permissions" not in entry and workflow_perm is not None:
            entry["permissions"] = copy.deepcopy(workflow_perm)
        defaults = entry.get("defaults")
        if isinstance(defaults, dict) and isinstance(defaults.get("run"), dict):
            for key in ("shell", "working-directory"):
                defaults["run"].pop(key, None)
            if not defaults["run"]:
                del defaults["run"]
            if not defaults:
                del entry["defaults"]
        return entry

    @staticmethod
    def _run_defaults(job: dict, workflow_defaults) -> dict:
        """The shell and the working directory a ``run`` step written in this job gets when it says nothing."""
        run = {}
        for source in (workflow_defaults, job.get("defaults")):
            one = source.get("run") if isinstance(source, dict) else None
            if isinstance(one, dict):
                run.update({k: v for k, v in one.items() if k in ("shell", "working-directory")})
        return {"shell": run.get("shell") or _runner_shell(job.get("runs-on")), "working-directory": run.get("working-directory")}

    def expand_jobs(self, workflow_name: str, wf: dict, inputs, prefix: str = "", stack=()):
        if not isinstance(wf, dict) or not isinstance(wf.get("jobs"), dict):
            raise ExpandError("%s has no jobs" % workflow_name)
        env = wf.get("env") if isinstance(wf.get("env"), dict) else None
        perm = wf.get("permissions")
        defaults = wf.get("defaults") if isinstance(wf.get("defaults"), dict) else None
        out = {}

        def put(full, entry):
            if full in out:
                raise ExpandError("%s: two jobs are named %r" % (workflow_name, full))
            out[full] = entry

        for jname, job in wf["jobs"].items():
            if not isinstance(job, dict):
                continue
            if inputs is not None:
                job = substitute(job, {"inputs": inputs})
            for mname, mjob, dynamic in self.expand_matrix(jname, job):
                full = prefix + mname
                uses = mjob.get("uses")
                if isinstance(uses, str):
                    entry = self._entry(mjob, env, perm, defaults, prefix)
                    if dynamic:
                        entry["matrix"] = "dynamic: " + dynamic
                        self.note(workflow_name, full, "dynamic-matrix", dynamic)
                    put(full, entry)
                    local = LOCAL_WORKFLOW.match(uses)
                    if not local:
                        if not uses.startswith("./"):
                            self.note(workflow_name, full, "remote-reusable-workflow", uses)
                        else:
                            self.note(workflow_name, full, "missing-local-workflow", uses)
                        continue
                    called = self._workflow(local.group(1))
                    if called is None:
                        self.note(workflow_name, full, "missing-local-workflow", uses)
                        continue
                    if local.group(1) in stack or len(stack) >= MAX_DEPTH:
                        raise ExpandError("the workflow %s calls itself" % local.group(1))
                    given = mjob.get("with") if isinstance(mjob.get("with"), dict) else {}
                    on = called.get("on", called.get(True)) if isinstance(called, dict) else None
                    declared = (on.get("workflow_call") or {}).get("inputs") if isinstance(on, dict) and isinstance(on.get("workflow_call"), dict) else None
                    child_inputs = {}
                    for key, spec in (declared or {}).items():
                        if key in given:
                            child_inputs[key] = given[key]
                        elif isinstance(spec, dict) and "default" in spec:
                            child_inputs[key] = spec["default"]
                    for child, body in self.expand_jobs(local.group(1), called, child_inputs, full + " / ", stack + (workflow_name,)).items():
                        put(child, body)
                    continue
                entry = self._entry(mjob, env, perm, defaults, prefix)
                if dynamic:
                    entry["matrix"] = "dynamic: " + dynamic
                    self.note(workflow_name, full, "dynamic-matrix", dynamic)
                scope, steps = _Scope(), []
                self.expand_steps(mjob.get("steps"), workflow_name, full, scope, steps, (), self._run_defaults(mjob, defaults))
                entry = self.resolve(entry, scope, workflow_name, full)
                entry["steps"] = steps
                put(full, entry)
        return out

    def expand_workflow(self, name: str) -> dict:
        wf = self._workflow(name)
        if wf is None:
            raise ExpandError("no such workflow: %s" % name)
        on = wf.get("on", wf.get(True)) if isinstance(wf, dict) else None
        record = {"on": copy.deepcopy(on), "jobs": self.expand_jobs(name, wf, None)}
        for key in ("name", "run-name", "concurrency"):
            if key in wf:
                record[key] = copy.deepcopy(wf[key])
        return record


def expand_repository(root: Path, only=None) -> dict:
    root = Path(root)
    folder = root / ".github" / "workflows"
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix in (".yml", ".yaml")) if folder.is_dir() else []
    if only:
        wanted = [Path(n).name for n in only]
        missing = [n for n in wanted if n not in names]
        if missing:
            raise ExpandError("no such workflow file under .github/workflows: " + ", ".join(missing))
        names = sorted(set(wanted))
    expander = Expander(root)
    workflows = {name: expander.expand_workflow(name) for name in names}
    return {
        "version": 2,
        "job_count": sum(len(w["jobs"]) for w in workflows.values()),
        "workflows": workflows,
        "unexpanded": [dict(zip(("workflow", "job", "kind", "detail"), item)) for item in sorted(expander.unexpanded)],
    }


def dumps(data) -> str:
    return json.dumps(data, sort_keys=True, indent=1, ensure_ascii=False) + "\n"


# --------------------------------------------------------------------------------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------------------------------------------------------------------------------
def comparable_job(entry: dict) -> dict:
    """The job as the comparison reads it: steps without their name and their id (the positions in the references carry the ids)."""
    out = copy.deepcopy(entry)
    steps = []
    for step in out.get("steps") or []:
        step.pop("name", None)
        step.pop("id", None)
        steps.append(step)
    if "steps" in out:
        out["steps"] = steps
    return out


def _short(value, limit: int = 160) -> str:
    text = json.dumps(value, sort_keys=True, ensure_ascii=False) if not isinstance(value, str) else repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _describe(before, after) -> str:
    if isinstance(before, str) and isinstance(after, str) and ("\n" in before or "\n" in after):
        left, right = before.split("\n"), after.split("\n")
        for index in range(max(len(left), len(right))):
            one = left[index] if index < len(left) else None
            two = right[index] if index < len(right) else None
            if one != two:
                return "line %d: %s -> %s" % (index + 1, _short(one), _short(two))
    return "%s -> %s" % (_short(before), _short(after))


def _field_differences(before: dict, after: dict):
    for key in sorted(set(before) | set(after)):
        if key == "steps":
            continue
        if before.get(key) != after.get(key):
            yield key, before.get(key, "<absent>"), after.get(key, "<absent>")


def compare_jobs(workflow: str, name: str, before: dict, after: dict, original_before: dict, original_after: dict):
    where = "%s: %s" % (workflow, name)
    for key, one, two in _field_differences(before, after):
        yield "%s: job: %s: %s" % (where, key, _describe(one, two))
    left, right = before.get("steps") or [], after.get("steps") or []
    names_left = [s.get("name") for s in original_before.get("steps") or []]
    names_right = [s.get("name") for s in original_after.get("steps") or []]
    matcher = difflib.SequenceMatcher(a=[json.dumps(s, sort_keys=True) for s in left], b=[json.dumps(s, sort_keys=True) for s in right], autojunk=False)

    def label(position, names):
        given = names[position - 1] if 0 < position <= len(names) else None
        return "step %d%s" % (position, " (%s)" % given if given else "")

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            for offset in range(i2 - i1):
                one, two = left[i1 + offset], right[j1 + offset]
                for key in sorted(set(one) | set(two)):
                    if one.get(key) != two.get(key):
                        yield "%s: %s: %s: %s" % (where, label(i1 + offset + 1, names_left), key, _describe(one.get(key, "<absent>"), two.get(key, "<absent>")))
            continue
        for index in range(i1, i2):
            yield "%s: %s: removed: %s" % (where, label(index + 1, names_left), _short(left[index]))
        for index in range(j1, j2):
            yield "%s: step %d%s: added (position in the after list): %s" % (
                where,
                index + 1,
                " (%s)" % names_right[index] if index < len(names_right) and names_right[index] else "",
                _short(right[index]),
            )


def compare_data(before: dict, after: dict):
    """Every difference between two expansions, as lines of text."""
    lines = []
    b_wf, a_wf = before.get("workflows", {}), after.get("workflows", {})
    for wf in sorted(set(b_wf) | set(a_wf)):
        if wf not in b_wf:
            lines.append("%s: workflow only in the after description" % wf)
            continue
        if wf not in a_wf:
            lines.append("%s: workflow only in the before description" % wf)
            continue
        for key in sorted((set(b_wf[wf]) | set(a_wf[wf])) - {"jobs"}):
            if b_wf[wf].get(key) != a_wf[wf].get(key):
                lines.append("%s: workflow: %s: %s" % (wf, key, _describe(b_wf[wf].get(key, "<absent>"), a_wf[wf].get(key, "<absent>"))))
        jb, ja = b_wf[wf]["jobs"], a_wf[wf]["jobs"]
        only_before = sorted(set(jb) - set(ja))
        only_after = sorted(set(ja) - set(jb))
        # a job that is only renamed: the same body under another name
        by_body = {}
        for name in only_after:
            by_body.setdefault(json.dumps(comparable_job(ja[name]), sort_keys=True), []).append(name)
        for name in list(only_before):
            body = json.dumps(comparable_job(jb[name]), sort_keys=True)
            if by_body.get(body):
                other = by_body[body].pop(0)
                lines.append("%s: %s: job: renamed to %s (same steps, same fields)" % (wf, name, other))
                only_before.remove(name)
                only_after.remove(other)
        for name in only_before:
            lines.append("%s: %s: job only in the before description" % (wf, name))
        for name in only_after:
            lines.append("%s: %s: job only in the after description" % (wf, name))
        for name in sorted(set(jb) & set(ja)):
            one, two = comparable_job(jb[name]), comparable_job(ja[name])
            if one != two:
                lines.extend(compare_jobs(wf, name, one, two, jb[name], ja[name]))
    return lines


# --------------------------------------------------------------------------------------------------------------------------------------------------
def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Expand the workflows of a repository into what each job runs, or compare two expansions.")
    parser.add_argument("--root", help="the repository directory")
    parser.add_argument("--workflow", action="append", default=[], help="only this workflow file (repeatable)")
    parser.add_argument("--out", help="where to write the JSON")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="compare two descriptions: exit 0 when equal, 1 when different")
    args = parser.parse_args(argv)

    if args.compare:
        try:
            before = json.loads(Path(args.compare[0]).read_text(encoding="utf-8"))
            after = json.loads(Path(args.compare[1]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            print("cannot read a description: %s" % error, file=sys.stderr)
            return 2
        if before.get("version") != after.get("version"):
            print("cannot compare descriptions of different versions: %r and %r" % (before.get("version"), after.get("version")), file=sys.stderr)
            return 2
        lines = compare_data(before, after)
        for line in lines:
            print(line)
        if lines:
            print("%d difference(s)" % len(lines))
            return 1
        print("equal: every job runs the same")
        return 0

    if not args.root or not args.out:
        parser.error("--root and --out are required (or --compare BEFORE AFTER)")
    try:
        data = expand_repository(Path(args.root), args.workflow or None)
    except (ExpandError, yaml.YAMLError, OSError) as error:
        print("cannot expand: %s" % error, file=sys.stderr)
        return 2
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(dumps(data))
    kinds = {}
    for item in data["unexpanded"]:
        kinds[item["kind"]] = kinds.get(item["kind"], 0) + 1
    print(
        "%d workflow(s), %d job(s); not expanded: %s"
        % (len(data["workflows"]), data["job_count"], ", ".join("%s=%d" % kv for kv in sorted(kinds.items())) or "none")
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
