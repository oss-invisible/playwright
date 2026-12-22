"""The host side of the Linux census: the list of cells, one cell (build the user's image, run the probe in it), and the table.

    python lab.py matrix                 the cells, as a GitHub Actions matrix
    python lab.py cell <id> <out.json>   build and run one cell; a non-zero exit is a failure of the LAB, never of a browser
    python lab.py table <folder>         the table of every cell's out.json
"""
import hashlib
import itertools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "images.json")) as handle:
    CONFIG = json.load(handle)

# The conditions of a container. The first value of each is the default one.
FACTORS = {
    "user": ["root", "uid12345"],
    "shm": ["64m", "1g"],
    "rootfs": ["rw", "ro"],
    "home": ["ok", "unset", "unwritable"],
    "caps": ["default", "drop-all"],
    "userns": ["denied", "allowed"],
    "pid1": ["python", "init"],
    "memory": ["free", "1g"],
    "cpu": ["free", "half"],
    "path": ["plain", "accented"],
}
DEFAULTS = {name: values[0] for name, values in FACTORS.items()}
FLAGS = {
    ("user", "uid12345"): ["-u", "12345:12345"],
    ("user", "uid1234"): ["-u", "1234:1234"],
    ("shm", "1g"): ["--shm-size", "1g"],
    ("rootfs", "ro"): ["--read-only", "--tmpfs", "/tmp:exec,mode=1777"],
    ("caps", "drop-all"): ["--cap-drop", "ALL"],
    ("userns", "allowed"): ["--security-opt", "seccomp=unconfined", "--security-opt", "apparmor=unconfined"],
    ("pid1", "init"): ["--init"],
    ("memory", "1g"): ["--memory", "1g", "--memory-swap", "1g"],
    ("cpu", "half"): ["--cpus", "0.5"],
}
ROOTS = {"plain": "/opt/probe", "accented": "/opt/prova con spazi è qui"}


def pairwise():
    """Rows that hold every pair of values of two factors at least once (greedy, deterministic)."""
    names = list(FACTORS)
    wanted = {((a, x), (b, y)) for a, b in itertools.combinations(names, 2) for x in FACTORS[a] for y in FACTORS[b]}
    rows = []
    while wanted:
        seed = min(wanted)
        row = dict(seed)
        for name in names:
            if name not in row:
                row[name] = max(FACTORS[name], key=lambda value: (sum(
                    ((pair[0][0] == name and pair[0][1] == value and row.get(pair[1][0]) == pair[1][1]) or
                     (pair[1][0] == name and pair[1][1] == value and row.get(pair[0][0]) == pair[0][1])) for pair in wanted), value == DEFAULTS[name]))
        wanted -= {((a, row[a]), (b, row[b])) for a, b in itertools.combinations(names, 2)}
        rows.append(row)
    return rows


def cells():
    found = {}
    for name, image in CONFIG["images"].items():
        for variant in image.get("variants", ["bare", "deps"]):
            found["%s.%s" % (name, variant)] = {"image": name, "variant": variant, "conditions": dict(DEFAULTS)}
    base = CONFIG["conditions_image"]
    for name, values in FACTORS.items():
        for value in values[1:]:
            found["cond.only-%s-%s" % (name, value)] = {"image": base, "variant": "deps", "conditions": dict(DEFAULTS, **{name: value})}
    for number, row in enumerate(pairwise(), 1):
        found["cond.pair-%02d" % number] = {"image": base, "variant": "deps", "conditions": row}
    # A user with no line in /etc/passwd, the way Kubernetes starts an image: with the HOME Docker then gives ("/") and with none at all.
    for home in ("docker", "unset"):
        found["cond.uid1234-home-%s" % home] = {"image": base, "variant": "deps", "conditions": dict(DEFAULTS, user="uid1234", home=home)}
    return found


def download(url, sha256, target):
    urllib.request.urlretrieve(url, target)
    with open(target, "rb") as handle:
        got = hashlib.sha256(handle.read()).hexdigest()
    if got != sha256:
        raise SystemExit("LAB: %s has sha256 %s, expected %s" % (url, got, sha256))


