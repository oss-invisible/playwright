"""E2E: our browser reads, in the same dual-stack lab, what retail Firefox 162 reads (the verdict is "the same outcome as retail"), or the difference is declared.

The lab is ``_dualstack_lab`` (Linux: network namespaces, root; Windows: one loopback adapter, administrator); its servers are ``_dualstack_dns``, ``_dualstack_services`` (sites over h2 and h3, DoH, STUN, the
echoes the core asks where it leaves from), ``_dualstack_echo`` (plain HTTP), the fake proxies ``_dualstack_proxies`` and the resolver trap ``_dualstack_trap``. ``_dualstack_matrix`` holds the cases and the
verdict, ``_dualstack_cells`` is the executor of one cell. This file builds the lab, runs the references (retail) first and ours after, one browser at a time on the machine, hands the records to the verdict and
writes a report (JSON and Markdown, one pair for each part) in the folder ``DUALSTACK_REPORT_DIR`` names.

* ``DUALSTACK_PART`` (``i/n``): the cells of part ``i`` of ``n`` (``matrix.plan_parts``: a fixed division that keeps together the cells that ask the same retail references; ``python tests/_dualstack_matrix.py plan
  --parts N --platform linux|windows`` prints it); each part runs the references its own cells need, and one part of the division also runs the diagnoses.
* ``INVPW_BINARY_PATH`` is the engine under test and ``INVPW_RETAIL_FIREFOX`` the retail 162; either one missing is red, never a skip.
* The runs that ``he.control`` judges (``matrix.observed_by_the_control``) are browsers that COME BACK: a browser that has run before is enrolled by Nimbus in the rollouts of the record the lab pins (Happy Eyeballs among them) when it
  starts, while one on a new profile receives them seconds after it starts, racing its first page. Once per part and per side, before the references, ``make_model`` runs ``_dualstack_cells.py model`` (launch 1: a new profile that
  trusts the CA of the lab, Nimbus enrols, a clean quit) as a child process in the network of ``cli46``; each observed run of the side is then launch 2, on a copy of that model (``case["profile_model"]``). A model that was not made is a
  line of the controls and the observed runs of its side are not launched. The report puts the ``timeline`` of each of those runs (when the rollout pref arrived, when the first request started) next to its cell.
* The v6 the core declares is read from the environment of the browser's own process (``STEALTHFOX_WEBRTC_NETWORK``) while the cell runs: what the core wrote, never a comment.
* The known differences are ``tests/gates/dualstack_known_differences.json``: a difference nobody declares is red, and a declared one that is no longer seen is red. A reading of a cell that does not have one of its declared
  differences is made ``matrix.MORE_LOOKS`` more times (ours and the retail runs it is read against), and the difference is no longer seen only when none of the readings has it.
* Each known difference is measured against retail in the same run: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared.

Windows runs the cells it can (the dual-stack adapter with the ``--declared-exits`` of the services, and the ones of the proxies: an address of their own for each namespace of proxies) and says, with ``lab.WINDOWS_WHY_OS``, why each other one is not there; the report holds that perimeter.

Each cell runs in the lab of its home (``Perimeter.lab_home``): on Linux the one lab holds every home; on Windows the adapter is made for one home at a time (``lab.WindowsLab(label=...)``), so a part that has a cell of a home with IPv4
only (``direct-cli4``) runs everything of the dual-stack home (models, references, cells, diagnoses), closes that lab, builds the lab of the other home and runs the references and cells that belong to it (``matrix.homes_of_part``,
``run_matrix``). Each lab has its own ports, description, structure and models (a model profile trusts the CA of the lab it was made in), and the judgement reads each run in the lab it ran in.
"""
from __future__ import annotations

import contextlib
import functools
import gzip
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import psutil
import pytest

import _dualstack_cells as cells
import _dualstack_heorder as heorder
import _dualstack_latency as latency
import _dualstack_lab as lab
import _dualstack_machine_resolver as machine_questions_read
import _dualstack_matrix as matrix
import _dualstack_mozilla as mozilla
import _dualstack_mozlog as mozlog
import _dualstack_services as services
import _dualstack_structure as structure
import _firefox_background_hosts as background_hosts
import _dualstack_phases as phases
import _dualstack_proxies as proxies
import _lab_egress
import _retail_reference as retail
from _waits import wait_until

#: ``wall_clock``: the verdict of the cell ``names-only-h3-direct-home`` reads the Navigation Timing ``connectStart`` of its page against half of the idle timeout of HTTP/3 of the browser (``matrix.check_connect_start``): a duration that
#: a machine with no CPU left stretches. The three tests of this file share one fixture that runs every cell of the part (the cells are not tests), so the module is the narrowest unit that runs the cell, and it runs in the serial lane,
#: the whole machine to itself.
pytestmark = [pytest.mark.e2e, pytest.mark.wall_clock]

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CELLS_SCRIPT = HERE / "_dualstack_cells.py"
MATRIX_SCRIPT = HERE / "_dualstack_matrix.py"
PROXIES_SCRIPT = HERE / "_dualstack_proxies.py"
SERVICES_SCRIPT = HERE / "_dualstack_services.py"
BINARY_VARIABLE = "INVPW_BINARY_PATH"
#: The end of a hang of one cell (a deadline, never an expectation: a healthy cell ends far before it; below the 15 minutes of the work of a leg, so a run that hangs is cut here and named, not cancelled with its job) and the step of the look at the browser's environment.
CASE_DEADLINE_S = 600.0
#: The end of the launch that reads the prefs of ours (``read_build_prefs``), shorter than a run: it starts a browser, reads one value and closes it. It comes before the run, so both can be cut in one job: ``PREFS_DEADLINE_S + CASE_DEADLINE_S``
#: is 780 s, below the 15 minutes (900 s) of the work of a leg (the rows of ``ci/required-suites.json`` are longer by the slow downloads), and a hang of either is named here and not cancelled with the job.
PREFS_DEADLINE_S = 180.0
WATCH_STEP_S = 0.05
#: The end of the wait for the listener of a site to count the datagram the test sent it (``send_udp_probe``): a guard against a block, never an expectation. When it ends the record of the run says so (``udp_probe``, ``counted`` false) and the check reads ``blocked: ...`` (red, never green: ``matrix.blocked_probe_reading``), which is not the unmeasured of a listener that was shown to hear nothing.
PROBE_DEADLINE_S = 60.0
LINUX, WINDOWS = "linux", "windows"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab

@dataclass
class World:
    """The lab as built: where each run goes (a prefix of the command), what the servers published, and where their records are."""
    platform: str
    work: Path
    ports: matrix.Ports
    ca_bundle: Path
    geoip: Path
    prefix: Callable[[str], List[str]]
    services_log: Path
    proxy_logs: List[Path]
    trap_log: Optional[Path]
    description: Dict[str, Any]
    #: The record of the lab's DNS: every question of every client, the core's own before the launch of a browser included (a run begins at its mark).
    dns_log: Optional[Path] = None
    #: The compressed Firefox logs of the runs of ``mozlog.SELECTED_RUNS`` that ran, by run (an empty list: the run left no file). Diagnosis only.
    mozlogs: Dict[str, List[Path]] = field(default_factory=dict)
    #: For a log, the number of its first records that are the lab's own diagnosis (the questions of ``WindowsLab.dns_proof``), not of any run: no run reads them, whatever its mark is.
    diagnostic: Dict[Path, int] = field(default_factory=dict)
    #: For a log written by a server that queues its records (the DNS of the lab and the trap: ``ServerProcess.flush``), the call that returns once every query the server answered before it is in the file. A reader of
    #: such a log calls it first: a client that has its answer may have it before the record is written.
    flushers: Dict[Path, Callable[[], None]] = field(default_factory=dict)
    #: The file of the network's latency (``_dualstack_latency``): the lab's DNS and DoH read it at each question; ``set_network`` writes it.
    latency: Optional[Path] = None
    #: What the system says of the structure that closes the lab (``_dualstack_structure.read_back``), read at the end of the runs and before the teardown; None while it was not read (the verdict says so, red).
    structure: Optional[Dict[str, Any]] = None
    #: The build of the Windows of this host (``matrix.host_windows_build``), None on Linux: the verdict closes an entry with a ``reference`` when it is 22000 or more (a Windows 11 host: the retail of the lab is not below it).
    windows_build: Optional[int] = None
    #: The capture of the DNS packets in the namespace of the home client (``mozlog.DnsCapture``): Linux, diagnostic run only; None otherwise. Diagnosis only: nothing judges it.
    capture: Optional[mozlog.DnsCapture] = None
    #: The home this lab was built for (``lab.client``'s label; ``Perimeter.lab_home`` of the cells that run in it): the dual-stack one, unless Windows was asked for another (``build_world``).
    home: str = lab.DUAL_STACK
    #: The call that closes this lab and every server in it (``run_matrix`` calls it, after reading the structure, before the lab of the next home is built); None where whoever built the world closes it.
    close: Optional[Callable[[], None]] = None
    #: The processes of the fake proxies (one per namespace on Linux, one in all on Windows), each started to answer ``lab.RESET_COMMAND``: ``reset_proxies`` asks every one before a run, so that the doubles of the classes
    #: that keep a state are new for each run (retail, ours, diagnosis) and not left as the run before left them. Empty where the world has none (a stand-in).
    proxy_servers: List[lab.ServerProcess] = field(default_factory=list)

    def reset_proxies(self) -> None:
        """Put every proxy of every process of proxies back to what a new one has and return once each process has said so (``ServerProcess.reset``). ``lab.LabError`` when one does not answer."""
        for server in self.proxy_servers:
            server.reset()

    def mark_proxies(self) -> None:
        """Ask every process of proxies to write the mark of its proxies and return once each has said so (``ServerProcess.mark``): the requests a proxy had received up to now are told from the ones that come after. ``lab.LabError`` when one does not answer."""
        for server in self.proxy_servers:
            server.mark()

    def set_network(self, held: Optional[str], aaaa_first: bool, doh_aaaa_first: bool = False, hold_https: bool = True, tls_after_ipv6: bool = False, https_after_addresses: bool = False, https_after_answers: Tuple[str, ...] = (), https_first: bool = False) -> None:
        """The network the next run is made in: the answer of type ``held`` of a name that has both families waits until the site has accepted a connection of the same client over the other family (``_dualstack_latency``; ``latency.RELEASE_GUARD_SECONDS``
        is the one time, a guard: when it runs out the control reads a lab blocked), at the lab's DNS and DoH, whoever asks (both browsers, the proxies); ``held`` None holds nothing (``Cell.held`` of every cell but the twin). ``aaaa_first`` is the condition ``matrix.AAAA_FIRST`` of the run (``Cell.aaaa_first``, ``Reference.aaaa_first``): the lab sends the A answer of a name only after it has sent the AAAA of the
        same name to the same client. ``tls_after_ipv6`` (``Cell.tls_after_ipv6``) holds the TLS of the IPv4 connection until the IPv6 one completed. ``doh_aaaa_first`` (``Cell.doh_aaaa_first``, a run of ours behind a road) is the order of the DoH alone: its n-th A after its n-th AAAA.
        ``https_after_addresses`` (``Cell.https_after_addresses``) holds the HTTPS record of a name until the A and the AAAA questions of the client arrived; ``https_after_answers`` (``Cell.https_after_answers``) until the answers of those types were sent.
        ``https_first`` (``Cell.https_first``) is the mirror: the answers of the addresses of a name with an HTTPS record wait until that record was sent."""
        if self.latency is not None:
            latency.write_network(self.latency, held, [matrix.destination_host(d) for d in matrix.HE_DESTINATIONS], aaaa_first=aaaa_first, doh_aaaa_first=doh_aaaa_first, **({} if hold_https else {"hold_https": False}), **({"tls_after_ipv6": True} if tls_after_ipv6 else {}), **({"https_after_addresses": True} if https_after_addresses else {}), **({"https_after_answers": https_after_answers} if https_after_answers else {}), **({"https_first": True} if https_first else {}),
                                  **({"tls_names": [matrix.destination_host("dual")]} if tls_after_ipv6 and held is None else {}))

    def read(self, path: Path) -> List[Dict[str, Any]]:
        """The records of ``path``, every one that its server had answered before this call included."""
        barrier = self.flushers.get(path)
        if barrier is not None:
            barrier()
        return lab.read_jsonl(path)

    def marks(self) -> Dict[Path, int]:
        return {path: max(len(self.read(path)), self.diagnostic.get(path, 0)) for path in [self.services_log] + self.proxy_logs + ([self.dns_log] if self.dns_log is not None else []) + ([self.trap_log] if self.trap_log is not None else [])}

    def since(self, marks: Dict[Path, int], path: Path) -> List[Dict[str, Any]]:
        """The records of ``path`` that belong to the run begun at its mark (``matrix.after_the_mark``: by order of arrival, and none of a connection that was accepted before the mark)."""
        return matrix.after_the_mark(self.read(path), max(marks.get(path, 0), self.diagnostic.get(path, 0)))


