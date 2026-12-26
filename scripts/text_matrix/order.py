"""Which readings are first-launch ones: ours and the retail by turns on one fresh runner, with the state of the machine between them.

    python scripts/text_matrix/order.py <folder of the retail firefox.exe> <our firefox.exe> <out-dir>

A retail 162.0.2 that runs for the first time on a windows-2025 runner draws some text differently from every later launch. This says whether our
engine changes side once the retail has run, and prints what changed in the machine before each launch: services, the font cache files and the
names (never the data) of the current user's registry values. A retail reading of capture.py is the second launch of its profile; the first one is
listed as ``<number>-retail-first``.
"""

import gzip
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import compare
import matrix

SEQUENCE = ("ours", "retail", "ours", "retail", "retail", "ours")
CAPTURE = str(Path(__file__).with_name("capture.py"))
MACHINE = ("Get-Service FontCache* | ForEach-Object { 'service ' + $_.Name + ' ' + $_.Status }; "
           "'uptime ' + [int]((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalSeconds; "
           "Get-ChildItem -Force 'C:\\Windows\\ServiceProfiles\\LocalService\\AppData\\Local\\FontCache' -ErrorAction SilentlyContinue | "
           "ForEach-Object { 'fontcache ' + $_.Name + ' ' + $_.Length }")


def machine() -> list:
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", MACHINE], capture_output=True, text=True, timeout=120)
    return [line.strip() for line in done.stdout.splitlines() if line.strip()]


def registry() -> dict:
    """(key, value name) -> hash of its data, for the current user."""
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "hkcu.reg"
        subprocess.run(["reg.exe", "export", "HKCU", str(file), "/y"], capture_output=True, timeout=300)
        text = file.read_text(encoding="utf-16", errors="replace")
    out: dict = {}
    key, name, data = "", None, []
    for line in text.splitlines() + [""]:
        if name is not None and line.startswith("  "):
            data.append(line.strip())
            continue
        if name is not None:
            out[(key, name)] = hash("".join(data))
            name = None
        if line.startswith("["):
            key = line.strip("[]")
            out.setdefault((key, ""), 0)
        else:
            found = re.match(r'("(?:[^"\\]|\\.)*"|@)=(.*)$', line)
            if found:
                name, data = found.group(1), [found.group(2)]
    return out


def changes(before: dict, after: dict) -> list:
    new = ["new %s :: %s" % k for k in sorted(set(after) - set(before))]
    other = ["changed %s :: %s" % k for k in sorted(set(after) & set(before)) if after[k] != before[k]]
    return new + other


def items(folder: Path) -> dict:
    (found,) = [p for p in folder.glob("*.json.gz")]
    with gzip.open(found, "rt", encoding="utf-8") as f:
        return json.load(f)["items"]


def differing(a: dict, b: dict) -> list:
    return [n for n in a if n in b and "z" in a[n] and "z" in b[n] and compare.pixels(a[n]) != compare.pixels(b[n])]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    retail, ours, out = (Path(a).resolve() for a in sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=True)
    was, readings = registry(), {}
    for number, who in enumerate(SEQUENCE, 1):
        label = "%d-%s" % (number, who)
        now = registry()
        print("== before %s" % label, flush=True)
        for line in machine():
            print("   %s" % line)
        for line in changes(was, now)[:60]:
            print("   registry %s" % line[:200])
        was = now
        if who == "ours":
            args = ["ours", str(out / label), "--binary", str(ours), "--seeds", "0", "--scales", "1.0"]
        else:
            args = ["retail", str(retail), str(out / label), "--scales", "1.0", "--branches", "product"]
        subprocess.run([sys.executable, CAPTURE, *args], check=True, timeout=600)
        if who == "retail":
            readings[label + "-first"] = items(out / label / "first-launch")
        readings[label] = items(out / label)
    print("== after the last launch")
    for line in machine() + ["registry %s" % c[:200] for c in changes(was, registry())[:60]]:
        print("   %s" % line)
    print("== drawings whose pixels differ (all / of group f367)")
    f367 = {s["id"] for s in matrix.drawings() if s["group"] == "f367"}
    refs = ("2-retail", "5-retail")
    print("   %-16s %s" % ("", "  ".join("%-20s" % ("vs " + r) for r in refs)))
    for label, read in readings.items():
        cells = []
        for ref in refs:
            names = differing(read, readings[ref])
            cells.append("%-20s" % ("%d / %d" % (len(names), sum(n in f367 for n in names))))
        print("   %-16s %s" % (label, "  ".join(cells)))


if __name__ == "__main__":
    main()
