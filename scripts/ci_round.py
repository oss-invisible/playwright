"""The route of a round: which line the tree is compared with, the key of what would be judged, and whether it is judged already.

The job `route` of .github/workflows/tests.yml runs it first. It answers three things:

  * `base`  the branch this tree is compared with: the base of the pull request, `main` for main, the queue and a line of the engine, the branch itself for
            a `release/**` branch, else the nearest of main and release/* (scripts/ci_changed_tests.py);
  * `key`   the hash of everything that decides a verdict: the tree, the core of the round, the list and the judge of the base, the image of every runner it
            judges on, and what a step installs, downloads or checks out from a place that moves (the versions the index serves today for every system and
            Python of the round, the patch series, the files of the core's main);
  * `mode`  `full` (the short check, then every job), `short` (the short check only: a push of a branch with no pull request) or `reuse` (nothing runs:
            a green run of a pull request, or of the merge queue, judged the same key; `run` names it).

The gate of a green pull request run uploads the artifact `round-key-<key>`. A push of main, a queue entry and a branch push look for it. Any branch may
upload an artifact of that name, so the run that did is what proves, and only when all of this holds: it ran .github/workflows/tests.yml of this repository
(never of a fork), of a pull request or of the queue; its head is a commit of the very tree that is being routed; it is a run of a change toward main; it
concluded with success and no job of it ended other than success or a skip; and it ran the whole round itself (its gate uploaded the proof, which a reused
round and a short one do not). A round started by hand and a round of a line of the engine never reuse.

A pull request run executes the workflow of the merge of its head with its base, which the tree of the head does not say: a second pull request of the same
head toward another branch runs that branch's. So the base is read from GitHub: the merge commit the run executed (named on the workflows of this repository
it called), whose first parent has to be on main and second to be the head of the run, and the base of that pull request has to be main. A run of the queue
has to be on a queue of main. A base that cannot be read proves nothing.

A full green round also says what it proved (`round.json`: the tree of the package, the commit and tree of the core, the engine with the sha256 of its archives,
the list and the judge): in `round-key-<key>` with one row per line of the list, and, for a core built from a commit, in `round-core-<tree of the core>`, which the
release of the core asks before it publishes.

Anything that cannot be asked or computed gives `full`: the answer to a doubt is to run.

    python scripts/ci_round.py          the route (mode, base, key, run)
    python scripts/ci_round.py base     the base alone, for a job that runs before the route or without it
    python scripts/ci_round.py short    the verdict of the short check, over NEEDS (the `needs` of its job, as JSON)
    python scripts/ci_round.py gate     what the gate asks before anything else: the route, then the short check or the proof of a reuse
    python scripts/ci_round.py record DIR   write what a full round proved into DIR/key and DIR/core
    python scripts/ci_round.py wait     wait for the short check of the pull request on ROUND_SHA, for a workflow that cannot `needs` it
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_changed_tests  # noqa: E402  (a sibling script)
import ci_py_lock  # noqa: E402  (a sibling script)
import ci_verdict  # noqa: E402  (a sibling script)

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = "round-key-"
CORE_REPO = "oss-invisible/core"
WORKFLOW = ".github/workflows/tests.yml"
PROVING_EVENTS = ("pull_request", "merge_group")
# The job and its step of tests.yml that upload the proof: the step runs in a full round only, after the verdict.
PROOF_JOB, PROOF_STEP = "gate", "the proof of this round, under its key"
# The branches the queue of main runs on, and the ref GitHub gives the merge commit of a pull request.
QUEUE_OF_MAIN = "gh-readonly-queue/main/"
MERGE_REF = re.compile(r"refs/pull/(\d+)/merge\Z")
# The name of the job `short` of tests.yml, as its check run carries it.
SHORT_JOB = "short check"
# Read at the commit the round compares with: what judges the unit suite.
LISTS = ("ci/required-suites.json", "ci/required-suites.d", "ci/retired-tests.json", "scripts/ci_verdict.py")
# The resolver of the key (the job `route` installs it from its hashed lock), and the lowest Python the package takes (`requires-python`): the resolution
# holds for every system and every Python from there, not for the machine the route runs on.
UV = ci_py_lock.UV
PYTHON = "3.11"
# One set for every way a step of the round installs from the index, worded as the command words it: a command is one resolution. Resolved together, the
# constraint of one holds a package back and the key misses the version another command gets. `.` is the tree with its dependencies, `build-system` the
# isolated environment that builds a source folder, `invisible-core` the core the tree names, `playwright-pin` the Playwright of scripts/playwright_pin.txt, and a
# `suite/` or `wpt/` file a requirements file of an upstream suite, at the commit the tree names. tests/test_every_install_of_a_round_is_named_by_the_key.py
# reads the workflows and refuses a command with no set and a set no command installs.
INSTALLS = (
    ("pip",),
    ("pip==26.2",),
    ("pytest",),
    (".",),
    (".", "maxminddb"),
    (".[dev]",),
    ("build-system",),
    ("invisible-core",),
    ("playwright-pin",),
    ("playwright==1.61.0",),  # the official side of official-suite.yml
    ("invisible-playwright",),
    ("invisible-playwright", "pytest>=7", "cryptography>=41", "certifi"),
    ("pyyaml==6.0.3",),  # the workflow-rules action of the core
    ("cryptography>=42",),  # the tracking key a job makes for the browsers it starts
    ("suite/requirements.txt", "suite/local-requirements.txt"),
    (".[dev]", "wpt/tools/serve/requirements.txt", "wpt/tools/manifest/requirements.txt", "wpt/tools/webtransport/requirements.txt"),
    ("wpt/tools/manifest/requirements.txt",),  # the plan of the web round
)
# What hatchling asks for on top of the build requirements of pyproject.toml, for an editable install.
EDITABLE = "editables~=0.3"
# The upstream suites: the folder the round checks each one out into, the file of the tree that names the commit, and the repository.
UPSTREAM = {"suite": ("official_suite/SHA", "microsoft/playwright-python"), "wpt": ("wpt_bank/SHA", "web-platform-tests/wpt")}
RAW_URL = "https://raw.githubusercontent.com/%s/%s/%s"
# The pointer of an engine line: the wheels it names are installed, and their dependencies are not those of this tree.
POINTER = "ci/engine-candidate.json"
# The one file a job downloads from a branch that moves: the list of the patch series (web-tests.yml), in the engine's repository, which is private.
SERIES_URL = "https://api.github.com/repos/oss-invisible/engine/contents/SERIES?ref=%s"
# What a round reads from the main branch of the core (a checkout with `ref: main`): the regression checker, the retail scripts and the captures.
CORE_MAIN_READ = ("captures/runner", "scripts/ci_regressions.py", "scripts/ci_skips.py", "scripts/retail")


def _git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def base_line(event, ref, base_ref, branch, root=ROOT):
    """The name of the branch this round compares the tree with."""
    if event == "pull_request":
        return base_ref
    if event == "merge_group" or ref == "refs/heads/main" or ref.startswith("refs/heads/engine/"):
        return "main"
    if branch.startswith("release/"):
        return branch
    return ci_changed_tests.nearest_line(root, branch)[0]


def lists_commit(event, ref, base, queue_base):
    """The commit the list and the judge are read at."""
    if event == "push" and ref == "refs/heads/main":
        return "HEAD^1"
    if event == "merge_group":
        return queue_base
    return "origin/" + base


def lists_of(commit, root=ROOT):
    """{path: the git object of it at `commit`} ("absent" for a path the commit does not have)."""
    found = {}
    for path in LISTS:
        try:
            found[path] = _git(root, "rev-parse", "--verify", "--quiet", "%s:%s" % (commit, path))
        except subprocess.CalledProcessError:
            found[path] = "absent"
    return found


def upstream_today(root=ROOT):
    """{the path a command names: the text of that requirements file} of the upstream suites, at the commits the tree names."""
    found = {}
    for path in sorted({word for words in INSTALLS for word in words if word.split("/")[0] in UPSTREAM}):
        folder, inside = path.split("/", 1)
        pin, repo = UPSTREAM[folder]
        commit = (root / pin).read_text(encoding="utf-8").strip()
        with urllib.request.urlopen(RAW_URL % (repo, commit, inside), timeout=60) as reply:
            found[path] = reply.read().decode("utf-8")
    return found


def lines_asked(path, text):
    """The requirements of an upstream file. An option (`-r`, `-e`, `--index-url`) names more than the file says, so it gives no key."""
    lines = [line.split(" #")[0].strip() for line in text.splitlines()]
    lines = [line for line in lines if line and not line.startswith("#")]
    if any(line.startswith("-") for line in lines):
        raise ValueError("%s has an option line, which the key cannot read" % path)
    return lines


def requirement_sets(pyproject_text, playwright_pin, upstream):
    """{the words of the command: what it asks the index for}, one for every set of INSTALLS."""
    data = tomllib.loads(pyproject_text)
    project = data["project"]
    dependencies = list(project.get("dependencies", []))
    of_tree = {
        ".": dependencies,
        ".[dev]": dependencies + list(project.get("optional-dependencies", {}).get("dev", [])),
        "build-system": list(data.get("build-system", {}).get("requires", [])) + [EDITABLE],
        "invisible-core": [line for line in dependencies if line.lower().replace("_", "-").startswith("invisible-core")],
        "playwright-pin": ["playwright==" + playwright_pin],
    }
    of_tree.update({path: lines_asked(path, text) for path, text in upstream.items()})
    return {" ".join(words): [line for word in words for line in of_tree.get(word, [word])] for words in INSTALLS}


def compile_with_uv(requirements_of, run=subprocess.run):
    """`name==version ; marker` for every system and Python the round can run on, so a dependency only Windows or only one Python installs is named too.
    A core of a branch is found through PIP_FIND_LINKS (the action core-from-branch sets it). A resolution that fails or names nothing raises."""
    links = os.environ.get("PIP_FIND_LINKS")
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "requirements.in"
        source.write_text("\n".join(requirements_of) + "\n", encoding="utf-8")
        command = ["uv", "pip", "compile", str(source), "--universal", "--python-version", PYTHON, "--no-header", "--no-annotate"]
        done = run(command + (["--find-links", links] if links else []), check=True, capture_output=True, text=True, encoding="utf-8", timeout=300)
    lines = [line.strip() for line in done.stdout.splitlines() if "==" in line and not line.lstrip().startswith("#")]
    if not lines:
        raise ValueError("uv pip compile named no package")
    return lines


def series_today(root=ROOT):
    """The sha256 of the list of the patch series, at the commit web-tests.yml reads it at. ENGINE_TOKEN is the token of the engine's repository:
    a run that has none (a pull request from a fork) has no key, so it reuses nothing and nothing reuses it."""
    token = os.environ.get("ENGINE_TOKEN")
    if not token:
        raise ValueError("no token of the engine's repository: the key cannot name the series")
    ref = subprocess.run([sys.executable, str(root / "wpt_bank" / "folders.py"), "ref"], cwd=str(root), check=True, capture_output=True,
                         text=True, encoding="utf-8",
                         env=dict(os.environ, PYTHONUTF8="1"), timeout=60).stdout.strip()
    asked = urllib.request.Request(SERIES_URL % ref, headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github.raw+json"})
    with urllib.request.urlopen(asked, timeout=60) as reply:
        return hashlib.sha256(reply.read()).hexdigest()


def core_main_today(api=None):
    """["core-main:<path>@<sha>"] of what a round reads from the core's main: a change of one of them ends the reuse."""
    found = {entry["path"]: entry["sha"] for entry in (api or gh_api)("repos/%s/git/trees/main?recursive=1" % CORE_REPO)["tree"]}
    return ["core-main:%s@%s" % (path, found[path]) for path in CORE_MAIN_READ]


