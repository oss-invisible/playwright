"""Probe F414, second round (study, never merged): which piece of ours moves the share of first loads that time out.

Every arm opens a new browser for every load. ours: Juggler as shipped. ours-noload: the JugglerFrame actor without its "load"
listener. ours-nonet: the network tap never started. engine-prefs: our binary by Marionette with the prefs ours writes (the baseline
with no Juggler). engine-env: the same plus the environment and the profile files the core gives to ours.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "probe"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "wpt_bank"))

import _dualstack_cells as cells
import _retail_reference as retail
import f414_cold as first
import run as bank
from invisible_core.jar import open_jar

ARMS = ("ours", "ours-noload", "ours-nonet", "engine-prefs", "engine-env")
EDITS = {
    "ours-noload": ("Juggler.js", "          load: {capture: true},\n", ""),
    "ours-nonet": ("NetworkObserver.js", "netTap.start(this._tapClient(), contentTypeNames(), tlsVersionNames(), shadowPath);", "void shadowPath;"),
}
# Variables the display of an arm sets for itself, and those of the process that runs the probe.
NOT_CARRIED = ("DISPLAY", "XAUTHORITY", "PWD", "OLDPWD", "SHLVL", "_")
SHOWN = ("MOZ_", "STEALTHFOX_", "XDG_", "LANG", "LC_", "GTK_", "GDK_", "DBUS_")


def variant(engine: str, arm: str, work: Path) -> str:
    """A copy of the engine directory with one edit in one script of Juggler (a loose file, or a member of an omni.ja); the path of its binary."""
    name, old, new = EDITS[arm]
    binary = Path(engine).resolve()
    target = work / arm
    shutil.copytree(binary.parent, target, symlinks=True)

    def changed(text: str, where: str) -> str:
        if text.count(old) != 1:
            raise SystemExit(f"{arm}: the line to change is there {text.count(old)} times in {where}")
        print(f"{arm}: {where} changed", flush=True)
        return text.replace(old, new)

    loose = [path for path in target.rglob(name) if "juggler" in str(path).lower()]
    if len(loose) == 1:
        text = changed(loose[0].read_text(encoding="utf-8"), str(loose[0].relative_to(target)))
        if loose[0].is_symlink():
            loose[0].unlink()
        loose[0].write_text(text, encoding="utf-8")
        return str(target / binary.name)
    packed = []
    for omni in target.rglob("omni.ja"):
        jar = open_jar(omni)
        packed += [(omni, jar, member) for member in jar.names() if member.endswith("/" + name) and "juggler" in member.lower()]
    if loose or len(packed) != 1:
        raise SystemExit(f"{arm}: {name} found {len(loose)} times loose and {len(packed)} times in omni.ja")
    omni, jar, wanted = packed[0]
    content = {member: jar.read(member) for member in sorted(jar.names())}
    content[wanted] = changed(content[wanted].decode("utf-8"), f"{omni.relative_to(target)}!{wanted}").encode("utf-8")
    with zipfile.ZipFile(omni, "w", zipfile.ZIP_STORED) as out:
        for member, data in content.items():
            out.writestr(member, data)
    return str(target / binary.name)


def browser_of(binary: str) -> int:
    """The pid of the one browser process of `binary` (the one with a profile that is not a content process)."""
    wanted = str(Path(binary).resolve().parent)
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            executable = os.readlink(entry / "exe")
            line = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if executable.startswith(wanted) and b"-contentproc" not in line and b"-profile" in line:
            found.append(int(entry.name))
    if len(found) != 1:
        raise SystemExit(f"browser processes of ours: {found}")
    return found[0]


def what_ours_is_given(trust_model: Path, extra: Path) -> dict:
    """The environment of a launch of ours (only what differs from ours of this process) and, in `extra`, the profile files the core writes."""
    from invisible_playwright import InvisiblePlaywright

    profile = Path(tempfile.mkdtemp(prefix="invpw-given-"))
    try:
        cells.copy_trust_model(trust_model, profile)
        with InvisiblePlaywright(seed=bank.SEED, binary_path=bank.ENGINE, headless=True, profile_dir=profile, timezone=bank.ZONE, locale=bank.LANGUAGE):
            pid = browser_of(bank.ENGINE)
            environ = dict(entry.split("=", 1) for entry in Path(f"/proc/{pid}/environ").read_bytes().decode("utf-8", "replace").split("\0") if "=" in entry)
            argv = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace").split("\0")
            print("argv of ours:", [a for a in argv if a], flush=True)
            for name in ("persona.json", "security_state"):
                source = profile / name
                if source.is_dir():
                    shutil.copytree(source, extra / name)
                elif source.exists():
                    shutil.copyfile(source, extra / name)
            print("profile files carried:", sorted(p.name for p in extra.iterdir()), flush=True)
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    changed = {k: v for k, v in environ.items() if os.environ.get(k) != v and k not in NOT_CARRIED}
    removed = [k for k in os.environ if k not in environ and k not in NOT_CARRIED]
    for name in sorted(changed):
        print("env", name, "=", changed[name] if name.startswith(SHOWN) else "(not shown)", flush=True)
    print("env removed:", sorted(removed), flush=True)
    return {"changed": changed, "removed": removed}


@contextlib.contextmanager
def marionette_as_given(executable: str, prefs: dict, given: dict, extra: Path, dpr: float, trust_model: Path):
    before_env = dict(os.environ)
    before_copy = cells.copy_trust_model

    def copy(model: Path, profile: Path) -> Path:
        before_copy(model, profile)
        shutil.copytree(extra, profile, dirs_exist_ok=True)
        return profile

    os.environ.update(given["changed"])
    for name in given["removed"]:
        os.environ.pop(name, None)
    cells.copy_trust_model = copy
    context = first.marionette(executable, prefs, dpr, trust_model)
    try:
        go = context.__enter__()
    finally:
        cells.copy_trust_model = before_copy
        os.environ.clear()
        os.environ.update(before_env)
    try:
        yield go
    finally:
        context.__exit__(None, None, None)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wpt", required=True, type=Path)
    parser.add_argument("--venv", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--shard", required=True, type=int)
    parser.add_argument("--reps", type=int, default=20)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="invpw-f414-"))
    reports, extra = work / "reports", work / "extra"
    reports.mkdir()
    extra.mkdir()
    trust_model = work / "trust"
    cells.prepare_trust_model(retail.retail_executable(), str(args.wpt / "tools" / "certs" / "cacert.pem"), trust_model)
    totals: dict = collections.defaultdict(collections.Counter)
    engine = bank.ENGINE
    engines = {arm: variant(engine, arm, work) for arm in EDITS}
    with bank.server(args.wpt.resolve(), args.venv, reports, args.out / "server.log"), open(args.out / "cold.jsonl", "w", encoding="utf-8") as lines:
        from invisible_playwright import InvisiblePlaywright

        with InvisiblePlaywright(seed=bank.SEED, binary_path=engine, headless=True, timezone=bank.ZONE, locale=bank.LANGUAGE) as browser:
            dpr = browser.new_page().evaluate("devicePixelRatio")
        prefs = first.our_prefs(trust_model)
        given = what_ours_is_given(trust_model, extra)

        @contextlib.contextmanager
        def ours_of(binary: str):
            bank.ENGINE = binary
            try:
                with bank.ours(trust_model, dpr) as go:
                    yield go
            finally:
                bank.ENGINE = engine

        launchers = {
            "ours": lambda: ours_of(engine),
            "ours-noload": lambda: ours_of(engines["ours-noload"]),
            "ours-nonet": lambda: ours_of(engines["ours-nonet"]),
            "engine-prefs": lambda: first.marionette(engine, prefs, dpr, trust_model),
            "engine-env": lambda: marionette_as_given(engine, prefs, given, extra, dpr, trust_model),
        }
        for rep in range(args.reps):
            turn = (rep + args.shard) % len(ARMS)
            for arm in ARMS[turn:] + ARMS[:turn]:
                started = time.monotonic()
                try:
                    with launchers[arm]() as go:
                        row = first.once(go, reports)
                except Exception as failure:  # noqa: BLE001  the failure of one launch is its outcome
                    row = {"outcome": f"{type(failure).__name__}: {str(failure)[:300]}"}
                lines.write(json.dumps({"mode": "cold", "arm": arm, "rep": rep, "seconds": round(time.monotonic() - started, 2), **row}) + "\n")
                lines.flush()
                totals[arm][first.label(row)] += 1
    for arm, counted in sorted(totals.items()):
        print(arm, dict(counted), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
