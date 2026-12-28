"""A run of the merge queue (`merge_group`) does the same jobs as a pull request and gives the same verdict.

The rule (no network, no browser: the files of the workflows are read, and the script of the core branch is run on stand-ins):

* `tests.yml` starts on `merge_group`, and keeps the triggers it had.
* In `tests.yml`, in every workflow it calls and in their local actions, every condition (`if:`) and every expression says the same on a run of the
  queue as on a pull request: the base and the head of the queue entry stand for the base and the head of the pull request. So no job is skipped on the
  queue that runs on a pull request, none is declared skipped there that is not, and none reads another base. What differs is listed in DIFFERS with why.
* A queue run is never cancelled, and no workflow of a push starts on a branch of the queue (`gh-readonly-queue/**`), which would judge the same commit twice.
* The core of a queue run is the one of the pull request its entry tries: its head branch and body are not in the event, so the script asks for them.

The expressions are evaluated for the two events with what is not known to both left as a symbol; a field of the event that the two tables do not
give is taken to differ, so a new expression that reads one is red here until it says what it reads on the queue.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import itertools
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github" / "workflows"
SCRIPT = ROOT / "scripts" / "ci_core_branch.py"

BASE, HEAD, SHA = "b" * 40, "a" * 40, "c" * 40
QUEUE_REF_NAME = "gh-readonly-queue/main/pr-7-" + BASE
#: The same pull request (number 7, branch `feature`, to main), as a pull request and as an entry of the queue: what each event says.
PULL_REQUEST = {
    "github.event_name": "pull_request",
    "github.ref": "refs/pull/7/merge",
    "github.ref_name": "7/merge",
    "github.ref_type": "branch",
    "github.head_ref": "feature",
    "github.base_ref": "main",
    "github.event.pull_request.number": 7,
    "github.event.pull_request.base.sha": BASE,
    "github.event.pull_request.head.sha": HEAD,
    # Only a run started by hand gives inputs: both read nothing.
    "github.event.inputs.core_ref": "",
    "github.event.inputs.source": "",
}
QUEUE = {
    "github.event_name": "merge_group",
    "github.ref": "refs/heads/" + QUEUE_REF_NAME,
    "github.ref_name": QUEUE_REF_NAME,
    "github.ref_type": "branch",
    "github.head_ref": "",
    "github.base_ref": "",
    "github.event.merge_group.base_sha": BASE,
    "github.event.merge_group.head_sha": HEAD,
    "github.event.inputs.core_ref": "",
    "github.event.inputs.source": "",
}
#: What one event carries and the other does not is null on the other.
ONLY_ON = {"pull_request": "github.event.pull_request.", "merge_group": "github.event.merge_group."}
#: What GitHub gives both runs from the run itself. Every other `github.*` name the tables do not give is taken to differ.
SAME_ON_BOTH = {"github.sha", "github.repository", "github.repository_owner", "github.run_id", "github.run_number", "github.run_attempt",
                "github.workflow", "github.job", "github.token", "github.actor", "github.workspace", "github.action_path", "github.server_url"}

#: (file, job, key) of an expression that says something else on a queue run, and why that is right.
DIFFERS = {
    ("changed-tests.yml", "*", "env.BRANCH"): "the script compares with the base commit, which both runs give, and reads the branch only without one",
    ("core-on-index.yml", "*", "env.EVENT"): "scripts/ci_core_branch.py asks for the pull request of a queue entry (tested below)",
    ("core-on-index.yml", "*", "env.REF_NAME"): "the branch of a queue entry names the pull request it tries (tested below)",
    ("core-on-index.yml", "*", "env.HEAD_REF"): "empty on a queue run: the script reads it from the pull request (tested below)",
    ("core-on-index.yml", "*", "env.PR_BODY"): "empty on a queue run: the script reads it from the pull request (tested below)",
    (".github/actions/engine-token/action.yml", "*", "if"): "a pull request from a fork may not read the key of the engine and is red; a queue run holds only "
        "code that somebody with write permission put there (tests/test_the_engine_key_is_read_only_by_trusted_code.py)",
    ("tests.yml", "route", "if"): "the route reads the series of the engine for the key of the round, and only trusted code may ask for that token: a "
        "pull request from a fork has no key and reuses nothing; a queue run holds only code that somebody with write permission put there",
    **{("tests.yml", "*", "env.ROUND_" + name): "scripts/ci_round.py reads the event: the same base and the same jobs for a pull request and its queue entry (tested below)"
       for name in ("EVENT", "REF", "BRANCH", "BASE_REF", "QUEUE_BASE")},
}
#: A `run:` that reads the event from the environment, and why it says the same on both.
READS_THE_ENVIRONMENT = {
    ("official-suite.yml", 'case "${GITHUB_BASE_REF:-$GITHUB_REF_NAME}" in release/*)'):
        "a pull request of this round is to main only, and neither `main` nor the branch of a queue entry of main is `release/*`",
}
EVENT_ENVIRONMENT = re.compile(r"\bGITHUB_(?:EVENT_NAME|EVENT_PATH|REF|REF_NAME|REF_TYPE|BASE_REF|HEAD_REF)\b")


# ---------------------------------------------------------------------------------------------------------- reading a workflow

_KEY = re.compile(r"""^("[^"]*"|'[^']*'|[^\s:#'"\[{][^:]*?|\$\{\{[^}]*\}\})\s*:(?:\s+(.*))?$""")
_BLOCK = re.compile(r"^([|>])[+-]?(?:\s+#.*)?$")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _blank(line):
    return not line.strip() or line.strip().startswith("#")


def _without_comment(value):
    quote = ""
    for i, c in enumerate(value):
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"" and (i == 0 or value[i - 1] in " [{,:(=|&!"):
            quote = c
        elif c == "#" and (i == 0 or value[i - 1] == " "):
            return value[:i].rstrip()
    return value.rstrip()


def _split(inside):
    """The items of a flow collection, split at the commas that are in no quote and no bracket."""
    out, depth, quote, last = [], 0, "", 0
    for i, c in enumerate(inside):
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == "," and not depth:
            out.append(inside[last:i])
            last = i + 1
    out.append(inside[last:])
    return [x.strip() for x in out if x.strip()]


def _scalar(value):
    if value.startswith("[") and value.endswith("]"):
        return [_scalar(x) for x in _split(value[1:-1])]
    if value.startswith("{") and value.endswith("}"):
        return {_scalar(k.strip()): _scalar(v.strip()) for k, _, v in (x.partition(":") for x in _split(value[1:-1]))}
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return value


def read(text):
    """A workflow file as dicts, lists and strings (the YAML these files are written in; a test below holds it to what it must read)."""
    lines = text.splitlines()

    def significant(i):
        while i < len(lines) and _blank(lines[i]):
            i += 1
        return i

    def value_at(i, indent, rest):
        """(value, next line) of what follows `key:` or `- ` of a line at `indent`, whose text after it is `rest`."""
        block = _BLOCK.match(rest)
        if block:
            body = []
            while i < len(lines) and (not lines[i].strip() or _indent(lines[i]) > indent):
                body.append(lines[i])
                i += 1
            margin = next((_indent(x) for x in body if x.strip()), 0)
            body = [x[margin:] for x in body]
            joined = "\n".join(body) if block.group(1) == "|" else " ".join(x.strip() for x in body if x.strip())
            return joined.rstrip(), i
        rest = _without_comment(rest)
        if rest:
            more = [rest]
            j = significant(i)
            while j < len(lines) and _indent(lines[j]) > indent:
                more.append(_without_comment(lines[j].strip()))
                i, j = j + 1, significant(j + 1)
            return _scalar(" ".join(more)), i
        j = significant(i)
        if j < len(lines) and (_indent(lines[j]) > indent or (_indent(lines[j]) == indent and lines[j].lstrip().startswith("- "))):
            return node(j, _indent(lines[j]))
        return None, i

    def node(i, indent):
        if lines[i].lstrip().startswith("-"):
            items = []
            while i < len(lines) and _indent(lines[i]) == indent and lines[i].lstrip().startswith("-"):
                rest = lines[i].lstrip()[1:].strip()
                if rest and _KEY.match(rest) and rest[0] not in "'\"[{":
                    lines[i] = " " * (indent + 2) + rest
                    item, i = node(i, indent + 2)
                else:
                    item, i = value_at(i + 1, indent, rest)
                items.append(item)
                i = significant(i)
            return items, i
        out = {}
        while i < len(lines) and _indent(lines[i]) == indent:
            found = _KEY.match(lines[i].strip())
            if not found:
                break
            out[_scalar(found.group(1))], i = value_at(i + 1, indent, found.group(2) or "")
            i = significant(i)
        return out, i

    start = significant(0)
    spec, end = node(start, _indent(lines[start]))
    assert significant(end) >= len(lines), "the reader stopped at line %d: %r" % (end + 1, lines[end])
    return spec


def _read(path):
    return read(path.read_text(encoding="utf-8"))


def round_of_the_gate(entry="tests.yml"):
    """{file name: spec} of `tests.yml`, of every workflow it calls (and they call), and of the local actions of their steps."""
    found, todo = {}, [entry]
    while todo:
        name = todo.pop()
        if name in found:
            continue
        path = ROOT / name if name.endswith("/action.yml") else WORKFLOWS / name
        found[name] = _read(path)
        for _, body in _jobs(name, found[name]):
            if not may_run(body):
                continue
            for use in [body.get("uses")] + [s.get("uses") for s in body.get("steps") or []]:
                if use and use.startswith("./.github/workflows/"):
                    todo.append(use.rsplit("/", 1)[1])
                elif use and use.startswith("./.github/actions/"):
                    todo.append(use[2:] + "/action.yml")
    return found


def _jobs(name, spec):
    if name.endswith("/action.yml"):
        return [("runs", spec["runs"])]
    return list(spec["jobs"].items())


# ---------------------------------------------------------------------------------------------------------- evaluating an expression

_TOKEN = re.compile(r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<num>\d+(?:\.\d+)?)|(?P<op>&&|\|\||==|!=|<=|>=|[!<>(),\[\]])"
                    r"|(?P<name>[A-Za-z_][\w-]*(?:\.(?:[\w-]+|\*))*)|(?P<prop>\.(?:[\w-]+|\*)))")


def parse_expression(text):
    tokens, at = [], 0
    text = text.strip()
    while at < len(text):
        found = _TOKEN.match(text, at)
        assert found, "an expression this test cannot read: %r at %r" % (text, text[at:])
        tokens.append((found.lastgroup, found.group(found.lastgroup)))
        at = found.end()
    pos = [0]

    def peek():
        return tokens[pos[0]] if pos[0] < len(tokens) else (None, None)

    def take(value=None):
        kind, got = peek()
        assert value is None or got == value, "%r is expected in %r" % (value, text)
        pos[0] += 1
        return kind, got

    def chain(operator, operand, tag):
        parts = [operand()]
        while peek() == ("op", operator):
            take()
            parts.append(operand())
        return parts[0] if len(parts) == 1 else (tag,) + tuple(parts)

    def either():
        return chain("||", both, "or")

    def both():
        return chain("&&", equality, "and")

    def equality():
        left = order()
        while peek()[1] in ("==", "!="):
            operator = take()[1]
            left = ("cmp", operator, left, order())
        return left

    def order():
        left = unary()
        while peek()[1] in ("<", ">", "<=", ">="):
            operator = take()[1]
            left = ("cmp", operator, left, unary())
        return left

    def unary():
        if peek() == ("op", "!"):
            take()
            return ("not", unary())
        return primary()

    def primary():
        node = atom()
        while peek() == ("op", "[") or peek()[0] == "prop":
            kind, got = take()
            if kind == "prop":
                node = ("call", "index", node, ("lit", got[1:]))
            else:
                node = ("call", "index", node, either())
                take("]")
        return node

    def atom():
        kind, got = take()
        if kind == "str":
            return ("lit", got[1:-1].replace("''", "'"))
        if kind == "num":
            return ("lit", float(got) if "." in got else int(got))
        if got == "(":
            inner = either()
            take(")")
            return inner
        assert kind == "name", "%r is not expected in %r" % (got, text)
        if got in ("true", "false", "null"):
            return ("lit", {"true": True, "false": False, "null": None}[got])
        if peek() == ("op", "("):
            take()
            arguments = []
            while peek() != ("op", ")"):
                arguments.append(either())
                if peek() == ("op", ","):
                    take()
            take(")")
            return ("call", got) + tuple(arguments)
        return ("name", got)

    result = either()
    assert pos[0] == len(tokens), "%r is read only up to %r" % (text, tokens[pos[0]:])
    return result


def on(values, node):
    """What is left of the expression on the event whose fields are `values`: the known names replaced, the rest kept."""
    tag = node[0]
    if tag == "lit":
        return ("lit", "" if node[1] is None else node[1])
    if tag == "name":
        name = node[1]
        event = values["github.event_name"]
        if name in values:
            return ("lit", values[name])
        if any(name.startswith(prefix) and other != event for other, prefix in ONLY_ON.items()):
            return ("lit", "")
        if name.startswith("github.") and name not in SAME_ON_BOTH:
            return ("sym", name + " of " + event)
        return ("sym", name)
    if tag == "not":
        inner = on(values, node[1])
        return ("lit", not inner[1]) if inner[0] == "lit" else ("not", inner)
    if tag == "cmp":
        left, right = on(values, node[2]), on(values, node[3])
        if left[0] == right[0] == "lit" and node[1] in ("==", "!="):
            same = str(left[1]).lower() == str(right[1]).lower()
            return ("lit", same if node[1] == "==" else not same)
        return ("cmp", node[1], left, right)
    if tag == "call":
        arguments = [on(values, a) for a in node[2:]]
        if node[1] == "startsWith" and all(a[0] == "lit" for a in arguments):
            return ("lit", str(arguments[0][1]).lower().startswith(str(arguments[1][1]).lower()))
        return ("call", node[1]) + tuple(arguments)
    # `a || b` is the first operand that is true, or the last one; `a && b` the first that is false, or the last one.
    ends_at = bool if tag == "or" else (lambda v: not v)
    parts = []
    for i, part in enumerate(node[1:]):
        part = on(values, part)
        if part[0] == "lit":
            if ends_at(part[1]):
                parts.append(part)
                break
            if i < len(node) - 2:
                continue
        parts.extend(part[1:] if part[0] == tag else [part])
    return parts[0] if len(parts) == 1 else (tag,) + tuple(parts)


def truth(node):
    """What is left of a condition, where only true or false counts."""
    if node[0] == "lit":
        return ("lit", bool(node[1]))
    if node[0] == "not":
        inner = truth(node[1])
        return ("lit", not inner[1]) if inner[0] == "lit" else ("not", inner)
    if node[0] not in ("and", "or"):
        return node
    decides = node[0] == "or"
    parts = [truth(p) for p in node[1:]]
    if ("lit", decides) in parts:
        return ("lit", decides)
    parts = [p for p in parts if p != ("lit", not decides)]
    if not parts:
        return ("lit", not decides)
    return parts[0] if len(parts) == 1 else (node[0],) + tuple(parts)


def condition(block):
    """The tree of the `if` of a job or a step; true without one."""
    text = str(block.get("if", "true")).strip()
    return parse_expression(re.sub(r"^\$\{\{(.*)\}\}$", r"\1", text, flags=re.S))


def may_run(block):
    """Whether a job can run on a pull request or on a queue run: its `if` alone does not say no on both."""
    return any(truth(on(values, condition(block))) != ("lit", False) for values in (PULL_REQUEST, QUEUE))


def _expressions(value, key):
    """[(key, expression)] of every `${{ }}` of a value of a job or a step, its `if` left out."""
    if isinstance(value, dict):
        return [x for k, v in value.items() if k != "concurrency" and (key, k) != ("", "if")
                for x in _expressions(v, (key + "." if key else "") + str(k))]
    if isinstance(value, list):
        return [x for v in value for x in _expressions(v, key)]
    if not isinstance(value, str):
        return []
    return [(key, found) for found in re.findall(r"\$\{\{(.*?)\}\}", value, re.S)]


def differences(name, spec):
    """[((file, job, key), message)] for every condition and expression of a workflow that says something else on a queue run than on a pull
    request. A step runs when its job's `if` and its own hold; a job or a step that runs on neither event is read no further."""
    out = []
    for job, body in _jobs(name, spec):
        blocks = [("the job", {k: v for k, v in body.items() if k != "steps"}, condition(body))]
        blocks += [(s.get("name") or s.get("id") or s.get("uses") or "step %d" % i, s, ("and", condition(body), condition(s)))
                   for i, s in enumerate(body.get("steps") or [])]
        for step, block, tree in blocks:
            a, b = truth(on(PULL_REQUEST, tree)), truth(on(QUEUE, tree))
            if a != b:
                out.append(((name, job, "if"), "%s: job `%s`, %s, `if: %s` is %r on a pull request and %r on a queue run"
                            % (name, job, step, block.get("if"), a, b)))
            if a == b == ("lit", False):
                continue
            for key, expression in _expressions(block, ""):
                tree = parse_expression(expression)
                first, second = on(PULL_REQUEST, tree), on(QUEUE, tree)
                if first != second:
                    out.append(((name, job, key), "%s: job `%s`, %s, `%s: %s` is %r on a pull request and %r on a queue run"
                                % (name, job, step, key, " ".join(expression.split()), first, second)))
    return out