def _start(stack: contextlib.ExitStack, name: str, prefix: Sequence[str], argv: Sequence[str], folder: Path, flushable: bool = False, resettable: bool = False) -> lab.ServerProcess:
    server = lab.ServerProcess(name, list(prefix) + list(argv), folder, flushable, resettable)
    stack.callback(server.stop)
    server.start()
    return server


def _read_ports(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _proxy_places(platform: str) -> List[Tuple[str, str, List[str], str]]:
    """``(name of the process, namespace or "", the proxies' ``where`` values, the address it listens on)`` for each process of proxies: one per namespace on both systems (on Windows the namespaces are no namespace, and the
    process of each one leaves from the exit of its own, ``lab.proxy_exits``)."""
    if platform == WINDOWS:
        return [("proxies-px", "", [matrix.WHERE_PX], lab.SITE4), ("proxies-pxa", "", [matrix.WHERE_CTX], lab.SITE4)]
    return [("proxies-px", lab.router("px").ns, [matrix.WHERE_PX], lab.PROXY_LAN4),
            ("proxies-pxa", lab.router(lab.CONTEXT_PROXY).ns, [matrix.WHERE_CTX], lab.context_proxy_host(4))]


def _trust_of_the_lab(work: Path, *bundles: Path) -> Path:
    """The file every client of the lab is given to trust it (``REQUESTS_CA_BUNDLE`` of the core, the root imported into the retail profile): the authorities of the lab, the one of the sites and the one of the
    HTTPS proxies, both made by ``LabAuthority`` and nothing else. The certificate of an HTTPS proxy is then verified like every other one, by the core that measures the exit through it and by the browser."""
    joined = work / "lab-trust.pem"
    joined.write_bytes(b"".join(path.read_bytes().rstrip(b"\n") + b"\n" for path in bundles))
    return joined


def prove_the_dns(windows: Any, dns_log: Path, description: Dict[str, Any], say: Callable[[str], None], flush: Callable[[], None] = lambda: None) -> Dict[Path, int]:
    """The proof of the Windows DNS (``WindowsLab.dns_proof``: the rule, A and AAAA of dual.test, the cache cleared again), made once the lab's DNS answers and before any run: the text is printed with ``say`` and
    kept in ``description``; what comes back is the number of records of the lab's DNS log that the proof made (``World.diagnostic``), which no run reads: ``flush`` is called first, so the count holds every
    question the proof was answered. Never raises, except what ``flush`` raises: it is a reading, not a judgement."""
    try:
        proof = windows.dns_proof()
    except Exception as failure:      # noqa: BLE001
        proof = "the proof could not be made: %s: %s" % (type(failure).__name__, failure)
    description["dns_proof"] = proof
    try:
        say("[dns proof] Windows, with the rule in and the DNS of the lab answering:\n" + proof)
    except Exception as failure:      # noqa: BLE001
        description["dns_proof_print_error"] = "%s: %s" % (type(failure).__name__, failure)
    flush()
    return {dns_log: len(lab.read_jsonl(dns_log))}


def build_world(stack: contextlib.ExitStack, work: Path, say: Callable[[str], None] = lambda text: None, home: str = lab.DUAL_STACK) -> World:
    """Builds the lab of this system and starts everything in it; ``stack`` closes it all, the lab last. Raises ``lab.LabError`` (or the error of a server) when something cannot be made. ``say`` prints a line
    of the diagnosis where the job's log shows it (on Windows, what the system answers for ``dual.test`` once the rule and the lab's DNS are up). ``home`` is the home whose lab Windows builds (``lab.WindowsLab(label=home)``:
    the families of the adapter, and the exits its services declare, are the home's); the lab of Linux holds every home, and ``home`` there can only be the dual-stack one. The families of the lab, which its DNS binds and its
    services serve, come from ``WindowsLab.families`` on Windows (the families of the home) and are ``lab.ALL_FAMILIES`` on Linux."""
    platform = LINUX if sys.platform.startswith("linux") else WINDOWS
    if platform == LINUX and home != lab.DUAL_STACK:
        raise ValueError("the lab of Linux holds every home at once: it is not built for the home %r" % home)
    work.mkdir(parents=True, exist_ok=True)
    description: Dict[str, Any] = {"platform": sys.platform}
    if platform == LINUX:
        linux = lab.LinuxLab()
        stack.callback(linux.teardown)
        linux.build()
        description["linux"] = linux.describe()
        server_prefix, server_ns = linux.exec_prefix(lab.server_ns()), lab.server_ns()
        prefix_of: Callable[[str], List[str]] = lambda label: linux.exec_prefix(lab.client(label).ns)      # noqa: E731
        families: Sequence[int] = lab.ALL_FAMILIES
        extra_services: List[str] = []
    else:
        windows = lab.WindowsLab(label=home)
        stack.callback(lambda: lab.WindowsLab.teardown(windows.nrpt_rule, dns_client=windows.dns_client))
        windows.build()
        stack.callback(machine_questions_read.restore_channel, machine_questions_read.enable_channel())      # the event log of the DNS client, which says which process asked (``_dualstack_machine_resolver``), is on and large enough for the whole run
        stack.callback(machine_questions_read.restore_process_audit, machine_questions_read.enable_process_audit())      # the Security log records each process born with its command line, which is where the line of a process that ended before it was read is taken from
        description["windows"] = windows.state()
        server_prefix, server_ns = [], lab.LABEL_ON_WINDOWS
        prefix_of = lambda label: []      # noqa: E731
        families = windows.families
        client = lab.client(home)
        extra_services = ["--declared-exits"] + [client.exit_address(family) for family in families]
    zone = work / "zone.json"
    lab.run([sys.executable, str(SERVICES_SCRIPT), "zone", "--out", str(zone)])
    dns_log = work / "dns-log.jsonl"
    network = work / latency.PROFILE_FILE
    latency.write_network(network, None, [matrix.destination_host(d) for d in matrix.HE_DESTINATIONS])
    dns_server = _start(stack, "dns", server_prefix, lab.dns_argv(server_ns, dns_log, network, families, home if platform == WINDOWS else None) + ["--zone", str(zone)], work, flushable=True)
    flushers: Dict[Path, Callable[[], None]] = {dns_log: dns_server.flush}
    diagnostic = prove_the_dns(windows, dns_log, description["windows"], say, dns_server.flush) if platform == WINDOWS else {}
    out, ports_file = work / "services", work / "services-ports.json"
    _start(stack, "services", server_prefix, [sys.executable, str(SERVICES_SCRIPT), "serve", "--out", str(out), "--ports-file", str(ports_file), "--namespace", server_ns, "--latency", str(network)] + extra_services, work)
    _start(stack, "echo", server_prefix, lab.echo_argv(work / "echo-log.jsonl", work / "echo-port.json", network), work)
    published = _read_ports(ports_file)
    trap_log: Optional[Path] = None
    if platform == LINUX:
        trap_log = work / "trap-log.jsonl"
        flushers[trap_log] = _start(stack, "trap", linux.exec_prefix(lab.router("px").ns), lab.trap_argv(lab.router("px").ns, trap_log), work, flushable=True).flush
    allow = work / "allow.json"
    allow.write_text(json.dumps(matrix.allowed_networks()), encoding="utf-8")
    authority = services.LabAuthority(work / "proxy-authority")
    proxy_ports: Dict[str, Tuple[str, int]] = {}
    proxy_logs: List[Path] = []
    proxy_servers: List[lab.ServerProcess] = []
    configs_of: Dict[str, List[Dict[str, Any]]] = {}
    for name, namespace, wheres, host in _proxy_places(platform):
        certificate = authority.issue(name, [], [host])
        configs_of[name] = [item for where in wheres for item in matrix.proxy_configs(where, host, (str(certificate[0]), str(certificate[1])), int(published["site"]))]
    for name, namespace, _wheres, _host in _proxy_places(platform):
        config, log, listed = work / (name + "-config.json"), work / (name + "-log.jsonl"), work / (name + "-ports.json")
        config.write_text(json.dumps(configs_of[name]), encoding="utf-8")
        prefix = linux.exec_prefix(namespace) if platform == LINUX else []
        argv = [sys.executable, str(PROXIES_SCRIPT), "serve", "--config", str(config), "--dns", lab.DNS4, "--dns-port", str(lab.DNS_PORT), "--log", str(log), "--allow", str(allow),
                "--ports-file", str(listed)]
        if platform == WINDOWS:
            argv += ["--declared-exits", *lab.proxy_exits(wheres[0], home)]      # the proxies of a namespace leave from the exits of their own (held on the adapter), as in the namespace of Linux: a site reads the exit of the road it came by
        proxy_servers.append(_start(stack, name, prefix, argv, work, resettable=True))
        proxy_logs.append(log)
        proxy_ports.update({key: (item["host"], int(item["port"])) for key, item in _read_ports(listed)["ports"].items()})
    capture: Optional[mozlog.DnsCapture] = None
    if platform == LINUX:
        capture = mozlog.DnsCapture(lab.client(lab.DUAL_STACK).ns, work)      # the lab is up and nothing has asked yet: the capture starts before the models and the runs, and stops before the lab comes down
        stack.callback(capture.stop)
        capture.start()
    geoip = work / "geoip-aio-all.mmdb"
    geoip.write_bytes(_lab_egress.lab_database_bytes())
    ports = matrix.Ports(site=int(published["site"]), hint=int(published["hint"]), stun=int(published["stun"]), echo=lab.read_echo_port(work / "echo-port.json"), proxies=proxy_ports, plain=int(published["plain"]), plain_page=int(published["plain-page"]))
    return World(platform, work, ports, _trust_of_the_lab(work, out / services.CA_BUNDLE_NAME, authority.bundle), geoip, prefix_of, out / services.LOG_NAME, proxy_logs, trap_log, description, dns_log, diagnostic=diagnostic, flushers=flushers, latency=network, windows_build=matrix.host_windows_build(), capture=capture, home=home, proxy_servers=proxy_servers)


# ---------------------------------------------------------------------------------------------------------------------------------------------- one run

def declared_in_tree(pid: int) -> Optional[str]:
    """The value of ``STEALTHFOX_WEBRTC_NETWORK`` in the environment of the process ``pid`` or of one below it (the browser the core launched), None when none carries it (yet)."""
    try:
        root = psutil.Process(pid)
        family = [root] + root.children(recursive=True)
    except psutil.Error:
        return None
    for process in family:
        try:
            value = process.environ().get(cells.core_environment.WEBRTC_NETWORK)
        except (psutil.Error, OSError, NotImplementedError):
            continue
        if value:
            return value
    return None


class DeclarationWatch:
    """A thread that looks, with a deadline and until it sees it, at the environment of the browser started below ``pid``: what the core declared to the engine."""

    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.value: Optional[str] = None
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._run, name="declaration-watch", daemon=True)

    def _seen(self) -> bool:
        if self._stopped.is_set():
            return True
        self.value = declared_in_tree(self.pid)
        return self.value is not None

    def _run(self) -> None:
        wait_until(self._seen, CASE_DEADLINE_S, lambda: time.sleep(WATCH_STEP_S))

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> Optional[str]:
        self._stopped.set()
        self._thread.join(30)
        return self.value


#: The most records of one server's log kept in the file of a run that failed or was cut (the last ones: a log that long is read where it is, in the logs of the lab).
SERVERS_ROWS_KEPT = 2000


def _failed_record(side: str, name: str, why: str) -> Dict[str, Any]:
    record = cells.new_record(side, name)
    record["launch"] = {"ok": False, "error": {"class": "CellDidNotRun", "message": why}}
    record["errors"].append(why)
    return record


def _command(executor: str, side: str, case: Path, out: Path, world: World) -> List[str]:
    if executor == matrix.EXECUTOR_CELLS:
        return [sys.executable, str(CELLS_SCRIPT), "run", "--side", side, "--case", str(case), "--out", str(out)]
    if executor == matrix.EXECUTOR_PLAIN:
        return [sys.executable, str(MATRIX_SCRIPT), matrix.EXECUTOR_PLAIN, "--side", side, "--echo-port", str(world.ports.echo), "--case", str(case), "--out", str(out)]
    if executor == matrix.EXECUTOR_PRECONNECT:
        return [sys.executable, str(MATRIX_SCRIPT), matrix.EXECUTOR_PRECONNECT, "--side", side, "--site-log", str(world.services_log), "--case", str(case), "--out", str(out)]
    return [sys.executable, str(MATRIX_SCRIPT), matrix.EXECUTOR_CONTEXT, "--case", str(case), "--out", str(out)]


