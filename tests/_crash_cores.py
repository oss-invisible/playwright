"""TEMPORARY: the core of every crash of an engine the tests start, read by gdb after a test that fails. Remove it with tests/_generation_evidence.py once the
exit by SIGSEGV (-11) of the engine in generate mode on Linux (runs 44985244053 and 45014369018) is understood and fixed.

A release build crashes in silence: MOZ_CRASH, MOZ_RELEASE_ASSERT and a Rust panic write to a null address and print nothing, so stderr cannot tell a crash the
code wanted from a bad access. The core can: `gMozCrashReason` says the reason of a wanted crash, the faulting address and the thread that fell say the rest.

* `lift_the_core_limit_of_the_session()`: once, at the start of pytest (tests/conftest.py, `pytest_configure`), on Linux: the soft RLIMIT_CORE of the pytest
  process raised to its hard limit. Every process a test starts inherits it, the engines the CORE launches included (its `generate` passes no limit of its own),
  so a crash of any of them leaves a core where `kernel.core_pattern` says. The Linux e2e jobs (e2e.yml, and gate.yml of the engine series) point it at
  `$INVPW_CORE_DIR` and install gdb.
* `after_the_report(nodeid, when, failed)`: tests/conftest.py calls it after each phase of every test (`pytest_runtest_makereport`). When `$INVPW_CORE_DIR` is set:
  after a phase that FAILED, every `core*` there is read by gdb into `<evidence>/cores/<nodeid>/<core>.gdb.txt` and deleted, and `notes.txt` says what was found
  (no core included); after the teardown of a test that did not fail, the cores left are read the same way into `<evidence>/cores/after-passing/<nodeid>/`,
  deleted, and listed in `<evidence>/cores/after-passing-tests.txt` (a crash in a passing test is information too). `<evidence>` is
  `$RUNNER_TEMP/invpw-evidence`, the folder the e2e jobs upload.
* A CORE GOES TO WHOEVER LAUNCHED ITS PID. The cores are one folder for every xdist worker of the job, and a browser dies while other workers' tests end:
  by moment, a passing test beside it took the core and the failing one said "no core file" (run 51590786889, playwright PR 821). Every process a pytest
  process starts is written down beside the cores (`owner.<pid>.<pid of pytest>`, `_write_down_what_this_process_starts`), and a test leaves a core whose pid another
  process wrote. A core whose pid nobody wrote (a child of the browser, a browser started by a script a test runs) goes to the first test that sees it.
* ONE TEST READS A CORE. A test takes a core first by renaming it (`claimed.<pid>.<core>`, one
  atomic rename: of two tests that see it, one only gets it), and only then reads and deletes it; the other test notes that the core was taken. Before,
  a passing test beside a failing one deleted the cores it saw unread, the failing test's own among them: in run 47733526136 (playwright PR 626, Linux
  part 1) the bare launch's browser crashed in a thread `pool`, and gdb found `core.pool.87315` gone while it opened it.
* A CORE A TEST MADE FOR ITSELF IS ITS OWN. A test that crashes a process on purpose names the crashing thread `own-<something>` and sets `$INVPW_CORE_OWNER` to
  that name: only a phase run with that value sees the core, and it sees no other, so the test takes no core of another worker either. Without it the teardown of a passing test of another worker took it before the failing phase looked:
  in run 51347071607 (gate, wrapper.unit.all.linux) the core of the fake engine (`core.python.34038`) was read after a passing test and the test that made it
  found none.
* `gdb_text(core, into)`: the one gdb path of the tests: the executable is the one the core's header names (else `$INVPW_BINARY_PATH`), and the text holds the
  backtrace of every thread, their names, the signal's address, `gMozCrashReason`, the registers, the shared libraries with their addresses and build ids, and the
  mappings. Only the text is kept: a core of the engine is hundreds of MB.
* `artifact_name(name)`: the one way a name the system gave becomes the name of a file of the evidence. The kernel names a core `core.%e.%p.%t`, and `%e` is the
  name of the thread that fell, which a thread chooses with any character: in run 50440682521 (gate, wrapper.e2e.ab_host_crash-linux-x86_64) the suite was
  green and the upload of the evidence failed on `core.sqldb:d~lite #1.4029.1797655899.gdb.txt` ("Contains the following character: Colon :"). Each
  character the upload refuses in a path, and each path separator, becomes `_`; the name as the system gave it is the first line of the text (`core: <name>`).

Best effort: nothing here raises, and nothing here decides a test.
"""
from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