def _listed(where):
    """The row of DIFFERS that allows <where>: the one of its job, else the one of every job of its file."""
    name, job, key = where
    return next((row for row in ((name, job, key), (name, "*", key)) if row in DIFFERS), None)


def test_a_row_of_one_job_allows_no_other_job():
    assert _listed(("tests.yml", "route", "if")) == ("tests.yml", "route", "if")
    assert _listed(("tests.yml", "short", "if")) is None


def _branch_matches(pattern, branch):
    regex = "".join(".*" if part == "**" else "[^/]*" if part == "*" else re.escape(part) for part in re.split(r"(\*\*|\*)", pattern))
    return re.fullmatch(regex, branch) is not None


def starts_on_a_queue_branch(spec):
    events = spec.get("on")
    if isinstance(events, str):
        events = {events: None}
    elif isinstance(events, list):
        events = dict.fromkeys(events)
    if "push" not in events:
        return False
    push = events["push"] or {}
    if push.get("branches"):
        return any(_branch_matches(p, QUEUE_REF_NAME) for p in push["branches"])
    if push.get("branches-ignore"):
        return not any(_branch_matches(p, QUEUE_REF_NAME) for p in push["branches-ignore"])
    return not push.get("tags")


# ---------------------------------------------------------------------------------------------------------- the checks can fail

