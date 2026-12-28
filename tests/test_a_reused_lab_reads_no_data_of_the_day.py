"""A lab whose verdict is reused reads no data of the day.

A round reuses a verdict when the key of `scripts/ci_round.py` is the same, and the key holds no download a lab makes while it runs. So the install lab and
the Linux images read the files of the repository (the GeoIP database of `scripts/ci_lab_geoip.py`, the security state of `ci/security-state/`). The one test
of the install lab that has to ask the real feed of Mozilla is in a file of its own, run by a job that is never reused.
"""
from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import re
import zipfile
from pathlib import Path

import _install_lab as lab
import _install_machine as um
import pytest

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
WORKFLOWS = ROOT / ".github" / "workflows"
GEOIP_SHA = json.loads((ROOT / "ci" / "geoip.json").read_text(encoding="utf-8"))["mmdb_sha256"]
STATE_SHA = json.loads((ROOT / "ci" / "security-state.pin.json").read_text(encoding="utf-8"))["sha256"]
#: The ways a test takes the ready security state away from the product, which then asks the feed of Mozilla of the day.
TAKES_THE_STATE_AWAY = re.compile(r"""(?:!=|pop\(|delenv\()\s*["']STEALTHFOX_SECURITY_STATE["']""")


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROUND = _load("ci_round_under_a_reused_lab", ROOT / "scripts" / "ci_round.py")