#: The bound of the wait for the end of the thread that relays the requests for a mark once the executor has ended (the end of its standard output is the event; a browser that outlived its executor and still holds the pipe is what this bounds).
MARK_RELAY_JOIN_S = 30.0


def _relay_marks(world: World, process: "subprocess.Popen[str]", failures: List[str]) -> None:
    """The channel of the executor of a run of ours that has a road: every line ``lab.MARK_REQUEST`` it writes on its standard output is a request for a mark of the proxies, made once its launch has returned and before its first page
    (``_dualstack_cells.ask_for_mark``). Each is relayed as ``World.mark_proxies`` (every process of proxies writes the marks of its proxies and says so) and answered on the standard input of the executor: ``lab.MARK_ANSWER``,
    or ``lab.MARK_FAILED`` (with the lab error in ``failures``) when a process of proxies did not answer. Any other line the executor, or a browser that inherited its standard output, writes is read and dropped, so that
    nothing blocks on a full pipe. Ends at the end of the standard output."""
    assert process.stdin is not None and process.stdout is not None
    for line in process.stdout:
        if line.strip() != lab.MARK_REQUEST:
            continue
        try:
            world.mark_proxies()
            answer = lab.MARK_ANSWER
        except lab.LabError as failure:
            failures.append(str(failure))
            answer = lab.MARK_FAILED
        try:
            process.stdin.write(answer + "\n")
            process.stdin.flush()
        except (OSError, ValueError):
            pass      # the executor is gone: what it still writes is read to its end


#: What the home sends to the UDP port of the site before a run that counts datagrams: one datagram per family, from a socket of its own, with the head ``matrix.UDP_PROBE``.
PROBE_CODE = (
    "import socket, sys\n"
    "for family, address in ((socket.AF_INET, sys.argv[1]), (socket.AF_INET6, sys.argv[2])):\n"
    "    sock = socket.socket(family, socket.SOCK_DGRAM)\n"
    "    sock.sendto(bytes.fromhex(sys.argv[4]), (address, int(sys.argv[3])))\n"
    "    sock.close()\n")


def send_udp_probe(world: World, net: str, marks: Dict[Path, int]) -> bool:
    """A datagram of the test to the UDP port of the hint site, over IPv4 and over IPv6, from the namespace of the home ``net``, and the wait (an event: the record of the site, ``PROBE_DEADLINE_S`` only a guard) until the listener of the site has
    counted both. It is the proof that a count of zero in ``matrix.check_direct_udp`` is not a deaf listener: the same road that a datagram of the browser around the proxy would take. Linux only (the cell is: ``Cell.windows_key``). True when the listener counted both, False when the guard ended the wait: ``execute`` writes it in the record of the run."""
    sent = subprocess.run(world.prefix(net) + [sys.executable, "-c", PROBE_CODE, lab.SITE4, lab.SITE6, str(world.ports.hint), matrix.UDP_PROBE.hex()], capture_output=True, text=True, check=False)
    counted = wait_until(lambda: len({r.get("family") for r in world.since(marks, world.services_log) if r.get("event") == "datagram" and r.get("head") == matrix.UDP_PROBE.hex()}) == 2, PROBE_DEADLINE_S, lambda: time.sleep(WATCH_STEP_S))
    if sent.returncode:
        sys.stderr.write("the datagrams of the probe were not sent from %s: %s\n" % (net, (sent.stderr or sent.stdout).strip()))
    return counted


def probe_relay(world: World, net: str, module: Any, road: matrix.Road) -> Dict[str, Any]:
    """The probe of the laboratory of the double of a class (``module.probe_argv``, ``module.probe_problems``), made before the leg of ours of a cell the module lists in ``PROBED_CELLS``: the client of the probe runs in the namespace of the home ``net`` (as ``send_udp_probe``), through
    the double of ``road``, and prints one line of JSON; then every process of proxies writes its mark (``World.mark_proxies``), so that the log holds every record of the double for the probe, and the records of the road written since the marks taken before the probe are
    read, and the wait is for the record of the association being closed (an event of the log, ``PROBE_DEADLINE_S`` only a guard: when the guard ends it, the client is ``{"error": ...}`` with the name of the wait, a lab error), so that no record of the probe is written after the marks of the run. ``{"client": the answer of the client, "records": the records of the double on ``road``}``: a client that
    cannot run or whose answer cannot be read is ``{"error": the reason}``, which ``module.probe_problems`` says is a lab error; nothing here raises for a double that does not do what the class says. The caller, ``execute``, calls this BEFORE it takes the marks of the run: the records of the
    probe are in no slice of the run (``World.since``, ``matrix.after_the_mark``), so they are in no reading and not in ``rule_fired``."""
    host, port = world.ports.proxies[road.name]
    before = world.marks()
    client: Dict[str, Any]
    try:
        done = subprocess.run(world.prefix(net) + module.probe_argv(host, port, services.STUN4, PROBE_DEADLINE_S), capture_output=True, text=True, check=False, timeout=PROBE_DEADLINE_S * 2)
        lines = [line for line in done.stdout.splitlines() if line.strip()]
        client = json.loads(lines[-1]) if lines else {"error": "the client of the probe exited %s and printed nothing: %s" % (done.returncode, (done.stderr or "").strip()[-300:])}
    except (OSError, ValueError, subprocess.SubprocessError) as failure:
        client = {"error": "the client of the probe could not be run or read: %s: %s" % (type(failure).__name__, failure)}

    def written() -> List[Dict[str, Any]]:
        return [r for path in world.proxy_logs for r in world.since(before, path) if r.get("proxy") == road.name]

    try:
        world.mark_proxies()
    except lab.LabError as failure:
        client = {"error": "the proxies did not write their marks after the probe: %s" % failure}
    if client.get("associated") and not wait_until(lambda: any(r.get("command") == "UDP_ASSOCIATE" and r.get("outcome") == proxies.CLOSED for r in written()), PROBE_DEADLINE_S, lambda: time.sleep(WATCH_STEP_S)):
        # The guard ended the wait: a record of the probe may still come after the marks of the run, so it is a lab error with its name, never a silence (``module.probe_problems`` reads ``error``).
        client = {**client, "error": "the double wrote no closed record of the association of the probe within PROBE_DEADLINE_S (%g s)" % PROBE_DEADLINE_S}
    return {"client": client, "records": written()}


def _prefs_unmeasured(case: Dict[str, Any], why: str, seconds: Optional[float] = None) -> Dict[str, Any]:
    """The answer of the command ``prefs`` that could not be had: every pref of the case ``unmeasured`` and the reason, never a value and never an exception. ``seconds``: how long the command ran (``read_build_prefs``)."""
    return {"build_prefs": {name: cells.pref_reading(None) for name in case["read_prefs"]}, "errors": ["build_prefs: %s" % why], "launch": None, "seconds": seconds}


