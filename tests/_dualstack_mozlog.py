"""The Firefox log (``MOZ_LOG``) of the few runs of the dual-stack matrix that a diagnosis reads. Diagnosis only: a run with no log file is never red, and nothing here judges.

The log of the selected runs is written ONLY when the option ``DUALSTACK_MOZLOG`` is on (``diagnostic``; the ``dualstack_mozlog`` input of the e2e workflow sets it). A normal run has no log of ``nsHostResolver``
or ``TRR``: the names it asked are in the lab's DNS and its trap (``_dualstack_names.outside_the_zone``), and a browser that writes a log at level 5 is slower than one that does not. The runs observed by the
control of Happy Eyeballs (``nsHttp`` only) are not diagnostic and keep their log: cut to the lines of the control (``HappyEyeballs``, and ``Creating DnsAndConnectSocket``: a connection set up without it) in a normal run, whole in a diagnostic one (``observed_cut``).

Why these runs: two hypotheses of the report of run 48691380194 are open and the verdict cannot tell them apart, because it sees what the page reads and not what the browser did with the names (the first two runs below), and one fact of the retail browser is open for the same reason (the last).

* A/B, the HTTPS record behind SOCKS5 (``proxy-socks5-both-v4``): whether the browser asks for the HTTPS record at all when the proxy resolves the name (A) or asks and does not use the answer (B);
  ``nsHostResolver`` and ``TRR`` show the questions and ``nsHttp`` shows what the channel did with them.
* The race of the first visit to the HTTP/3 hint site (``direct-cli46``, ``remote-cli46`` and the retail reference they share, ``cli46/standard``): what the connection manager had when the first request was made
  (``nsHttp``), and when the answers of the resolver arrived (``nsHostResolver``).
* The retail browser of ``proxy-socks4-v6`` (``retail-clipx_socks4-v6_standard``): on Windows it does not start the ICE gathering in that cell (state ``new``, no candidate, the lab's STUN never asked), on Linux it does
  (``complete``). ``signaling:5`` (the PeerConnection and its ICE state) and ``mtransport:5`` (the transport and its gathering) of that run, on both systems, say where the gathering stops. The other four runs keep ``MOZ_LOG``.

The packets of the DNS in the namespace of the home client (``cli46``, ``DnsCapture``): on Linux, with the option on, ``tcpdump`` writes every packet to port 53 that the namespace sends or receives (UDP and TCP, IPv4 and IPv6) from the time the lab is up until the
part has run, and the file goes to the report as ``dns-cli46.pcap.gz`` next to ``dns-log.jsonl.gz``. It tells whether the answers the lab's DNS logged reached the client's namespace, and from which socket each question left. A capture that
cannot start or fails writes ``dns-cli46.pcap.txt`` with the reason, and the part goes on: it is data, never a verdict.

The log reaches the browser through the environment: the core keeps ``MOZ_LOG`` and ``MOZ_LOG_FILE`` out of the variables it removes (``invisible_core.environment.MOZ_DIAGNOSTICS``, kept by
``_engine_env.without_the_hosts``, called by ``launch.build_launch_env``), and the retail session starts the browser with the environment of its process. Firefox writes one file for each of its processes
(``%PID`` in the name of ``MOZ_LOG_FILE``); each is compressed with gzip when the run ends. No ``rotate``: the lines from the start are the point.
"""
from __future__ import annotations

import gzip
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

import _dualstack_heorder as heorder

