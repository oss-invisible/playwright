"""A run may stand for another only when both judged the same thing, so what a step of the round installs or downloads is in the key.

The rule: every `pip install` and `apt-get install` of a workflow (and of an action) of the round is one of these, and nothing else:

  * of the tree itself (the package, a wheel the round built, a requirements file of the tree or of a suite fetched at the commit the tree fixes);
  * a version written in the tree (`name==version`);
  * a name the key resolves today: a dependency, a dev extra or the build backend of pyproject.toml, a tool of `ci_round.TOOLS`, the published
    package of `ci_round.PUBLISHED`;
  * an `apt-get install --no-download`: the packages come from the cache of linux-deps.yml, whose key is the runner image and the list;
  * a line of DECLARED, with its reason.

A file a step downloads is the list of the patch series (`ci_round.SERIES_URL`, its hash is in the key) or a line of DECLARED_DOWNLOADS. No other
installer is used.

A checkout of the core's main (`ref: main`) takes only paths of `ci_round.CORE_MAIN_READ` (their git sha is in the key).

What the key does not hold, on purpose: what is installed inside the containers of linux-images (their base images are fixed by digest, the packages
of their distribution are not), and the .deb files a cache of linux-deps.yml holds (one cache for one image and one list).
"""
import re
import shlex

import pytest

import ci_round
from _round_workflows import WORKFLOWS, closure, every_workflow, jobs

pytestmark = pytest.mark.unit

ROOT = WORKFLOWS.parents[1]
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
SERIES_AS_WRITTEN = ci_round.SERIES_URL % "${REF%$'\\r'}"
OTHER_INSTALLERS = re.compile(r"(?<![`\w-])(?:npm (?:i|ci|install)|choco install|winget install|cargo install|gem install|dnf install|zypper in)\b")
INSTALL = re.compile(r"(?<![`\w-])(pip|apt-get(?: \$APT)?) install(?![\w-])")
LOCAL = (".", ".[dev]", "./core-under-test", "$1", "$BUILT_WHEEL")


def texts():
    """{file name: its lines, comment lines left out} of the workflows of the round and of the actions they use."""
    found = {name: "\n".join(jobs(DOCUMENTS[name]).values()) for name in ROUND}
    for name in sorted(set(re.findall(r"uses: \./\.github/actions/([\w-]+)", "\n".join(found.values())))):
        text = (ROOT / ".github" / "actions" / name / "action.yml").read_text(encoding="utf-8").replace("\r\n", "\n")
        found["actions/" + name] = re.sub(r"(?m)^[ \t]*#.*\n", "", text)
    return found


def lines_of(text):
    """The command lines: a line that ends in a backslash is one with the next, the label of `limited N "..."` is not a command."""
    return re.sub(r'limited \d+ "[^"]*"', "", text.replace("\\\n", " ")).split("\n")


def installs(found):
    """[(file, pip|apt-get, the words after `install`)] of every install command."""
    out = []
    for name, text in found.items():
        for line in lines_of(text):
            match = INSTALL.search(line)
            if match:
                rest = re.split(r" #|;|&&|\|\|| \| | \d?>[^=]| >>?[ \t]", line[match.end():] + " ")[0].strip()
                out.append((name, match.group(1).split()[0], rest))
    return out


def named(pyproject):
    """The names the key resolves today."""
    wanted = ci_round.requirements(pyproject) + list(ci_round.TOOLS) + list(ci_round.PUBLISHED)
    return {re.match(r"[A-Za-z0-9_.-]+", item).group(0).lower().replace("_", "-") for item in wanted}


def unnamed(found, pyproject):
    """The installs the key does not name."""
    known, faults = named(pyproject), []
    for name, tool, rest in installs(found):
        if (name, rest) in DECLARED or (tool == "apt-get" and "--no-download" in rest.split()):
            continue
        if tool == "apt-get":
            faults.append("%s: apt-get install %s" % (name, rest))
            continue
        words = shlex.split(rest)
        while words:
            word = words.pop(0)
            if word == "-r":
                value = words.pop(0)
                if not value.startswith(("wpt/", "suite/", "ci/")):
                    faults.append("%s: a requirements file from elsewhere: %s" % (name, value))
            elif word.startswith("-") or word in LOCAL or "==" in word:
                continue
            else:
                plain = re.match(r"[A-Za-z0-9_.-]*", word).group(0).lower().replace("_", "-")
                if plain not in known or "@" in word:
                    faults.append("%s: pip install %s" % (name, word))
    return faults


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


def pyproject():
    return (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_every_install_of_the_round_is_named_by_the_key():
    found = texts()
    assert len(installs(found)) > 40, "the reading found the installs of the round"
    assert unnamed(found, pyproject()) == []


def test_every_declared_install_is_still_there():
    there = {(name, rest) for name, _tool, rest in installs(texts())}
    assert [line for line in DECLARED if line not in there] == []


@pytest.mark.parametrize("command, fault", [
    ("python -m pip install pyyaml", "pip install pyyaml"),
    ('"$PY" -m pip install -q "pytest>=7" requests-mock', "pip install requests-mock"),
    ("pip install -r /tmp/requirements.txt", "a requirements file from elsewhere: /tmp/requirements.txt"),
    ('pip install "invisible-core @ git+https://github.com/oss-invisible/core@main"', "pip install invisible-core @"),
    ("sudo apt-get install -y jq", "apt-get install -y jq"),
])
def test_an_install_the_key_does_not_name_is_caught(command, fault):
    found = texts()
    found["tests.yml"] += "\n      - run: " + command + "\n"
    faults = unnamed(found, pyproject())
    assert len(faults) == 1 and fault in faults[0], faults


def test_a_tool_taken_off_the_list_is_caught(monkeypatch):
    monkeypatch.setattr(ci_round, "TOOLS", tuple(name for name in ci_round.TOOLS if name != "twine"))
    assert any("pip install twine" in fault for fault in unnamed(texts(), pyproject()))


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


def test_the_key_takes_the_three_resolutions_and_the_series(tmp_path, monkeypatch):
    import json

    (tmp_path / "pyproject.toml").write_text('[build-system]\nrequires = ["hatchling"]\n[project]\ndependencies = ["invisible-core==9.1.0"]\n'
                                             '[project.optional-dependencies]\ndev = ["pytest<9"]\n', encoding="utf-8")
    asked = []

    def run(command, **kwargs):
        report = command[command.index("--report") + 1]
        packages = command[command.index("--report") + 2:]
        asked.append(packages)
        found = [{"metadata": {"name": re.match(r"[A-Za-z0-9_-]+", item).group(0), "version": str(len(asked))}} for item in packages]
        with open(report, "w", encoding="utf-8") as handle:
            json.dump({"install": found}, handle)

    found = ci_round.resolve_today(tmp_path, run=run, series=lambda root: "abc", core=lambda: ["core-main:x@y"])
    assert asked == [["invisible-core==9.1.0", "pytest<9", "hatchling"], list(ci_round.TOOLS), list(ci_round.PUBLISHED)]
    assert "invisible-core==1" in found and "series@abc" in found and "invisible-playwright==3" in found and "core-main:x@y" in found
    assert {"pytest==1", "pytest==2"} <= set(found), "a tool is listed at its own version too"