def read_build_prefs(world: World, run_id: str, side: str, case: Dict[str, Any], case_file: Path, kept: Path, net: str) -> Dict[str, Any]:
    """The prefs of the build of ours that the case names (``read_prefs``), read from the browser itself by the command ``prefs`` of the executor (``cells.read_ours_prefs``): ours is launched once more, as the run launches it plus Marionette,
    in the same network, BEFORE the run (``execute`` calls this ahead of the marks of the run's slice, so what that launch asks of the lab is in none of the run's records, ``matrix.after_the_mark``); it is closed when the command ends, at
    ``PREFS_DEADLINE_S`` at the latest. ``{"build_prefs": ..., "errors": ..., "launch": ..., "seconds": ...}``: a command that wrote no answer, an answer that is cut or has not the shape, is every pref ``unmeasured`` and the reason in ``errors``,
    never a value. ``seconds`` is how long the command ran (wall clock, from its start to the end of its tree): a measure that ``execute`` records (``build_prefs_launch_seconds``), never judged, so no threshold reads it.

    The limit of the mark, accepted: ``execute`` takes the marks of the logs of the lab (``World.marks``) right after this returns, that is once the process tree of this launch has ended: the command came back by itself (it closed
    its browser before it wrote its answer) or ``lab.kill_tree`` closed the tree at the deadline. The mark is taken on that event and not after a time, so nothing waits for a late record. A server may still write, after the mark, the
    record of a connection that this launch made before the tree ended; ``World.since`` / ``matrix.after_the_mark`` leave out every record of a connection accepted before the mark, so that record is not the run's."""
    answer_file = kept / (run_id + ".prefs.json")
    answer_file.unlink(missing_ok=True)
    why = ""
    env = {k: v for k, v in os.environ.items() if k != cells.core_environment.WEBRTC_NETWORK}
    started = time.monotonic()
    with open(kept / (run_id + ".prefs.stderr.txt"), "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(world.prefix(net) + [sys.executable, str(CELLS_SCRIPT), "prefs", "--side", side, "--case", str(case_file), "--out", str(answer_file)], env=env, stdout=subprocess.DEVNULL, stderr=stderr, text=True)
        try:
            process.communicate(timeout=PREFS_DEADLINE_S)
        except subprocess.TimeoutExpired:
            lab.kill_tree(process.pid)
            process.communicate()
            why = "the command prefs of %s did not end in %.0f s" % (run_id, PREFS_DEADLINE_S)
    seconds = round(time.monotonic() - started, 3)
    if not answer_file.is_file():
        return _prefs_unmeasured(case, why or "the command prefs exited %s and wrote no answer" % process.returncode, seconds)
    try:
        answer = json.loads(answer_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as failure:      # a file that was cut (the tree was killed while it wrote) is not an answer
        return _prefs_unmeasured(case, "%sthe answer of the command prefs of %s cannot be read (%s: %s)" % (why + ": " if why else "", run_id, type(failure).__name__, failure), seconds)
    if not isinstance(answer, dict) or not isinstance(answer.get("build_prefs"), dict) or not isinstance(answer.get("errors"), list):
        return _prefs_unmeasured(case, "the answer of the command prefs of %s has not the shape {build_prefs, errors}" % run_id, seconds)
    missing = [name for name in case["read_prefs"] if not isinstance(answer["build_prefs"].get(name), dict)]
    if missing:
        answer["build_prefs"].update({name: cells.pref_reading(None) for name in missing})
        answer["errors"] = list(answer["errors"]) + ["build_prefs: the answer of the command prefs has no entry for %s" % ", ".join(missing)]
    answer.setdefault("launch", None)
    answer["seconds"] = seconds
    return answer


def execute(world: World, run_id: str, executor: str, side: str, case: Dict[str, Any], net: str, roads: Sequence[matrix.Road], watch: bool, observed: bool = False, held: Optional[str] = None, aaaa_first: bool = False,
            probe_udp: bool = False, probe_relay_of: Optional[Tuple[Any, matrix.Road]] = None, doh_aaaa_first: bool = False, tls_after_ipv6: bool = False,
            https_after_addresses: bool = False, https_after_answers: Tuple[str, ...] = (), https_first: bool = False) -> matrix.RunData:
    """One run, in the network ``net``: the executor as a child process (closed with its tree at the deadline), its record, the declaration its browser carried, and the slices of the servers' records
    written during it. Before the marks of the logs are taken the proxies are put back to what new ones have (``World.reset_proxies``): a reset that is not answered is the record of a run that was not launched (``_not_launched``). ``observed`` (``matrix.observed_by_the_control``): the run's Firefox log is the one of the control column, and the files it left are in ``RunData.mozlog``. ``held`` is the type of answer the network of the run holds back and ``aaaa_first`` and ``doh_aaaa_first`` its order (``matrix.AAAA_FIRST``, ``Cell.doh_aaaa_first``) (``World.set_network``, written before the run starts). ``probe_relay_of`` is ``(module of the class, road)`` for a cell whose double the laboratory probes (``_dualstack_matrix.relay_probe_module``): the probe (``probe_relay``) is made before the reset and the marks, and its answer is ``RunData.relay_probe``. A run of ours on a road that is a proxy (``cells.marks_its_road``) is given a channel on the standard input and the standard output of its executor (``mark_channel`` in its case): the executor asks for a mark of the proxies when its launch has returned, ``_relay_marks`` asks every process of proxies and answers it, and a mark that was not answered is the record of a run that was not launched. Never raises: a run that produced nothing is
    a record that says so."""
    folder = world.work / "runs"
    folder.mkdir(parents=True, exist_ok=True)
    given = os.environ.get(matrix.REPORT_VARIABLE)
    kept = Path(given) / "runs" if given else folder      # the report folder is uploaded with `if: always()`: the stderr and the record of each run are kept even when the job is cancelled
    kept.mkdir(parents=True, exist_ok=True)
    case_file, out_file, stderr_file = folder / (run_id + ".case.json"), kept / (run_id + ".out.json"), kept / (run_id + ".stderr.txt")
    phase_file, servers_file = phases.phase_path(out_file), kept / (run_id + ".servers.json")      # next to the record: the executor derives the same path from its --out
    road = case.get("road")
    channel = executor == matrix.EXECUTOR_CELLS and isinstance(road, dict) and cells.marks_its_road(side, road)      # the run of ours that has a road asks for a mark of the proxies, once its launch has returned
    if channel:
        case = dict(case, mark_channel=True)
    case_file.write_text(json.dumps(case, indent=2, sort_keys=True), encoding="utf-8")
    out_file.unlink(missing_ok=True)
    phase_file.unlink(missing_ok=True)
    servers_file.unlink(missing_ok=True)
    world.set_network(held, aaaa_first, doh_aaaa_first, hold_https=matrix.RESOLUTION_DELAY_PREF not in case.get("clock_prefs", {}), tls_after_ipv6=tls_after_ipv6, https_after_addresses=https_after_addresses, https_after_answers=https_after_answers, https_first=https_first)      # with a long wait for the preferred address an early HTTPS answer starts nothing
    build = read_build_prefs(world, run_id, side, case, case_file, kept, net) if side != "retail" and case.get("read_prefs") else None      # ours only: retail reads its own in its run (``cells.read_retail_prefs``)
    relay_probe = probe_relay(world, net, probe_relay_of[0], probe_relay_of[1]) if probe_relay_of is not None else None      # before the reset and the marks: what the double wrote for the probe is in no slice of the run
    try:      # every run is born with the doubles of the proxies as new (retail, ours and diagnosis alike): a double that keeps a state is not left as the run before left it
        world.reset_proxies()
    except lab.LabError as failure:
        return _not_launched(world, run_id, side, "lab error, no finding about ours: the fake proxies were not reset before the run: %s" % failure)
    marks = world.marks()
    probe: Optional[Dict[str, Any]] = None
    if probe_udp:      # inside the slice of this run, before its browser: the datagrams of the test are in the record the run is judged on (``matrix.DIRECT_UDP_CHECK``)
        probe = {"counted": send_udp_probe(world, net, marks), "guard_s": PROBE_DEADLINE_S}
    asks = isinstance(road, dict) and road.get("kind", cells.ROAD_DIRECT) != cells.ROAD_DIRECT      # the run with a proxy at the launch: the cells that read the questions of its processes to the resolver of the machine (``matrix.judge_cell``)
    question, question_sent, mark_id = machine_questions_read.probe_name(), None, 0
    births_mark: Optional[int] = None      # on Windows, where the births of the processes of this run are read from
    if asks:      # inside the slice of this run, before its browser: the question of the test for a name that exists once, which the reading of the run must find (``_dualstack_machine_resolver``)
        try:
            mark_id = machine_questions_read.last_record_id() if world.platform == WINDOWS else 0
            births_mark = machine_questions_read.last_birth_record_id() if world.platform == WINDOWS else None
            if world.platform == LINUX and not world.prefix(net):      # a question asked from the test's own namespace is not the question of the client of the run
                question_sent = "the network %s has no namespace to ask from" % net
            else:
                question_sent = machine_questions_read.send_probe(world.prefix(net), question)
        except lab.LabError as failure:
            question_sent = str(failure)
    env = {k: v for k, v in os.environ.items() if k != cells.core_environment.WEBRTC_NETWORK}
    log_folder = world.work / "mozlog"
    if mozlog.selected(run_id) or observed:
        log_folder.mkdir(parents=True, exist_ok=True)
        env.update(mozlog.environment(run_id, log_folder, observed))
    argv = world.prefix(net) + _command(executor, side, case_file, out_file, world)
    value: Optional[str] = None
    why = ""
    mark_failures: List[str] = []
    relay: Optional[threading.Thread] = None
    processes: Dict[int, str] = {}
    roles: Dict[int, str] = {}
    process_counts: Optional[Dict[str, int]] = None
    unread_processes: List[Dict[str, Any]] = []
    filled, births_failure = 0, None
    with open(stderr_file, "w", encoding="utf-8") as stderr:
        if channel:      # the executor asks on its standard output and is answered on its standard input (``_relay_marks``); it prints nothing else, and what its browser prints there is read and dropped
            process = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr, text=True)
            relay = threading.Thread(target=_relay_marks, args=(world, process, mark_failures), name="relay-marks-%s" % run_id, daemon=True)
            relay.start()
        else:
            process = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=stderr, text=True)
        watcher = DeclarationWatch(process.pid) if watch else None
        if watcher is not None:
            watcher.start()
        births = None if births_mark is None else functools.partial(machine_questions_read.read_births, births_mark)
        tree = machine_questions_read.tree_for_run(process.pid, world.platform == LINUX, births=births) if asks else None      # on both systems: the processes of the pings and of the generator are counted from it (``process_counts``), and on Windows each question is read by the process that asked; on Linux the test is the subreaper of the tree, so a ping process whose parent ended before it was read stays in it
        if tree is not None:
            tree.start()
        try:
            if channel:
                process.wait(timeout=CASE_DEADLINE_S)      # not ``communicate``: the thread of the channel reads the standard output
            else:
                process.communicate(timeout=CASE_DEADLINE_S)
        except subprocess.TimeoutExpired:
            lab.kill_tree(process.pid)
            if channel:
                process.wait()
            else:
                process.communicate()
            why = "the run %s did not end in %.0f s" % (run_id, CASE_DEADLINE_S)
        finally:
            if watcher is not None:
                value = watcher.stop()
            if tree is not None:
                processes = tree.stop()
                roles, process_counts, unread_processes = tree.roles(), tree.process_counts(), tree.unread_processes()
                filled, births_failure = tree.filled, tree.births_failure
    if relay is not None:
        relay.join(MARK_RELAY_JOIN_S)      # it ends at the end of the standard output of the executor
        with contextlib.suppress(OSError, ValueError):
            assert process.stdin is not None
            process.stdin.close()
    if mark_failures:
        getattr(processes, "close", lambda: None)()
        return _not_launched(world, run_id, side, "lab error, no finding about ours: the fake proxies were not marked at the launch of the run: %s" % "; ".join(mark_failures))
    if mozlog.selected(run_id) or observed:
        world.mozlogs[run_id] = mozlog.compress(run_id, log_folder, only=mozlog.observed_cut(run_id))
    carried = run_log(world, run_id, observed)
    wrote = out_file.is_file()
    if wrote:
        record = json.loads(out_file.read_text(encoding="utf-8"))
    else:
        tail = stderr_file.read_text(encoding="utf-8", errors="replace")[-600:]
        where = phases.last(phase_file)
        record = _failed_record(side, run_id, (why or "the run %s exited %s and wrote no record: %s" % (run_id, process.returncode, tail)) + "; the last phase it wrote: %s" % (where or "none"))
        out_file.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")      # kept at once: the job may be cancelled after this, and the record of a run that wrote none would be lost
    if build is not None:      # the record of the run says which pref of the build it was measured against, and whatever went wrong in reading it
        record["build_prefs"] = build["build_prefs"]
        record["build_prefs_launch"] = build.get("launch")      # the profile of that launch and its three differences from the measured one (``cells.PREFS_LAUNCH_DIFFERENCES``)
        record["build_prefs_launch_seconds"] = build.get("seconds")      # how long it ran: recorded, never judged
        record["errors"] = list(record.get("errors") or []) + list(build["errors"])
    if probe is not None:      # and whether the wait for the listener to hear the probe ended by itself or by its guard
        record["udp_probe"] = probe
    if asks:      # the questions the processes of the run put to the resolver of the machine (kept in the report with the rest of the record)
        record["machine_resolver"] = machine_questions(world, net, marks, mark_id, question, question_sent, processes, roles, process_counts)
        record["machine_resolver"]["unread_processes"] = unread_processes      # which processes ``processes["unread"]`` counts, with their state and seconds: recorded, never judged
        record["machine_resolver"]["filled_from_births"] = filled      # how many took their command line from the record of their birth: recorded, never judged
        if births_failure is not None:
            record["machine_resolver"]["births_failure"] = births_failure
    names = {r.name for r in roads}
    slices = matrix.slices_of(world.since(marks, world.services_log), [world.since(marks, path) for path in world.proxy_logs], names)
    data = matrix.RunData(record=record, declared=value, extra=dict(record.get("extra") or {}), mozlog=carried, dns_path=lab.dns_path_of(world.description), relay_probe=relay_probe, **resolver_logs(world, marks), **slices)
    if why or not wrote or process.returncode or not (record.get("launch") or {}).get("ok") or record.get("errors") or executor == matrix.EXECUTOR_PRECONNECT:
        _keep_servers(servers_file, data)      # a run that failed or was cut, and every run of the preconnect executor (the site's accepts and its ?v= requests, the proxy's slice, read after the run): the slices of the servers' records are kept with its record, in the folder the workflows upload
    return data


@functools.lru_cache(maxsize=None)
def _background_of(binary: str) -> Dict[str, Any]:
    return background_hosts.service_background_hosts(binary)


def background_of_the_binary(binary: str) -> Dict[str, Any]:
    """The hosts of the background services of the binary under test (``_firefox_background_hosts.service_background_hosts``), read once per binary: the binary of this leg, Linux or Windows."""
    return dict(_background_of(binary))