OLD = """
name: old
on:
  push:
    branches-ignore: [main]
  pull_request:
jobs:
  version:
    if: github.event_name == 'pull_request'
    steps:
      - name: seeds
        if: github.event_name == 'pull_request' && needs.a.outputs.x == 'true'   # a comment
        env:
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
      - name: gate
        with:
          declared-skips: |
            ${{ github.event_name != 'pull_request' && 'version' || '' }}
"""
NEW = """
name: new
on:
  push:
    branches-ignore: [main, "gh-readonly-queue/**"]
  pull_request:
  merge_group:
jobs:
  version:
    if: github.event_name == 'pull_request' || github.event_name == 'merge_group'
    steps:
      - name: seeds
        if: >-
          (github.event_name == 'pull_request' || github.event_name == 'merge_group')
          && needs.a.outputs.x == 'true'
        env:
          BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.merge_group.base_sha }}
          REF: ${{ inputs.base || github.event.pull_request.base.sha || github.event.merge_group.base_sha || (github.ref == 'refs/heads/main' && github.event.before) || 'main' }}
      - name: gate
        with:
          declared-skips: |
            ${{ github.event_name != 'pull_request' && github.event_name != 'merge_group' && 'version' || '' }}
"""


def test_the_check_sees_a_job_a_step_a_base_and_a_skip_that_differ_on_a_queue_run():
    found = [where[1:] for where, _ in differences("old.yml", read(OLD))]
    assert found == [("version", "if"), ("version", "if"), ("version", "env.BASE_SHA"), ("version", "if"), ("version", "with.declared-skips")], (
        "the job, the step of the seeds and its base, the step of the gate (skipped with its job) and what it declares skipped: %s" % found)
    assert starts_on_a_queue_branch(read(OLD))
    assert differences("new.yml", read(NEW)) == []
    assert not starts_on_a_queue_branch(read(NEW))
    never = read("jobs:\n  a:\n    if: startsWith(github.ref, 'refs/heads/engine/')\n    steps:\n      - if: github.event_name == 'push'\n"
                 "        env:\n          A: ${{ github.base_ref }}\n")
    assert differences("x.yml", never) == [], "a job that runs on neither event is not of the round"
    unknown = read("jobs:\n  a:\n    if: github.event.action != 'closed'\n")
    assert [where for where, _ in differences("x.yml", unknown)] == [("x.yml", "a", "if")], "a field no table gives is taken to differ"