def _sha(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


# ── the install lab ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_install_lab_serves_the_database_of_the_repository(monkeypatch, tmp_path):
    asked = []

    def real(repo, asset, into, tag):
        asked.append((repo, asset, tag))
        return lab.Release(repo, tag, [Path(into) / asset])

    answers = iter(["firefox-80 engine.tar.xz", "geoip-aio-all.mmdb.zip geoip-aio-all.mmdb"])
    monkeypatch.setattr(um, "_ask", lambda *a: next(answers))
    monkeypatch.setattr(lab, "gh_release", real)
    monkeypatch.delenv("INVPW_E2E_ENGINE_ARCHIVES", raising=False)
    name, releases = um.releases_of("python", tmp_path)
    assert name == "engine.tar.xz"
    assert asked == [(um.ENGINE_REPO, "engine.tar.xz", "firefox-80")], "only the engine, at the tag of the seal, comes from GitHub"
    geoip = next(r for r in releases if r.repo == um.GEOIP_REPO)
    with zipfile.ZipFile(geoip.files["geoip-aio-all.mmdb.zip"]) as packed:
        assert _sha(packed.read("geoip-aio-all.mmdb")) == GEOIP_SHA
    assert geoip.tag > "2000.01.01", "the test of a newer release names the copy in the cache 2000.01.01"


def test_the_lab_cannot_ask_github_for_the_latest_release():
    assert inspect.signature(lab.gh_release).parameters["tag"].default is inspect.Parameter.empty


def _files_of_the_lab(text: str) -> "tuple[list, list]":
    """(the files of the job that reads the data of the day, the files of the job whose verdict is reused), from install-lab.yml."""
    found = re.search(r"FILES: \$\{\{ inputs\.feed && '([^']*)' \|\| '([^']*)' \}\}", text)
    assert found, "install-lab.yml names the files of its two jobs in one expression"
    return found.group(1).split(), found.group(2).split()


def _calls_of_the_lab(tests_yml: str) -> dict:
    """{job of tests.yml that calls install-lab.yml: its text}."""
    jobs = re.split(r"(?m)^(?=  [A-Za-z0-9_-]+:\n)", tests_yml[tests_yml.index("\njobs:\n"):])
    return {j.split(":", 1)[0].strip(): j for j in jobs if "uses: ./.github/workflows/install-lab.yml" in j}


def feed_problems(sources: dict, lab_yml: str, tests_yml: str, never_reused) -> list:
    """What lets a verdict on the data of the day be reused, or a test of the lab run nowhere."""
    fed, kept = _files_of_the_lab(lab_yml)
    found = []
    for name, source in sorted(sources.items()):
        path = "tests/" + name
        if (path in fed) == (path in kept):
            found.append("%s is run by both jobs of the lab or by none" % path)
        if TAKES_THE_STATE_AWAY.search(source) and path not in fed:
            found.append("%s asks the feed of the day and its verdict is reused" % path)
    calls = _calls_of_the_lab(tests_yml)
    feeding = [job for job, text in calls.items() if re.search(r"(?m)^      feed: true$", text)]
    if not feeding:
        found.append("no job of tests.yml runs the files of the data of the day")
    for job in feeding:
        for event, ref in (("push", "refs/heads/main"), ("merge_group", "refs/heads/gh-readonly-queue/main/pr-1")):
            if job not in never_reused(event, ref):
                found.append("%s is reused on %s" % (job, event))
        if "needs.route.outputs.install == 'true'" not in calls[job]:
            found.append("%s does not start in a reused round" % job)
    return found


def _lab_texts() -> "tuple[dict, str, str]":
    sources = {p.name: p.read_text(encoding="utf-8") for p in sorted(TESTS.glob("test_install_lab_*_e2e.py"))}
    return sources, (WORKFLOWS / "install-lab.yml").read_text(encoding="utf-8"), (WORKFLOWS / "tests.yml").read_text(encoding="utf-8")


def test_the_test_that_asks_the_feed_of_the_day_is_never_reused():
    assert feed_problems(*_lab_texts(), ROUND.never_reused) == []


FEED = "test_install_lab_security_state_feed_e2e.py"


@pytest.mark.parametrize("what, says", [
    ("moved back", "asks the feed of the day"),
    ("reused", "is reused on push"),
    ("never started", "does not start in a reused round"),
    ("run by nobody", "by both jobs of the lab or by none"),
])
def test_the_check_of_the_feed_is_red_when_it_breaks(what, says):
    sources, lab_yml, tests_yml = _lab_texts()
    never = ROUND.never_reused
    if what == "moved back":
        sources["test_install_lab_environment_e2e.py"] += '\nenv = {k: v for k, v in e.items() if k != "STEALTHFOX_SECURITY_STATE"}\n'
    elif what == "reused":
        def never(event, ref):
            return ["build", "user-install"]
    elif what == "never started":
        tests_yml = tests_yml.replace("needs.route.outputs.install == 'true'", "false")
    else:
        lab_yml = lab_yml.replace("tests/" + FEED, "")
    assert any(says in problem for problem in feed_problems(sources, lab_yml, tests_yml, never))


# ── the Linux images ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────

class _Built(Exception):
    """Raised in the place of `docker build`, once the context has been read."""


def test_the_context_of_a_linux_image_holds_the_data_of_the_repository(monkeypatch, tmp_path):
    images = _load("linux_images_lab_data", ROOT / "ci" / "linux-images" / "lab.py")
    held = {}

    def build(command, log, env=None):
        context = Path(command[-1])
        held["geoip"] = _sha((context / "data" / "geoip-aio-all.mmdb").read_bytes())
        held["state"] = _sha((context / "data" / "security-state" / "securitystate-result.json").read_bytes())
        held["files"] = [p.name for p in (context / "data" / "security-state" / "security_state").iterdir()]
        raise _Built

    monkeypatch.setattr(images.tempfile, "mkdtemp", lambda: str(tmp_path))
    monkeypatch.setattr(images, "download", lambda *a: None)
    monkeypatch.setattr(images.subprocess, "run", lambda *a, **kw: None)
    monkeypatch.setattr(images, "build_image", build)
    with pytest.raises(_Built):
        images.cell(next(iter(images.cells())), str(tmp_path / "result.json"))
    assert held == {"geoip": GEOIP_SHA, "state": STATE_SHA, "files": ["laboratory.txt"]}


def image_problems(dockerfile: str) -> list:
    """What would let the product in the image take the data of the day: the files not copied, or a variable not set before the fetch."""
    lines = [line for line in dockerfile.splitlines() if not line.lstrip().startswith("#")]
    text = "\n".join(lines).replace("\\\n", " ").splitlines()
    fetch = next(i for i, line in enumerate(text) if "invisible_playwright fetch" in line)
    before = "\n".join(text[:fetch])
    found = []
    if 'COPY ["data/", "${ROOT}/data/"]' not in before:
        found.append("the data is not copied before the fetch")
    for variable, value in (("STEALTHFOX_GEOIP_MMDB", "data/geoip-aio-all.mmdb"), ("STEALTHFOX_SECURITY_STATE", "data/security-state")):
        if not re.search(r'(?m)^ENV (?:.* )?%s="\$\{ROOT\}/%s"' % (variable, value), before):
            found.append("%s is not set before the fetch" % variable)
    return found


def _dockerfile() -> str:
    return (ROOT / "ci" / "linux-images" / "Dockerfile").read_text(encoding="utf-8")


def test_the_product_in_a_linux_image_reads_the_data_of_the_repository():
    assert image_problems(_dockerfile()) == []


@pytest.mark.parametrize("old, new", [
    ('COPY ["data/", "${ROOT}/data/"]', "# no data"),
    ("STEALTHFOX_GEOIP_MMDB=", "ANOTHER="),
    ("STEALTHFOX_SECURITY_STATE=", "ANOTHER="),
])
def test_the_check_of_the_image_is_red_when_it_breaks(old, new):
    text = _dockerfile()
    assert old in text
    assert image_problems(text.replace(old, new, 1))