def machine_questions(world: World, net: str, marks: Dict[Path, int], mark_id: int, probe: str, sent: Optional[str], tree: Dict[int, str], roles: Optional[Dict[int, str]] = None,
                      process_counts: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """The record ``machine_resolver`` of a run (``_dualstack_machine_resolver``): the questions its processes put to the resolver of the machine, and how many processes of the pings and of the generator of the security state its tree had (``process_counts``; ``roles`` tells
    Windows which process asked as which). Never raises: a reading that fails is a record with a lab error."""
    try:
        if sent is not None:
            return machine_questions_read.failed_record(probe, "the question of the test for the name %s was not put: %s" % (probe, sent))
        if world.platform == WINDOWS:
            def name_of(pid: int) -> Optional[str]:
                try:
                    return psutil.Process(pid).name()
                except psutil.Error:
                    return None
            events = machine_questions_read.read_until(mark_id, machine_questions_read.send_end_probes())      # after the exit of the last process of the run, one question on every processor: the channel is read when it holds them all
            found = machine_questions_read.windows_record(events, tree, os.getpid(), probe, world.since(marks, world.dns_log) if world.dns_log is not None else [], name_of,
                                                          machine_questions_read.read_channel(), roles, process_counts)
            pings = sorted(pid for pid, role in (roles or {}).items() if role == machine_questions_read.ROLE_PING)
            found["ping_pids"] = pings
            found["ping_questions"] = [{key: event.get(key) for key in ("name", "type", "pid", "time")} for event in events if event["pid"] in pings]
            found["ping_connections"] = machine_questions_read.connections_of([record for path in world.proxy_logs for record in world.since(marks, path)])
        else:
            log = world.trap_log if net == lab.PROXY_CLIENT else world.dns_log
            if log is None:
                return machine_questions_read.failed_record(probe, "the lab has no log of the resolver of the network %s" % net)
            found = machine_questions_read.linux_record(world.since(marks, log), net, probe, process_counts)
        found["background"] = background_of_the_binary(os.environ.get(BINARY_VARIABLE, ""))      # the names the binary under test makes Firefox ask for by itself, each with its source: the judgement reports them and never judges them
        return found
    except Exception as failure:      # a reading that fails is the lab's error, never the end of the run
        return machine_questions_read.failed_record(probe, "%s: %s" % (type(failure).__name__, failure))
    finally:
        getattr(tree, "close", lambda: None)()      # the numbers of the run go back to the system once its events are read


def machine_resolver(world: World) -> Optional[matrix.MachineResolver]:
    """The resolver of the machine of the browser in this lab and the client its questions come from: on Linux the trap (the client ``clipx``), on Windows the lab's DNS (the home the lab was built for); None where the lab has neither."""
    if world.trap_log is not None:
        return matrix.MachineResolver(str(world.trap_log), lab.PROXY_CLIENT)
    return matrix.MachineResolver(str(world.dns_log), world.home) if world.dns_log is not None else None


def resolver_logs(world: World, marks: Dict[Path, int]) -> Dict[str, Any]:
    """What a run holds of the logs of its machine's resolver (``RunData``'s ``dns_log``, ``trap_log`` and ``unread``): the records of each since the marks, and the names of those the lab should have a file of and has none. A log with no file reads as
    no record (``lab.read_jsonl``), so on Linux a trap whose file is missing is an empty list here and its name is in ``unread``: the check that reads it must look at ``unread`` before it counts the records."""
    return {"dns_log": world.since(marks, world.dns_log) if world.dns_log is not None else [], "trap_log": world.since(marks, world.trap_log) if world.trap_log is not None else None, "unread": unread_logs(world)}


def unread_logs(world: World) -> Tuple[str, ...]:
    """The logs of the machine's resolver this lab should have and has no file of (the trap on Linux, the lab's DNS on Windows): what a check that reads them cannot count as no questions (``RunData.unread``)."""
    needed = ([("trap", world.trap_log)] if world.platform == LINUX else []) + [("dns", world.dns_log)]
    return tuple(name for name, path in needed if path is None or not Path(path).is_file())


def run_log(world: World, run_id: str, observed: bool) -> Optional[List[Path]]:
    """The files of the Firefox log that go to the verdict with the run: those of a run observed by the control (``observed``) and, in a diagnostic run, those of each selected run (``mozlog.selected``), which the names
    column judges and requires; an empty list is a run that left none, None a run that was not logged at all."""
    if observed or mozlog.selected(run_id):
        return list(world.mozlogs.get(run_id, []))
    return None


def _keep_servers(path: Path, data: matrix.RunData) -> None:
    """What the servers recorded during a run: the site, the echo, the DoH, the STUN, the DNS of the lab, the resolver trap of the machine of the browser and the proxies of its roads, at most ``SERVERS_ROWS_KEPT`` records of each (the last ones)."""
    slices = {"site": data.site_log, "echo": data.echo_log, "doh": data.doh_log, "stun": data.stun_log, "dns": data.dns_log, "trap": data.trap_log or [], "proxy": data.proxy_log}
    kept = {name: rows[-SERVERS_ROWS_KEPT:] for name, rows in slices.items()}
    dropped = {name: len(rows) - len(kept[name]) for name, rows in slices.items() if len(rows) > len(kept[name])}
    path.write_text(json.dumps({"servers": kept, "earlier_records_dropped": dropped}, indent=2, sort_keys=True, default=list) + "\n", encoding="utf-8")


def _run_name(text: str) -> str:
    return "".join(c if c.isalnum() or c in "-." else "_" for c in text)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the matrix

@dataclass
class Look:
    """One more reading of a cell (or of a proxy diagnosis) whose first reading did not have one of its declared differences (``matrix.declared_not_shown``): ours again, and the retail runs it is read against made
    again with it, in the same lab and under the same conditions.
    stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared"""
    ours: matrix.RunData
    ours_name: str
    #: The retail runs made again for this reading, by ``Reference.id`` (a diagnosis: its one retail run, by the id of the diagnosis), and the name each was run under.
    references: Dict[str, matrix.RunData]
    reference_names: Dict[str, str]


@dataclass
class Measured:
    selected: List[matrix.Cell]
    perimeters: Dict[str, matrix.Perimeter]
    references: Dict[str, matrix.RunData]
    reference_list: List[matrix.Reference]
    ours: Dict[str, matrix.RunData]
    world: World
    #: D<n>: for each proxy diagnosis, the run of ours and the run of retail (reported, never judged).
    diagnoses: Dict[str, Tuple[matrix.RunData, matrix.RunData]]
    #: The model profiles of the part by side (``make_model``), the observed runs' browsers that come back start from; empty where the part has no observed run. The ones of the dual-stack lab; those of the lab of another home are in ``models_of_homes``.
    models: Dict[str, "Model"] = field(default_factory=dict)
    #: The labs the part ran in, by home, in the order they were built (the dual-stack one first, ``world``): each run was made in the lab of its home and is read there. Empty is the one ``world``.
    worlds: Dict[str, "World"] = field(default_factory=dict)
    #: The home whose lab each reference (``Reference.id``) ran in; a reference that is not here ran in the dual-stack lab. The home of a cell is ``perimeters[cell.id].lab_home``.
    reference_homes: Dict[str, str] = field(default_factory=dict)
    #: The models of the labs that are not the dual-stack one, by home and side: a model profile trusts the CA of the lab it was made in, so each lab makes its own.
    models_of_homes: Dict[str, Dict[str, "Model"]] = field(default_factory=dict)
    #: The lines of the controls for each lab that was not built (a lab error, never a finding about ours): its runs were not launched.
    lab_problems: List[str] = field(default_factory=list)
    #: By cell or diagnosis, the further readings (``matrix.MORE_LOOKS``) of one whose first reading did not have one of its declared differences; a cell that had them all has no entry.
    #: stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    looks: Dict[str, List[Look]] = field(default_factory=dict)

    @property
    def model_problems(self) -> List[str]:
        """The lines of the controls for each model that was not made (a lab error, never a finding about ours)."""
        every = [self.models] + [models for _home, models in sorted(self.models_of_homes.items())]
        return [model.problem for models in every for _side, model in sorted(models.items()) if model.problem]

    @property
    def labs(self) -> Dict[str, "World"]:
        """The labs the part ran in, by home (the dual-stack one first)."""
        return self.worlds or {self.world.home: self.world}

    def lab_of(self, home: str) -> "World":
        """The lab of ``home``; the dual-stack one for a home whose lab was not built (its runs are records of runs that did not start)."""
        return self.labs.get(home, self.world)

    def home_of_cell(self, cell_id: str) -> str:
        perimeter = self.perimeters.get(cell_id)
        return perimeter.lab_home if perimeter is not None else lab.DUAL_STACK

    def home_of_reference(self, ref_id: str) -> str:
        return self.reference_homes.get(ref_id, lab.DUAL_STACK)


def _net(world: World, label: str) -> str:
    return lab.LABEL_ON_WINDOWS if world.platform == WINDOWS else label


#: The network, the reference and the cell whose browsers make the models: the direct run on the dual-stack network, with no pref of the case (the model is the same for every run that comes back from it).
MODEL_NET = "cli46"
MODEL_REFERENCE = matrix.Reference(MODEL_NET, "standard")
MODEL_CELL = "direct-cli46"
#: ``ours`` in process comes back from a profile; ``ours-remote`` (``launch_server``) serves no persistent profile and stays on a new one.
RETURNING_CELL_SIDE = "ours"


@dataclass
class Model:
    """The model profile of one side: its directory and the rollout pref its store holds, or ``problem`` (what was not made, and the runs of the side that were not launched)."""
    side: str
    directory: Optional[Path] = None
    rollout_pref: Optional[Dict[str, Any]] = None
    problem: str = ""


def returns_reference(ref: matrix.Reference) -> bool:
    """Whether the retail run of ``ref`` is observed by ``he.control``, so it comes back from the model. A reference started with ``-first-startup`` is observed too, but it is a new profile by its nature (the flag only works
    on one) and it is the pair of a cell of ours that stays on a new profile (``remote-cli46``): it never comes back."""
    return matrix.observed_by_the_control(ref.executor, ref.road, ref.workload) and not ref.first_startup


def returns_cell(cell: matrix.Cell) -> bool:
    """Whether ours runs ``cell`` as a browser that comes back: the control observes it and the side is ours in process (``RETURNING_CELL_SIDE``)."""
    return cell.side == RETURNING_CELL_SIDE and matrix.observed_by_the_control(cell.executor, cell.road, cell.workload)


def model_case(world: World, side: str) -> Dict[str, Any]:
    """The case file of the model of ``side``: the reference ``MODEL_REFERENCE`` for retail, the cell ``MODEL_CELL`` for ours, both with no pref of a case, the clocks of Happy Eyeballs included: the launch that comes back is given those of its own case."""
    ca = str(world.ca_bundle)
    if side == "retail":
        case = matrix.build_reference_case(MODEL_REFERENCE, world.ports, ca)
    else:
        case = matrix.build_case(next(c for c in matrix.cells_catalogue() if c.id == MODEL_CELL), world.ports, ca, str(world.geoip), platform=world.platform)
    del case["clock_prefs"]
    return case


#: The folders the model profile keeps no copy of in the artifact of the report: caches the browser fills while it runs, which are large and say nothing of Nimbus.
MODEL_ARTIFACT_SKIPPED_FOLDERS = ("cache2", "startupCache", "safebrowsing")


def keep_model_artifacts(side: str, out: Path, result_file: Path, report: Optional[str] = None) -> None:
    """What is kept of the model of ``side`` in the folder of the report (``report``, by default the variable ``matrix.REPORT_VARIABLE``; nothing when there is none), under ``models/``, whatever the end of the child
    that made it: ``model-<side>.result.json`` (a copy of the file of result of the child), ``model-<side>.files.txt`` (each file of the directory of the model with its size; a directory that is not there is said, and
    so is every failure of a copy) and ``model-<side>.tar.gz`` (the directory without the folders of ``MODEL_ARTIFACT_SKIPPED_FOLDERS``). Data for the people who read the report, it decides nothing: no exception leaves it."""
    given = report if report is not None else os.environ.get(matrix.REPORT_VARIABLE)
    if not given:
        return
    folder = Path(given)
    name, lines = "model-" + side, []
    try:
        target = folder / "models"
        target.mkdir(parents=True, exist_ok=True)
        try:
            if Path(result_file).is_file():
                shutil.copyfile(result_file, target / (name + ".result.json"))
            else:
                lines.append("no result file: the child wrote none")
        except OSError as failure:
            lines.append("the result file was not copied: %s: %s" % (type(failure).__name__, failure))
        out = Path(out)
        if not out.is_dir():
            lines.append("the directory of the model (%s) is not there" % out.name)
        else:
            def _skipped(error: OSError) -> None:
                lines.append("a folder was not listed: %s: %s" % (type(error).__name__, error))

            for root, _folders, files in os.walk(out, onerror=_skipped):
                for file in sorted(files):
                    path = Path(root) / file
                    try:
                        lines.append("%d\t%s" % (path.stat().st_size, path.relative_to(out).as_posix()))
                    except OSError as failure:
                        lines.append("?\t%s\t%s: %s" % (path.relative_to(out).as_posix(), type(failure).__name__, failure))
            try:
                with tarfile.open(target / (name + ".tar.gz"), "w:gz") as archive:
                    archive.add(out, arcname=name, filter=lambda info: None if Path(info.name).name in MODEL_ARTIFACT_SKIPPED_FOLDERS else info)
            except (OSError, tarfile.TarError) as failure:
                lines.append("the archive was not made: %s: %s" % (type(failure).__name__, failure))
        (target / (name + ".files.txt")).write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    except Exception as failure:      # noqa: BLE001  nothing leaves here: the model is judged by its result, never by the copy of what it left
        with contextlib.suppress(Exception):
            (folder / "models" / (name + ".files.txt")).write_text("\n".join(lines + ["the artifacts were not kept: %s: %s" % (type(failure).__name__, failure)]) + "\n", encoding="utf-8")


def make_model(world: World, side: str) -> Model:
    """The model of ``side``, made by ``_dualstack_cells.py model`` as a child process like a run (``execute``): the prefix of the network of ``MODEL_NET`` (on Linux the namespace, where the production names of Mozilla resolve to the
    lab: a model made by this process would reach the real Mozilla), its stderr kept in the folder of the report, the tree killed at ``CASE_DEADLINE_S``. Never raises: a model that was not made is ``problem``."""
    folder = world.work / "models"
    folder.mkdir(parents=True, exist_ok=True)
    given = os.environ.get(matrix.REPORT_VARIABLE)
    kept = Path(given) / "runs" if given else folder
    kept.mkdir(parents=True, exist_ok=True)
    tag = side if world.home == lab.DUAL_STACK else "%s-%s" % (side, world.home)      # the files of the model of another home's lab are not the ones of the dual-stack lab's
    out = folder / ("model-" + tag)
    case_file, stderr_file, result_file = folder / ("model-%s.case.json" % tag), kept / ("model-%s.stderr.txt" % tag), cells.model_result_path(out)
    case_file.write_text(json.dumps(model_case(world, side), indent=2, sort_keys=True), encoding="utf-8")
    result_file.unlink(missing_ok=True)
    world.set_network(None, False)      # the model is made for the profile, not for a name of the lab that has both families: no order is declared
    env = {k: v for k, v in os.environ.items() if k != cells.core_environment.WEBRTC_NETWORK}
    argv = world.prefix(_net(world, MODEL_NET)) + [sys.executable, str(CELLS_SCRIPT), "model", "--side", side, "--case", str(case_file), "--out", str(out)]
    why = ""
    with open(stderr_file, "w", encoding="utf-8") as stderr:
        process = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=stderr, text=True)
        try:
            process.communicate(timeout=CASE_DEADLINE_S)
        except subprocess.TimeoutExpired:
            lab.kill_tree(process.pid)
            process.communicate()
            why = "the child that makes it did not end in %.0f s" % CASE_DEADLINE_S
    keep_model_artifacts(tag, out, result_file)
    result: Dict[str, Any] = json.loads(result_file.read_text(encoding="utf-8")) if result_file.is_file() else {}
    if not why and process.returncode == 0 and result.get("ok") and out.is_dir():
        return Model(side, out, dict(result["rollout_pref"]))
    if not why:
        error = result.get("error") or {}
        why = ("%s: %s" % (error.get("class"), error.get("message"))) if error else "the child exited %s and wrote no result: %s" % (process.returncode, stderr_file.read_text(encoding="utf-8", errors="replace")[-600:])
    return Model(side, problem=why)