def cell(cell_id, out):
    spec = cells()[cell_id]
    image, conditions, reference = CONFIG["images"][spec["image"]], spec["conditions"], CONFIG["reference"]
    root = ROOTS[conditions["path"]]
    context = tempfile.mkdtemp()
    ref = os.path.join(context, "ref")
    os.mkdir(ref)
    for kind in ("firefox", "geckodriver"):
        archive = os.path.join(context, kind + ".tar")
        download(reference[kind + "_url"], reference[kind + "_sha256"], archive)
        subprocess.run(["tar", "-xf", archive, "-C", ref], check=True)
        os.remove(archive)
    for name in ("probe.py", "Dockerfile"):
        shutil.copy(os.path.join(HERE, name), context)
    args = {"BASE": image["base"], "SETUP": image["setup"], "DEPS": image["deps"] if spec["variant"] == "deps" else "true",
            "PY": image["python"], "ROOT": root, "PACKAGE": CONFIG["package"], "CORE": CONFIG.get("core", "")}
    build = ["docker", "build", "--progress=plain", "-t", "census", "--secret", "id=gh,env=GITHUB_TOKEN"]
    for key, value in args.items():
        build += ["--build-arg", "%s=%s" % (key, value)]
    subprocess.run(build + [context], check=True, env=dict(os.environ, DOCKER_BUILDKIT="1"))

    flags = []
    for name, value in conditions.items():
        flags += FLAGS.get((name, value), [])
    accent = "" if conditions["path"] == "plain" else " ò"
    home = {"ok": "/tmp/home" + accent, "unset": None, "unwritable": "/proc", "docker": None}[conditions["home"]]
    command = ['%s/venv/bin/python' % root, '%s/probe.py' % root]
    if conditions["home"] == "docker":
        pass
    elif home is None:
        command = ["env", "-u", "HOME"] + command
    else:
        flags += ["-e", "HOME=" + home]
    if accent:
        flags += ["-e", "TMPDIR=/tmp/tmp" + accent]
    if conditions["cpu"] == "half":
        flags += ["-e", "PROBE_DEADLINE=900"]
    flags += ["--ulimit", "core=-1"]
    run = ["docker", "run", "--rm", "--name", "census"] + flags + ["census"] + command
    print(" ".join(run), flush=True)
    facts, tail = [], []
    process = subprocess.Popen(run, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    for line in process.stdout:
        print(line, end="", flush=True)
        tail = (tail + [line.rstrip()])[-40:]
        if line.startswith("FACT "):
            facts.append(json.loads(line[5:]))
    code = process.wait()
    with open(out, "w") as handle:
        json.dump({"cell": cell_id, "spec": spec, "exit": code, "facts": facts, "tail": [] if any(f.get("done") for f in facts) else tail}, handle)
    if code == 125:
        raise SystemExit("LAB: docker could not start the container")


def table(folder):
    results = []
    for top, _, leaves in os.walk(folder):
        for leaf in leaves:
            if leaf.endswith(".json"):
                with open(os.path.join(top, leaf)) as handle:
                    results.append(json.load(handle))
    results.sort(key=lambda r: r["cell"])
    print("cells: %d of %d" % (len(results), len(cells())))
    print("| cell | conditions | ref headless | ref xvfb | ours | ours: step, error | userns | missing libs ours / ref | left (ours) |")
    print("|---|---|---|---|---|---|---|---|---|")
    for result in results:
        facts = result["facts"]
        env = next((f for f in facts if f.get("env")), {})

        def outcome(browser):
            launches = [f for f in facts if f.get("browser") == browser and "launch" in f]
            return "-" if not launches else "%d/2" % sum(f["ok"] for f in launches)

        failed = next((f for f in facts if f.get("browser") == "ours" and "launch" in f and not f["ok"]), None)
        why = "%s: %s" % (failed["step"], failed["error"]) if failed else "" if env else "no probe (exit %s): %s" % (result["exit"], " / ".join(result["tail"][-3:]))
        for name in ("pip", "fetch"):
            if env.get(name, {}).get("rc"):
                why = "%s failed: %s | %s" % (name, env[name]["tail"], why)
        changed = ", ".join("%s=%s" % (k, v) for k, v in result["spec"]["conditions"].items() if v != DEFAULTS[k])
        missing = env.get("missing", {})
        left = next((f for f in facts if f.get("browser") == "ours" and f.get("leftovers")), {})
        print("| %s | %s | %s | %s | %s | %s | %s | %s / %s | p=%s f=%s |" % (
            result["cell"], changed, outcome("ref-headless"), outcome("ref-xvfb"), outcome("ours"),
            why.replace("\n", " ").replace("|", "/")[:400], env.get("userns", "-"), " ".join(missing.get("ours", [])), " ".join(missing.get("ref", [])),
            len(left.get("processes", [])), len(left.get("files", []))))


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "matrix":
        chosen = sorted(cells())
        only = os.path.join(HERE, "only.txt")  # a branch that chases one defect runs the cells it names
        if os.path.exists(only):
            with open(only) as handle:
                named = handle.read().split()
            chosen = [name for name in chosen if name in named]
        print(json.dumps({"cell": chosen}))
    elif command == "cell":
        cell(sys.argv[2], sys.argv[3])
    else:
        table(sys.argv[2])