#: The folder under `$RUNNER_TEMP` the e2e workflows upload (`invpw-evidence-*`, "Keep what the tests saved").
EVIDENCE_FOLDER = "invpw-evidence"
CORES = "cores"
AFTER_PASSING = "after-passing-tests.txt"
#: The folder under `<evidence>/cores` of gdb's text of the cores that tests which did not fail took.
AFTER_PASSING_FOLDER = "after-passing"
#: The prefix of a core a test has taken (renamed): `core*` no longer matches it, so no other test sees it.
CLAIMED = "claimed."
#: The start of the thread name (`%e` of `core.%e.%p.%t`, at most 15 characters) of a process a test crashes for itself; `$INVPW_CORE_OWNER` holds the whole name.
OWNED = "own-"
#: The prefix of the note that says which pytest process started a pid: `owner.<pid>.<pid of pytest>`, beside the cores.
OWNER = "owner."
#: How long gdb may take to read a core of the engine, and to read its header only.
GDB_TIMEOUT_S = 600
HEADER_TIMEOUT_S = 120
#: What gdb prints from the core: the crashing thread first, then every thread with its name, the signal, the reason of a wanted crash, where libxul is.
GDB_COMMANDS = (
    "set pagination off",
    "set width 0",
    "bt",
    "info threads",
    "thread apply all bt",
    "p $_siginfo",
    "p $_siginfo._sifields._sigfault.si_addr",
    "x/s *(char**)&gMozCrashReason",
    "info registers",
    "x/8i $pc",
    "info sharedlibrary",
    "python print('\\n'.join('%s %s' % (o.filename, o.build_id) for o in gdb.objfiles()))",
    "info proc mappings",
)
_HEADER = re.compile(r"Core was generated by `([^']*)'")
#: The characters the upload of an artifact refuses in a path (actions/upload-artifact: `"`, `:`, `<`, `>`, `|`, `*`, `?`, carriage return, line feed), and the
#: two path separators, which would make one name of the system a folder and a file.
_REFUSED_IN_AN_ARTIFACT = re.compile(r'[":<>|*?\r\n/\\]')
#: The tests a phase of which failed: their teardown reads its cores too.
_FAILED = set()
#: The class itself, taken when this module is imported: a test that puts a double in its place (`monkeypatch.setattr(subprocess, "Popen", ...)`) is not what is wrapped.
_POPEN = subprocess.Popen


def _write_down(pid):
    where = os.environ.get("INVPW_CORE_DIR")
    if where:
        with contextlib.suppress(OSError):
            Path(where, "%s%d.%d" % (OWNER, pid, os.getpid())).touch()


def _write_down_what_this_process_starts():
    """`os.posix_spawn` (the core's launch of the engine on Linux) and `subprocess.Popen` (everything else) write down the pid they started. Once."""
    if getattr(_POPEN, "_invpw_written_down", False):
        return
    execute_child = _POPEN._execute_child

    def written_down(self, *args, **kwargs):
        execute_child(self, *args, **kwargs)
        _write_down(self.pid)

    _POPEN._execute_child = written_down
    _POPEN._invpw_written_down = True
    spawn = getattr(os, "posix_spawn", None)
    if spawn is not None:
        def spawned(*args, **kwargs):
            pid = spawn(*args, **kwargs)
            _write_down(pid)
            return pid

        os.posix_spawn = spawned