def resolve_today(root=ROOT, run=subprocess.run, series=series_today, core=core_main_today, upstream=upstream_today):
    """What a round would install and download today, on any machine of the round: every line carries the set it was resolved in."""
    if (root / POINTER).exists():
        raise ValueError("%s names wheels whose dependencies the key does not resolve" % POINTER)
    sets = requirement_sets((root / "pyproject.toml").read_text(encoding="utf-8"),
                            (root / "scripts" / "playwright_pin.txt").read_text(encoding="utf-8").strip(), upstream(root))
    found = {"series@" + series(root), *core()}
    for command, asked in sets.items():
        found.update("%s: %s" % (command, line) for line in compile_with_uv(asked, run))
    return sorted(found)


def images_of(text):
    """{label: image} of the `label=image` lines of IMAGES: one line for every runner label the round judges on."""
    return dict(line.partition("=")[::2] for line in text.split())


def key_of(tree, core_source, core_sha, images, lists, versions):
    """One hash over everything that decides a verdict. A part that is unknown gives no key ("")."""
    if not tree or not core_source or not images or not all(images.values()) or not versions:
        return ""
    parts = {"tree": tree, "core": [core_source, core_sha], "images": images, "lists": lists, "versions": versions}
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode("utf-8")).hexdigest()