def test_the_reader_reads_the_round():
    files = round_of_the_gate()
    for name in ("tests.yml", "e2e.yml", "core-on-index.yml", "changed-tests.yml", "official-suite.yml", "web-tests.yml", "web-tests-part.yml",
                 "fakeweb.yml", "regressions-prove.yml", ".github/actions/core-from-branch/action.yml"):
        assert name in files, "%s is not read as a part of the round of the gate: %s" % (name, sorted(files))
    for name, spec in files.items():
        if name.endswith("/action.yml"):
            continue
        text = (WORKFLOWS / name).read_text(encoding="utf-8").split("\njobs:\n", 1)[1]
        assert list(spec["jobs"]) == re.findall(r"(?m)^  ([A-Za-z0-9_-]+):[ ]*(?:#.*)?$", text), name
        steps = sum(len(body.get("steps") or []) for body in spec["jobs"].values())
        conditions = sum(1 for _, body in _jobs(name, spec) for block in [body] + (body.get("steps") or []) if "if" in block)
        assert steps == len(re.findall(r"(?m)^      - ", text)), "%s: the steps read are not the steps of the file" % name
        assert conditions == len(re.findall(r"(?m)^(?:    |        |      - )if:", text)), "%s: the conditions read are not those of the file" % name


# ---------------------------------------------------------------------------------------------------------- the round of the queue


