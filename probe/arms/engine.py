"""Probe (branch only, never merged): the engine of one build run of the series, downloaded, checked against the digest of the artifact, sealed, and named for the steps that follow."""
import hashlib
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

REPO = "oss-invisible/firefox_antidetect_patch"
RUN = 52036423928
ARTIFACTS = {"linux": ("linux-x86_64", 17948054447), "win32": ("win-x86_64", 17949386049)}


def main():
    system, artifact = ARTIFACTS[sys.platform]
    root = Path(os.environ["RUNNER_TEMP"].replace("\\", "/")) / "engine"
    (root / "art").mkdir(parents=True)
    info = json.loads(subprocess.run(["gh", "api", "repos/%s/actions/artifacts/%d" % (REPO, artifact)], check=True, capture_output=True, text=True).stdout)
    if info["workflow_run"]["id"] != RUN:
        raise SystemExit("FAIL artifact %d is of run %s, not %d" % (artifact, info["workflow_run"]["id"], RUN))
    archive = root / "asset.zip"
    with open(archive, "wb") as out:
        subprocess.run(["gh", "api", "repos/%s/actions/artifacts/%d/zip" % (REPO, artifact)], check=True, stdout=out)
    digest = hashlib.sha256()
    with open(archive, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    if "sha256:" + digest.hexdigest() != info["digest"]:
        raise SystemExit("FAIL artifact %d: sha256 %s, the artifact says %s" % (artifact, digest.hexdigest(), info["digest"]))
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
    seal = root / "seal.json"
    env = dict(os.environ, INVISIBLE_CORE_AUTOFIX="off", INVISIBLE_CORE_PIN="allow")
    subprocess.run([sys.executable, "-m", "invisible_core", "seal", "--binary", str(exe), "--tag", "firefox-80", "-o", str(seal)], check=True, env=env)
    with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as out:
        for name, value in (("FF", exe.as_posix()), ("INVPW_BINARY_PATH", exe.as_posix()), ("INVISIBLE_SEAL_FILE", seal.as_posix()),
                            ("INVISIBLE_CORE_AUTOFIX", "off"), ("INVISIBLE_CORE_PIN", "allow")):
            out.write("%s=%s\n" % (name, value))
    print("engine of run %d: %s, %s, sha256 %s" % (RUN, found[0].name, info["digest"], digest.hexdigest()[:12]))


main()
