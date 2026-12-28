"""The host side of the Linux images suite: the list of cells, one cell (build the user's image with the package of this checkout, run the probe
in it), and the verdict over every cell.

    python lab.py matrix <set>              the cells of a set (pr, all), as a GitHub Actions matrix
    python lab.py cell <id> <out.json>      build and run one cell; a non-zero exit is a failure of the LAB, never of a browser
    python lab.py verdict <set> <folder>    the table of every cell's out.json and the one verdict

The expected outcome of a cell is what the official Firefox does in the same container. Where it works, ours works and leaves nothing behind;
where it does not, ours either works or says what the system lacks. The cells where it does not are declared (REF_DOES_NOT_OPEN and the images
without the libraries), so a cell that stops opening it, or starts to, is red.
"""
import hashlib
import importlib.util
import itertools
import json
import os
import pathlib
import re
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


#: The fewest cells of each set: a list that got shorter is red.
FLOORS = {"pr": 12, "all": 55}
#: The conditions in which the official Firefox does not open either (measured: run 51226613059), besides every image without the libraries.
REF_DOES_NOT_OPEN = frozenset({
    "cond.only-home-unwritable", "cond.pair-02", "cond.pair-03", "cond.pair-04", "cond.pair-08",
    "cond.uid1234-home-docker", "cond.uid1234-home-unset"})


def reference_opens(cell_id):
    """True when the official Firefox is expected to work in the cell."""
    return not cell_id.endswith(".bare") and cell_id not in REF_DOES_NOT_OPEN


def says_what_is_missing(error):
    """What the product says when the system, not the browser, is what is missing (invisible_core._linux_deps): the command that installs the
    packages, with the libraries the loader did not find (or Xvfb, which is a program), or that this system cannot run it."""
    if "the browser cannot run on this system" in error or "this build needs glibc" in error:
        return True
    return "Install what the browser needs: " in error and ("missing libraries: " in error or "Xvfb" in error)


def chosen(name):
    """The pull request runs the pairs of the container conditions; a candidate runs every cell."""
    return sorted(c for c in cells() if name == "all" or c.startswith("cond.pair-"))


#: The distributions a registry row or a report names by their own name, not by their cell.
NAMES = {"python-3.11-bullseye.deps": "debian-11", "almalinux-9.deps": "rhel-9"}


def part(spec):
    """The cells of one part of the whole list, `spec` = "i/n" (1 <= i <= n). The parts are disjoint and hold every cell."""
    number, _, count = spec.partition("/")
    if not (number.isdigit() and count.isdigit() and 1 <= int(number) <= int(count)):
        raise ValueError("a part is i/n with 1 <= i <= n, not %r" % spec)
    return chosen("all")[int(number) - 1::int(count)]


def launches(facts, browser):
    """True when the browser's two launches both did everything."""
    found = [f for f in facts if f.get("browser") == browser and "launch" in f]
    return len(found) == 2 and all(f["ok"] for f in found)


def own_last_line(facts):
    """The last line the official Firefox printed when started by hand in the cell, with and without a display; None unless both exited
    and printed the same one. The probe records it when our launch fails."""
    hand = next((f["by_hand"] for f in facts if f.get("by_hand")), {})
    found = set()
    for name in ("ref-headless", "ref-xvfb"):
        state, _, printed = hand.get(name, "").partition("\n")
        if not state.startswith("exit ") or not printed.strip():
            return None
        found.add(printed.strip().splitlines()[-1].strip())
    return found.pop() if len(found) == 1 else None


def fails_like_the_official(result, errors):
    """With no HOME set, ours may fail with no advice when it reports the very line the official Firefox printed in the same cell."""
    line = own_last_line(result["facts"])
    return result["spec"]["conditions"]["home"] == "unset" and line is not None and all(
        line in (printed.strip() for printed in error.splitlines()) for error in errors)