def started_by_another(core):
    """True when another pytest process, and not this one, wrote down the pid in the core's name (`core.<name>.<pid>[.<time>]`)."""
    numbers = core.name.split(".")[-2:]
    # `%t` is seconds since 1970 (ten digits); a pid has at most seven.
    pid = numbers[0] if len(numbers) == 2 and len(numbers[1]) > 8 else numbers[-1]
    if not pid.isdigit():
        return False
    owners = [note.name.rsplit(".", 1)[1] for note in core.parent.glob("%s%s.*" % (OWNER, pid))]
    return bool(owners) and str(os.getpid()) not in owners


def lift_the_core_limit_of_the_session():
    """Linux: RLIMIT_CORE of this process raised, inherited by every child. As root (a Linux runner's limit is soft 0, hard 0, and root may lift the hard one) both the soft
    and the hard limit become unlimited, so a browser that crashes leaves its core; as another user the soft one is raised to the hard one. Elsewhere, or if it is refused, nothing.
    On every system, first: what this process starts from now on is written down (a core goes to whoever launched its pid)."""
    _write_down_what_this_process_starts()
    if not sys.platform.startswith("linux"):
        return
    try:
        import resource

        _soft, hard = resource.getrlimit(resource.RLIMIT_CORE)
        if os.geteuid() == 0:
            resource.setrlimit(resource.RLIMIT_CORE, (resource.RLIM_INFINITY, resource.RLIM_INFINITY))
        else:
            resource.setrlimit(resource.RLIMIT_CORE, (hard, hard))
    except (ImportError, OSError, ValueError):
        pass


def core_pattern():
    try:
        return Path("/proc/sys/kernel/core_pattern").read_text(encoding="utf-8").strip()
    except OSError as exc:
        return "unreadable: %r" % (exc,)


def gdb():
    """The gdb command (a list), or None when gdb is not installed."""
    found = shutil.which("gdb")
    return [found] if found else None


def evidence_root():
    base = os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()
    return Path(base) / EVIDENCE_FOLDER / CORES


def folder_name(nodeid):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", nodeid).strip("_")[:150] or "unnamed"


def artifact_name(name):
    """`name`, a name the system gave (a core's), as the name of one file the upload of the artifact accepts: each character it refuses in a path, and each
    path separator, is `_`; every other character stays. The caller writes `name` itself inside the file."""
    return _REFUSED_IN_AN_ARTIFACT.sub("_", name)


def _cores():
    where = os.environ.get("INVPW_CORE_DIR")
    if not where or not Path(where).is_dir():
        return None, []
    owner = os.environ.get("INVPW_CORE_OWNER")
    seen = (path for path in Path(where).glob("core*") if path.is_file() and _visible_to(path.name, owner) and not started_by_another(path))
    return Path(where), sorted(seen, key=lambda path: path.stat().st_mtime)


def _visible_to(name, owner):
    """A test with its own name (`owner`) sees only its cores, a test without one every core but those. A core name without a thread name (`core`, `core.<pid>`) is seen by both."""
    parts = name.split(".")
    if len(parts) < 2 or parts[1].isdigit():
        return True
    return parts[1] == owner if owner else not parts[1].startswith(OWNED)


