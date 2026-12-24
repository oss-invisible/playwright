"""Under `pipefail` no command pipes into a reader that leaves early (`grep -q`, `grep -m`, `head`).

The reader closes the pipe at the line it wanted, the command before it is killed by SIGPIPE while it still writes, and `pipefail` turns a success into a failure,
at random: `apt-cache show ... | grep -qx` read a real package as none and a job was red. Read the output whole first (`x="$(cmd)"; grep -q ... <<<"$x"`), or give
the reader the file (`grep -m1 PATTERN file`). Two forms stay allowed: `echo` and `printf` in front (one write, done before the reader can leave), and a pipeline
whose status is thrown away with `|| true`.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
EARLY = re.compile(r"(?<!\|)\|(?!\|)\s*(?:sudo\s+)?(?:head\b|grep\s+(?:-\S+\s+)*?(?:-[a-zA-Z]*[qm]|--quiet|--max-count))")
ONE_WRITE = re.compile(r"(?:!\s+)?(?:echo|printf)\b[^|]*$")
STARTS_A_COMMAND = re.compile(r"&&|\|\||;|\$\(|\bif\b|\bwhile\b")
PIPEFAIL = re.compile(r"^\s*set\s[^\n#]*pipefail", re.M)


def steps_with_pipefail(text):
    """(first line number, script) of every `run:` of a workflow that runs under pipefail: `set ... pipefail` in it, or `shell: bash` (which GitHub runs with it)."""
    lines = text.split("\n")
    everywhere = re.search(r"(?m)^\s*defaults:\s*\n\s*run:\s*\n\s*shell:\s*bash\s*$", text)
    out = []
    for i, line in enumerate(lines):
        found = re.match(r"^(\s*)(- )?run:\s*(.*)$", line)
        if not found:
            continue
        indent = len(found.group(1)) + len(found.group(2) or "")
        body = []
        if found.group(3).strip() in ("|", "|-", ">", ">-"):
            for following in lines[i + 1:]:
                if following.strip() and len(following) - len(following.lstrip()) <= indent:
                    break
                body.append(following)
        else:
            body = [found.group(3)]
        start = i
        while start > 0 and not lines[start].lstrip().startswith("- "):
            start -= 1
        end = i + len(body) + 1
        while end < len(lines) and (not lines[end].strip() or len(lines[end]) - len(lines[end].lstrip()) >= indent):
            end += 1
        script = "\n".join(body)
        if everywhere or PIPEFAIL.search(script) or re.search(r"(?m)^\s*(- )?shell:\s*bash\s*$", "\n".join(lines[start:end])):
            out.append((i + 2 if len(body) > 1 else i + 1, script))
    return out


def violations(script):
    """The lines of a script under pipefail that pipe into a reader that leaves early."""
    joined = re.sub(r"\\\n\s*", " ", script)
    bad = []
    for line in joined.split("\n"):
        code = line.strip()
        if code.startswith("#"):
            continue
        found = EARLY.search(code)
        if not found or re.search(r"\|\|\s*true\s*$", code) or ONE_WRITE.match(STARTS_A_COMMAND.split(code[:found.start()])[-1].strip()):
            continue
        bad.append(code)
    return bad


def scripts_under_pipefail():
    for path in sorted(ROOT.glob(".github/workflows/*.yml")):
        for _, script in steps_with_pipefail(path.read_text(encoding="utf-8")):
            yield path, script
    for path in sorted(ROOT.glob("scripts/**/*.sh")):
        text = path.read_text(encoding="utf-8")
        if PIPEFAIL.search(text):
            yield path, text


def test_no_script_under_pipefail_pipes_into_a_reader_that_leaves_early():
    scripts = list(scripts_under_pipefail())
    assert len(scripts) >= 10, "the scripts were not found: the check would say nothing"
    bad = ["%s: %s" % (path.relative_to(ROOT).as_posix(), line) for path, script in scripts for line in violations(script)]
    assert bad == [], "\n".join(bad)


@pytest.mark.parametrize("line", [
    'if apt-cache show "$r" 2>/dev/null | grep -qx "Package: $r"; then :; fi',
    'tool --version | grep -q ":1$" || missing=1',
    'first="$(find . -name x | head -1)"',
    'if gh release view "$T" --json assets | grep -qx "$f"; then :; fi',
    'diff a b | head -20 >&2',
    'echo x; ls | grep -m1 y',
])
def test_the_forms_that_fail_at_random_are_found(line):
    assert violations(line) == [line]


@pytest.mark.parametrize("line", [
    'printf \'%s\' "$REF" | grep -Eq \'^[0-9a-f]+$\' || exit 1',
    'if ! printf \'%s\' "$REF" | grep -q x; then exit 1; fi',
    'sudo find /tmp -user root | head -40 || true',
    'grep -m1 x file.txt',
    'cmd | sed -n 1p',
    '# cmd | head -1',
    '[ "$n" -gt 0 ] && ! echo "$summary" | grep -qE \'skipped|deselected\'',
])
def test_the_forms_that_cannot_fail_so_are_not_found(line):
    assert violations(line) == []


def test_a_step_is_read_only_when_it_runs_under_pipefail():
    step = "jobs:\n  a:\n    steps:\n      - name: n\n%s        run: |\n          %sls | head -1\n"
    assert [violations(s) for _, s in steps_with_pipefail(step % ("", ""))] == []
    assert [violations(s) for _, s in steps_with_pipefail(step % ("        shell: bash\n", ""))] == [["ls | head -1"]]
    assert [violations(s) for _, s in steps_with_pipefail(step % ("", "set -euo pipefail\n          "))] == [["ls | head -1"]]
