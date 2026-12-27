"""A Linux image of the census is built at test time and its packages come from public mirrors: dnf leaves a slow mirror, apt asks
again for a file whose connection was dropped, and what the build printed
stays on disk when the step that runs it is cut."""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent / "ci" / "linux-images"
_SPEC = importlib.util.spec_from_file_location("linux_images_lab_mirrors", HERE / "lab.py")
lab = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lab)


def test_dnf_leaves_a_slow_mirror_before_it_installs_anything():
    text = (HERE / "Dockerfile").read_text(encoding="utf-8")
    runs = [line for line in text.splitlines() if line.startswith("RUN ")]
    first = runs[0]
    assert first.startswith("RUN if [ -f /etc/dnf/dnf.conf ]; then "), first
    assert ">> /etc/dnf/dnf.conf" in first
    # dnf's own floor is 1000 bytes a second
    assert int(re.search(r"minrate=(\d+)", first).group(1)) >= 100_000
    assert 1 <= int(re.search(r"timeout=(\d+)", first).group(1)) <= 30
    assert runs[2:4] == ['RUN eval "$SETUP"', 'RUN eval "$DEPS"']


def test_apt_asks_again_for_a_file_whose_connection_was_dropped():
    text = (HERE / "Dockerfile").read_text(encoding="utf-8")
    second = [line for line in text.splitlines() if line.startswith("RUN ")][1]
    assert second.startswith("RUN if [ -d /etc/apt/apt.conf.d ]; then "), second
    assert "> /etc/apt/apt.conf.d/" in second
    # the apt of Debian 11 asks once: one dropped connection ends the whole install
    assert int(re.search(r'Acquire::Retries "(\d+)"', second).group(1)) >= 3
    assert 1 <= int(re.search(r'Acquire::http::Timeout "(\d+)"', second).group(1)) <= 60


def test_the_build_log_is_in_the_folder_the_e2e_jobs_upload(monkeypatch, tmp_path):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    assert Path(lab.build_log_path("a.deps", "x/result.json")) == tmp_path / "invpw-evidence" / "linux-images" / "a.deps.build.log"
    monkeypatch.delenv("RUNNER_TEMP")
    assert Path(lab.build_log_path("a.deps", str(tmp_path / "result.json"))) == tmp_path / "a.deps.build.log"


def test_each_line_of_the_build_is_on_disk_while_the_build_still_runs(tmp_path):
    log = tmp_path / "evidence" / "build.log"
    # the child ends with 0 only once it reads its own first line back from the log
    child = (
        "import pathlib, sys, time\n"
        "print('step one', flush=True)\n"
        "for _ in range(600):\n"
        "    if 'step one' in pathlib.Path(sys.argv[1]).read_text(encoding='utf-8'):\n"
        "        sys.exit(0)\n"
        "    time.sleep(0.05)\n"
        "sys.exit(3)\n"
    )
    lab.build_image([sys.executable, "-c", child, str(log)], str(log))
    assert "step one" in log.read_text(encoding="utf-8")


def test_a_build_that_fails_is_an_error_and_keeps_what_it_printed(tmp_path):
    log = tmp_path / "build.log"
    with pytest.raises(lab.subprocess.CalledProcessError):
        lab.build_image([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(1)"], str(log))
    assert {"out", "err"} <= set(log.read_text(encoding="utf-8").split())


def test_the_cell_builds_its_image_through_the_log():
    source = (HERE / "lab.py").read_text(encoding="utf-8")
    assert "build_image(build + [context], build_log_path(cell_id, out)" in source
    assert "subprocess.run(build" not in source