#: What the product writes by name in the state directory it uses when its cache cannot be written: the geoip database, its download lock,
#: the state of its update check and the font list. A directory ends with "/".
STATE_WRITTEN = re.compile(r"geoip/(\.download\.lock|\.last-check\.json|[^/]+/(geoip-aio-all\.mmdb)?)?|fonts/(bundle-fonts-[0-9a-f]+\.list)?")


def may_keep_state(conditions):
    """True in the cells where the product cannot keep that state in its cache (a read-only filesystem) or has no home of its own to write."""
    return conditions["rootfs"] == "ro" or conditions["home"] in ("unwritable", "unset")


def state_left(result, state):
    """The state directory as a residue, or nothing: allowed only where the conditions of the cell say so, and only when it is a directory of
    mode 0700, owned by the user, holding nothing but what the product writes."""
    if not state:
        return []
    if (may_keep_state(result["spec"]["conditions"]) and state["directory"] and state["mode"] == 0o700 and state["owner"] == state["uid"]
            and all(STATE_WRITTEN.fullmatch(entry) for entry in state["entries"])):
        return []
    return ["%s (mode %o, owner %d, user %d: %s)" % (state["dir"], state["mode"], state["owner"], state["uid"], ", ".join(state["entries"]))]


def h264_encoder(facts):
    """A declared difference from Firefox on Windows, which encodes H.264 everywhere: on Linux the encoder is the one of the system's libavcodec,
    so VideoEncoder says false for avc1 where the system has none. Red both ways: false with a libavcodec, and true without one.
    stock-test: tests/test_the_engine_decodes_h264_and_aac_without_the_host_libavcodec_e2e.py::test_h264_and_aac_decode_with_the_host_library_hidden"""
    seen = [f for f in facts if f.get("browser") == "ours" and "avc1_encoder" in f]
    if not seen:
        return ["no H.264 encoder reading"]
    # stock-test: tests/test_the_engine_decodes_h264_and_aac_without_the_host_libavcodec_e2e.py::test_h264_and_aac_decode_with_the_host_library_hidden
    return sorted({"VideoEncoder avc1 is %s with libavcodec=%s: the declared difference is false only without one" % (f["avc1_encoder"], f["libavcodec"])
                   for f in seen if f["avc1_encoder"] is not f["libavcodec"]})


def h264_aac_playback(facts):
    """From firefox-78 the engine brings its own H.264 and AAC decoders: the video plays on every image, with or without a system libavcodec."""
    seen = [f for f in facts if f.get("browser") == "ours" and "h264_aac_plays" in f]
    if not seen:
        return ["no H.264 playback reading"]
    return sorted({"H.264 with AAC does not play on firefox-%d" % f["engine_major"] for f in seen
                   if f["engine_major"] >= 78 and not f["h264_aac_plays"]})


def judge(result):
    """The reasons one cell is red; none when it is green."""
    facts = result["facts"]
    if not any(f.get("done") for f in facts):
        return ["the probe did not finish (exit %s)" % result["exit"]]
    env = next(f for f in facts if f.get("env"))
    bad = ["%s failed" % name for name in ("pip", "fetch") if env[name]["rc"]]
    reference = launches(facts, "ref-headless") or launches(facts, "ref-xvfb")
    if reference != reference_opens(result["cell"]):
        bad.append("the official Firefox %s here and the cell declares the opposite" % ("works" if reference else "does not work"))
    # The control of the lock check: the official Firefox looks its host name up, so its lock shows the container's address. Where it
    # does not (no address but the loopback one, or no lock found), a loopback lock of ours would prove nothing.
    control = [f.get("lock") or "" for f in facts if str(f.get("browser", "")).startswith("ref-") and "launch" in f and f["ok"]]
    if any(not lock or lock.startswith("127.") for lock in control):
        bad.append("the official Firefox's profile lock does not show a host name lookup here: %s" % sorted(set(control)))
    if not launches(facts, "ours"):
        errors = [f["error"] for f in facts if f.get("browser") == "ours" and "launch" in f and not f["ok"]]
        if reference:
            bad.append("the official Firefox works here and ours does not")
        elif len(errors) != 2 or not (all(says_what_is_missing(e) for e in errors) or fails_like_the_official(result, errors)):
            bad.append("neither browser works and ours does not say what is missing")
    else:
        bad += h264_encoder(facts) + h264_aac_playback(facts)
    left = next((f for f in facts if f.get("browser") == "ours" and f.get("leftovers")), None)
    # Firefox makes its downloads folder in HOME at startup, named in its language: retail behaviour. The reference's is there before ours starts;
    # ours can have another name, its language following the exit the session leaves from. Only that folder itself: what is in it stays listed.
    folders = {"%s/%s" % (env["home"], f["downloads_folder"]) for f in facts if f.get("browser") == "ours" and "downloads_folder" in f and env.get("home")}
    found = left and left["processes"] + [p for p in left["files"] if p not in folders] + state_left(result, left.get("state"))
    if left is None or found:
        bad.append("left behind: %s" % found)
    return bad


