"""``RUNNER_NAMES`` of the Windows lab (``_dualstack_lab``) is the list the rule gives from the names the diagnostic run 49792315354 saw, and the script that makes the extract of such a run is executed here.

The data is ``tests/data/dualstack_runner_names/run-49792315354.json``, made by ``scripts/dualstack_runner_names.py`` from the artifacts of the three Windows jobs of that run: for each job the names ``firefox.exe`` asked and the
names the other processes asked. The rule (the module of the script, ``kept``): the names the other processes asked, minus the lab's zone, minus the names ``firefox.exe`` also asks, minus the local names.

* (i) no name ``firefox.exe`` asked is covered by an entry of ``RUNNER_NAMES`` (an exact name, or a name under a suffix): a browser name must reach the lab's DNS;
* (ii) every name the rule keeps is covered: the runner's own services keep their resolvers, or the job loses its agent;
* (iii) every entry covers at least one name the rule keeps: a list does not grow by hand;
* (iv) the wildcard GitHub declares needed for essential operations is covered whole, not only the names of it the run happened to see.
The script is run on a small folder of artifacts made here (no pid, no process name, no path in what it writes), and the lab's rule for the exceptions is checked with the real list.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "scripts"))

import _dualstack_lab as lab  # noqa: E402
import _dualstack_services as services  # noqa: E402
import dualstack_runner_names as names  # noqa: E402

pytestmark = pytest.mark.unit

DATA = HERE / "data" / "dualstack_runner_names" / "run-49792315354.json"


def data() -> Dict[str, Any]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def covered(name: str) -> List[str]:
    return [entry for entry in lab.RUNNER_NAMES if names.covers(entry, name)]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the list against the data

def test_the_extract_is_the_three_windows_jobs_of_the_run_with_names_only() -> None:
    said = data()
    assert said["run"] == "49792315354" and sorted(said["jobs"]) == ["windows-1", "windows-2", "windows-3"]
    assert all(sorted(job) == ["firefox", "others"] and job["firefox"] and job["others"] for job in said["jobs"].values())
    text = DATA.read_text(encoding="utf-8")
    assert "pids" not in text and "\\\\" not in text and ":/" not in text, "the extract carries names, no process id and no path of a machine"


def test_no_name_firefox_asked_is_covered_by_the_runner_names() -> None:
    wrong = {name: covered(name) for name in names.firefox_names(data()) if covered(name)}
    assert not wrong, "a name of the browser would keep the resolvers of the runner and leave the lab: %s" % wrong


def test_every_name_the_rule_keeps_is_covered_by_the_runner_names() -> None:
    kept = names.kept(data(), services.build_zone())
    assert kept, "the rule keeps the names of the runner's services"
    missing = [name for name in kept if not covered(name)]
    assert not missing, "names the runner's own processes asked, and no entry of RUNNER_NAMES stands for them: %s" % missing


def test_every_name_of_the_wildcard_github_declares_essential_is_covered() -> None:
    """``*.actions.githubusercontent.com``: https://docs.github.com/en/actions/reference/runners/self-hosted-runners#accessible-domains-by-function. The run saw one name of it (``results-receiver``);
    the runner asks others later (``run-actions-*``, ``broker``, ``vstoken``), and a job that cannot resolve them is cancelled."""
    under = ["%s.actions.githubusercontent.com" % label for label in ("results-receiver", "run-actions-1-azure-eastus", "broker", "vstoken", "pipelinesghubeus6")]
    missing = [name for name in under if not covered(name)]
    assert not missing, "names of the wildcard GitHub declares essential that would go to the lab's DNS: %s" % missing


def test_every_entry_of_the_runner_names_covers_a_name_the_rule_keeps() -> None:
    kept = names.kept(data(), services.build_zone())
    useless = [entry for entry in lab.RUNNER_NAMES if not any(names.covers(entry, name) for name in kept)]
    assert not useless, "entries that stand for no name the diagnostic run saw: %s" % useless
    assert len(set(lab.RUNNER_NAMES)) == len(lab.RUNNER_NAMES), "an entry twice"
    assert all(entry == entry.lower() and not entry.endswith(".") for entry in lab.RUNNER_NAMES)


def test_a_name_that_is_local_or_the_labs_or_the_browsers_is_not_kept() -> None:
    kept = names.kept(data(), services.build_zone())
    assert not [n for n in kept if names.is_local(n)], "the name of the machine, wpad, ..localmachine and the reverse names are not names of a service"
    assert not set(kept) & set(services.build_zone()), "a name of the lab's zone is answered by the lab's DNS"
    assert not set(kept) & set(names.firefox_names(data())), "archive.mozilla.org, github.com and release-assets.githubusercontent.com are asked by the browser too"
    for local in ("..localmachine", "wpad", "runnervm7itno", "7.8.a.b.f.0.e.9.3.6.5.0.e.3.2.f.0.0.0.0.0.0.0.0.0.0.0.0.0.8.e.f.ip6.arpa"):
        assert names.is_local(local), local
    assert not names.is_local("time.windows.com")


def test_a_suffix_covers_the_names_under_it_and_an_exact_name_only_itself() -> None:
    assert names.covers(".githubapp.com", "hosted-compute-watchdog-prod-iad-01.githubapp.com")
    assert not names.covers(".githubapp.com", "githubapp.com") and not names.covers(".githubapp.com", "evilgithubapp.com")
    assert names.covers("pypi.org", "pypi.org") and not names.covers("pypi.org", "files.pypi.org") and not names.covers("pypi.org", "xpypi.org")
    assert names.covers("PyPI.org.", "pypi.org")


def test_the_lab_sends_exactly_the_runner_names_to_the_resolvers_of_the_runner(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the real list, ``WindowsLab._nrpt`` adds the rule for "." and one rule whose namespaces are exactly ``RUNNER_NAMES``, to the resolvers read before the rule."""
    scripts: List[str] = []

    def recorded(script: str, check: bool = True, timeout: float = 180.0) -> "subprocess.CompletedProcess[str]":
        scripts.append(script)
        if "Get-DnsClientServerAddress" in script:
            return subprocess.CompletedProcess([script], 0, '["10.1.0.2"]\n', "")
        return subprocess.CompletedProcess([script], 0, ("rule-1\n" if "-Namespace '.'" in script else "rule-2\n") if "Add-DnsClientNrptRule" in script else "", "")

    monkeypatch.setattr(lab, "powershell", recorded)
    windows = lab.WindowsLab()
    windows._nrpt()
    exception = next(s for s in scripts if "Add-DnsClientNrptRule" in s and "-Namespace '.'" not in s)
    assert "-Namespace %s " % ",".join("'%s'" % n for n in lab.RUNNER_NAMES) in exception and "-NameServers '10.1.0.2'" in exception, exception
    assert windows.nrpt_exceptions == "rule-2"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the script