def executable_of(core, command):
    """The executable the core's header names when it is a file, else `$INVPW_BINARY_PATH` (or `$STEALTHFOX_E2E_BINARY`), else None. Returns (path, how)."""
    header = ""
    try:
        done = subprocess.run(command + ["-batch", "-nx", "-c", str(core)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=HEADER_TIMEOUT_S)
        header = done.stdout.decode("utf-8", "replace")
    except Exception as exc:  # best effort
        header = "header unreadable: %r" % (exc,)
    match = _HEADER.search(header)
    named = match.group(1).split()[0] if match and match.group(1).split() else None
    if named and Path(named).is_file():
        return named, "from the core's header"
    for variable in ("INVPW_BINARY_PATH", "STEALTHFOX_E2E_BINARY"):
        if os.environ.get(variable) and Path(os.environ[variable]).is_file():
            return os.environ[variable], "from $%s (the header names %r)" % (variable, named)
    return None, "none (the header names %r)" % (named,)


def claim(core):
    """`core` renamed to `claimed.<pid>.<name>` in its folder, one atomic rename: of two tests (two workers) that see it, one only gets it.
    -> the path of the taken core, or None when another test took it first."""
    taken = core.with_name("%s%d.%s" % (CLAIMED, os.getpid(), core.name))
    try:
        os.rename(str(core), str(taken))
    except OSError:
        return None
    return taken


def gdb_text(core, into, name=None):
    """gdb's text of `core` in `into/<artifact_name(name)>.gdb.txt` (`name`: the core's name before it was taken; its own name by default), its first line
    `core: <name>`. One line saying what was done. Does not delete the core."""
    name = name or core.name
    command = gdb()
    size = core.stat().st_size
    if command is None:
        return "core %s (%d bytes, kernel.core_pattern %r) but gdb is not installed" % (name, size, core_pattern())
    exe, how = executable_of(core, command)
    argv = command + ["-batch", "-nx"]
    for line in GDB_COMMANDS:
        argv += ["-ex", line]
    argv += ([exe] if exe else []) + ["-c", str(core)]
    target = into / (artifact_name(name) + ".gdb.txt")
    try:
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=GDB_TIMEOUT_S)
        target.write_bytes(("core: %s\nexecutable: %s (%s)\n\n" % (name, exe, how)).encode("utf-8", "surrogateescape") + done.stdout)
        return "core %s (%d bytes): gdb exited %d, %d bytes of text in %s; executable %s" % (name, size, done.returncode, len(done.stdout), target.name, how)
    except Exception as exc:
        return "core %s (%d bytes): gdb failed: %r" % (name, size, exc)


def after_the_report(nodeid, when, failed):
    """After a phase (`setup`, `call`, `teardown`) of the test `nodeid`: see the module's docstring. Never raises."""
    try:
        failed_before = nodeid in _FAILED
        if failed:
            _FAILED.add(nodeid)
        if when == "teardown":
            _FAILED.discard(nodeid)
        where, cores = _cores()
        if where is None:
            return
        if failed or (failed_before and cores):
            into = evidence_root() / folder_name(nodeid)
            into.mkdir(parents=True, exist_ok=True)
            notes = ["%s failed (phase %s); INVPW_CORE_DIR %s, kernel.core_pattern %r, gdb %s" % (nodeid, when, where, core_pattern(), gdb())]
            if not cores:
                notes.append("no core file in %s" % where)
            for core in cores:
                taken = claim(core)
                if taken is None:
                    notes.append("core %s: taken by another test of the job before this one (a worker beside it): its text is in that test's folder or under %s/"
                                 % (core.name, AFTER_PASSING_FOLDER))
                    continue
                notes.append(gdb_text(taken, into, core.name))
                with contextlib.suppress(OSError):
                    taken.unlink()
            with open(str(into / "notes.txt"), "a", encoding="utf-8", errors="surrogateescape") as sink:
                sink.write("\n".join(notes) + "\n")
        elif when == "teardown" and cores:
            root = evidence_root()
            into = root / AFTER_PASSING_FOLDER / folder_name(nodeid)
            lines = []
            for core in cores:
                taken = claim(core)
                if taken is None:
                    continue
                into.mkdir(parents=True, exist_ok=True)
                lines.append("%s\t%s\n" % (nodeid, gdb_text(taken, into, core.name)))
                with contextlib.suppress(OSError):
                    taken.unlink()
            if lines:
                root.mkdir(parents=True, exist_ok=True)
                with open(str(root / AFTER_PASSING), "a", encoding="utf-8", errors="surrogateescape") as sink:
                    sink.writelines(lines)
    except Exception:  # the evidence is best effort: the test's own outcome is what counts
        pass