#: The modules of the log and its two options (``sync``: written as they happen, ``timestamp``: a time on each line).
MOZ_LOG = "timestamp,sync,nsHttp:5,nsHostResolver:5,TRR:5"
#: The modules of the log of the retail browser of ``proxy-socks4-v6`` (see the docstring of the module).
SOCKS4_V6_MOZ_LOG = "timestamp,sync,signaling:5,mtransport:5"
#: The modules a diagnostic run adds to the log of every run the control observes, by side (the side is the first word of the run id, ``ours`` or ``retail``): where the first TLS handshake of a fresh browser waits (``pipnss``: the task that loads the loadable roots and the OS client certificates module; ``certverifier``: the start of each verification, which waits for that task), and for retail the socket transport.
TLS_GATE_MODULES: Dict[str, str] = {"retail": "pipnss:5,certverifier:5,nsSocketTransport:5", "ours": "pipnss:5,certverifier:5"}
#: The modules a diagnostic run gives EVERY retail run, observed by the control or not (``retail_logged``), at least: the log of the retail browser of each cell, whole, with the names its resolver asked and the system calls it made for them (``GetAddrInfo``).
RETAIL_DIAGNOSTIC_MODULES = "timestamp,sync,nsHttp:5,nsHostResolver:5,GetAddrInfo:5"
#: The runs that are logged, by the name of the run (``ours-<cell>``, ``retail-<reference>`` with ``/`` as ``_``), and the modules of each (see the docstring of the module).
RUN_MODULES: Dict[str, str] = {
    "ours-proxy-socks5-both-v4": MOZ_LOG,
    "ours-direct-cli46": MOZ_LOG,
    "ours-remote-cli46": MOZ_LOG,
    "retail-cli46_standard": MOZ_LOG,
    "retail-clipx_socks4-v6_standard": SOCKS4_V6_MOZ_LOG,
}
#: The runs that are logged: the keys of ``RUN_MODULES``, its one source.
SELECTED_RUNS: FrozenSet[str] = frozenset(RUN_MODULES)
LOG_PREFIX = "mozlog-"
LOG_SUFFIX = ".moz.log"
NO_FILE = "no file"


#: The variable that turns the diagnostic logs on, and the values that mean on.
OPTION = "DUALSTACK_MOZLOG"
_ON = ("1", "true", "yes", "on")


