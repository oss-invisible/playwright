"""Canvas text on a machine with more than one GPU: official Firefox, accelerated canvas as built against off, NVIDIA against Intel, scale 1.0 and 1.25.

    python scripts/text_matrix/gpus.py --retail <folder of firefox.exe> --out <results folder> [--reference <folder of retail-s*-l1.json.gz>]
    python scripts/text_matrix/gpus.py --report <one results folder> [--reference <folder>]      # only redoes the analysis, no browser

Eight readings, one after the other; a small Firefox window opens and closes by itself. No key and no mouse input is sent. Each reading is two launches:
the first opens the page from the command line, with no automation protocol (with Marionette on, the page of the command line does not open); the second,
on the same prefs and the same exe, reads about:support over Marionette. A reading is given up on when the page stops making progress: PAGE_SECONDS for the
browser to ask for the page, BEAT_SECONDS from one beat of the page to the next; the line says where it had got to. CAP_SECONDS is the cap of the whole run,
and two readings in a row with no result stop it.

The browser is a copy of the given folder, without its updater, in one temporary folder; every profile is inside it. At the end the folder is deleted, and so
are the HKCU values and Start Menu shortcuts that name it. A run that was killed is cleaned by the next one with the same --out (last-work.txt holds its
folder). Results: <out>/<time>/.
"""
from __future__ import annotations

import argparse
import ctypes
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from ctypes import wintypes
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import capture  # noqa: E402
import compare  # noqa: E402
import marionette  # noqa: E402
import matrix  # noqa: E402

VERSION = "162.0.2"
SCALES = ("1.0", "1.25")
GPUS = {2: "nvidia", 1: "intel"}  # Windows graphics preference of one exe: 2 high performance, 1 power saving
BRANCHES = {"asis": {}, "off": {"gfx.canvas.accelerated": False}}
CAP_SECONDS = 20 * 60
GPUPREF = r"Software\Microsoft\DirectX\UserGpuPreferences"
SWEPT = ((r"Software\Microsoft\Windows\CurrentVersion\Run", False), (r"Software\Mozilla\Firefox", True),
         (r"Software\Classes\AppUserModelId", True), (GPUPREF, False))
PREFS = {
    **capture.PREFS,
    "browser.startup.page": 0,
    "browser.startup.homepage": "about:blank",
    "startup.homepage_welcome_url": "",
    "startup.homepage_override_url": "",
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    "app.update.auto": False,
    "app.update.checkInstallTime": False,
    "browser.tabs.warnOnClose": False,
    "widget.windows.window_occlusion_tracking.enabled": False,
    "toolkit.winRegisterApplicationRestart": False,
    "datareporting.healthreport.uploadEnabled": False,
    "app.normandy.enabled": False,
    "app.shield.optoutstudies.enabled": False,
    "termsofuse.bypassNotification": True,
    "browser.preonboarding.enabled": False,
}
XULSTORE = {"chrome://browser/content/browser.xhtml": {"main-window": {
    "screenX": "20", "screenY": "20", "width": "600", "height": "450", "sizemode": "normal"}}}
RENDERER_JS = ("(() => { try { const c = document.createElementNS('http://www.w3.org/1999/xhtml', 'canvas'); const gl = c.getContext('webgl'); "
               "const e = gl.getExtension('WEBGL_debug_renderer_info'); return gl.getParameter(e ? e.UNMASKED_RENDERER_WEBGL : gl.RENDERER); } "
               "catch (err) { return 'error: ' + err; } })()")


def support_script() -> str:
    mark = "resolve({graphics: snapshot.graphics,"
    assert mark in capture.ABOUT_SUPPORT
    return capture.ABOUT_SUPPORT.replace(mark, "resolve({renderer: %s, graphics: snapshot.graphics," % RENDERER_JS)


# ---- the drawings ----

def accelerable(s: dict) -> bool:
    """DrawTargetWebgl takes a canvas only from 16 px of side and 128x128 px of area."""
    return min(s["w"], s["h"]) >= 16 and s["w"] * s["h"] >= 128 * 128


def specs() -> list:
    """The matrix of the CI run, plus every canvas drawing too small to be accelerated again in a canvas of a site's default size (id + .big)."""
    plain = matrix.drawings()
    big = [dict(s, id=s["id"] + ".big", w=max(s["w"], 300), h=max(s["h"], 150)) for s in plain
           if s["kind"] in ("canvas", "worker") and not accelerable(s)]
    return plain + big + matrix.metrics_only()


