"""Do two debuginfo levels of rustc give a function two PGO hashes?

A profile is made by a build with full debuginfo and applied by a build with line tables only. Here the same crates are
built both ways: the hashes of the two instrumented builds are compared, and the profile of the first is applied to both.
"""
import glob
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FULL, LINES = "-Cdebuginfo=2", "-Cdebuginfo=line-tables-only"
WARN = "-Cllvm-args=-pgo-warn-missing-function"


def out(*command, **kw):
    return subprocess.run(command, check=True, capture_output=True, text=True, **kw).stdout


HOST = re.search(r"^host: (.*)$", out("rustc", "-vV"), re.M).group(1)
PROFDATA = os.path.join(out("rustc", "--print", "sysroot").strip(), "lib", "rustlib", HOST, "bin", "llvm-profdata" + (".exe" if os.name == "nt" else ""))
EXE = "rustpgo.exe" if os.name == "nt" else "rustpgo"


def build(name, flags):
    target = os.path.join(HERE, "target-" + name)
    env = dict(os.environ, RUSTFLAGS=" ".join(flags), CARGO_TARGET_DIR=target)
    got = subprocess.run(["cargo", "build", "-vv", "--release", "--target", HOST], cwd=HERE, env=env,
                         capture_output=True, text=True, errors="replace")
    if got.returncode:
        print(got.stderr[-6000:])
        sys.exit("build %s failed" % name)
    return os.path.join(target, HOST, "release", EXE), got.stderr


def profile(name, level):
    raw = os.path.join(HERE, "raw-" + name)
    shutil.rmtree(raw, ignore_errors=True)
    exe, _ = build("gen-" + name, [level, "-Cprofile-generate=" + raw])
    print("%s ran: %s" % (name, out(exe).strip()))
    merged = os.path.join(HERE, name + ".profdata")
    out(PROFDATA, "merge", "-o", merged, *glob.glob(os.path.join(raw, "*.profraw")))
    hashes, function = {}, None
    for line in out(PROFDATA, "show", "--all-functions", merged).splitlines():
        if line.startswith("  ") and not line.startswith("    ") and line.endswith(":"):
            function = line.strip()[:-1]
        elif line.startswith("    Hash: "):
            hashes[function] = line.split()[-1]
    return merged, hashes


print(out("rustc", "-vV").replace("\n", " | "))
full_profile, full = profile("full", FULL)
_, lines = profile("lines", LINES)
common = set(full) & set(lines)
differing = sorted(n for n in common if full[n] != lines[n])
print("== hashes: full %d lines %d common %d differing %d only_full %d only_lines %d" % (
    len(full), len(lines), len(common), len(differing), len(set(full) - common), len(set(lines) - common)))
for name in differing[:8]:
    print("   differs", name[:150], full[name], lines[name])
for name, level in (("full", FULL), ("lines", LINES)):
    _, log = build("use-" + name, [level, "-Cprofile-use=" + full_profile, WARN])
    print("== profile of the full build applied to the %s build: hash mismatch %d, no profile data %d" % (
        name, len(re.findall("hash mismatch", log)), len(re.findall("no profile data available", log))))
    for line in [l for l in log.splitlines() if "hash mismatch" in l][:4]:
        print("  ", line[:220])