def test_the_gate_starts_on_the_merge_queue_and_keeps_its_other_triggers():
    spec = _read(WORKFLOWS / "tests.yml")
    events = spec["on"]
    assert "merge_group" in events, "tests.yml does not start on the merge queue: a queue entry would wait for `gate` for ever"
    assert events["merge_group"] == {"types": ["checks_requested"]}, events["merge_group"]
    assert events["pull_request"] == {"branches": ["main", "release/**"]}, events["pull_request"]
    assert events["push"] == {"branches": ["main", "engine/**"]}, events["push"]
    assert "gate" in spec["jobs"] and spec["jobs"]["gate"].get("name", "gate") == "gate", "the required check keeps the name `gate`"


def test_every_job_and_step_of_the_round_says_on_a_queue_run_what_it_says_on_a_pull_request():
    found = [x for name, spec in round_of_the_gate().items() for x in differences(name, spec)]
    wrong = [message for where, message in found if _listed(where) is None]
    assert not wrong, ("a queue run must do what a pull request does. For a base use `github.event.pull_request.base.sha || "
                       "github.event.merge_group.base_sha`; for a condition take `merge_group` with `pull_request`:\n" + "\n".join(wrong))
    unused = sorted(set(DIFFERS) - {_listed(where) for where, _ in found})
    assert not unused, "DIFFERS lists what no longer differs: %s" % unused