def body() -> bytes:
    spec = json.dumps(specs(), ensure_ascii=False).replace("</", "<\\/")
    script = (HERE / "page.js").read_text(encoding="utf-8")
    return ('<!doctype html><meta charset="utf-8"><title>text matrix</title><body>'
            '<script type="application/json" id="spec">%s</script><script>%s</script>' % (spec, script)).encode("utf-8")


# ---- processes: one job object per launch, the whole tree dies with it ----

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")
kernel32.CreateJobObjectW.restype = wintypes.HANDLE
kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
kernel32.QueryInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p]
kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]
CREATE_SUSPENDED = 0x4


class BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class ExtendedLimits(ctypes.Structure):
    _fields_ = [("Basic", BasicLimits), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


class Accounting(ctypes.Structure):
    _fields_ = [("times", ctypes.c_int64 * 4), ("PageFaults", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD), ("TotalTerminated", wintypes.DWORD)]


class Job:
    """A process tree that dies when the job is killed or closed (KILL_ON_JOB_CLOSE, so also if this script is stopped)."""

    def __init__(self):
        self.handle = kernel32.CreateJobObjectW(None, None)
        assert self.handle, ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.Basic.LimitFlags = 0x2000
        assert kernel32.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)), ctypes.WinError(ctypes.get_last_error())

    def start(self, argv: list, env: dict) -> None:
        startup = subprocess.STARTUPINFO()
        startup.dwFlags = subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 4  # SW_SHOWNOACTIVATE, as far as Firefox honours it
        self.process = subprocess.Popen(argv, env=env, creationflags=CREATE_SUSPENDED, startupinfo=startup)
        handle = int(self.process._handle)
        if not kernel32.AssignProcessToJobObject(self.handle, handle):
            self.process.kill()
            raise ctypes.WinError(ctypes.get_last_error())
        ntdll.NtResumeProcess(handle)

    def alive(self) -> bool:
        return self.process.poll() is None

    def close(self) -> int:
        """Kills the tree and returns how many of its processes are still alive (0 when clean)."""
        kernel32.TerminateJobObject(self.handle, 1)
        account = Accounting()
        for _ in range(100):
            kernel32.QueryInformationJobObject(self.handle, 1, ctypes.byref(account), ctypes.sizeof(account), None)
            if not account.ActiveProcesses:
                break
            time.sleep(0.1)
        left = account.ActiveProcesses
        kernel32.CloseHandle(self.handle)
        return left


def close(job: Job, what: str) -> None:
    left = job.close()
    if left:
        raise SystemExit("%s: %d processes still alive after the kill, stopping" % (what, left))


# ---- what the run changes, and how it is put back ----

def sweep_registry(needle: str) -> list:
    """Deletes the HKCU values that name the temporary copy (``needle`` is its unique folder name). Returns what it deleted."""
    removed = []
    needle = needle.lower()

    def walk(path, recurse):
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE)
        except OSError:
            return
        with key:
            subkeys, values, _ = winreg.QueryInfoKey(key)
            hits = []
            for i in range(values):
                name, data, _ = winreg.EnumValue(key, i)
                if needle in name.lower() or needle in str(data).lower():
                    hits.append(name)
            for name in hits:
                winreg.DeleteValue(key, name)
                removed.append(path + " : " + name.rsplit("\\", 1)[-1])
            names = [winreg.EnumKey(key, i) for i in range(subkeys)] if recurse else []
        for name in names:
            walk(path + "\\" + name, True)

    for path, recurse in SWEPT:
        walk(path, recurse)
    return removed


def set_gpu_preference(exe: str, preference: int) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, GPUPREF, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, exe, 0, winreg.REG_SZ, "GpuPreference=%d;" % preference)