def _model_problem(side: str, why: str, runs: Sequence[str], home: str = lab.DUAL_STACK) -> str:
    return ("lab error, no finding about ours: the model profile of %s%s (the browser that comes back for the runs the control observes) was not made: %s; its runs were not launched: %s"
            % (side, "" if home == lab.DUAL_STACK else " in the lab of the home %s" % home, why, ", ".join(runs) or "none"))


def _not_launched(world: World, run_id: str, side: str, why: str) -> matrix.RunData:
    """The record of a run that was not launched because its model was not made: the failed record of a run that did not run (``_failed_record``), kept in the report folder like every run's."""
    given = os.environ.get(matrix.REPORT_VARIABLE)
    kept = Path(given) / "runs" if given else world.work / "runs"
    kept.mkdir(parents=True, exist_ok=True)
    record = _failed_record(side, run_id, "not launched: " + why)
    (kept / (run_id + ".out.json")).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return matrix.RunData(record=record)


def run_matrix(world: World, part: Tuple[int, int], open_lab: Optional[Callable[[str], World]] = None) -> Measured:
    """The models first (once per side, only for a part that has an observed run), then the references (retail, one at a time), then each cell of the part (ours, one at a time): the order the lab is shared in. The part is the one
    ``matrix.plan_parts`` gives this system: its cells, the references they need (once each) and, in one part only, the diagnoses. The runs that the control observes come back from the model of their side.

    ``world`` is the lab of the dual-stack home, built. Each cell runs in the lab of its home (``Perimeter.lab_home``), and so does each reference it is read against (``matrix.homes_of_part``): where the part has cells of another
    home (Windows: ``direct-cli4``), everything of the dual-stack home is run first (models, references, cells, diagnoses), the structure of that lab is read and it is closed (``World.close``), and ``open_lab(home)`` builds the lab of
    the next home, which runs its references and cells (and makes its own models: a model profile trusts the CA of the lab it was made in); the last lab is left up for the caller. A lab that is not built is a line of the controls
    (``Measured.lab_problems``: ``the lab was not built, no finding about ours``) and the runs of its home are records of runs that were not launched.

    A cell (or a diagnosis) whose reading does not have one of the differences the file declares for it (``matrix.read_known``, the file ``judge_all`` judges against) is read ``matrix.MORE_LOOKS`` more times at once,
    ours and the retail runs it is read against, while its lab is up (``Measured.looks``)."""
    known = matrix.read_known()["differences"]
    perimeters = {cell.id: matrix.perimeter(cell, world.platform) for cell in matrix.cells_catalogue()}
    plan = matrix.part_plan(matrix.cells_catalogue(), part, world.platform)
    groups = matrix.homes_of_part(plan, world.platform)
    if len(groups) > 1 and open_lab is None:
        raise ValueError("the part has cells of the homes %s: the lab of each is built by ``open_lab``, and a cell is never run in the lab of another home" % ", ".join(g.home for g in groups[1:]))
    measured = Measured(list(plan.cells), perimeters, {}, [], {}, world, {}, worlds={world.home: world})
    current: Optional[World] = world
    for position, group in enumerate(groups):
        if position:
            if current is not None:
                _leave(current)
                current = None
            assert open_lab is not None
            try:
                current = open_lab(group.home)
            except Exception as failure:      # noqa: BLE001  a lab that was not built is a red line with its words, and its runs are not launched
                _lab_not_built(measured, group, failure)
                continue
            if current.home != group.home:
                raise ValueError("the lab that was built is the one of the home %r, and the cells of the home %r are to run in it" % (current.home, group.home))
            measured.worlds[group.home] = current
        _run_group(current, group, measured, known)
    return measured


def _leave(world: World) -> None:
    """The lab is still up: what closes it is read from the system, once the runs are over and before the teardown, and then it is closed (the next lab is built after this one is gone)."""
    world.structure = structure.read_back(world.platform)
    if world.close is not None:
        world.close()
        world.proxy_servers.clear()      # the processes of the proxies are gone with the lab: no run is made in it after this
        world.flushers.clear()      # the servers are gone, and each flushed its log before it was stopped (``ServerProcess.stop``): the files hold every record, and a reader that asked a server for the barrier would find none


def _lab_not_built(measured: Measured, group: matrix.HomeGroup, failure: BaseException) -> None:
    """The lab of ``group.home`` could not be built: the runs of its references and cells are the failed records of runs that did not start, and the controls say so."""
    names = [("retail", ref, _run_name("retail-" + ref.id)) for ref in group.references] + [(cell.side, cell, _run_name("ours-" + cell.id)) for cell in group.cells]
    why = ("the lab was not built, no finding about ours: %s: %s (the lab of the home %s; its runs were not launched: %s)" % (type(failure).__name__, failure, group.home, ", ".join(name for _side, _item, name in names) or "none"))
    for side, item, name in names:
        if isinstance(item, matrix.Cell):
            measured.ours[item.id] = _not_launched(measured.world, name, side, why)
        else:
            measured.references[item.id] = _not_launched(measured.world, name, side, why)
            measured.reference_list.append(item)
            measured.reference_homes[item.id] = group.home
    measured.lab_problems.append(why)


def _reference_run(world: World, ref: matrix.Reference, models: Dict[str, "Model"], suffix: str = "") -> matrix.RunData:
    """One run of the retail reference ``ref`` in the lab ``world``, under the name ``retail-<id>`` and ``suffix``."""
    name = _run_name("retail-" + ref.id + suffix)
    roads = [ref.road] if ref.road is not None else []
    case = matrix.build_reference_case(ref, world.ports, str(world.ca_bundle), str(world.services_log), [str(path) for path in world.proxy_logs], machine_resolver(world))
    if returns_reference(ref):
        if models["retail"].problem:
            return _not_launched(world, name, "retail", models["retail"].problem)
        case["profile_model"] = str(models["retail"].directory)
    return execute(world, name, ref.executor, "retail", case, _net(world, ref.net), roads, watch=False,
                   observed=matrix.observed_by_the_control(ref.executor, ref.road, ref.workload), held=ref.held, aaaa_first=ref.aaaa_first, tls_after_ipv6=ref.tls_after_ipv6,
                   https_after_addresses=ref.https_after_addresses, https_after_answers=ref.https_after_answers, https_first=ref.https_first)


def _cell_run(world: World, cell: matrix.Cell, models: Dict[str, "Model"], suffix: str = "") -> matrix.RunData:
    """One run of ours of ``cell`` in the lab ``world``, under the name ``ours-<id>`` and ``suffix``."""
    name = _run_name("ours-" + cell.id + suffix)
    roads = ([cell.road] if cell.road is not None else []) + [c.road for c in cell.contexts]
    case = matrix.build_case(cell, world.ports, str(world.ca_bundle), str(world.geoip), str(world.services_log), platform=world.platform, proxy_logs=[str(path) for path in world.proxy_logs], resolver=machine_resolver(world))
    if returns_cell(cell):
        if models["ours"].problem:
            return _not_launched(world, name, cell.side, models["ours"].problem)
        case["profile_model"] = str(models["ours"].directory)
    return execute(world, name, cell.executor, cell.side, case, _net(world, cell.net), roads, watch=True,
                   observed=matrix.observed_by_the_control(cell.executor, cell.road, cell.workload), held=cell.held, aaaa_first=cell.aaaa_first, doh_aaaa_first=cell.doh_aaaa_first, tls_after_ipv6=cell.tls_after_ipv6, https_after_addresses=cell.https_after_addresses, https_after_answers=cell.https_after_answers, https_first=cell.https_first, probe_udp=matrix.DIRECT_UDP_CHECK in cell.checks,
                   probe_relay_of=(probed, cell.road) if (probed := matrix.relay_probe_module(cell)) is not None else None)


def _diagnosis_runs(world: World, diagnosis: matrix.ProxyDiagnosis, suffix: str = "") -> Tuple[matrix.RunData, matrix.RunData]:
    """The run of retail and then the run of ours of one proxy diagnosis, returned as ``(ours, retail)``."""
    theirs = execute(world, _run_name("retail-" + diagnosis.id + suffix), matrix.EXECUTOR_CELLS, "retail", matrix.build_reference_case(diagnosis.reference, world.ports, str(world.ca_bundle)),
                     _net(world, diagnosis.net), [diagnosis.road], watch=False)
    mine = execute(world, _run_name("ours-" + diagnosis.id + suffix), matrix.EXECUTOR_CELLS, "ours", matrix.build_case(diagnosis.cell, world.ports, str(world.ca_bundle), str(world.geoip), platform=world.platform),
                   _net(world, diagnosis.net), [diagnosis.road], watch=False)
    return mine, theirs


def _look_suffix(number: int) -> str:
    return ".look%d" % number


def _look_again(world: World, measured: Measured, item_id: str, known: Sequence[Dict[str, Any]], perimeter: matrix.Perimeter, first: Callable[[], matrix.CellResult], again: Callable[[int], Look]) -> None:
    """``matrix.MORE_LOOKS`` more readings of ``item_id`` (a cell or a diagnosis) when its first reading does not have one of the differences ``known`` declares for it: one reading cannot show that a difference is gone."""
    if not any(entry["cell"] == item_id for entry in known):
        return
    if matrix.declared_not_shown(first(), known, perimeter, system=world.platform):
        measured.looks[item_id] = [again(number) for number in range(2, matrix.MORE_LOOKS + 2)]


def _run_group(world: World, group: matrix.HomeGroup, measured: Measured, known: Sequence[Dict[str, Any]] = ()) -> None:
    """What ``group`` (the references, cells and, in the dual-stack lab, diagnoses of one home) runs in the lab ``world``, in the order of one lab: the models, the references, the cells, the diagnoses. The runs are put in ``measured``.
    A cell or diagnosis whose reading does not have one of its differences of ``known`` is read again right after it (``_look_again``)."""
    wanted: List[matrix.Reference] = list(group.references) + (list(matrix.DIAGNOSTICS) if group.diagnostics else [])
    coming_back = {"retail": [_run_name("retail-" + ref.id) for ref in wanted if returns_reference(ref)], "ours": [_run_name("ours-" + cell.id) for cell in group.cells if returns_cell(cell)]}
    models = measured.models if world.home == lab.DUAL_STACK else measured.models_of_homes.setdefault(world.home, {})
    for side in ("retail", "ours"):
        if coming_back[side]:
            models[side] = make_model(world, side)
            if models[side].problem:
                models[side].problem = _model_problem(side, models[side].problem, coming_back[side], world.home)
    measured.reference_list.extend(wanted)
    measured.reference_homes.update({ref.id: world.home for ref in wanted})
    for ref in wanted:
        measured.references[ref.id] = _reference_run(world, ref, models)
    for cell in group.cells:
        measured.ours[cell.id] = _cell_run(world, cell, models)
        perimeter = measured.perimeters[cell.id]

        def first(cell: matrix.Cell = cell) -> matrix.CellResult:
            return matrix.judge_cell(cell, measured.ours[cell.id], measured.references, world.ports, matrix.zone_reader(world.geoip), measured.perimeters[cell.id].skip_slots)

        def again(number: int, cell: matrix.Cell = cell) -> Look:
            suffix = _look_suffix(number)
            needed = matrix.needed_references(cell, measured.perimeters[cell.id])
            references = {ref.id: _reference_run(world, ref, models, "%s.%s" % (suffix, cell.id)) for ref in needed}
            names = {ref.id: _run_name("retail-%s%s.%s" % (ref.id, suffix, cell.id)) for ref in needed}
            return Look(_cell_run(world, cell, models, suffix), _run_name("ours-" + cell.id + suffix), references, names)

        _look_again(world, measured, cell.id, known, perimeter, first, again)
    for diagnosis in matrix.PROXY_DIAGNOSES if group.diagnostics else ():      # made once, by the part of the division that has them
        measured.diagnoses[diagnosis.id] = _diagnosis_runs(world, diagnosis)

        def first_of_diagnosis(diagnosis: matrix.ProxyDiagnosis = diagnosis) -> matrix.CellResult:
            return matrix.judge_diagnosis(diagnosis, measured.diagnoses[diagnosis.id][0], world.ports)

        def diagnosis_again(number: int, diagnosis: matrix.ProxyDiagnosis = diagnosis) -> Look:
            suffix = _look_suffix(number)
            mine, theirs = _diagnosis_runs(world, diagnosis, suffix)
            return Look(mine, _run_name("ours-" + diagnosis.id + suffix), {diagnosis.id: theirs}, {diagnosis.id: _run_name("retail-" + diagnosis.id + suffix)})

        _look_again(world, measured, diagnosis.id, known, matrix.Perimeter(), first_of_diagnosis, diagnosis_again)