def test_the_route_of_a_queue_entry_of_main_is_the_route_of_its_pull_request():
    spec = importlib.util.spec_from_file_location("ci_round", ROOT / "scripts" / "ci_round.py")
    round_ = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(round_)
    pull, queue = (PULL_REQUEST["github.ref"], "feature"), (QUEUE["github.ref"], QUEUE["github.ref_name"])
    assert round_.base_line("pull_request", pull[0], "main", pull[1]) == round_.base_line("merge_group", queue[0], "", queue[1]) == "main"
    for proof in (None, 7):
        pull_mode = round_.mode_of("pull_request", pull[0], False, proof)
        queue_mode = round_.mode_of("merge_group", queue[0], False, proof)
        # The one difference: an entry of the queue does not run again what a pull request already proved on the same key.
        assert (pull_mode, queue_mode) == ("full", "reuse" if proof else "full")
    needed = {name: {"result": "success"} for name in ("route", "short", "core-on-index", "noreply-identity", "list-against-main", "version")}
    needed["route"]["outputs"] = {"mode": "full"}
    assert round_.gate_faults(needed, "pull_request", pull[0]) == round_.gate_faults(needed, "merge_group", queue[0]) == []


def test_no_script_of_a_step_reads_the_event_from_the_environment_but_the_ones_listed():
    found = []
    for name, spec in round_of_the_gate().items():
        for job, body in _jobs(name, spec):
            for step in body.get("steps") or []:
                for line in str(step.get("run") or "").splitlines():
                    if EVENT_ENVIRONMENT.search(line) and not line.strip().startswith("#"):
                        found.append((name, job, line.strip()))
    wrong = [x for x in found if not any(x[0] == file and x[2].startswith(start) for file, start in READS_THE_ENVIRONMENT)]
    assert not wrong, "a step reads a variable of the event that a queue run gives another value; say in the workflow what it reads: %s" % wrong
    assert all(any(file == x[0] and x[2].startswith(start) for x in found) for file, start in READS_THE_ENVIRONMENT), "a listed line is gone"
    scripts = [p for folder in ("scripts", "official_suite", "wpt_bank", ".github/actions") for p in (ROOT / folder).rglob("*")
               if p.suffix in (".py", ".sh", ".ps1", ".js", ".mjs", ".yml")]
    assert any(p.name == "ci_core_branch.py" for p in scripts)
    readers = [p.relative_to(ROOT).as_posix() for p in scripts if EVENT_ENVIRONMENT.search(p.read_text(encoding="utf-8", errors="replace"))]
    assert not readers, "a script reads the event from the environment, so this test cannot tell what it does on a queue run: %s" % readers


def test_a_queue_run_is_never_cancelled():
    checked = 0
    for name, spec in round_of_the_gate().items():
        if name.endswith("/action.yml"):
            continue
        for block in [spec.get("concurrency")] + [body.get("concurrency") for _, body in _jobs(name, spec)]:
            if not isinstance(block, dict) or "cancel-in-progress" not in block:
                continue
            checked += 1
            cancel = str(block["cancel-in-progress"]).strip()
            inner = re.fullmatch(r"\$\{\{(.*)\}\}", cancel, re.S)
            value = truth(on(QUEUE, parse_expression(inner.group(1) if inner else cancel)))
            assert value == ("lit", False), "%s: a run of the queue can be cancelled (`cancel-in-progress: %s`)" % (name, cancel)
    assert checked, "no concurrency block is read"