def start_menu_links() -> set:
    return set((Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs").rglob("*.lnk"))


def sweep_links(before: set, needle: str) -> list:
    removed = []
    for link in start_menu_links() - before:
        data = link.read_bytes().lower()
        if needle.lower().encode() in data or needle.lower().encode("utf-16-le") in data:
            link.unlink()
            removed.append(link.name)
    return removed


def ini_hashes() -> dict:
    root = Path(os.environ["APPDATA"]) / "Mozilla" / "Firefox"
    return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() if (root / name).is_file() else None
            for name in ("profiles.ini", "installs.ini")}


def program_data() -> set:
    """Names under ProgramData/Mozilla*: Firefox may keep a file per install path there. Only listed, never deleted."""
    root = Path(os.environ["ProgramData"])
    out = set()
    for top in root.glob("Mozilla*"):
        try:
            out.update(str(p.relative_to(root)) for p in top.rglob("*"))
        except OSError:
            out.add(top.name + " (not readable)")
    return out


def delete_folder(folder: Path) -> bool:
    for _ in range(20):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            break
        time.sleep(0.5)
    return not folder.exists()


def clean_killed_run(last: Path, say) -> None:
    if not last.is_file():
        return
    work = Path(last.read_text(encoding="utf-8").strip())
    if work.name.startswith("text-gpus-"):
        say("an earlier run did not finish: folder %s, registry values removed: %s" % (
            "deleted" if delete_folder(work) else "STILL THERE", sweep_registry(work.name) or "none"))
    last.unlink()


def check_retail(folder: Path) -> dict:
    app = capture.application(folder)
    assert app["version"] == VERSION, "expected retail %s, found %s" % (VERSION, app["version"])
    assert not (folder / "distribution" / "policies.json").exists(), "a retail with policies is not a user's Firefox"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            winreg.CloseKey(winreg.OpenKey(root, r"Software\Policies\Mozilla\Firefox"))
        except OSError:
            continue
        raise AssertionError("Firefox policies in the registry: not a user's Firefox")
    return app


# ---- the launches ----

def profile_of(folder: Path, prefs: dict) -> Path:
    folder.mkdir()
    (folder / "user.js").write_text("".join("user_pref(%s, %s);\n" % (json.dumps(k), json.dumps(v)) for k, v in prefs.items()), encoding="utf-8")
    (folder / "xulstore.json").write_text(json.dumps(XULSTORE), encoding="utf-8")
    return folder


def environment() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("MOZ_")}
    env["MOZ_CRASHREPORTER_DISABLE"] = "1"
    return env


def read_page(exe: Path, work: Path, number: int, prefs: dict, page: bytes, deadline: float) -> tuple:
    """(reading or None, why there is none, the beats). No automation protocol: the page comes from the command line."""
    profile = profile_of(work / ("p-%d" % number), prefs)
    served = capture.Served(page)
    job = Job()
    try:
        job.start([str(exe), "-no-remote", "-wait-for-browser", "-profile", str(profile), served.url + "?retail=1"], environment())
        why = served.wait(capture.PAGE_SECONDS, capture.BEAT_SECONDS, alive=job.alive, deadline=deadline)
    finally:
        close(job, "reading %d" % number)
        served.close()
        shutil.rmtree(profile, ignore_errors=True)
    if why:
        return None, why, served.beats
    try:
        return served.result(), "", served.beats
    except (SystemExit, ValueError, KeyError) as error:
        return None, str(error), served.beats


def read_support(exe: Path, work: Path, number: int, prefs: dict) -> dict:
    """A second launch on the same prefs, with Marionette: the renderer and what about:support says of the graphics."""
    port = capture.free_port()
    profile = profile_of(work / ("a-%d" % number), {**prefs, "marionette.port": port, "remote.prefs.recommended": False})
    job = Job()
    try:
        job.start([str(exe), "-no-remote", "-wait-for-browser", "-profile", str(profile), "-marionette", "-remote-allow-system-access"],
                  {**environment(), "MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"})
        client = marionette.Marionette(port, timeout=capture.PAGE_SECONDS)
        try:
            client.sock.settimeout(capture.PAGE_SECONDS)
            return client.chrome(support_script())
        finally:
            client.close()
    except (OSError, RuntimeError, ValueError) as error:
        return {"error": "%s: %s" % (type(error).__name__, error)}
    finally:
        close(job, "about:support %d" % number)
        shutil.rmtree(profile, ignore_errors=True)