def gh_api(path):
    done = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True, encoding="utf-8", timeout=60)
    return json.loads(done.stdout)


def jobs_of(repo, run, api):
    """Every job of the latest attempt of a run."""
    jobs, page = [], 1
    while True:
        answer = api("repos/%s/actions/runs/%d/jobs?filter=latest&per_page=100&page=%d" % (repo, run, page))
        jobs += answer["jobs"]
        if not answer["jobs"] or len(jobs) >= answer["total_count"]:
            return jobs
        page += 1


def whole_green_round(jobs):
    """No job ended other than success or a skip, and the gate uploaded the proof: the run is neither a reused round nor a short one."""
    return (all(job.get("conclusion") in ("success", "skipped") for job in jobs)
            and any(job.get("name") == PROOF_JOB and job.get("conclusion") == "success"
                    and any(step.get("name") == PROOF_STEP and step.get("conclusion") == "success" for step in job.get("steps") or [])
                    for job in jobs))


def toward_main(repo, run, api):
    """Was `run`, of a pull request or of the queue, a run of a change toward main? Every answer is GitHub's, none the run's own record."""
    if run.get("event") == "merge_group":
        return str(run.get("head_branch", "")).startswith(QUEUE_OF_MAIN)
    executed = set()
    for called in run.get("referenced_workflows") or []:
        merge = MERGE_REF.match(str(called.get("ref") or ""))
        if merge and str(called.get("path", "")).startswith(repo + "/.github/workflows/"):
            executed.add((int(merge.group(1)), called.get("sha")))
    if len(executed) != 1:
        return False
    number, sha = executed.pop()
    if (api("repos/%s/pulls/%d" % (repo, number)).get("base") or {}).get("ref") != "main":
        return False
    # The base of a pull request can be changed after its run; the parents of the merge commit the run executed cannot.
    parents = [parent["sha"] for parent in api("repos/%s/git/commits/%s" % (repo, sha))["parents"]]
    if len(parents) != 2 or parents[1] != run.get("head_sha"):
        return False
    return api("repos/%s/compare/%s...main?per_page=1" % (repo, parents[0])).get("status") in ("ahead", "identical")