def _report_folder() -> Path:
    given = os.environ.get(matrix.REPORT_VARIABLE)
    return Path(given) if given else ROOT / "result" / "dualstack-matrix"


def _label(part: Tuple[int, int]) -> str:
    return "%dof%d" % part


@dataclass
class Outcome:
    measured: Measured
    controls: List[str]
    verdict: matrix.Verdict
    file_problems: List[str]
    results: List[matrix.CellResult]
    #: What the report says of the names, never red by itself: the names the lab's DNS and its trap refused (``names_asked_outside_the_zone``) and the structure that closes the lab (``names_structure``: what was read, what sets it, its problems).
    names_report: Dict[str, Any] = field(default_factory=dict)
    #: By cell or diagnosis, what was judged of each further reading of it (``Measured.looks``); the first reading is the one in ``results``.
    more: Dict[str, List[matrix.CellResult]] = field(default_factory=dict)

    @property
    def red(self) -> List[str]:
        return self.controls + self.file_problems + self.verdict.red


def names_runs(measured: Measured, home: Optional[str] = None) -> Dict[str, matrix.RunData]:
    """Every run of the part by its name (``retail-<reference>``, ``ours-<cell>``), the diagnoses' too: ``matrix.names_control_problems`` judges the ones that were observed. With ``home``, only the runs made in the lab of that
    home (the names a run resolved are read against the lab that answered them)."""
    runs = {_run_name("retail-" + ref_id): run for ref_id, run in measured.references.items() if home in (None, measured.home_of_reference(ref_id))}
    runs.update({_run_name("ours-" + cell_id): run for cell_id, run in measured.ours.items() if home in (None, measured.home_of_cell(cell_id))})
    for diagnosis_id, (mine, theirs) in measured.diagnoses.items():
        if home in (None, lab.DUAL_STACK):
            runs[_run_name("ours-" + diagnosis_id)], runs[_run_name("retail-" + diagnosis_id)] = mine, theirs
    for item_id, looks in measured.looks.items():
        if home in (None, measured.home_of_cell(item_id)):
            for look in looks:
                runs[look.ours_name] = look.ours
                runs.update({look.reference_names[ref_id]: run for ref_id, run in look.references.items()})
    return runs


def asked_names(world: World) -> List[str]:
    """Every name asked of the lab's DNS or its trap in the whole session, with the zone's names too (the judge keeps the ones the zone does not have)."""
    names: set = set()
    for path in (world.dns_log, world.trap_log):
        if path is not None:
            names |= {str(r["name"]) for r in world.read(path) if r.get("name")}
    return sorted(names)


def known_names(world: World) -> List[str]:
    """Every name the lab answered in the whole session: its DNS log, the trap's log, the names its DoH answered (the records of ``service == "doh"`` in the log of the services, written by ``_dualstack_services.LabDoh``;
    a browser that falls back to the DoH after the NXDOMAIN of the lab's DNS has its answer there and in no record of the DNS) and its zone."""
    names = set(services.build_zone())
    for path in (world.dns_log, world.trap_log):
        if path is not None:
            names |= {str(r["name"]) for r in world.read(path) if r.get("name")}
    names |= {str(r["name"]) for r in world.read(world.services_log) if r.get("service") == "doh" and r.get("name")}
    return sorted(names)


def judge_names(world: World, runs: Dict[str, matrix.RunData], environ: Optional[Dict[str, str]] = None) -> Tuple[List[str], Dict[str, Any]]:
    """``(the red problems, the fields of the report)`` of the names of one part. Red: a name a Firefox log shows resolved that the lab never answered (only the runs that have a log), in a diagnostic run (``mozlog.diagnostic``)
    each selected run that was made must have a log with the lines of ``nsHostResolver``, and the structure that closes the lab must read back as the plan says (``_dualstack_structure``, in every run). Not red: the names the lab's DNS
    and its trap were asked that the zone does not have (``names_asked_outside_the_zone``): the lab refused them, so none left the lab."""
    problems = matrix.names_control_problems(runs, known_names(world), mozlog.required_logs(runs, environ))
    rule = (world.description.get("windows") or {}).get("nrpt_rule")
    closed = structure.judge(world.structure, rule)
    report = {"names_asked_outside_the_zone": matrix.names_asked_outside_the_zone(asked_names(world), services.build_zone()), "names_structure": structure.report(world.structure, closed)}
    return problems + closed, report


def judge_all(measured: Measured) -> Outcome:
    world = measured.world
    zone_of = {home: matrix.zone_reader(each.geoip) for home, each in measured.labs.items()}      # each cell is judged with the ports and the zones of the lab it ran in
    results = [matrix.judge_cell(cell, measured.ours[cell.id], measured.references, measured.lab_of(measured.home_of_cell(cell.id)).ports, zone_of.get(measured.home_of_cell(cell.id), zone_of[world.home]),
                                 measured.perimeters[cell.id].skip_slots) for cell in measured.selected]
    judged = [d for d in matrix.PROXY_DIAGNOSES if d.id in measured.diagnoses]      # the part that has the diagnoses judges ours there; retail's run is only reported
    results += [matrix.judge_diagnosis(d, measured.diagnoses[d.id][0], world.ports) for d in judged]
    more: Dict[str, List[matrix.CellResult]] = {}      # the further readings of the cells and diagnoses that had them, judged as the first one was, against the retail runs made with each
    for cell in measured.selected:
        for look in measured.looks.get(cell.id, ()):
            home = measured.home_of_cell(cell.id)
            more.setdefault(cell.id, []).append(matrix.judge_cell(cell, look.ours, {**measured.references, **look.references}, measured.lab_of(home).ports, zone_of.get(home, zone_of[world.home]),
                                                                  measured.perimeters[cell.id].skip_slots))
    for d in judged:
        for look in measured.looks.get(d.id, ()):
            more.setdefault(d.id, []).append(matrix.judge_diagnosis(d, look.ours, world.ports))
    controls = matrix.control_problems(measured.references, measured.reference_list, system=world.platform)
    controls += matrix.he_control_problems(results)      # what Happy Eyeballs was given is a control of the lab too
    for item_id, looks in measured.looks.items():      # the runs of the further readings are held to the same controls
        total = len(looks) + 1
        for number, (look, result) in enumerate(zip(looks, more.get(item_id, ())), 2):
            made = [ref for ref in measured.reference_list if ref.id in look.references]
            said = matrix.control_problems(look.references, made, system=world.platform) + matrix.he_control_problems([result])
            controls += ["[look %d of %d of %s] %s" % (number, total, item_id, problem) for problem in said]
    controls += matrix.leg_problems(world.platform, world.windows_build)      # a Windows leg that did not record its build cannot judge the entries with a reference
    controls += measured.model_problems      # a model profile that was not made is a lab error, and the runs that come back from it were not launched
    controls += measured.lab_problems      # so is a lab that was not built
    names_report: Dict[str, Any] = {}
    if matrix.NAMES_CONTROL_ON:      # a name a Firefox log shows resolved that the lab never answered, and the structure of the closed lab: of each lab, with the runs made in it
        for home, each in measured.labs.items():
            named, report_of = judge_names(each, names_runs(measured, home))
            if home == world.home:
                names_report = report_of
                controls += named
            else:
                names_report.setdefault("names_of_other_labs", {})[home] = report_of
                controls += ["[the lab of the home %s] %s" % (home, problem) for problem in named]
    raw = matrix.read_known()
    status, main = matrix.main_known()
    table_status, unjudged = matrix.main_unjudged_slots()      # the slots main does not judge on each cell, computed from the code of main
    file_problems = matrix.known_problems(raw, matrix.judged_ids(), main, status, unjudged)
    if table_status == "unknown" and status != "unknown":
        file_problems.append("the catalogue of main cannot be read (the slots it does not judge): fetch %s, or name a copy of the table in %s" % (matrix.MAIN_REF, matrix.MAIN_UNJUDGED_VARIABLE))
    verdict = matrix.judge(results, raw.get("differences", []) if isinstance(raw, dict) else [], measured.perimeters,
                           [c.id for c in measured.selected] + [d.id for d in judged], system=world.platform, host_build=world.windows_build, more_looks=more)
    return Outcome(measured, controls, verdict, file_problems, results, names_report, more)


def _file_name(text: str) -> str:
    return "".join(c if c.isalnum() or c in "._-" else "_" for c in text)


def write_records(measured: Measured, folder: Path) -> None:
    """The whole record of the executor for each cell (``ours-<cell>.json``) and each reference (``ref-<reference>.json``), as the executor wrote it: the artifact of the run keeps what the report summarises."""
    folder.mkdir(parents=True, exist_ok=True)
    runs = [("ours-" + cell_id, data) for cell_id, data in measured.ours.items()] + [("ref-" + ref_id, data) for ref_id, data in measured.references.items()]
    for name, (mine, theirs) in measured.diagnoses.items():
        runs += [("ours-" + name, mine), ("ref-" + name, theirs)]
    for looks in measured.looks.values():
        for look in looks:
            runs.append((look.ours_name, look.ours))
            runs += [("ref-" + look.reference_names[ref_id][len("retail-"):], data) for ref_id, data in look.references.items()]
    for name, data in runs:
        (folder / (_file_name(name) + ".json")).write_text(json.dumps(data.record, indent=2, sort_keys=True, default=list) + "\n", encoding="utf-8")


def write_diagnostic_logs(world: World, folder: Path, stem: str) -> Dict[str, Any]:
    """The Firefox logs of the selected runs (``mozlog``), the raw log of the DNS trap, the raw log of the lab's DNS and the record of each process of the fake proxies (``proxy_logs``: one JSON line per request, with its ``target_kind``,
    ``target``, ``family`` and ``outcome``, so who resolved a name is read there), copied to ``<stem>.mozlog/`` of the report folder (so into the artifact of the part); what the report says of them: the
    modules of each run selected, the runs selected, and for each run that ran its files (or ``no file``), where the log of the trap, the log of the lab's DNS and each proxy's log is. The DNS logs are flushed first. Diagnosis only: a run with no file does not turn anything red."""
    target = folder / (stem + ".mozlog")
    target.mkdir(parents=True, exist_ok=True)
    ran: Dict[str, Any] = {}
    for run, paths in sorted(world.mozlogs.items()):
        for path in paths:
            shutil.copyfile(path, target / path.name)
        ran[run] = [stem + ".mozlog/" + path.name for path in paths] or mozlog.NO_FILE
    trap: Any = mozlog.NO_FILE
    if world.trap_log is not None:
        world.read(world.trap_log)      # the barrier of the server: every query it answered is in the file
        if world.trap_log.is_file():
            name = "dns-trap-log.jsonl.gz"
            with open(world.trap_log, "rb") as source, gzip.open(target / name, "wb") as sink:
                shutil.copyfileobj(source, sink)
            trap = stem + ".mozlog/" + name
    dns_copy: Any = mozlog.NO_FILE
    if world.dns_log is not None:
        world.read(world.dns_log)
        if world.dns_log.is_file():
            name = "dns-log.jsonl.gz"
            with open(world.dns_log, "rb") as source, gzip.open(target / name, "wb") as sink:
                shutil.copyfileobj(source, sink)
            dns_copy = stem + ".mozlog/" + name
    packets: Any = mozlog.NO_FILE
    if world.capture is not None:
        written = world.capture.finish(target)      # ends the capture (the part has run), then the file of the packets or the note that says why there is none
        if written is not None:
            packets = stem + ".mozlog/" + written
    proxy_logs: Dict[str, Any] = {}
    for path in world.proxy_logs:
        key = path.name[:-len("-log.jsonl")] if path.name.endswith("-log.jsonl") else path.name
        proxy_logs[key] = mozlog.NO_FILE
        if path.is_file():
            name = path.name + ".gz"
            with open(path, "rb") as source, gzip.open(target / name, "wb") as sink:
                shutil.copyfileobj(source, sink)
            proxy_logs[key] = stem + ".mozlog/" + name
    return {"diagnostic": mozlog.diagnostic(), "modules": dict(sorted(mozlog.RUN_MODULES.items())), "selected": sorted(mozlog.SELECTED_RUNS), "ran": ran, "dns_trap_log": trap, "dns_log": dns_copy, "dns_cli46_capture": packets, "proxy_logs": proxy_logs}


def timeline_of(cell: matrix.Cell, ours: matrix.RunData, references: Dict[str, matrix.RunData]) -> Optional[Dict[str, Any]]:
    """What the report says, next to the cell, of when the rollout pref arrived and when the first request started in its run of ours and in the run of the retail reference the control compares it with (``ref_family``): the
    ``timeline`` of each record (``_dualstack_cells.start_timeline``), None for a side that did not come back. None when neither did."""
    theirs = references.get(cell.ref_family.id) if cell.ref_family is not None else None
    found = {"ours": ours.record.get("timeline"), "retail": theirs.record.get("timeline") if theirs is not None else None}
    return found if any(found.values()) else None