def launch(exe: Path, work: Path, number: int, gpu: int, branch: str, scale: str, page: bytes, base: dict, out: Path, deadline: float, say) -> bool:
    label = "%s %s scale %s" % (GPUS[gpu], branch, scale)
    prefs = {**PREFS, **BRANCHES[branch], "layout.css.devPixelsPerPx": scale}
    set_gpu_preference(str(exe), gpu)
    began = time.monotonic()
    say("%s: started" % label)
    read, why, beats = read_page(exe, work, number, prefs, page, deadline)
    if read is None:
        say("%s: NO READING: %s" % (label, why))
        say("  beats: %s" % (" | ".join(beats) or "none"))
        return False
    paged = time.monotonic() - began
    state = read_support(exe, work, number, prefs)
    meta = {**base, "scale": scale, "launch": 1, "branch": branch, "gpu_preference": gpu, "about_support": state, "beats": beats}
    capture.keep(out / GPUS[gpu] / branch, "retail-s%s-l1" % scale, read, meta)
    graphics = state.get("graphics", {})
    features = {f.get("name"): f.get("status") for f in graphics.get("featureLog", {}).get("features", [])}
    errors = sum("err" in item for item in read["items"].values())
    say("%s: page %.0f s, about:support %.0f s; %d items, %d with an error; %d beats; renderer %s; accelerated canvas %s; webrender %s; "
        "pref gfx.canvas.accelerated %s %s" % (label, paged, time.monotonic() - began - paged, len(read["items"]), errors, len(beats),
                                               state.get("renderer"), features.get("ACCELERATED_CANVAS2D"), features.get("WEBRENDER"),
                                               state.get("prefs", {}).get("gfx.canvas.accelerated"), state.get("error", "")))
    if state.get("renderer") and GPUS[gpu] not in state["renderer"].lower():
        say("  WARNING: asked for %s, the renderer says otherwise: this reading may have used the other GPU" % GPUS[gpu])
    return True


def run(retail: Path, root: Path, reference: Path) -> int:
    began = time.monotonic()
    app = check_retail(retail)
    root.mkdir(parents=True, exist_ok=True)
    out = root / time.strftime("%Y-%m-%d-%H%M%S")
    out.mkdir()
    lines: list = []

    def say(text):
        print(text, flush=True)
        lines.append("%s %s" % (time.strftime("%H:%M:%S"), text))
        (out / "lines.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    last = root / "last-work.txt"
    clean_killed_run(last, say)
    video = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                            "Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name + ' | driver ' + $_.DriverVersion }"],
                           capture_output=True, text=True, timeout=120).stdout.split("\n")
    video = [v.strip() for v in video if v.strip()]
    say("retail %s build %s; GPUs: %s" % (VERSION, app["buildID"], video))
    base = {"browser": "retail", "application": app, "libraries": capture.libraries(retail), "host": capture.host(),
            "fonts": capture.fonts_of(Path(os.environ["SystemRoot"]) / "Fonts"), "video": video}
    work = Path(os.path.realpath(tempfile.mkdtemp(prefix="text-gpus-")))
    last.write_text(str(work), encoding="utf-8")
    links_before = start_menu_links()
    ini_before = ini_hashes()
    data_before = program_data()
    page = body()
    done = silent = 0
    plan = [(gpu, branch, scale) for scale in SCALES for gpu in GPUS for branch in BRANCHES]
    try:
        say("copying the retail folder")
        shutil.copytree(retail, work / "app", ignore=shutil.ignore_patterns(
            "updater.exe", "updater.ini", "maintenanceservice*", "uninstall", "tobedeleted", "default-browser-agent.exe",
            "crashreporter.exe", "pingsender.exe"))
        exe = work / "app" / "firefox.exe"
        say("a first launch of the copy, kept apart: a copy that has never run may draw differently")
        launch(exe, work, len(plan), 2, "asis", "1.0", page, base, out / "first-launch", began + CAP_SECONDS, say)
        for number, (gpu, branch, scale) in enumerate(plan):
            if silent == 2 or time.monotonic() - began > CAP_SECONDS - capture.PAGE_SECONDS:
                say("stopping after %d of %d readings: %s" % (number, len(plan), "two in a row gave nothing" if silent == 2 else "the time cap"))
                break
            if launch(exe, work, number, gpu, branch, scale, page, base, out, began + CAP_SECONDS, say):
                done, silent = done + 1, 0
            else:
                silent += 1
    finally:
        deleted = delete_folder(work)
        say("cleanup: temporary folder %s" % ("deleted" if deleted else "STILL THERE: %s" % work.name))
        say("cleanup: registry values removed: %s" % (sweep_registry(work.name) or "none"))
        say("cleanup: Start Menu shortcuts removed: %s" % (sweep_links(links_before, work.name) or "none"))
        ini_after = ini_hashes()
        say("cleanup: profiles.ini/installs.ini %s" % ("unchanged" if ini_after == ini_before else
            "CHANGED (not written by this script): %s" % [k for k in ini_after if ini_after[k] != ini_before[k]]))
        say("cleanup: new entries under ProgramData/Mozilla* (left there): %s" % (sorted(program_data() - data_before)[:20] or "none"))
        if deleted:
            last.unlink(missing_ok=True)
    say("%d of %d readings in %.0f s; the browser is closed. Analysing." % (done, len(plan), time.monotonic() - began))
    report(out, reference, say)
    say("results in %s" % out)
    return 0 if done == len(plan) else 1


