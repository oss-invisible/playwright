"""A run may stand for another only when both judged the same thing, so what a step of the round installs or downloads is in the key.

The rule: every command of the round that resolves packages (`pip install`, `python -m build`, `pip wheel`) has its own set in `ci_round.INSTALLS`,
worded as the command words it, and the key resolves every set on its own; a set no command installs is refused too. An action of another repository is
named with the commit and the sets it installs (INSTALLS_OF_ACTIONS): a new commit is read again. Left out, on purpose:

  * a hashed lock of the tree (`--require-hashes -r ci/py-lock/...`): the tree fixes every byte;
  * an `apt-get install --no-download`: the packages come from the cache of linux-deps.yml, whose key is the runner image and the list;
  * a line of DECLARED, with its reason.

The reader does not guess the other way: a line of a step that names pip, uv, uvx or pipx (or that installs with apt) is red unless it is an
install read above, a form of HARMLESS_VERBS or a `pip download --no-deps` of exact versions, a label, or a line of DECLARED_LINES. A new way to
write an install is therefore red until the reader learns it. A folded `run: >` is read as the one command YAML makes of it.

A file a step downloads is the list of the patch series (`ci_round.SERIES_URL`, its hash is in the key) or a line of DECLARED_DOWNLOADS. No other
installer is used.

A checkout of the core's main (`ref: main`) takes only paths of `ci_round.CORE_MAIN_READ` (their git sha is in the key).

What the key does not hold, on purpose: what is installed inside the containers of linux-images (their base images are fixed by digest, the packages
of their distribution are not), and the .deb files a cache of linux-deps.yml holds (one cache for one image and one list).
"""
import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from _round_workflows import WORKFLOWS, closure, every_workflow, jobs

pytestmark = pytest.mark.unit

ROOT = WORKFLOWS.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ci_py_lock  # noqa: E402
import ci_round  # noqa: E402

DOCUMENTS = every_workflow()
ROUND = closure(DOCUMENTS)

# (file, the words after `install`) of an install the key does not name, and why that is right.
DECLARED = {
    ("linux-deps.yml", "-y -qq apt-utils"):
        "builds the index of the .deb cache, on an image that lacks the tool; no suite sees it",
    ("e2e.yml", '--no-deps --force-reinstall "invisible-core @ git+https://github.com/oss-invisible/core@${CORE_REF}"'):
        "only a run of e2e.yml started by hand names a commit; no call of the round passes core_ref (tested below)",
}
# (file, the URL as written) of a download the key does not name.
DECLARED_DOWNLOADS = {
    ("linux-deps.yml", "$u"): "the .deb files of the cache, one cache for one runner image and one list",
}
# (file, the whole line) that names a tool and installs nothing the reader can read, and why that is right.
DECLARED_LINES = {
    ('tests.yml', 'failure|cancelled) echo "an install instruction is not uv"; exit 1 ;;'):
        'prose: the message of a step that looks for the word uv',
    ('user-install.yml', '("pip", [sys.executable, "-m", "pip", "download", "--no-deps", "--no-cache-dir", "--disable-pip-version-check", "--quiet",'):
        'asks the index for the published wheel: a download of it alone, to a new temporary folder',
    ('user-install.yml', '("uv", [sys.executable, "-m", "uv", "pip", "compile", "-", "--no-deps", "--no-cache", "--quiet"], f"{dist}=={version}\\n"),'):
        'asks the index whether uv resolves the published version: nothing is installed',
    ('user-install.yml', 'print(f"::notice::pip and uv resolve {dist} {version} from the index, {need} rounds in a row (attempt {n})")'):
        'prose: the notice of the two answers',
    ('core-on-index.yml', 'f"the index no `pip install` in this repository can resolve, so "'):
        'prose: the message of an assertion',
}
SERIES_AS_WRITTEN = ci_round.SERIES_URL % "${REF%$'\\r'}"
OTHER_INSTALLERS = re.compile(r"(?<![`\w-])(?:npm (?:i|ci|install)|choco install|winget install|cargo install|gem install|dnf install|zypper in)\b")
INSTALL = re.compile(r"(?<![`\w-])(pip|apt-get(?: \$APT)?) install(?![\w-])")
UNREAD = "not a form the reader reads"
APT_INSTALL = re.compile(r"(?<![\w-])apt(?:-get)?(?![\w-])[^;&|#\n]*?(?<![\w-])install(?![\w-])")
TOOL = re.compile(r"(?:(?<![\w-])|(?<=-m))(?:pip3?(?:\.\d+)?|pipx|uvx?)(?![\w-])")
# What may follow the name of a tool that installs nothing.
HARMLESS_VERBS = ("--version", "freeze", "list", "check", "cache")
DOWNLOAD_OPTIONS = ("--no-deps", "--no-cache-dir", "--quiet", "--disable-pip-version-check")
# A YAML line that names a tool and runs nothing.
LABEL = re.compile(r"^\s*(?:- )?(?:name|description): |^\s*cache: pip\s*$")