def diagnostic(environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the diagnostic logs are on: ``DUALSTACK_MOZLOG`` is ``1``, ``true``, ``yes`` or ``on`` (the environment of the process when ``environ`` is None). Anything else, or nothing, is off."""
    return (os.environ if environ is None else environ).get(OPTION, "").strip().lower() in _ON


def selected(run_id: str, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether ``run_id`` is logged for the diagnosis: it is one of ``SELECTED_RUNS`` and the option is on."""
    return run_id in SELECTED_RUNS and diagnostic(environ)


def retail_logged(run_id: str, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether ``run_id`` is a retail run (its id starts with ``retail-``) of a diagnostic run: each of them is logged, whether the control observes it or not, and its log goes to the report. Off with the option off."""
    return run_id.startswith("retail-") and diagnostic(environ)


def logged(run_id: str, observed: bool = False, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether the browser of ``run_id`` writes a log that is kept: the run is observed by the control, selected (``selected``) or a retail run of a diagnostic run (``retail_logged``)."""
    return observed or selected(run_id, environ) or retail_logged(run_id, environ)


def _joined(first: str, second: str) -> str:
    """The modules of ``first`` then those of ``second`` that ``first`` does not have (by name, without the level), as one ``MOZ_LOG`` value."""
    names = {part.split(":", 1)[0] for part in first.split(",") if part}
    return ",".join([part for part in first.split(",") if part] + [part for part in second.split(",") if part and part.split(":", 1)[0] not in names])


def logs_names(run_id: str) -> bool:
    """Whether the modules of ``run_id`` include the resolver's (``nsHostResolver``): its log is the one that says which names the browser resolved."""
    return "nsHostResolver" in RUN_MODULES.get(run_id, "")


def required_logs(made: Iterable[str], environ: Optional[Mapping[str, str]] = None) -> Dict[str, bool]:
    """The runs of ``made`` (the names of the runs a part made) that a diagnostic run requires a Firefox log from: for each one that ``selected`` says is logged, whether that log must also hold the lines of the resolver
    (``logs_names``). Empty when the option is off: a normal run has no such requirement."""
    return {run_id: logs_names(run_id) for run_id in sorted(made) if selected(run_id, environ)}


def file_stem(run_id: str) -> str:
    """The name of the files of a run: the side and the cell or reference are in ``run_id``; the process id (``%PID``) is put in by the browser."""
    return LOG_PREFIX + run_id + "."


def environment(run_id: str, folder: Path, observed: bool = False, environ: Optional[Mapping[str, str]] = None) -> Dict[str, str]:
    """The variables that give a run its log: its own modules (``RUN_MODULES``) for a run that is selected (with the option on, see ``selected``), those of the control (``heorder.MOZ_LOG``) for an observed run that is not (``observed``: the browser
    resolves the names itself, see ``_dualstack_matrix.observed_by_the_control``), nothing for any other. With the option on, an observed run also logs the modules of its side in ``TLS_GATE_MODULES``, and every retail run (``retail_logged``) logs at
    least ``RETAIL_DIAGNOSTIC_MODULES`` besides the modules it has."""
    chosen = selected(run_id, environ)
    if not logged(run_id, observed, environ):
        return {}
    modules = RUN_MODULES[run_id] if chosen else heorder.MOZ_LOG if observed else ""
    if observed and diagnostic(environ):
        extra = TLS_GATE_MODULES.get(run_id.split("-", 1)[0])
        if extra:
            modules = modules + "," + extra
    if retail_logged(run_id, environ):
        modules = _joined(modules, RETAIL_DIAGNOSTIC_MODULES)
    return {"MOZ_LOG": modules, "MOZ_LOG_FILE": str(Path(folder) / (file_stem(run_id) + "%PID" + LOG_SUFFIX))}


def observed_cut(run_id: str, environ: Optional[Mapping[str, str]] = None) -> Union[str, Tuple[str, ...]]:
    """The text a log line must hold to stay in the compressed log of ``run_id`` (the ``only`` of ``compress``): nothing is cut (``""``) for a run that ``selected`` logs, and, with the option on (``diagnostic``), for every run the
    control observes; ``heorder.LOG_MARKS`` (the lines of Happy Eyeballs and the lines of a connection set up without it, the ones the control reads and the artifact stays small with) otherwise. Why whole: the diagnosis measures, cell by cell, the time between
    the DNS prefetch of the channel of ``dual.test`` (``nsHttpChannel::MaybeStartDNSPrefetch``, nsHttpChannel.cpp:8577-8585, with Happy Eyeballs on) and ``BeginConnect`` on one side and the attempt of Happy Eyeballs (``HappyEyeballsConnectionAttempt``
    ctor) on the other; the ``nsHttp`` lines of the channel are not about Happy Eyeballs and a cut log has none of them. The control reads attempts from the lines that hold ``LOG_MARK`` and ignores the rest, so it reads a whole log as it reads a cut one."""
    return "" if selected(run_id, environ) or diagnostic(environ) else heorder.LOG_MARKS


def compress(run_id: str, folder: Path, only: Union[str, Sequence[str]] = "") -> List[Path]:
    """Each file the browser wrote for ``run_id`` in ``folder`` compressed to ``<file>.gz`` (the original removed); the compressed files, sorted. An empty list is a run with no file. With ``only``, the
    compressed file keeps the lines that hold that text (or one of those texts) and no other (the log of an observed run is cut to the lines the control reads: Happy Eyeballs and the connections set up without it, and the artifact stays small; ``observed_cut`` says when it is not cut)."""
    out: List[Path] = []
    for path in sorted(Path(folder).glob(file_stem(run_id) + "*")):
        if path.suffix == ".gz" or not path.is_file():
            continue
        target = path.with_name(path.name + ".gz")
        with open(path, "rb") as source, gzip.open(target, "wb") as sink:
            if only:
                needles = [n.encode("utf-8") for n in ([only] if isinstance(only, str) else only)]
                sink.writelines(line for line in source if any(n in line for n in needles))
            else:
                shutil.copyfileobj(source, sink)
        path.unlink()
        out.append(target)
    return out


# ---------------------------------------------------------------------------------------------------------------------------------------------- the packets of the DNS in the namespace of the client

CAPTURE_FILE = "dns-cli46.pcap"
CAPTURE_NAME = CAPTURE_FILE + ".gz"
CAPTURE_NOTE = CAPTURE_FILE + ".txt"
#: How long ``tcpdump`` has to say it listens, and to end after SIGTERM: bounds for a process that does not, never the pace of one that does.
CAPTURE_START_DEADLINE = 10.0
CAPTURE_STOP_DEADLINE = 10.0
LISTENING = "listening on"
STDERR_TAIL = 600


def capture_command(namespace: str, target: Path, platform: Optional[str] = None, environ: Optional[Mapping[str, str]] = None) -> Optional[List[str]]:
    """The command that captures the DNS packets of ``namespace`` into ``target`` (``tcpdump`` of every interface, a packet at a time, no names, port 53: UDP and TCP, IPv4 and IPv6, run as root so it can write where the
    lab's files are), or None when there is none to run: the option is off (``diagnostic``) or the system is not Linux (``platform``: ``sys.platform`` when None)."""
    if not diagnostic(environ) or not (sys.platform if platform is None else platform).startswith("linux"):
        return None
    return ["ip", "netns", "exec", namespace, "tcpdump", "-i", "any", "-U", "-n", "-Z", "root", "-w", str(target), "port", "53"]


class DnsCapture:
    """One capture of the DNS of a namespace for the length of a part (diagnosis only: nothing here raises into the part, nothing judges). ``start`` begins it when ``capture_command`` has a command; ``finish`` ends it and
    puts the file in a folder as ``CAPTURE_NAME``, or the reason there is none as ``CAPTURE_NOTE``; ``stop`` ends it (SIGTERM, then a kill after ``CAPTURE_STOP_DEADLINE``) and may be called again: it is also what the
    close of the lab calls, so that a part that fails closes the process too."""

    def __init__(self, namespace: str, work: Path, environ: Optional[Mapping[str, str]] = None, platform: Optional[str] = None,
                 popen: Callable[..., Any] = subprocess.Popen, clock: Callable[[], float] = time.monotonic) -> None:
        self.namespace, self.work, self.environ, self.platform, self._popen, self._clock = namespace, Path(work), environ, platform, popen, clock
        self.target = self.work / CAPTURE_FILE
        self.stderr_path = self.work / (CAPTURE_FILE + ".stderr.txt")
        self.process: Any = None
        self.problem = ""
        self._stderr: Any = None
        self._ended = False

    @property
    def wanted(self) -> bool:
        return capture_command(self.namespace, self.target, self.platform, self.environ) is not None

    def start(self) -> None:
        command = capture_command(self.namespace, self.target, self.platform, self.environ)
        if command is None:
            return
        try:
            self.work.mkdir(parents=True, exist_ok=True)
            self._stderr = open(self.stderr_path, "wb")
            self.process = self._popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self._stderr)
        except Exception as failure:      # noqa: BLE001  a capture that cannot start is a note, not a red part
            self.problem = "tcpdump could not be started: %s: %s" % (type(failure).__name__, failure)
            self._close_stderr()
            return
        deadline = self._clock() + CAPTURE_START_DEADLINE
        while self._clock() < deadline and self.process.poll() is None and LISTENING not in self._said():
            time.sleep(0.05)      # a bound on the process saying it listens, so the first packet is in the file: the capture is started before the first question

    def _said(self) -> str:
        try:
            return self.stderr_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def _close_stderr(self) -> None:
        if self._stderr is not None:
            try:
                self._stderr.close()
            except OSError:
                pass
            self._stderr = None

    def stop(self) -> None:
        if self._ended or self.process is None:
            return
        self._ended = True
        try:
            if self.process.poll() is None:
                self.process.send_signal(signal.SIGTERM)
                try:
                    self.process.wait(CAPTURE_STOP_DEADLINE)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(CAPTURE_STOP_DEADLINE)
            code = self.process.returncode
            if code not in (0, -signal.SIGTERM) and not self.problem:
                tail = self._said().strip()[-STDERR_TAIL:]
                self.problem = "tcpdump ended with exit %r before it was stopped, its stderr ends: %s" % (code, tail or "(nothing)")
        except Exception as failure:      # noqa: BLE001
            self.problem = self.problem or "tcpdump could not be stopped: %s: %s" % (type(failure).__name__, failure)
        finally:
            self._close_stderr()

    def finish(self, folder: Path) -> Optional[str]:
        """Stops the capture and writes into ``folder`` ``CAPTURE_NAME`` (the file, gzipped) or, when there is none, ``CAPTURE_NOTE`` with the reason; the name written, or None when no capture was wanted (option off, not Linux)."""
        if not self.wanted:
            return None
        self.stop()
        folder = Path(folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not self.problem and self.target.is_file():
                with open(self.target, "rb") as source, gzip.open(folder / CAPTURE_NAME, "wb") as sink:
                    shutil.copyfileobj(source, sink)
                return CAPTURE_NAME
            reason = self.problem or "tcpdump left no file (%s)" % ("it was never started" if self.process is None else "its stderr ends: " + (self._said().strip()[-STDERR_TAIL:] or "(nothing)"))
            (folder / CAPTURE_NOTE).write_text(reason + "\n", encoding="utf-8")
            return CAPTURE_NOTE
        except OSError as failure:      # noqa: BLE001
            self.problem = "the capture could not be copied: %s: %s" % (type(failure).__name__, failure)
            return None
