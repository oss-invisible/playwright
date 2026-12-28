"""The workflows of a round read as text (PyYAML is not installed where the unit suite runs): the jobs of a file, what each one calls, the values of
a matrix key, the runner labels of a `runs-on`, and the workflows a workflow calls. A shape this reading does not understand raises or reads as
nothing, so the test that asks fails instead of passing on an empty answer."""
import re
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
LABEL = re.compile(r"(?:ubuntu|windows|macos)-[\w.-]+")


def every_workflow():
    """{file name: text} of every workflow."""
    return {p.name: p.read_text(encoding="utf-8").replace("\r\n", "\n") for p in sorted(WORKFLOWS.glob("*.yml"))}


def jobs(text):
    """{job id: its block, comment lines left out} of a workflow."""
    body = text[text.index("\njobs:\n") + len("\njobs:\n"):]
    body = re.sub(r"(?m)^[ \t]*#.*\n", "", body)
    parts = re.split(r"(?m)^  ([A-Za-z0-9_-]+):[ \t]*(?:#.*)?\n", body)
    return dict(zip(parts[1::2], parts[2::2]))


def called(block):
    """The workflow of this repository a job calls, or None."""
    found = re.search(r"(?m)^    uses: \./\.github/workflows/([\w.-]+)[ \t]*$", block)
    return found.group(1) if found else None


def closure(documents, start="tests.yml"):
    """`start` and every workflow it calls, directly or through another one."""
    seen, todo = [], [start]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.append(name)
            todo += [found for found in map(called, jobs(documents[name]).values()) if found]
    return seen


def matrix_of(block):
    """The text of the `matrix:` of a job."""
    found = re.search(r"(?m)^      matrix:[ \t]*\n((?:(?:        .*|[ \t]*)\n)*)", block)
    return found.group(1) if found else ""


def values(block, key):
    """Every value a matrix key takes, from its list and from its rows; [] when it cannot be read."""
    found = []
    pattern = r"(?m)(?:^[ \t]*(?:- )?|[{,][ \t]*)%s:[ \t]*(?:\[([^\]]*)\]|([^,}\n]+))" % re.escape(key)
    for listed, single in re.findall(pattern, matrix_of(block)):
        for value in (listed.split(",") if listed else [single]):
            value = value.strip().strip("'\"")
            if value.startswith("${{"):
                return []
            found.append(value)
    return found


def labels(block):
    """The runner labels of the `runs-on` of a job; none for a job that only calls a workflow (of this repository or of another one)."""
    found = re.search(r"(?m)^    runs-on:[ \t]*(.+?)[ \t]*$", block)
    if not found:
        assert re.search(r"(?m)^    uses: \S+", block), "a job with neither a runs-on nor a workflow to call"
        return set()
    said = found.group(1)
    if LABEL.fullmatch(said):
        return {said}
    key = re.fullmatch(r"\$\{\{\s*matrix\.(\w+)\s*\}\}", said)
    if key:
        read = set(values(block, key.group(1)))
    else:
        read = set(re.findall(r"'(%s)'" % LABEL.pattern, said)) if said.startswith("${{") else set()
    assert read and all(LABEL.fullmatch(label) for label in read), "a runs-on this reading does not understand: %s" % said
    return read