def texts():
    """{file name: its lines, comment lines left out} of the workflows of the round and of the actions they use."""
    found = {name: "\n".join(jobs(DOCUMENTS[name]).values()) for name in ROUND}
    for name in sorted(set(re.findall(r"uses: \./\.github/actions/([\w-]+)", "\n".join(found.values())))):
        text = (ROOT / ".github" / "actions" / name / "action.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        found["actions/" + name] = re.sub(r"(?m)^[ \t]*#.*\n", "", text)
    return found


def lines_of(text):
    """The command lines: a line that ends in a backslash is one with the next, so are the lines of a folded block (`run: >`), and the label of
    `limited N "..."` is not a command."""
    lines, column = [], None
    for line in re.sub(r'limited \d+ "[^"]*"', "", text.replace("\\\n", " ")).split("\n"):
        if column is not None and line.strip() and len(line) - len(line.lstrip()) > column:
            lines[-1] += " " + line.strip()
            continue
        folded = re.match(r"([ \t]*(?:- )?)[\w-]+: >[+-]?[ \t]*$", line)
        column = len(folded.group(1)) if folded else None
        lines.append(line)
    return lines


def command_of(after):
    """What of `after` belongs to the command it starts: up to the next command, redirection or comment."""
    return re.split(r" #|;|&&|(?<![<>&])&(?![&>\d])|\|\|| \| | \d?>[^=]| >>?[ \t]", after + " ")[0]


def installs(found):
    """[(file, pip|apt-get, the words after `install`)] of every install command."""
    out = []
    for name, text in found.items():
        for line in lines_of(text):
            for match in INSTALL.finditer(line):
                out.append((name, match.group(1).split()[0], command_of(line[match.end():]).strip()))
    return out


def harmless(tool, after):
    """Whether what follows the name of a tool installs nothing: a verb of HARMLESS_VERBS, or a download of exact versions and nothing that comes with them.
    `uvx` has no verb: its first word is the package it installs and runs, so only `uvx --version` installs nothing."""
    words = command_of(after).split()
    if tool == "uvx":
        return words[:1] == ["--version"]
    if words[:1] != ["download"]:
        return words[:1] != [] and words[0] in HARMLESS_VERBS
    try:
        words = shlex.split(command_of(after))[1:]
    except ValueError:
        return False
    for option in ("--dest", "-d"):
        while option in words:
            del words[words.index(option):words.index(option) + 2]
    asked = [word for word in words if word not in DOWNLOAD_OPTIONS]
    return "--no-deps" in words and asked != [] and all(re.fullmatch(r"[\w.\[\]-]+==(?:[\w.+!-]|\$\{\{[^}]*\}\})+", word) for word in asked)


def unread(found):
    """["file: line"] of the lines that name a package tool in a way the reader does not read."""
    out = []
    for name, text in found.items():
        for line in lines_of(text):
            if LABEL.search(line) or (name, line.strip()) in DECLARED_LINES:
                continue
            read = [(match.start(), match.end() + len(command_of(line[match.end():])))
                    for pattern in (INSTALL, BUILDS) for match in pattern.finditer(line)]
            named = [match for match in TOOL.finditer(line) if not harmless(match.group(), line[match.end():])] + list(APT_INSTALL.finditer(line))
            if any(not any(start <= match.start() < end for start, end in read) for match in named):
                out.append("%s: %s" % (name, line.strip()))
    return out


CORE_ACTIONS = "oss-invisible/core/.github/"
# The sets each action of another repository that the round uses needs, named with the commit. The actions of GitHub (actions/...) install nothing from an index.
INSTALLS_OF_ACTIONS = {
    CORE_ACTIONS + "actions/workflow-rules@525cf991f264d5fba8c72c3178baa315c7958861": [("pyyaml==6.0.3",)],
    # Installs only the wheels of a line, and a tree that names one has no key (tested below).
    CORE_ACTIONS + "actions/engine-candidate@12ec5b24cfee0eb0d7c8c09e31d25eef731db812": [],
    CORE_ACTIONS + "actions/verdict@c128b214d458d7b5ae14dda348c841813d7ff202": [],
    # Runs its own script over the change and installs nothing.
    CORE_ACTIONS + "actions/published-names@5cc98c2f95914e4331f47ff13d0ac148c94ead1a": [],
    CORE_ACTIONS + "actions/attest-verdict@cc9d169d47db3ac141c38ef2cc43647b9abb758d": [],
    CORE_ACTIONS + "actions/verify-verdict@cc9d169d47db3ac141c38ef2cc43647b9abb758d": [],
    CORE_ACTIONS + "workflows/noreply-identity.yml@b0c4914343521e49da5063817eddda27e3517d4c": [],
}
# The words of an install that change nothing about what is resolved.
PLAIN_OPTIONS = ("--upgrade", "--quiet", "-q", "--disable-pip-version-check", "--force-reinstall")
# A word of a command that stands for something the tree names.
STANDS_FOR = {
    "$BUILT_WHEEL": ".",
    "${BUILT_WHEEL:-invisible-playwright==$VERSION}": ".",  # the wheel of this tree, or the published one of the same version (engine lines only)
    "playwright==$(cat scripts/playwright_pin.txt)": "playwright-pin",
    "playwright==$PIN": "playwright-pin",
}
SOURCE_FOLDERS = (".", ".[dev]")
BUILDS = re.compile(r"(?<![\w-])(?:python3? -m build(?![\w-])|pip wheel(?![\w-]))")


def sets_of(name, rest):
    """The sets of the key that `pip install <rest>` of `name` needs, or None when the key cannot name it."""
    words = shlex.split(rest)
    if "--require-hashes" in words:
        files = [word for word in words if word not in ("--require-hashes", "-r")]
        return [] if files and all(word.startswith("ci/py-lock/") for word in files) else None
    asked, editable, no_deps, source = [], False, False, False
    for word in words:
        if word == "-e":
            editable = True
        elif word == "--no-deps":
            no_deps = True
        elif word in PLAIN_OPTIONS or word == "-r":
            continue
        elif word.startswith("-"):
            return None  # an option that changes what is installed
        elif word == "./core-under-test" or (word == "$1" and name == "actions/core-from-branch"):
            asked.append("invisible-core")
            source = source or word != "$1"
        elif word in STANDS_FOR:
            asked.append(STANDS_FOR[word])
        elif word.startswith("$"):
            return None
        else:
            asked.append(word)
            source = source or word in SOURCE_FOLDERS
    sets = [] if no_deps else [tuple(asked)]
    if no_deps and not (source and asked == ["invisible-core"]):
        return None
    return sets + ([("build-system",)] if source or editable else [])


def needed_sets(found):
    """(the faults, the sets the round needs)."""
    known = {frozenset(words) for words in ci_round.INSTALLS}
    listed = []
    for name, tool, rest in installs(found):
        if (name, rest) in DECLARED or (tool == "apt-get" and "--no-download" in rest.split()):
            continue
        listed.append((name, "%s install %s" % (tool, rest), sets_of(name, rest) if tool == "pip" else None))
    for name, text in found.items():
        for line in lines_of(text):
            if BUILDS.search(line) and not line.lstrip().startswith(("- name:", "name:")):
                listed.append((name, line.strip(), [("build-system",)]))
        for used in re.findall(r"(?m)^\s*(?:- )?uses:[ \t]*([^\s#]+)", text):
            if not used.startswith(("actions/", "./")):
                listed.append((name, "uses " + used, INSTALLS_OF_ACTIONS.get(used)))
    faults, needed = ["%s: %s" % (line, UNREAD) for line in unread(found)], set()
    for name, command, sets in listed:
        if sets is None:
            faults.append("%s: %s: not an install the key can name" % (name, command))
            continue
        for words in sets:
            needed.add(frozenset(words))
            if frozenset(words) not in known:
                faults.append("%s: %s: no set of the key resolves %s" % (name, command, " ".join(words)))
    return faults, needed


def downloads(found):
    """[(file, the URL as written)] of every curl or wget that writes a file."""
    out = []
    for name, text in found.items():
        for line in lines_of(text):
            match = re.search(r"(?<![`\w-])(?:curl|wget)\b", line)
            command = re.split(r" #|;|&&|\|\| | \| ", line[match.start():])[0] if match else ""
            if re.search(r" (?:-o|-O|--output)\b", command):
                url = re.findall(r'"(https?://[^"]+|\$\w+)"', command)
                out.append((name, url[-1] if url else command.strip()))
    return out


def unnamed_downloads(found):
    return ["%s: %s" % (name, url) for name, url in downloads(found) if url != SERIES_AS_WRITTEN and (name, url) not in DECLARED_DOWNLOADS]


def test_the_key_reads_the_series_of_the_engine_with_the_token_of_the_engine(monkeypatch):
    asked = []

    class _Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"a folder\n"

    def urlopen(request, timeout):
        asked.append((request.full_url, request.get_header("Authorization"), request.get_header("Accept")))
        return _Reply()

    monkeypatch.setattr(ci_round.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("ENGINE_TOKEN", "t0k")
    assert ci_round.series_today(ROOT) == hashlib.sha256(b"a folder\n").hexdigest()
    (url, authorization, accept), = asked
    assert url.startswith("https://api.github.com/repos/oss-invisible/engine/contents/SERIES?ref="), url
    assert (authorization, accept) == ("Bearer t0k", "application/vnd.github.raw+json")


def test_a_round_without_the_token_of_the_engine_has_no_key_and_asks_for_nothing(monkeypatch):
    asked = []
    monkeypatch.setattr(ci_round.urllib.request, "urlopen", lambda *a, **k: asked.append(a))
    monkeypatch.delenv("ENGINE_TOKEN", raising=False)
    with pytest.raises(ValueError, match="no token of the engine"):
        ci_round.series_today(ROOT)
    assert asked == []


def test_the_route_is_handed_the_token_of_the_engine_by_trusted_code_alone():
    route = jobs(DOCUMENTS["tests.yml"])["route"]
    token = route[route.index("id: series"):route.index("uses: ./.github/actions/engine-token")]
    assert "if: github.event_name == 'push' || github.event_name == 'workflow_dispatch' || github.event_name == 'merge_group' || " \
        "(github.event_name == 'pull_request' && github.event.pull_request.head.repo.full_name == github.repository)" in token
    assert "ENGINE_TOKEN: ${{ steps.series.outputs.token }}" in route


def test_every_install_of_the_round_has_its_own_set_in_the_key():
    found = texts()
    assert len(installs(found)) > 40, "the reading found the installs of the round"
    faults, needed = needed_sets(found)
    assert faults == []
    assert needed == {frozenset(words) for words in ci_round.INSTALLS}, "a set of the key that no command installs"


def test_every_declared_install_is_still_there():
    there = {(name, rest) for name, _tool, rest in installs(texts())}
    assert [line for line in DECLARED if line not in there] == []


@pytest.mark.parametrize("command, fault", [
    ("python -m pip install pyyaml", "resolves pyyaml"),
    ('"$PY" -m pip install -q invisible-playwright certifi', "resolves invisible-playwright certifi"),  # two names the key knows, in a set it does not have
    ('pip install -e ".[dev]" maxminddb', "resolves .[dev] maxminddb"),
    ("pip install -r /tmp/requirements.txt", "resolves /tmp/requirements.txt"),
    ('pip install "invisible-core @ git+https://github.com/oss-invisible/core@main"', "resolves invisible-core @ git+"),
    ("pip install --index-url https://example.com pytest", "not an install the key can name"),
    ('pip install "$SOMETHING"', "not an install the key can name"),
    ("sudo apt-get install -y jq", "not an install the key can name"),
    ("echo\n        uses: someone/action@0123456789012345678901234567890123456789", "not an install the key can name"),
    ("if x; then python -m pip install .; else python -m pip install pyyaml; fi", "resolves pyyaml"),  # the second command of a line
    (">\n          python -m pip\n          install pyyaml", "resolves pyyaml"),  # a folded `run: >` is one command
    ("pip3 install pyyaml", UNREAD),
    ("python -mpip install pyyaml", UNREAD),
    ("pip --quiet install pyyaml", UNREAD),
    ("pip wheel --no-deps . && pip3 wheel pyyaml", UNREAD),
    ("uv run pytest", UNREAD),
    ("uv sync", UNREAD),
    ("uv tool install ruff", UNREAD),
    ("uv pip install pytest", UNREAD),
    ("uvx ruff check", UNREAD),
    ("uvx list", UNREAD),  # for uvx the first word is the package it installs, not a verb
    ("uvx check", UNREAD),
    ("pipx install ruff", UNREAD),
    ("pip list; venv/bin/pip3 install pyyaml", UNREAD),
    ("python -m build & uv sync", UNREAD),  # a single `&` starts another command
    ("pip download pyyaml==6.0.3", UNREAD),  # without --no-deps what comes with it is not fixed
    ('pip download --no-deps "pyyaml>=6"', UNREAD),
    ('pip download --no-deps "pyyaml==6.*"', UNREAD),
    ("pip download --no-deps -r requirements.txt", UNREAD),
    ("pip download --no-deps --index-url https://example.com pyyaml==6.0.3", UNREAD),
    ("apt-get -y install jq", UNREAD),
    ("sudo apt install jq", UNREAD),
])
def test_an_install_without_its_set_is_caught(command, fault):
    found = texts()
    found["tests.yml"] += "\n      - run: " + command + "\n"
    faults = needed_sets(found)[0]
    assert len(faults) == 1 and fault in faults[0], faults


@pytest.mark.parametrize("command", [
    "pip --version", "python -m pip freeze > seen.txt", "pip list", "python -m pip check", "pip cache purge",
    'pip download --no-deps --dest "$RUNNER_TEMP/wheel" "invisible-core==${{ needs.a.outputs.pin }}"', "uv --version",
])
def test_a_form_that_installs_nothing_is_let_through(command):
    found = texts()
    found["tests.yml"] += "\n      - run: " + command + "\n"
    assert needed_sets(found)[0] == []


def test_every_declared_line_is_still_there():
    found = texts()
    there = {(name, line.strip()) for name, text in found.items() for line in lines_of(text)}
    assert [key for key in DECLARED_LINES if key not in there] == []


def test_a_set_taken_off_the_key_is_caught(monkeypatch):
    monkeypatch.setattr(ci_round, "INSTALLS", tuple(words for words in ci_round.INSTALLS if words != ("pytest",)))
    assert any("resolves pytest" in fault for fault in needed_sets(texts())[0])


def test_no_other_installer_is_used():
    found = texts()
    assert [name for name, text in found.items() if any(OTHER_INSTALLERS.search(line) for line in lines_of(text))] == []
    assert OTHER_INSTALLERS.search("      - run: npm ci"), "the pattern sees one"


def test_no_call_of_the_round_passes_a_core_ref_to_the_browser_suite():
    calls = [block for name in ROUND for block in jobs(DOCUMENTS[name]).values() if re.search(r"(?m)^    uses: \./\.github/workflows/e2e\.yml", block)]
    assert calls, "the round calls the browser suite"
    assert [block for block in calls if re.search(r"(?m)^      core_ref:", block)] == []


def test_a_download_is_the_patch_series_or_a_declared_one():
    found = texts()
    assert [url for _name, url in downloads(found) if url == SERIES_AS_WRITTEN], "web-tests.yml reads the series at the URL the key hashes"
    assert unnamed_downloads(found) == []
    found["tests.yml"] += '\n      - run: curl -fsSL -o tool "https://example.com/tool"\n'
    assert unnamed_downloads(found) == ["tests.yml: https://example.com/tool"]


def read_from_the_core_main(found):
    """(the paths the round checks out from the core's main, the checkouts that take the whole tree)."""
    paths, whole = set(), []
    for name, text in found.items():
        for step in re.split(r"(?m)^(?=\s*- (?:name|uses|id|if):)", text):
            if "repository: oss-invisible/core" not in step or not re.search(r"(?m)^\s+ref: main$", step):
                continue
            listed = re.search(r"sparse-checkout: \|\n((?:[ \t]+[\w./-]+\n)+)", step + "\n")
            if listed:
                paths |= {line.strip().rstrip("/") for line in listed.group(1).split("\n") if line.strip() and ":" not in line}
            else:
                whole.append(name)
    return paths, whole


def test_what_the_round_reads_from_the_core_main_is_in_the_key():
    found = texts()
    paths, whole = read_from_the_core_main(found)
    assert whole == []
    assert sorted(paths) == sorted(ci_round.CORE_MAIN_READ)
    found["tests.yml"] += "\n      - uses: actions/checkout@v4\n        with:\n          repository: oss-invisible/core\n          ref: main\n"
    assert read_from_the_core_main(found)[1] == ["tests.yml"]


def test_a_change_of_a_file_read_from_the_core_main_changes_what_is_resolved():
    def api(sha):
        return lambda path: {"tree": [{"path": name, "sha": sha if name == "scripts/retail" else "same"} for name in ci_round.CORE_MAIN_READ]}

    assert ci_round.core_main_today(api("a")) != ci_round.core_main_today(api("b"))
    with pytest.raises(KeyError):
        ci_round.core_main_today(lambda path: {"tree": []})


def _index(versions, asked=None):
    """The two resolvers over one fake index. `pip install --dry-run` answers for the machine that asks (Linux, one Python: no requirement with a
    marker here is true on it); `uv pip compile --universal` answers for every system and Python, one line a requirement with its marker."""
    def run(command, **kwargs):
        if command[0] == "uv":
            wanted = [line for line in Path(command[3]).read_text(encoding="utf-8").splitlines() if line]
        else:
            report = command[command.index("--report") + 1]
            wanted = command[command.index("--report") + 2:]
        if asked is not None:
            asked.append((command, wanted))
        found = []
        for item in wanted:
            requirement, _, marker = item.partition(";")
            name = re.match(r"[A-Za-z0-9_-]+", requirement.strip()).group(0)
            found.append((name, versions.get(name, "1"), marker.strip()))
        if command[0] == "uv":
            text = "".join("%s==%s%s\n" % (name, version, " ; " + marker if marker else "") for name, version, marker in found)
            return subprocess.CompletedProcess(command, 0, stdout=text)
        with open(report, "w", encoding="utf-8") as handle:
            json.dump({"install": [{"metadata": {"name": name, "version": version}} for name, version, marker in found if not marker]}, handle)
        return subprocess.CompletedProcess(command, 0, stdout="")

    return run


def _tree(tmp_path):
    (tmp_path / "pyproject.toml").write_text('''[build-system]
requires = ["hatchling"]
[project]
dependencies = ["invisible_core==9.1.0", "winonly>=1 ; sys_platform == 'win32'", "oldpython>=1 ; python_version < '3.12'"]
[project.optional-dependencies]
dev = ["pytest<9"]
''', encoding="utf-8")
    (tmp_path / "scripts").mkdir(exist_ok=True)
    (tmp_path / "scripts" / "playwright_pin.txt").write_text("1.2.3\n", encoding="utf-8")
    return tmp_path


SUITES = {path: "# pinned\nupstream-of-%d==1  # via x\n" % n
          for n, path in enumerate(word for words in ci_round.INSTALLS for word in words if word.split("/")[0] in ci_round.UPSTREAM)}


def _resolved(root, run, upstream=SUITES):
    return ci_round.resolve_today(root, run=run, series=lambda root: "abc", core=lambda: ["core-main:x@y"], upstream=lambda root: upstream)


def test_every_set_is_a_resolution_of_its_own(tmp_path):
    asked = []
    found = _resolved(_tree(tmp_path), _index({}, asked))
    sets = ci_round.requirement_sets((tmp_path / "pyproject.toml").read_text(encoding="utf-8"), "1.2.3", SUITES)
    assert [wanted for _, wanted in asked] == list(sets.values()) and len(sets) == len(ci_round.INSTALLS)
    assert sets["playwright-pin"] == ["playwright==1.2.3"]
    assert sets["invisible-core"] == ["invisible_core==9.1.0"]
    assert sets["pytest"] == ["pytest"] and "pytest<9" in sets[".[dev]"], "a command without the dev extra is not held back by it"
    assert sets["suite/requirements.txt suite/local-requirements.txt"] == ["upstream-of-0==1", "upstream-of-1==1"]
    assert {"series@abc", "core-main:x@y", "pytest: pytest==1", ".[dev]: pytest==1", "invisible-playwright: invisible-playwright==1"} <= set(found)


def test_no_set_of_this_tree_is_empty():
    sets = ci_round.requirement_sets((ROOT / "pyproject.toml").read_text(encoding="utf-8"), "1", SUITES)
    assert [command for command, asked in sets.items() if not asked] == [], "an empty set resolves to nothing, and then no round has a key"


def test_a_package_that_moves_in_one_set_changes_the_key_though_another_set_already_has_that_version(tmp_path):
    def versions(alone):
        def run(command, **kwargs):
            wanted = [line for line in Path(command[3]).read_text(encoding="utf-8").splitlines() if line]
            version = alone if wanted == ["pytest"] else "2"
            return subprocess.CompletedProcess(command, 0, stdout="".join("shared==%s\n" % (version,)) + "other==1\n")

        return _resolved(_tree(tmp_path), run)

    assert versions("1") != versions("2")


def test_an_upstream_file_with_an_option_line_gives_no_key(tmp_path):
    with pytest.raises(ValueError):
        _resolved(_tree(tmp_path), _index({}), upstream=dict(SUITES, **{"suite/requirements.txt": "-r more.txt\n"}))


def test_a_tree_that_names_wheels_of_a_line_gives_no_key(tmp_path):
    root = _tree(tmp_path)
    (root / "ci").mkdir()
    (root / ci_round.POINTER).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError):
        _resolved(root, _index({}))


def test_the_upstream_files_are_read_at_the_commits_the_tree_names(tmp_path, monkeypatch):
    asked = []

    class Reply:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"a==1\n"

    monkeypatch.setattr(ci_round.urllib.request, "urlopen", lambda url, timeout: asked.append(url) or Reply())
    assert sorted(ci_round.upstream_today(ROOT)) == sorted(SUITES)
    for folder, (pin, repo) in ci_round.UPSTREAM.items():
        commit = (ROOT / pin).read_text(encoding="utf-8").strip()
        assert [url for url in asked if "/%s/%s/" % (repo, commit) in url], folder


@pytest.mark.parametrize("name", ["winonly", "oldpython"], ids=["a-dependency-of-windows", "a-dependency-of-another-python"])
def test_a_new_version_of_a_dependency_the_machine_of_the_route_does_not_install_changes_the_key(tmp_path, name):
    def key(version):
        versions = _resolved(_tree(tmp_path), _index({name: version}))
        return ci_round.key_of("tree", "index", "sha", {"ubuntu-latest": "image"}, {}, versions)

    assert key("1") and key("1") != key("2")


def test_the_resolution_covers_every_python_the_package_accepts(tmp_path, monkeypatch):
    import tomllib

    lowest = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    assert lowest == ">=" + ci_round.PYTHON
    asked = []
    monkeypatch.delenv("PIP_FIND_LINKS", raising=False)
    _resolved(_tree(tmp_path), _index({}, asked))
    for command, _ in asked:
        assert command[:3] == ["uv", "pip", "compile"] and "--universal" in command and "--find-links" not in command
        assert command[command.index("--python-version") + 1] == ci_round.PYTHON
    del asked[:]
    monkeypatch.setenv("PIP_FIND_LINKS", "a-core-wheel-of-a-branch")
    _resolved(_tree(tmp_path), _index({}, asked))
    assert all(command[command.index("--find-links") + 1] == "a-core-wheel-of-a-branch" for command, _ in asked), asked


def test_the_route_installs_the_resolver_at_its_version_before_it_asks():
    route = (WORKFLOWS / "tests.yml").read_text(encoding="utf-8").split("\n  route:\n")[1].split("\n  static:\n")[0]
    install = "python -m pip install --require-hashes -r ci/py-lock/route.txt\n"
    assert install in route and route.index(install) < route.index("python scripts/ci_round.py")
    assert "uv==" not in route, "the resolver of the key comes from its hashed lock, not from the index by its version alone"
    locked = ci_py_lock.parse_lock((ROOT / "ci" / "py-lock" / "route.txt").read_text(encoding="utf-8"))
    assert [("%s==%s" % (name, version), bool(hashes)) for name, version, _, hashes in locked] == [(ci_round.UV, True)]


def test_a_resolution_that_names_nothing_gives_no_key(tmp_path):
    with pytest.raises(ValueError):
        _resolved(_tree(tmp_path), lambda command, **kwargs: subprocess.CompletedProcess(command, 0, stdout="# nothing\n"))
