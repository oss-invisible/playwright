"""Probe (branch only, never merged): the engine of one build run of the series, waited for, downloaded, checked against the digest of the artifact, sealed
with the core of each python given, and named for the steps that follow.

    python probe/arms/engine.py <LABEL> <build run> <CORE>=<python that has that core> [...]

It writes FF_<LABEL>, SEAL_<LABEL>_<CORE> and PY_<CORE>.
"""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

REPO = "oss-invisible/firefox_antidetect_patch"
ARTIFACTS = {"linux": ("linux-x86_64", "asset-linux-x86_64", "libxul.so"), "win32": ("win-x86_64", "asset-win-x86_64", "xul.dll")}


def api(*args):
    return subprocess.run(["gh", "api", *args], check=True, capture_output=True, text=True).stdout


def artifact(run, name):
    """The id of the artifact, waited for while the run that builds it is not over."""
    until = time.monotonic() + 85 * 60
    while True:
        over = api("repos/%s/actions/runs/%d" % (REPO, run), "--jq", ".status").strip() == "completed"
        ids = api("repos/%s/actions/runs/%d/artifacts?per_page=100" % (REPO, run), "--paginate", "--jq", '.artifacts[] | select(.name == "%s") | .id' % name).split()
        if len(ids) == 1:
            return ids[0]
        if ids or over or time.monotonic() > until:
            raise SystemExit("FAIL artifacts %s of run %d (over: %s): %r" % (name, run, over, ids))
        print("waiting for %s of run %d" % (name, run), flush=True)
        time.sleep(60)


def main(label, run, pythons):
    system, name, lib = ARTIFACTS[sys.platform]
    root = Path(os.environ["RUNNER_TEMP"].replace("\\", "/")) / ("engine-" + label)
    (root / "art").mkdir(parents=True)
    number = artifact(run, name)
    info = json.loads(api("repos/%s/actions/artifacts/%s" % (REPO, number)))
    archive = root / "asset.zip"
    with open(archive, "wb") as out:
        subprocess.run(["gh", "api", "repos/%s/actions/artifacts/%s/zip" % (REPO, number)], check=True, stdout=out)
    digest = hashlib.sha256()
    with open(archive, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    if "sha256:" + digest.hexdigest() != info["digest"]:
        raise SystemExit("FAIL artifact %s: sha256 %s, the artifact says %s" % (number, digest.hexdigest(), info["digest"]))
    with zipfile.ZipFile(archive) as z:
        z.extractall(root / "art")
    found = list((root / "art").rglob("firefox-*-stealth-%s.*" % system))
    if len(found) != 1:
        raise SystemExit("FAIL engine archives in the artifact: %r" % [p.name for p in found])
    ff = root / "ff"
    if found[0].name.endswith(".zip"):
        with zipfile.ZipFile(found[0]) as z:
            z.extractall(ff)
    else:
        with tarfile.open(found[0]) as tar:
            try:
                tar.extractall(ff, filter="tar")
            except TypeError:
                tar.extractall(ff)
    exe = ff / ("firefox.exe" if sys.platform == "win32" else "firefox")
    if not exe.is_file():
        raise SystemExit("FAIL no %s in %s: %r" % (exe.name, found[0].name, sorted(p.name for p in ff.iterdir())[:20]))
    exe.chmod(0o755)
    env = dict(os.environ, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    values = [("FF_" + label, exe.as_posix())]
    for core, python in pythons:
        seal = root / ("seal-%s.json" % core)
        subprocess.run([python, "-m", "invisible_core", "seal", "--binary", str(exe), "--tag", "firefox-80", "-o", str(seal)], check=True, env=env)
        values += [("SEAL_%s_%s" % (label, core), seal.as_posix()), ("PY_" + core, Path(python).as_posix())]
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as out:
        for key, value in values:
            out.write("%s=%s\n" % (key, value))
    print("engine %s of run %d: %s, %s; F504 in %s: %s" % (label, run, found[0].name, info["digest"], lib, b"face from file:" in (ff / lib).read_bytes()))


main(sys.argv[1], int(sys.argv[2]), [arg.split("=", 1) for arg in sys.argv[3:]])