def artifact(root: Path, label: str, run: str, browser: List[str], runner: List[str]) -> Path:
    """An artifact of a job as the Windows job uploads it: ``runner-names.json`` with its pids, its process names and its counts, and a ``providers.txt`` the script does not read."""
    folder = root / ("runner-names-%s-%s-1" % (label, run))
    folder.mkdir(parents=True)
    rows = lambda items, process: [{"name": n, "process": process, "pids": [4242, 7], "count": 3} for n in items]      # noqa: E731
    (folder / "runner-names.json").write_text(json.dumps({"browser": rows(browser, "firefox.exe"), "runner": rows(runner, "svchost.exe"), "queries": 9, "runner_names": runner}), encoding="utf-8")
    (folder / "providers.txt").write_text("{1C95126E} 0xFF\n", encoding="utf-8")
    return folder


def test_the_script_writes_the_names_of_each_job_and_nothing_else(tmp_path: Path) -> None:
    root = tmp_path / "names"
    artifact(root, "windows-2", "777", ["Dual.TEST.", "archive.mozilla.org"], ["time.example", "wpad", "archive.mozilla.org"])
    artifact(root, "windows-1", "777", ["dual.test"], ["svc.example", "time.example"])
    out = tmp_path / "out" / "run-777.json"
    done = subprocess.run([sys.executable, str(HERE.parent / "scripts" / "dualstack_runner_names.py"), str(root), "--output", str(out)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    said = json.loads(out.read_text(encoding="utf-8"))
    assert said["run"] == "777"
    assert said["jobs"] == {"windows-1": {"firefox": ["dual.test"], "others": ["svc.example", "time.example"]},
                            "windows-2": {"firefox": ["archive.mozilla.org", "dual.test"], "others": ["archive.mozilla.org", "time.example", "wpad"]}}, "names normalized and sorted, by job"
    text = out.read_text(encoding="utf-8")
    kept_jobs = json.dumps(said["jobs"])
    assert "4242" not in text and "svchost" not in kept_jobs and "firefox.exe" not in kept_jobs and str(tmp_path) not in text and "providers" not in text, "no pid, process name or path"
    assert sorted(said) == ["jobs", "run", "source"]
    assert names.kept(said, ["dual.test"]) == ["svc.example", "time.example"], "the rule on this extract: archive.mozilla.org is asked by the browser, wpad is local"


def test_a_folder_that_is_one_artifact_is_read_like_a_folder_of_them(tmp_path: Path) -> None:
    one = artifact(tmp_path, "windows-3", "55", ["a.test"], ["b.test"])
    assert names.extract(names.job_folders([one]))["jobs"] == {"windows-3": {"firefox": ["a.test"], "others": ["b.test"]}}


def test_artifacts_of_two_runs_a_job_twice_or_no_artifact_at_all_are_refused(tmp_path: Path) -> None:
    mixed = tmp_path / "mixed"
    artifact(mixed, "windows-1", "1", [], ["a.test"])
    artifact(mixed, "windows-2", "2", [], ["a.test"])
    with pytest.raises(SystemExit, match="2 runs"):
        names.extract(names.job_folders([mixed]))
    twice = tmp_path / "twice"
    first = artifact(twice, "windows-1", "1", [], ["a.test"])
    second = twice / "runner-names-windows-1-1-2"
    second.mkdir()
    (second / "runner-names.json").write_text((first / "runner-names.json").read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(SystemExit, match="two folders"):
        names.extract(names.job_folders([twice]))
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="no folder"):
        names.job_folders([empty])
    stray = tmp_path / "stray" / "names"
    stray.mkdir(parents=True)
    (stray / "runner-names.json").write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="no artifact of a job"):
        names.extract([stray])