def test_no_workflow_of_a_push_starts_on_a_branch_of_the_queue():
    wrong = [p.name for p in sorted(WORKFLOWS.glob("*.yml")) if starts_on_a_queue_branch(_read(p))]
    assert not wrong, ("these workflows start on the push of a queue branch, whose commit the merge_group run of tests.yml already judges: %s. "
                       "Ignore `gh-readonly-queue/**` or name the branches" % wrong)


# ---------------------------------------------------------------------------------------------------------- the core of a queue run


def _script():
    spec = importlib.util.spec_from_file_location("ci_core_branch_of_the_queue", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _heads(branch):
    return lambda asked: "%s\trefs/heads/%s\n" % (SHA, branch) if asked == branch else ""


@pytest.mark.parametrize("body, core_branch", [("text\nno line", "feature"), ("core-ref: other-core", "other-core"), (None, "feature")])
def test_the_core_of_a_queue_run_is_the_one_of_its_pull_request(body, core_branch):
    s = _script()
    asked = []

    def pull(number):
        asked.append(number)
        return json.dumps({"head": {"ref": "feature"}, "body": body})

    of_the_pull_request = s.resolve("pull_request", "7/merge", "feature", body or "", "75.90.0", _heads(core_branch))
    of_the_queue = s.resolve("merge_group", QUEUE_REF_NAME, "", "", "75.90.0", _heads(core_branch), pull=pull)
    assert of_the_queue == of_the_pull_request and of_the_queue[:2] == (core_branch, SHA) and asked == [7], (of_the_queue, asked)


def test_a_queue_run_whose_pull_request_cannot_be_told_is_red():
    s = _script()
    for ref_name in ("main", "gh-readonly-queue/main/pr-7", "feature/pr-7-" + BASE, ""):
        with pytest.raises(s.CoreBranchError, match="gh-readonly-queue"):
            s.resolve("merge_group", ref_name, "", "", None, _heads("feature"), pull=lambda number: pytest.fail("asked for %s" % number))
    for answer in ("not json", "[]", "{}", json.dumps({"head": {}}), json.dumps({"head": {"ref": 3}, "body": ""})):
        with pytest.raises(s.CoreBranchError, match="pull request #7"):
            s.resolve("merge_group", QUEUE_REF_NAME, "", "", None, _heads("feature"), pull=lambda number, reply=answer: reply)


# ---------------------------------------------------------------------------------------- a job a green round can skip is declared
# A queue run and a pull request can agree (the check above) and both be wrong: a job skipped by what the change holds, that the gate does not
# declare, is red on both.



def _verdict():
    """The pinned copy of the verdict of the core. Loaded when a test asks for it, never on import: the proof of a registry row copies this file, for its
    `read`, onto the parent of a fix, where the copy may not be."""
    spec = importlib.util.spec_from_file_location("core_verdict", ROOT / "tests" / "pinned" / "core-verdict.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: What is true of a full round that is going to be green, whatever the change holds. A condition these leave undecided depends on the change:
#: its job is skipped on some good round, so the gate has to declare that skip.
GREEN_FULL_ROUND = {
    "needs.route.outputs.mode": "full",
    "needs.short.result": "success",
    "needs.core-on-index.outputs.available": "true",
    "needs.build.outputs.digests": "x",  # a build that succeeded names its binaries
}
#: The events the gate gives a verdict on.
ROUNDS = {
    "pull-request": PULL_REQUEST,
    "queue": QUEUE,
    "push-of-main": {"github.event_name": "push", "github.ref": "refs/heads/main", "github.ref_name": "main"},
    "push-of-a-line": {"github.event_name": "push", "github.ref": "refs/heads/engine/firefox-99", "github.ref_name": "engine/firefox-99"},
}
_STATUS = {"always": True, "success": True, "failure": False, "cancelled": False}


def _green(node):
    """The tree with the status functions of a round in which nothing fails and nothing is cancelled."""
    if node[0] == "call" and node[1] in _STATUS:
        return ("lit", _STATUS[node[1]])
    if node[0] in ("lit", "name"):
        return node
    head = 2 if node[0] in ("call", "cmp") else 1
    return node[:head] + tuple(_green(a) for a in node[head:])


def _value(values, expression):
    return on(values, _green(parse_expression(expression)))


def skippable(event, load, file="tests.yml", inputs=()):
    """[(job id, name)] of the jobs that some green round of `event` skips, by the name the API gives them (a matrix unexpanded).

    It does not see the jobs inside a reusable workflow of another repository: only those of this one are read."""
    spec = load(file)
    events = spec.get("on")
    declared = ((events.get("workflow_call") or {}) if isinstance(events, dict) else {}).get("inputs") or {}
    given = {"inputs." + k: str((v or {}).get("default", "")) for k, v in declared.items()}
    given.update(inputs)
    jobs, can = spec["jobs"], {}

    def needed(job):
        needs = jobs[job].get("needs") or []
        return [needs] if isinstance(needs, str) else needs

    def may_be_skipped(job):
        if job not in can:
            text, tree = str(jobs[job].get("if", "true")), _green(condition(jobs[job]))
            loose = [n for n in needed(job) if may_be_skipped(n)]
            values = {name: "" for name in re.findall(r"inputs\.[\w-]+", text)}  # an input no one declares or gives is empty
            values.update(event, **GREEN_FULL_ROUND)
            values.update(given)
            values = {k: v for k, v in values.items() if v is not None}
            values.update({"needs.%s.result" % n: "success" for n in needed(job)})
            results = itertools.product(("success", "skipped"), repeat=len(loose))
            holds = all(truth(on(dict(values, **{"needs.%s.result" % n: r for n, r in zip(loose, got)}), tree)) == ("lit", True)
                        for got in results)
            # without a status function a job is skipped with the job it needs
            can[job] = not holds or bool(loose) and not re.search(r"\b(always|cancelled|failure|success)\(\)", text)
        return can[job]

    out = []
    for job, body in jobs.items():
        name = str(body.get("name", job))
        name = re.sub(r"\$\{\{\s*(inputs\.[\w-]+)\s*\}\}", lambda m: given.get(m.group(1)) or "", name)
        uses = body.get("uses") or ""
        if may_be_skipped(job):
            out.append((job, name))
        elif uses.startswith("./.github/workflows/"):
            passed = {}
            for key, value in (body.get("with") or {}).items():
                found = re.fullmatch(r"\$\{\{(.*)\}\}", str(value).strip(), re.S)
                got = _value(dict(event, **GREEN_FULL_ROUND), found.group(1)) if found else ("lit", value)
                passed["inputs." + key] = str(got[1]) if got[0] == "lit" else None  # None: not known, so no default stands in for it
            out += [(None, name + " / " + inner) for _, inner in skippable(event, load, uses.rsplit("/", 1)[1], passed)]
    return out


def declared_skips(event):
    step = [s for s in _read(WORKFLOWS / "tests.yml")["jobs"]["gate"]["steps"] if s.get("id") == "verdict"][0]

    def said(found):
        got = _value(dict(event, **GREEN_FULL_ROUND), found.group(1))
        assert got[0] == "lit", "the declared skip `%s` cannot be told on %s: %r" % (found.group(1), event["github.event_name"], got)
        return str(got[1])

    return _verdict().names(re.sub(r"\$\{\{(.*?)\}\}", said, step["with"]["declared-skips"], flags=re.S))


@pytest.mark.parametrize("event", ROUNDS.values(), ids=ROUNDS.keys())
def test_every_job_a_green_round_can_skip_is_declared_to_the_verdict(event):
    declared, matches = declared_skips(event), _verdict().matches
    # A job the gate needs is judged by its id too.
    missing = [name for job, name in skippable(event, lambda f: _read(WORKFLOWS / f))
               if not all(matches(said, declared) for said in (name, job) if said)]
    assert missing == [], ("the gate reds a skip it does not declare, and these jobs are skipped by what a change holds: declare them in "
                           "`declared-skips`, and make the step before the verdict refuse the skip that is wrong")


def test_the_check_sees_a_job_skipped_by_what_the_change_holds_and_the_job_behind_it():
    old = read("jobs:\n  pick:\n    runs-on: x\n  legs:\n    needs: pick\n    if: needs.pick.outputs.linux != ''\n  behind:\n    needs: legs\n"
               "  judged:\n    needs: [pick, legs]\n    if: always() && needs.pick.result == 'success'\n  called:\n"
               "    uses: ./.github/workflows/in.yml\n    with:\n      a: ${{ needs.pick.outputs.a }}\n")
    called = read("on:\n  workflow_call:\n    inputs:\n      a:\n        default: ''\njobs:\n  asked:\n    name: asked ${{ matrix.leg }}\n"
                  "    if: inputs.a == ''\n  always:\n    if: inputs.other == ''\n")
    files = {"tests.yml": old, "in.yml": called}
    assert [name for _, name in skippable(PULL_REQUEST, files.__getitem__)] == ["legs", "behind", "called / asked ${{ matrix.leg }}"]