def download(url, sha256, target):
    if not os.path.exists(target):
        urllib.request.urlretrieve(url, target + ".part")
        os.replace(target + ".part", target)
    with open(target, "rb") as handle:
        got = hashlib.sha256(handle.read()).hexdigest()
    if got != sha256:
        raise SystemExit("LAB: %s has sha256 %s, expected %s" % (url, got, sha256))


def build_log_path(cell_id, out):
    """Where the output of the image build of a cell is written: in a job, the folder the e2e workflows upload whatever the step did."""
    temp = os.environ.get("RUNNER_TEMP")
    folder = os.path.join(temp, "invpw-evidence", "linux-images") if temp else os.path.dirname(os.path.abspath(out))
    return os.path.join(folder, "%s.build.log" % cell_id)


def build_image(command, log, env=None):
    """`docker build`, each line on disk as it comes: a step cut by its time limit leaves what the build was doing, which the output pytest
    captures loses."""
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "w", encoding="utf-8") as handle:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        for line in process.stdout:
            handle.write(line)
            handle.flush()
            print(line, end="", flush=True)
        code = process.wait()
    if code:
        raise subprocess.CalledProcessError(code, command)


def _script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", "..", "scripts", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def lab_data(into):
    """The data the product would download on its first launch, as the repository fixes it: the GeoIP database (scripts/ci_lab_geoip.py) and the security
    state (ci/security-state/). The image names both (Dockerfile): the verdict of a cell is reused, so nothing it reads may change from one day to the next."""
    repo = os.path.join(HERE, "..", "..")
    geoip, state = _script("ci_lab_geoip"), _script("ci_lab_security_state")
    geoip.build(geoip.load_pin(os.path.join(repo, "ci", "geoip.json")), pathlib.Path(into))
    pin = os.path.join(repo, "ci", "security-state.pin.json")
    shutil.copytree(state.resolve(state.load_pin(pin), pin), os.path.join(into, "security-state"))


