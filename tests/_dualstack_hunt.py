"""THE HUNT BRANCH ONLY (``hunt/g4-p34-onstartup-net``): it is never merged, and nothing here judges. It answers one question with the diagnostic run of the e2e workflow: does the start of our browser
(``onStartup`` of the profile, Nimbus, Remote Settings) touch the network, and when, against the commands the client sends it.

One cell of the matrix is hunted, ``direct-cli46`` of ours (the run ``ours-direct-cli46``), in three launches, each with its own Firefox log (``MOZ_LOG`` below), its own trace of the commands
of Juggler and its own line in ``hunt-report.json`` (the folder ``hunt`` of the report of the part, so in the artifact of the job):

* ``L1`` ``first``: a NEW persistent profile (a copy of the model that trusts the lab's CA), the page of the lab, and the wait for Nimbus to enrol the pinned record of the lab; the browser ends cleanly.
* ``L2`` ``returning``: the SAME profile, launched again and measured as the matrix always measures ours (this is the run whose record the verdict reads). The three logs are
  ``mozlog-ours-direct-cli46-L1.<pid>.moz.log.gz``, ``-L2`` and ``-L3``, in ``hunt/mozlog``.
* ``L3`` ``first-startup``: another NEW persistent profile and ``-first-startup`` on the command line of the browser. What it records: whether the launch succeeds, the seconds from the launch to the answer of
  ``Browser.enable``, to the return of the launch and to the first load of the page, and the output of the browser. A launch that fails or goes past ``LAUNCH_LIMIT_S`` is written and the run goes on.

The trace is a patch of ``invisible_core.juggler.connection.Connection._write``, the one place every command passes through (``send``, ``send_placed``, ``send_async``, ``startup_send`` and ``post`` all end
there), in the process of the cell: the wrapper runs in process, there is no other. Each line of a trace file is ``<time.monotonic()> <method>``. ``startup_send`` is also wrapped, to write when each
startup command was answered (``startup_replies`` of the report), on the same clock.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

import _dualstack_mozlog as mozlog

CELL = "direct-cli46"
SIDE = "ours"
RUN = "ours-" + CELL
#: The modules of the Firefox log of each of the three launches, in every dispatch, with or without the input ``dualstack_mozlog``.
MOZ_LOG = "timestamp,sync,nsHttp:5,nsSocketTransport:5,nsHostResolver:5"
LOG_FOLDER = "mozlog"
FIRST, RETURNING, FIRST_STARTUP = "first", "returning", "first-startup"
#: The label of each launch; the name of its run is ``<run>-L<n>`` (``run_id``).
LABELS = {FIRST: "L1", RETURNING: "L2", FIRST_STARTUP: "L3"}
FIRST_STARTUP_ARG = "-first-startup"
#: A launch that has not returned after this is written as it is and the run goes on (the launch of the core has its own bound of 60 s, so a launch past it ends in an error).
LAUNCH_LIMIT_S = 60.0
#: The end of the wait for the enrolment of Nimbus in L1: a bound for a browser that never gets there, never a pace.
ENROLMENT_SECONDS = 120.0
REPORT_FILE = "hunt-report.json"
ONLY_CELLS_VARIABLE = "DUALSTACK_ONLY_CELLS"
STORE_FILE = "ExperimentStoreData.json"
UPDATE_DONE_PREF = "app.update.lastUpdateTime.rs-experiment-loader-timer"


def applies(side: str, name: str) -> bool:
    """Whether the cell ``name`` run on ``side`` is the hunted one."""
    return side == SIDE and name == CELL


def folder_of(out: Path) -> Path:
    """The folder of the hunt: ``hunt`` beside the ``runs`` folder the record of the run is written in (the report folder of the part, which the job uploads whole)."""
    return Path(out).resolve().parent.parent / "hunt"


def only_cells(environ: Optional[Dict[str, str]] = None) -> frozenset:
    """The cells that the job of the hunt measures (``DUALSTACK_ONLY_CELLS``, ids separated by commas); empty: every cell of the part."""
    return frozenset(item.strip() for item in (os.environ if environ is None else environ).get(ONLY_CELLS_VARIABLE, "").split(",") if item.strip())


def run_id(label: str) -> str:
    """The name of the run whose Firefox log a launch writes: ``<run>-L1``, ``<run>-L2``, ``<run>-L3``."""
    return "%s-%s" % (RUN, LABELS[label])


def log_environment(label: str, folder: Path) -> Dict[str, str]:
    """The variables that give each launch its own log file in ``<folder>/mozlog`` (``%PID`` in the name, one file for each Firefox process, as the matrix's own logs have it). They replace whatever ``MOZ_LOG`` the run's
    environment held (the option ``dualstack_mozlog`` gives the run ``ours-direct-cli46`` the log of the diagnostic runs): the three launches always have these modules."""
    return {"MOZ_LOG": MOZ_LOG, "MOZ_LOG_FILE": str(Path(folder) / LOG_FOLDER / (mozlog.file_stem(run_id(label)) + "%PID" + mozlog.LOG_SUFFIX))}


def prepare_logs(folder: Path) -> None:
    """The folder the logs are written in (Firefox does not make it)."""
    (Path(folder) / LOG_FOLDER).mkdir(parents=True, exist_ok=True)


def compress_logs(folder: Path) -> Dict[str, List[str]]:
    """Each file the three launches left, compressed with gzip (the original removed), by label; run when the last browser has ended."""
    return {LABELS[label]: [path.name for path in mozlog.compress(run_id(label), Path(folder) / LOG_FOLDER)] for label in LABELS}


def trace_name(label: str) -> str:
    return "commands-%s-%s.txt" % (LABELS[label], label)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the trace of the commands

class _State:
    lock = threading.Lock()
    sink: Optional[Any] = None
    connection: Optional[Any] = None
    startup: List[Dict[str, Any]] = []
    installed = False


def install() -> None:
    """Patches ``Connection._write`` (every command, with ``time.monotonic()`` at the write) and ``Connection.startup_send`` (when each startup command was answered). Once; a patch that is already in is kept."""
    if _State.installed:
        return
    from invisible_core.juggler import connection as juggler

    cls = juggler.Connection
    original_write, original_startup = cls._write, cls.startup_send

    def _write(self: Any, msg: Dict[str, Any]) -> Any:
        with _State.lock:
            _State.connection = self
            if _State.sink is not None:
                _State.sink.write("%.6f %s\n" % (time.monotonic(), msg.get("method")))
                _State.sink.flush()
        return original_write(self, msg)

    def startup_send(self: Any, method: str, params: Optional[dict] = None) -> Any:
        sent = time.monotonic()
        try:
            return original_startup(self, method, params)
        finally:
            with _State.lock:
                _State.startup.append({"method": method, "sent": round(sent, 6), "answered": round(time.monotonic(), 6)})

    cls._write, cls.startup_send = _write, startup_send
    _State.installed = True


class Trace:
    """What a launch left: ``startup`` (the startup commands with the monotonic time each was sent and answered) and ``output`` (the last lines the browser printed, from the connection the commands went through)."""

    def __init__(self) -> None:
        self.startup: List[Dict[str, Any]] = []
        self.output: List[str] = []


@contextlib.contextmanager
def trace(path: Path) -> Iterator[Trace]:
    """The commands sent in the block are written to ``path`` (``<time.monotonic()> <method>``). ``Trace.startup`` and ``Trace.output`` are filled when the block ends, even by an error."""
    install()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    found = Trace()
    with open(path, "w", encoding="utf-8") as sink:
        with _State.lock:
            _State.sink, _State.connection, _State.startup = sink, None, []
        try:
            yield found
        finally:
            with _State.lock:
                _State.sink = None
                found.startup = list(_State.startup)
                connection = _State.connection
            try:
                output = getattr(connection, "output", None)
                found.output = list(output.tail(200)) if output is not None else []
            except Exception:      # noqa: BLE001  the output is a reading, never a reason for the launch to end otherwise
                found.output = []


# ---------------------------------------------------------------------------------------------------------------------------------------------- Nimbus, read from the profile

def enrolled(profile: Path) -> List[str]:
    """The active enrolments Nimbus wrote into ``ExperimentStoreData.json`` of ``profile`` (empty where it is not there, or is being written)."""
    store = Path(profile) / STORE_FILE
    try:
        data = json.loads(store.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted(slug for slug, item in data.items() if isinstance(item, dict) and item.get("active")) if isinstance(data, dict) else []


def update_done(profile: Path) -> bool:
    """Whether ``prefs.js`` of ``profile`` holds the pref the loader of Nimbus sets when its update has gone through every recipe (written when the browser ends cleanly)."""
    try:
        return re.search(r'^user_pref\("%s",' % re.escape(UPDATE_DONE_PREF), (Path(profile) / "prefs.js").read_text(encoding="utf-8"), re.M) is not None
    except OSError:
        return False


def wait_for_enrolment(profile: Path, seconds: float = ENROLMENT_SECONDS) -> Dict[str, Any]:
    """Waits until Nimbus has an active enrolment in ``profile`` (an event of its store file, polled), at most ``seconds``; what it saw and how long it took."""
    started = time.monotonic()
    found: List[str] = []
    while True:
        found = enrolled(profile)
        if found or time.monotonic() - started >= seconds:
            break
        time.sleep(0.25)
    return {"enrolled": found, "waited_s": round(time.monotonic() - started, 3), "timed_out": not found}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the report

def write_launch(folder: Path, label: str, info: Dict[str, Any]) -> Path:
    """Puts what is known of the launch ``label`` in ``hunt-report.json`` of ``folder`` (the file keeps what the other launches wrote)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / REPORT_FILE
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {"run": RUN, "labels": dict(LABELS), "launches": {}}
    report["launches"][LABELS[label] + " " + label] = info
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return path


def launch_summary(label: str, folder: Path, started: float, found: Trace, **fields: Any) -> Dict[str, Any]:
    """The part of the report that every launch has: its label, where its trace and its log are, the startup commands relative to ``started`` (``time.monotonic()`` just before the launch), and the browser's output."""
    answered = {item["method"]: round(item["answered"] - started, 3) for item in found.startup}
    return {"label": LABELS[label], "role": label, "commands_file": trace_name(label), "mozlog": "%s/%s<pid>%s.gz" % (LOG_FOLDER, mozlog.file_stem(run_id(label)), mozlog.LOG_SUFFIX),
            "launch_started_monotonic": round(started, 6), "startup_replies": found.startup, "seconds_to_answer": answered, "browser_output": found.output, **fields}


def write_logs(folder: Path, logs: Dict[str, List[str]]) -> None:
    """The compressed Firefox logs of each launch, by label, in ``hunt-report.json``."""
    path = Path(folder) / REPORT_FILE
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {"run": RUN, "labels": dict(LABELS), "launches": {}}
    report["mozlogs"] = logs
    path.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