def prove(repo, key, tree, api=gh_api):
    """The id of a whole green run of a change toward main, of a pull request or of the queue, on a commit of `tree`, that judged `key`, or None."""
    listed = api("repos/%s/actions/artifacts?name=%s%s&per_page=30" % (repo, ARTIFACT, key))
    for artifact in listed.get("artifacts", []):
        origin = artifact.get("workflow_run") or {}
        if artifact.get("expired") or not origin.get("id") or origin.get("head_repository_id") != origin.get("repository_id"):
            continue
        run = api("repos/%s/actions/runs/%d" % (repo, origin["id"]))
        if (str(run.get("path", "")).split("@")[0] == WORKFLOW and run.get("event") in PROVING_EVENTS
                and run.get("conclusion") == "success" and (run.get("head_repository") or {}).get("full_name") == repo
                and (run.get("head_commit") or {}).get("tree_id") == tree and toward_main(repo, run, api)
                and whole_green_round(jobs_of(repo, run["id"], api))):
            return run["id"]
    return None


def mode_of(event, ref, short, proof):
    if event == "workflow_dispatch" or ref.startswith("refs/heads/engine/"):
        return "full"
    if proof and event in ("push", "merge_group"):
        return "reuse"
    return "short" if short else "full"


def route(env, root=ROOT, api=gh_api, resolve=resolve_today):
    """-> {mode, base, key, run} of the round described by the environment of the job."""
    event, ref, branch = env["ROUND_EVENT"], env["ROUND_REF"], env.get("ROUND_BRANCH", "")
    base = base_line(event, ref, env.get("ROUND_BASE_REF", ""), branch, root)
    key, proof, tree, lists = "", None, "", {}
    try:
        images = images_of(env.get("IMAGES", ""))
        lists = lists_of(lists_commit(event, ref, base, env.get("ROUND_QUEUE_BASE", "")), root)
        tree = _git(root, "rev-parse", "HEAD^{tree}")
        key = key_of(tree, env.get("CORE_SOURCE", ""), env.get("CORE_SHA", ""), images, lists, resolve(root))
        if key and mode_of(event, ref, False, True) == "reuse":
            proof = prove(env["REPO"], key, tree, api)
    except (subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
        print("the key or its proof could not be computed, so the round runs: %s: %s" % (type(exc).__name__, exc))
    mode = mode_of(event, ref, env.get("SHORT") == "true", proof)
    install = "true" if mode == "reuse" and never_reused(event, ref) else ""  # the jobs a reused round starts all the same
    return {"mode": mode, "base": base, "key": key, "run": str(proof or ""), "tree": tree, "lists": json.dumps(lists, sort_keys=True), "install": install}


def may_skip(event, ref, core_available):
    """The jobs of the short check a round of this kind may leave out. Every other one has to succeed."""
    allowed = set()
    if event not in PROVING_EVENTS:
        allowed.add("version")  # no version to compare outside a pull request and the queue
    if ref == "refs/heads/main" and event != "pull_request":
        allowed.add("changed-tests")  # main has no line to compare its test files with
        allowed.add("regressions-first")  # nor a row of its own to prove
    if not core_available and event == "push" and ref == "refs/heads/main":
        # The window between a merge that pins a core and the publication of that core.
        allowed |= {"docs-api", "wheel", "unit-first", "unit-judge"}
    return allowed


def faults(needs, allowed=()):
    """One line for every job of `needs` that neither succeeded nor is a skip the round allows."""
    found = []
    for job, entry in sorted(needs.items()):
        result = (entry or {}).get("result") or "missing"
        if result != "success" and not (result == "skipped" and job in allowed):
            found.append("%s: %s" % (job, result))
    return found


def short_faults(needs, event, ref):
    core = ((needs.get("core-on-index") or {}).get("outputs") or {}).get("available") == "true"
    return faults(needs, may_skip(event, ref, core))


def never_reused(event, ref):
    """The jobs that run even when the rest is reused, on main and in the merge queue: the install from the index, and the first install that asks the real
    feed of the security state (install-feed), whose data the key does not hold."""
    return ["build", "user-install", "install-feed"] if event == "merge_group" or ref == "refs/heads/main" else []


def gate_faults(needs, event, ref):
    """What makes the gate red before it reads any suite."""
    route_job = needs.get("route") or {}
    if route_job.get("result") != "success":
        return faults({"route": route_job})
    outputs = route_job.get("outputs") or {}
    if outputs.get("mode") != "reuse":
        return faults({"short": needs.get("short")})
    if not outputs.get("run"):
        return ["route: a reuse without the run that proves it"]
    # A reused round still asks what is not part of the key (the identity of the commits, the list, the version) and what is never reused.
    asked = ["core-on-index", "noreply-identity", "list-against-main"] + (["version"] if event in PROVING_EVENTS else []) + never_reused(event, ref)
    return faults({job: needs.get(job) for job in asked})


def _judge(argv, env):
    needs = json.loads(env["NEEDS"])
    judge = short_faults if argv == ["short"] else gate_faults
    found = judge(needs, env["ROUND_EVENT"], env["ROUND_REF"])
    for line in found:
        print("::error::" + line)
    if found:
        return 1
    reused = ((needs.get("route") or {}).get("outputs") or {}).get("run")
    print("reused: the verdict of run %s, which judged the same key" % reused if reused and argv == ["gate"] else "ok")
    return 0


def core_of(env, api=gh_api):
    """(commit, tree) of the core the round ran on: the one it built, or the commit the release of the pinned version is tagged at."""
    if env.get("CORE_SOURCE") == "branch":
        sha = env["CORE_SHA"]
        return sha, api("repos/%s/git/commits/%s" % (CORE_REPO, sha))["tree"]["sha"]
    commit = api("repos/%s/commits/v%s" % (CORE_REPO, env["CORE_PIN"]))
    return commit["sha"], commit["commit"]["tree"]["sha"]


def engine_of(root, wheels):
    """The engine the round ran on, with the sha256 of its archives: the candidate the pointer names, else the one the seal of the core's wheel pins."""
    pointer = root / "ci" / "engine-candidate.json"
    if pointer.is_file():
        data = json.loads(pointer.read_text(encoding="utf-8"))
        return {"tag": data["seal_tag"], "source": "candidate", "assets": {v["artifact"]: v["sha256"] for v in data["systems"].values()}}
    wheel = sorted(Path(wheels).glob("invisible_core-*.whl"))[0]
    with zipfile.ZipFile(wheel) as packed:
        seal = json.loads(packed.read("invisible_core/seal.json"))
    return {"tag": seal["tag"], "source": "published", "assets": {name: asset["sha256"] for name, asset in seal["assets"].items()}}


def record(env, out, root=ROOT, api=gh_api):
    """Write what a full round proved: `key/round.json` (with one `rows` entry per line of the list) and, for a core built from a commit, `core/round.json`."""
    sha, tree = core_of(env, api)
    proved = {"format": 1, "package_tree": env["ROUND_TREE"], "core_sha": sha, "core_tree": tree, "engine": engine_of(root, env["WHEELS"]),
              "lists": json.loads(env["ROUND_LISTS"])}
    suites = ci_verdict.load_required(root / "ci" / "required-suites.json")
    rows = {"%s/%s" % (suite["id"], system): "executed" for suite in suites for system in suite["os"]}
    for name, content in (("key", dict(proved, rows=rows)),) + ((("core", proved),) if env.get("CORE_SOURCE") == "branch" else ()):
        folder = Path(out) / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "round.json").write_text(json.dumps(content, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"core_tree": tree}


def short_of(repo, sha, api=gh_api):
    """The conclusion of the newest short check of `sha`, or None while there is none. A round of a branch names it `tests / short check`: not this one."""
    found = api("repos/%s/commits/%s/check-runs?check_name=%s&per_page=100" % (repo, sha, SHORT_JOB.replace(" ", "%20")))
    runs = [c for c in found.get("check_runs", []) if (c.get("app") or {}).get("slug") == "github-actions"]
    return max(runs, key=lambda c: c["id"]).get("conclusion") if runs else None


def wait_for_short(repo, sha, api=gh_api, sleep=time.sleep, clock=time.monotonic, limit=1500):
    """The conclusion of the short check of `sha`, waited for; "" when `limit` seconds pass without one."""
    started = clock()
    while True:
        try:
            said = short_of(repo, sha, api)
        except (subprocess.SubprocessError, OSError, ValueError) as exc:
            print("the check runs could not be read: %s: %s" % (type(exc).__name__, exc))
            said = None
        if said:
            return said
        if clock() - started > limit:
            return ""
        sleep(30)


def _output(found):
    """Print `name=value` lines and hand them to the step."""
    lines = "".join("%s=%s\n" % item for item in found.items())
    sys.stdout.write(lines)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["short"], ["gate"]):
        return _judge(argv, os.environ)
    if argv[:1] == ["record"] and len(argv) == 2:
        _output(record(os.environ, argv[1]))
        return 0
    if argv == ["wait"]:
        said = wait_for_short(os.environ["REPO"], os.environ["ROUND_SHA"])
        if said != "success":
            print("::error::the short check of %s is %s: nothing else runs" % (os.environ["ROUND_SHA"], said or "not finished"))
            return 1
        print("the short check is green")
        return 0
    if argv == ["base"]:
        env = os.environ
        _output({"base": base_line(env["ROUND_EVENT"], env["ROUND_REF"], env.get("ROUND_BASE_REF", ""), env.get("ROUND_BRANCH", ""))})
        return 0
    found = route(os.environ)
    _output(found)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        said = ("reused: the verdict of run %s, which judged the same key" % found["run"]) if found["mode"] == "reuse" else (
            "executed: %s round" % found["mode"])
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("%s\n\nbase `%s`, key `%s`\n" % (said, found["base"], found["key"] or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