def cell(cell_id, out, engine=None, seal=None, core=None):
    """`engine`: a folder with a `firefox` to run instead of the one the package fetches, with its `seal` file when it is not the package's own.
    `core`: the wheel of an `invisible_core` to run instead of the one the package pins (the core under test of a candidate).
    INVPW_ENGINE_DIR in the environment: the `engine` of a line round, the archive of the train before it is a release."""
    engine = engine or os.environ.get("INVPW_ENGINE_DIR") or None
    spec = cells()[cell_id]
    image, conditions, reference = CONFIG["images"][spec["image"]], spec["conditions"], CONFIG["reference"]
    root = ROOTS[conditions["path"]]
    context = tempfile.mkdtemp()
    ref = os.path.join(context, "ref")
    os.mkdir(ref)
    for kind in ("firefox", "geckodriver"):
        # one download for every cell of a job
        archive = os.path.join(tempfile.gettempdir(), "linux-images-%s.tar" % reference[kind + "_sha256"])
        download(reference[kind + "_url"], reference[kind + "_sha256"], archive)
        subprocess.run(["tar", "-xf", archive, "-C", ref], check=True)
    for name in ("probe.py", "Dockerfile"):
        shutil.copy(os.path.join(HERE, name), context)
    shutil.copy(os.path.join(HERE, "..", "..", "tests", "data", "bundled_codecs", "gizmo-short.mp4"), os.path.join(context, "v.mp4"))
    package = os.path.join(context, "package")
    shutil.copytree(os.path.dirname(os.path.dirname(HERE)), package, ignore=shutil.ignore_patterns(".git", "__pycache__", "tests", "docs", "ci"))
    if engine:
        shutil.copytree(engine, os.path.join(context, "engine"), symlinks=True)
    else:
        os.mkdir(os.path.join(context, "engine"))
    os.mkdir(os.path.join(context, "core"))
    if core:
        shutil.copy(core, os.path.join(context, "core"))
    if seal:
        shutil.copy(seal, os.path.join(context, "engine", "seal.json"))
    lab_data(os.path.join(context, "data"))
    args = {"BASE": image["base"], "SETUP": image["setup"], "DEPS": image["deps"] if spec["variant"] == "deps" else "true",
            "PY": image["python"], "ROOT": root}
    build = ["docker", "build", "--progress=plain", "-t", "census", "--secret", "id=gh,env=GITHUB_TOKEN"]
    for key, value in args.items():
        build += ["--build-arg", "%s=%s" % (key, value)]
    build_image(build + [context], build_log_path(cell_id, out), env=dict(os.environ, DOCKER_BUILDKIT="1"))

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
    # A browser of the package starts only with a tracking key, and nothing of this machine's tracking directory is in the container: the key stored
    # there goes in by its variable, so the command line the log prints holds the variable's name and never its value. The container gets a volume for
    # its own tracking directory, which probe.py names to the product.
    environment = dict(os.environ)
    folder = environment.get("INVISIBLE_TRACKING_DIR")
    if folder:
        with open(os.path.join(folder, "key"), encoding="ascii") as handle:
            environment["INVISIBLE_KEY"] = handle.read().strip()
        flags += ["-e", "INVISIBLE_KEY", "--tmpfs", "/tracking:mode=1777", "-e", "PROBE_TRACKING=/tracking/state"]
    run = ["docker", "run", "--rm", "--name", "census"] + flags + ["census"] + command
    print(" ".join(run), flush=True)
    facts, tail = [], []
    process = subprocess.Popen(run, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=environment)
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


def verdict(name, folder):
    results = []
    for top, _, leaves in os.walk(folder):
        for leaf in leaves:
            if leaf.endswith(".json"):
                with open(os.path.join(top, leaf)) as handle:
                    results.append(json.load(handle))
    results.sort(key=lambda r: r["cell"])
    expected = chosen(name)
    red = {cell_id: ["no result"] for cell_id in expected if cell_id not in {r["cell"] for r in results}}
    if len(expected) < FLOORS[name]:
        red["(list)"] = ["%d cells, the floor is %d" % (len(expected), FLOORS[name])]
    for result in results:
        if judge(result):
            red[result["cell"]] = judge(result)
    print("cells: %d of %d" % (len(results), len(expected)))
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
    print("")
    for cell_id in sorted(red):
        print("RED %s: %s" % (cell_id, "; ".join(red[cell_id])))
    print("verdict: %s" % ("%d red" % len(red) if red else "green"))
    return 1 if red else 0


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "matrix":
        print(json.dumps({"cell": chosen(sys.argv[2])}))
    elif command == "cell":
        cell(sys.argv[2], sys.argv[3], core=os.environ.get("INVPW_CORE_WHEEL") or None)
    else:
        sys.exit(verdict(sys.argv[2], sys.argv[3]))