def timeline_markdown(report_cells: Dict[str, Any]) -> str:
    """The table of the times of the runs that came back (the report's ``cells[...]["timeline"]``), in seconds from the start of each launch; "" when no cell has one. The rollout pref of ours is the sentence ``not readable without Marionette``."""
    rows: List[str] = []
    first: List[str] = []
    for cell_id, item in report_cells.items():
        for side, line in sorted((item.get("timeline") or {}).items()):
            if line and "rollout_pref_at_first_window" in line:
                first.append("| %s | %s | %s | %s | %s | %s |" % (cell_id, side, line["launch_returned_seconds"], line["rollout_pref_at_first_window"], line["first_request_seconds"], line["first_request_source"]))
            elif line:
                rows.append("| %s | %s | %s | %s | %s | %s |" % (cell_id, side, line["rollout_pref_seconds"], line["rollout_pref_already_set_when_read"], line["first_request_seconds"], line["first_request_source"]))
    parts: List[str] = []
    if rows:
        parts += ["", "Browsers that came back from their model (seconds from the start of the launch; reported, never judged):", "",
                  "| cell | side | rollout pref arrived | was already set when read | first request started | first request time from |", "|---|---|---|---|---|---|"] + rows
    if first:
        parts += ["", "Browsers started with -first-startup on a new profile (seconds from the start of the launch; the pref is read once, on its default branch, when the first window exists; reported, never judged):", "",
                  "| cell | side | launch returned | rollout pref at the first window | first request started | first request time from |", "|---|---|---|---|---|---|"] + first
    return "\n".join(parts) + "\n" if parts else ""


def write_report(outcome: Outcome, part: Tuple[int, int]) -> Path:
    measured = outcome.measured
    results = {r.cell: r for r in outcome.results}
    report_cells: Dict[str, Any] = {}
    for cell in measured.selected:
        rows = [row for row in outcome.verdict.rows if row["cell"] == cell.id]
        result = results[cell.id]
        bad = any(r["status"] in ("differs", "unmeasured", "no longer seen") for r in rows) or any(reading.reference_problems for reading in [result, *outcome.more.get(cell.id, ())])
        ours = measured.ours[cell.id]
        report_cells[cell.id] = {"references": [r.id for r in cell.references] or ["(none: measured against the plan of the lab)"], "status": "RED" if bad else "declared" if rows else "same",
                                 "rows": rows, "readings_ours": result.readings_ours, "readings_retail": result.readings_retail, "declared_v6": matrix.declared_v6(ours.declared),
                                 "webrtc.stun": matrix.stun_report(cell, ours, measured.references, measured.perimeters[cell.id].skip_slots),      # reported, never judged
                                 "exit.udp": ours.record.get("exit_udp"),      # reported, never judged
                                 "prefs_that_differ": ours.record.get("prefs_that_differ"), "launch": ours.record.get("launch"), "errors": ours.record.get("errors"),
                                 "timeline": timeline_of(cell, ours, measured.references)}
    diagnosis: Dict[str, Any] = {"lab": measured.world.description, "diagnostic_runs": {}, "references": {}}
    for ref in measured.reference_list:
        data = measured.references[ref.id]
        item = {"readings": matrix.readings(data.record, sync=True), "prefs_that_differ": data.record.get("prefs_that_differ"), "launch": data.record.get("launch"), "errors": data.record.get("errors"), **matrix.dns_report(data.dns_log)}
        if ref in matrix.DIAGNOSTICS:
            item["dns.queries"] = matrix.dns_queries(data.dns_log)      # the pairs [name, type] in the order they arrived: what the diagnosis reads
        (diagnosis["diagnostic_runs"] if ref in matrix.DIAGNOSTICS else diagnosis["references"])[ref.id] = item
    diagnosis["proxy_diagnoses"] = {name: {"ours": matrix.authority_records(mine), "retail": matrix.authority_records(theirs),
                                           "launch": {"ours": mine.record.get("launch"), "retail": theirs.record.get("launch")},
                                           "visits": {"ours": mine.record.get("visits"), "retail": theirs.record.get("visits")},
                                           "judged": {"ours": [row for row in outcome.verdict.rows if row["cell"] == name], "retail": "reported, never judged"},
                                           "dns.names": {"ours": matrix.dns_names(mine.dns_log), "retail": matrix.dns_names(theirs.dns_log)}}
                                    for name, (mine, theirs) in measured.diagnoses.items()}
    if measured.world.trap_log is not None:
        leaks, service = lab.trap_queries(measured.world.read(measured.world.trap_log))
        diagnosis["queries_at_the_dns_trap"] = len(leaks)
        diagnosis["connectivity_service_queries_at_the_dns_trap"] = len(service)
    perimeter = {cell_id: [list(item) for item in p.why_os] for cell_id, p in measured.perimeters.items() if p.why_os}
    folder = _report_folder()
    folder.mkdir(parents=True, exist_ok=True)
    stem = "dualstack-matrix-%s-%s" % (measured.world.platform, _label(part))
    diagnosis["mozlog"] = write_diagnostic_logs(measured.world, folder, stem)
    others = {home: each for home, each in measured.labs.items() if home != measured.world.home}      # the labs of the other homes of the part (Windows: cli4), each with its own description and logs
    if others:
        diagnosis["other_labs"] = {home: each.description for home, each in others.items()}
        diagnosis["mozlog_of_other_labs"] = {home: write_diagnostic_logs(each, folder, "%s-%s" % (stem, home)) for home, each in others.items()}
    report = {"part": "%d/%d" % part, "platform": measured.world.platform, "windows_build": measured.world.windows_build, "mozilla_unreachable": mozilla.unreachable(), "known_file": matrix.KNOWN_RELATIVE, "red": outcome.red, **outcome.names_report, "known": outcome.verdict.known, "cells": report_cells, "os_perimeter": perimeter,
              "second_looks": {item_id: [{"differences": [d.signature for d in reading.differences], "reference_problems": reading.reference_problems, "readings_ours": reading.readings_ours, "readings_retail": reading.readings_retail}
                                         for reading in [results[item_id], *more]] for item_id, more in outcome.more.items()},
              "models": {side: {"made": model.directory is not None, "rollout_pref": model.rollout_pref, "problem": model.problem or None} for side, model in sorted(measured.models.items())},
              "diagnosis": diagnosis}
    if len(measured.labs) > 1 or measured.lab_problems:      # a part with cells of another home: which lab each run was made in, and the models and problems of each
        report["labs"] = {"cells": {cell.id: measured.home_of_cell(cell.id) for cell in measured.selected}, "references": {ref.id: measured.home_of_reference(ref.id) for ref in measured.reference_list},
                          "built": list(measured.labs), "problems": measured.lab_problems,
                          "models": {home: {side: {"made": model.directory is not None, "rollout_pref": model.rollout_pref, "problem": model.problem or None} for side, model in sorted(models.items())}
                                     for home, models in sorted(measured.models_of_homes.items())}}
    (folder / (stem + ".json")).write_text(json.dumps(report, indent=2, sort_keys=True, default=list) + "\n", encoding="utf-8")
    write_records(measured, folder / (stem + ".records"))
    path = folder / (stem + ".md")
    path.write_text(matrix.render_markdown({**report, "os_perimeter": {k: [tuple(i) for i in v] for k, v in perimeter.items()}}) + timeline_markdown(report_cells), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------------------------------------------------------------------------- the fixtures

def _inputs_missing() -> List[str]:
    missing: List[str] = []
    binary = os.environ.get(BINARY_VARIABLE, "")
    if not binary or not Path(binary).is_file():
        missing.append("%s names %r: the engine under test is not there" % (BINARY_VARIABLE, binary))
    try:
        retail.retail_executable()
    except retail.MissingReference as failure:
        missing.append(str(failure))
    return missing


def _say_in_the_log(request: Any) -> Callable[[str], None]:
    """A line printed where the log of the job shows it: pytest redirects the descriptors 1 and 2 while a fixture runs, so the capture is suspended for the line."""
    def say(text: str) -> None:
        manager = request.config.pluginmanager.getplugin("capturemanager")
        if manager is None:
            print(text, flush=True)
            return
        with manager.global_and_fixture_disabled():
            print(text, flush=True)
    return say


def second_look_lines(outcome: Outcome) -> List[str]:
    """What the log of the job says of the further readings: how many cells had them, how many of the readings of each had each declared difference, and every reading."""
    # stock-test: tests/test_dualstack_matrix_e2e.py::test_every_cell_reads_what_retail_reads_or_its_difference_is_declared
    lines = ["[second look] %d cell%s read again: a declared difference was not in the first reading" % (len(outcome.more), "" if len(outcome.more) == 1 else "s")]
    first = {result.cell: result for result in outcome.results}
    for item_id, more in outcome.more.items():
        declared = [entry for entry in outcome.verdict.known if entry["cell"] == item_id]
        lines += ["[second look] %s: %r seen in %d of %d looks" % (item_id, entry["signature"], entry["seen_in"], entry["looks"]) for entry in declared]
        columns = [str(entry["signature"]).split(" ", 1)[0] for entry in declared]
        for number, reading in enumerate([first[item_id], *more], 1):
            read = "; ".join("%s ours=%s retail=%s" % (column, reading.readings_ours.get(column, "-"), reading.readings_retail.get(column, "-")) for column in columns)
            found = "; ".join(difference.signature for difference in reading.differences) or "none"
            lines.append("[second look] %s look %d: %s | differences: %s%s" % (item_id, number, read, found, " | reference: " + "; ".join(reading.reference_problems) if reading.reference_problems else ""))
    return lines


@pytest.fixture(scope="module")
def measured(tmp_path_factory: pytest.TempPathFactory, request: pytest.FixtureRequest) -> Any:
    """Everything of this part, measured once: the lab built, the references run, ours run, the lab closed. Each home of the part has its own lab (``run_matrix``): the first is built here, the others by ``open_lab`` where the
    home changes, each with a stack of its own that ``run_matrix`` closes (``World.close``) before the next lab is built and this fixture closes at the latest."""
    missing = _inputs_missing()
    if missing:
        pytest.fail("the matrix cannot run, no finding about ours: " + "; ".join(missing), pytrace=False)
    try:
        part = matrix.parse_part(os.environ.get(matrix.PART_VARIABLE))
    except ValueError as failure:
        pytest.fail(str(failure), pytrace=False)
    with contextlib.ExitStack() as outer:
        def open_lab(home: str) -> World:
            stack = contextlib.ExitStack()
            outer.callback(stack.close)      # what this lab still holds is closed when the part ends or fails; a second close does nothing
            try:
                built = build_world(stack, tmp_path_factory.mktemp("dualstack-matrix-" + lab.ns_prefix() + ("" if home == lab.DUAL_STACK else "-" + home)), _say_in_the_log(request), home)
            except BaseException:
                stack.close()
                raise
            built.close = stack.close
            return built

        try:
            world = open_lab(lab.DUAL_STACK)
        except Exception as failure:      # noqa: BLE001  the lab that was not built is a red run with its words, and the stack tears down what was made
            pytest.fail("the lab was not built, no finding about ours: %s: %s" % (type(failure).__name__, failure), pytrace=False)
        ran = run_matrix(world, part, open_lab)
        last = list(ran.labs.values())[-1]
        if last.structure is None:
            last.structure = structure.read_back(last.platform)      # the lab is still up: what closes it is read from the system, once the runs are over and before the teardown
        yield ran, part


@pytest.fixture(scope="module")
def outcome(measured: Any, request: pytest.FixtureRequest) -> Outcome:
    run, part = measured
    found = judge_all(run)
    write_report(found, part)
    say = _say_in_the_log(request)
    for line in second_look_lines(found):
        say(line)
    return found


# ---------------------------------------------------------------------------------------------------------------------------------------------- the tests

def test_the_lab_is_built_and_retail_reads_what_the_lab_promises(outcome: Outcome) -> None:
    """A control that is broken is red whatever ours does: retail reaches the sites over IPv6 on cli46 and cli6 and never on cli4, and every retail run launched and read everything."""
    assert not outcome.controls, "the control is broken, no finding about ours:\n  " + "\n  ".join(outcome.controls)


def test_the_file_of_known_differences_is_sound_and_only_shortens(outcome: Outcome) -> None:
    assert not outcome.file_problems, "the file of known differences:\n  " + "\n  ".join(outcome.file_problems)


def test_every_cell_reads_what_retail_reads_or_its_difference_is_declared(outcome: Outcome) -> None:
    """The one verdict: ours against retail 162 in the same lab, cell by cell. Red for a difference nobody declares and for a declared one that is not seen any more."""
    assert not outcome.verdict.red, "%d cells of the matrix differ from retail:\n  " % len(outcome.verdict.red) + "\n  ".join(outcome.verdict.red)