# ---- the analysis (no browser) ----

def items_of(path: Path):
    if not path.is_file():
        return None
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)["items"]


def light_diff(a: dict, b: dict):
    """(measureText fields differ, pixels differing, largest channel difference), or None when the two readings are equal."""
    metrics = bool(compare.metric_diffs(a, b))
    count, largest = 0, 0
    if "z" in a and "z" in b:
        pa, pb = compare.pixels(a), compare.pixels(b)
        if pa != pb:
            for i, (x, y) in enumerate(zip(memoryview(pa).cast("I"), memoryview(pb).cast("I"))):
                if x != y:
                    count += 1
                    largest = max(largest, max(abs(pa[4 * i + c] - pb[4 * i + c]) for c in range(4)))
    if not metrics and not count and ("err" in a) == ("err" in b):
        return None
    return metrics, count, largest


def table(title: str, a, b, classes: dict, say) -> None:
    if a is None or b is None:
        say("== %s: no reading" % title)
        return
    totals: dict = {}
    examples: dict = {}
    for name in set(a) & set(b):
        group = classes.get(name, "other")
        row = totals.setdefault(group, [0, 0, 0, 0])  # compared, differ in pixels, differ in metrics, largest difference
        row[0] += 1
        d = light_diff(a[name], b[name])
        if d:
            row[1] += d[1] > 0
            row[2] += d[0]
            row[3] = max(row[3], d[2])
            examples.setdefault(group, []).append((d[1], name))
    say("== %s" % title)
    for group, row in sorted(totals.items()):
        worst = [n for _, n in sorted(examples.get(group, []), reverse=True)[:5]]
        say("   %-16s compared %4d, pixels differ %4d, metrics differ %4d, largest channel difference %3d %s" % (
            group, row[0], row[1], row[2], row[3], worst or ""))


def report(out: Path, reference: Path, say) -> None:
    classes = {s["id"]: ("measured only" if s["kind"] == "metrics" else "control shapes" if s["group"] == "control" else
                         "big canvas" if s["id"].endswith(".big") else "canvas >=128x128" if accelerable(s) else "canvas small")
               for s in specs()}
    read = {(g, b, s): items_of(out / GPUS[g] / b / ("retail-s%s-l1.json.gz" % s)) for g in GPUS for b in BRANCHES for s in SCALES}
    first = items_of(out / "first-launch" / GPUS[2] / "asis" / "retail-s1.0-l1.json.gz")
    if first is not None:
        table("the first launch of the copy vs the same arm afterwards (%s asis scale 1.0)" % GPUS[2], first, read[(2, "asis", "1.0")], classes, say)
    say("THE QUESTION: does the accelerated canvas change the bytes of text? (control shapes must differ, or acceleration was not in use)")
    for gpu in GPUS:
        for scale in SCALES:
            table("%s scale %s: accelerated as built vs off" % (GPUS[gpu], scale), read[(gpu, "asis", scale)], read[(gpu, "off", scale)], classes, say)
    for branch in BRANCHES:
        for scale in SCALES:
            table("%s scale %s: NVIDIA vs Intel" % (branch, scale), read[(2, branch, scale)], read[(1, branch, scale)], classes, say)
    for scale in SCALES if reference else ():
        other = items_of(reference / ("retail-s%s-l1.json.gz" % scale))
        for gpu in GPUS:
            for branch in BRANCHES:
                table("%s %s scale %s vs the reference reading" % (GPUS[gpu], branch, scale), read[(gpu, branch, scale)], other, classes, say)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--retail", type=Path, help="folder of the official firefox.exe")
    parser.add_argument("--out", type=Path, help="folder of the results")
    parser.add_argument("--reference", type=Path, help="a folder of retail-s*-l1.json.gz to compare every reading with")
    parser.add_argument("--report", type=Path, help="redo the analysis of a results folder")
    args = parser.parse_args()
    if args.report:
        report(args.report, args.reference, lambda text: print(text, flush=True))
        return 0
    if not args.retail or not args.out:
        parser.error("--retail and --out are needed")
    return run(args.retail.resolve(), args.out.resolve(), args.reference)


if __name__ == "__main__":
    sys.exit(main())
