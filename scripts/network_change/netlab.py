"""The bring-up of the network-change measures: the Windows lab of the IPv4-only home (``cli4``) with the one address the browser leaves from, the lab's DNS and services, the trust model, and the reader of the browser's network log.

Shared by step 0 (``step0.py``: which stimulus makes retail Firefox say ``network:link-status-changed=changed``) and by the cases that come after it.

    lab = netlab.build(work, executable)      # the lab, the servers and the trust model; ``LabError`` when any of it cannot be made (what was made is torn down first)
    netlab.snapshot()                         # every IPv4 address of every KM-TEST adapter, as the system lists it now
    netlab.teardown(lab)                      # the servers, the policy rules and every KM-TEST adapter; safe twice, and from a fresh process (``teardown(None)``)

THE ADDRESS THE BROWSER LEAVES FROM. On Windows every address of the lab is local to the KM-TEST adapter, so a connection to one of them has the destination itself as its source (the reason the services of
the lab take ``--declared-exits``). This module adds the machine's address (``MACHINE``) to the adapter and sets ``SkipAsSource`` on every other IPv4 address of it: the system then no longer picks one of those
as the source of a connection, and the browser must leave from ``MACHINE``. Step 0 reads it back from the services' own record (``source`` of each request); this module only makes the lab say it.

The browser's log (``MozLog``): ``MOZ_LOG=timestamp,sync,nsNotifyAddr:5`` and ``MOZ_LOG_FILE`` make one line per event, ``<date> <time>.<microseconds> UTC - [<process>: <thread>]: <level>/<module> <text>``. The reader is
tolerant of the form (a line that does not match is kept with no time) and reads only whole lines.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"
sys.path.insert(0, str(TESTS))

import _dualstack_lab as lab  # noqa: E402
from _waits import wait_until  # noqa: E402

LabError = lab.LabError

#: The home the lab stands for: the one with IPv4 only (``WindowsLab(label=...)``: its adapter holds IPv4 addresses only and the build reads from the system that no other adapter has an IPv6 address).
HOME = "cli4"
#: The alias of the adapter the lab makes (``_dualstack_lab.ADAPTER_ALIAS``) and the description of every device of the kind (the second adapter of step 0 has it too, with a number after it).
ALIAS = lab.ADAPTER_ALIAS
DESCRIPTION = lab.ADAPTER_DESCRIPTION
#: The addresses of the machine and of the stimuli, in the documentation range 203.0.113.0/24 (built from numbers as every address of the lab is; none is written as text).
MACHINE = lab.v4(203, 0, 113, 21)
MACHINE_PREFIX = 24
#: The deadline of the wait for every address of an adapter to be ``Preferred``: a bound for a system that never says it, never the pace of one that does.
PREFERRED_GUARD_S = 120.0
#: The files the lab leaves in its work folder.
DNS_LOG = "dns-log.jsonl"
ZONE_FILE = "zone.json"
PORTS_FILE = "services-ports.json"
SERVICES_FOLDER = "services"
TRUST_FOLDER = "trust-model"
#: The processes of the lab by the words of their command lines (the servers, and the retail browser of a run: its profile folder is ``invpw-retail-*``), for the teardown of a fresh process.
LEFTOVER_MARKERS = ("_dualstack_dns.py", "_dualstack_services.py", "invpw-retail-")
#: The services of the lab that answer plain HTTP at the addresses of the site, and the key of the plain port in the ports the services publish.
PLAIN_SERVICES = ("plain", "plain-page")
PLAIN_PORT_KEY = "plain"


# ---------------------------------------------------------------------------------------------------------------------------------------------- the system's view

#: One PowerShell call: for each KM-TEST adapter its IPv4 addresses (an adapter with none is one row with no address), as compressed JSON. No double quote in it (``lab.powershell`` passes it on a command line).
SNAPSHOT_SCRIPT = (
    "$rows = foreach ($a in @(Get-NetAdapter | Where-Object { $_.InterfaceDescription -like '%s*' })) { "
    "$ips = @(Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue); "
    "if ($ips.Count -eq 0) { [pscustomobject]@{ alias = [string]$a.Name; address = $null; prefix = $null; skip_as_source = $null; state = $null; adapter_status = [string]$a.Status } } "
    "else { foreach ($ip in $ips) { [pscustomobject]@{ alias = [string]$a.Name; address = [string]$ip.IPAddress; prefix = [int]$ip.PrefixLength; skip_as_source = [bool]$ip.SkipAsSource; "
    "state = [string]$ip.AddressState; adapter_status = [string]$a.Status } } } }; "
    "ConvertTo-Json -Compress -Depth 4 -InputObject @($rows)" % DESCRIPTION)


def snapshot() -> List[Dict[str, Any]]:
    """Every IPv4 address of every KM-TEST adapter: ``alias``, ``address``, ``prefix``, ``skip_as_source``, ``state`` (``AddressState``) and ``adapter_status``, from one PowerShell call. ``LabError`` when the system printed no JSON."""
    done = lab.powershell(SNAPSHOT_SCRIPT, check=False)
    text = done.stdout.strip()
    if done.returncode != 0:
        raise LabError("the snapshot of the adapters failed (exit %d): %s %s" % (done.returncode, text[-300:], done.stderr.strip()[-300:]))
    if not text:
        return []
    try:
        parsed = json.loads(text.splitlines()[-1])
    except ValueError as failure:
        raise LabError("the snapshot of the adapters printed no JSON: %r (%s)" % (text[-300:], failure)) from failure
    if parsed is None:
        return []
    return [parsed] if isinstance(parsed, dict) else [dict(row) for row in parsed]


def wait_preferred(addresses: Sequence[str], alias: Optional[str] = None, seconds: float = PREFERRED_GUARD_S) -> Tuple[bool, List[Dict[str, Any]]]:
    """``(True, the last snapshot)`` once every address of ``addresses`` is ``Preferred`` (on the adapter ``alias`` when it is given); ``(False, the last snapshot)`` when ``seconds`` pass first (a guard, never a pace)."""
    last: List[Dict[str, Any]] = []

    def preferred() -> bool:
        last[:] = snapshot()
        held = {row["address"] for row in last if row.get("state") == "Preferred" and (alias is None or row.get("alias") == alias)}
        return all(address in held for address in addresses)

    return wait_until(preferred, seconds, lambda: time.sleep(0.5)), last


def windows_build() -> str:
    """``CurrentBuild.UBR`` of ``HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion``, as PowerShell reads it."""
    script = r"$k = Get-ItemProperty -Path 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'; '{0}.{1}' -f $k.CurrentBuild, $k.UBR"
    done = lab.powershell(script, check=False)
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else "unknown: %s" % (done.stderr.strip() or done.stdout.strip())[-200:]


# ---------------------------------------------------------------------------------------------------------------------------------------------- the lab

@dataclass
class Lab:
    """The lab that ``build`` made: its work folder, the Windows lab, the servers, the ports the services published, and the trust model."""
    work: Path
    windows: Any
    exit_address: str
    servers: List[Any] = field(default_factory=list)
    ports: Dict[str, int] = field(default_factory=dict)
    trust_model: Optional[Path] = None

    @property
    def services_log(self) -> Path:
        return self.work / SERVICES_FOLDER / _services().LOG_NAME

    @property
    def dns_log(self) -> Path:
        return self.work / DNS_LOG

    @property
    def ca_bundle(self) -> Path:
        return self.work / SERVICES_FOLDER / _services().CA_BUNDLE_NAME

    def plain_url(self, tag: str) -> str:
        """``http://<site>:<plain port>/family?s=<tag>``: the plain site of the services answers it (``{"family": 4, ...}``) and records the request with the ``query`` ``?s=<tag>`` and the ``source`` of its connection."""
        return "http://%s:%d%s?s=%s" % (lab.SITE4, self.ports[PLAIN_PORT_KEY], _services().FAMILY_PATH, tag)

    def read_services_log(self) -> List[Dict[str, Any]]:
        """The records of the services so far; a line the server is still writing is not read (the next call reads it)."""
        try:
            return lab.read_jsonl(self.services_log)
        except ValueError:
            return []


def _services() -> Any:
    """``tests/_dualstack_services.py``, imported when it is first needed: a teardown from a fresh process does not load the servers' modules."""
    import _dualstack_services as services

    return services


def _set_machine_address() -> None:
    """Adds ``MACHINE`` to the adapter and sets ``SkipAsSource`` on every other IPv4 address of it, each read back from the system, and waits for every address of the adapter to be ``Preferred``.

    WHY: on Windows every lab address is local, so a connection to one has the destination itself as its source; with the others skipped as a source, the browser must leave from the machine's address."""
    lab.powershell("New-NetIPAddress -InterfaceAlias '%s' -IPAddress '%s' -PrefixLength %d -SkipAsSource $false | Out-Null" % (ALIAS, MACHINE, MACHINE_PREFIX))
    lab.powershell("Get-NetIPAddress -InterfaceAlias '%s' -AddressFamily IPv4 | Where-Object { $_.IPAddress -ne '%s' } | ForEach-Object { Set-NetIPAddress -InterfaceAlias '%s' -IPAddress $_.IPAddress -SkipAsSource $true }"
                   % (ALIAS, MACHINE, ALIAS))
    rows = [row for row in snapshot() if row.get("alias") == ALIAS and row.get("address")]
    wrong = [row["address"] for row in rows if bool(row.get("skip_as_source")) != (row["address"] != MACHINE)]
    if MACHINE not in {row["address"] for row in rows}:
        raise LabError("the machine's address %s is not on the adapter %s after it was added: %s" % (MACHINE, ALIAS, rows))
    if wrong:
        raise LabError("SkipAsSource is not as set on %s of the adapter %s (only %s may be a source): %s" % (", ".join(wrong), ALIAS, MACHINE, rows))
    ready, last = wait_preferred([row["address"] for row in rows], ALIAS)
    if not ready:
        raise LabError("the addresses of %s were not all preferred in %.0f s (last: %s)" % (ALIAS, PREFERRED_GUARD_S, last))


def _start_servers(work: Path, windows: Any, exit_address: str, extra_names: Optional[Dict[str, Dict[str, List[str]]]] = None) -> List[Any]:
    """The lab's DNS (the complete zone of the services, and the names ``extra_names`` adds to it) and the services, as the matrix starts them on Windows (``tests/test_dualstack_matrix_e2e.py``, ``build_world``): the DNS with the
    lab's own log and the services with ``--declared-exits`` of the home. Each is closed with its whole tree; when one does not start, the ones that did are stopped and the error is raised."""
    script = lab.HERE / "_dualstack_services.py"
    zone = work / ZONE_FILE
    lab.run([sys.executable, str(script), "zone", "--out", str(zone)])
    if extra_names:
        table = json.loads(zone.read_text(encoding="utf-8"))
        taken = sorted(name for name in extra_names if name.lower() in table)
        if taken:
            raise LabError("the names %s are in the zone of the lab already: one table, one owner" % ", ".join(taken))
        table.update({name.lower(): {kind: list(values) for kind, values in records.items()} for name, records in extra_names.items()})
        zone.write_text(json.dumps(table, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    servers = [lab.ServerProcess("dns", lab.dns_argv(lab.LABEL_ON_WINDOWS, work / DNS_LOG, None, windows.families) + ["--zone", str(zone)], work, flushable=True),
               lab.ServerProcess("services", [sys.executable, str(script), "serve", "--out", str(work / SERVICES_FOLDER), "--ports-file", str(work / PORTS_FILE), "--namespace", lab.LABEL_ON_WINDOWS,
                                              "--declared-exits", exit_address], work)]
    started: List[Any] = []
    try:
        for server in servers:
            server.start()
            started.append(server)
    except BaseException:
        for server in reversed(started):
            server.stop()
        raise
    return servers


def add_addresses(addresses: Sequence[str]) -> None:
    """Each address of ``addresses`` added to the adapter as a host (/32) with ``SkipAsSource`` on, each read back from the system, and waits for every address of the adapter to be ``Preferred``: the browser still leaves from ``MACHINE``,
    and a server or a relay binds an address of these by name. ``LabError`` when one is not there or is not skipped as a source."""
    if not addresses:
        return
    lab.powershell("; ".join("New-NetIPAddress -InterfaceAlias '%s' -IPAddress '%s' -PrefixLength 32 -SkipAsSource $true | Out-Null" % (ALIAS, address) for address in addresses))
    rows = [row for row in snapshot() if row.get("alias") == ALIAS and row.get("address")]
    held = {row["address"]: row for row in rows}
    missing = [address for address in addresses if address not in held]
    wrong = [address for address in addresses if address in held and not held[address].get("skip_as_source")]
    if missing or wrong:
        raise LabError("the addresses %s are not on the adapter %s, or are not skipped as a source (%s): %s" % (", ".join(missing), ALIAS, ", ".join(wrong), rows))
    ready, last = wait_preferred([row["address"] for row in rows], ALIAS)
    if not ready:
        raise LabError("the addresses of %s were not all preferred in %.0f s after %s were added (last: %s)" % (ALIAS, PREFERRED_GUARD_S, ", ".join(addresses), last))


def trust_bundle(made_bundle: Path, extra: Sequence[Path], target: Path) -> Path:
    """The PEM file the trust model imports: the CA of the services, then each CA of ``extra`` (the authority of a case's own servers), one certificate after the other."""
    parts = [made_bundle.read_text(encoding="ascii")] + [path.read_text(encoding="ascii") for path in extra]
    target.write_text("".join(part if part.endswith("\n") else part + "\n" for part in parts), encoding="ascii")
    return target


def build(work: Path, executable: str, extra_names: Optional[Dict[str, Dict[str, List[str]]]] = None, extra_addresses: Sequence[str] = (), extra_ca: Sequence[Path] = ()) -> Lab:
    """Builds the lab of the IPv4-only home in the folder ``work`` (the servers' files, the zone, the trust model; none of it is for an artifact: keys of the lab's leaves are in it) and returns it.

    The adapter, its addresses, the policy rule and the DNS Client service as ``WindowsLab.build`` makes them; then ``MACHINE`` and ``SkipAsSource`` (``_set_machine_address``); then ``extra_addresses`` (``add_addresses``); then the
    DNS (its zone with ``extra_names`` in it) and the services; then the trust model (``tests/_dualstack_cells.prepare_trust_model``: a retail Firefox of ``executable`` imports the lab's CA, and each CA of ``extra_ca``, into a
    new profile and is closed; the model's files are what every retail run is given). ``LabError`` (or the error of a server or of the browser) when any of it cannot be made; what was made is torn down first."""
    work.mkdir(parents=True, exist_ok=True)
    windows = lab.WindowsLab(label=HOME)
    exit_address = lab.client(HOME).exit_address(4)
    if exit_address is None:
        raise LabError("the home %s has no IPv4 exit in the plan" % HOME)
    made = Lab(work=work, windows=windows, exit_address=exit_address)
    try:
        windows.build()
        _set_machine_address()
        add_addresses(list(extra_addresses))
        made.servers = _start_servers(work, windows, exit_address, extra_names)
        made.ports = {name: int(value) for name, value in json.loads((work / PORTS_FILE).read_text(encoding="utf-8")).items()}
        import _dualstack_cells as cells

        bundle = trust_bundle(made.ca_bundle, extra_ca, work / "trust-bundle.pem") if extra_ca else made.ca_bundle
        made.trust_model = cells.prepare_trust_model(executable, str(bundle), work / TRUST_FOLDER)
    except BaseException:
        teardown(made)
        raise
    return made


def kill_leftovers() -> None:
    """Every process whose command line holds one of ``LEFTOVER_MARKERS`` (a server of the lab, a retail browser of a run) killed with its tree; this process and its ancestors are never touched."""
    import psutil

    own = lab.ancestor_pids()
    for process in psutil.process_iter(["pid", "cmdline"]):
        try:
            if process.info["pid"] not in own and any(marker in " ".join(process.info["cmdline"] or []) for marker in LEFTOVER_MARKERS):
                lab.kill_tree(process.info["pid"])
        except psutil.Error:
            continue


def teardown(made: Optional[Lab] = None) -> None:
    """The servers stopped (their whole tree), the leftover processes of the lab killed, the policy rules and the DNS Client service put back, and every KM-TEST adapter removed (the second adapter of a measure too).
    Safe to call twice and from a fresh process (``made`` None: the rules the lab tagged and every device with the loopback hardware id are removed; the class of the DNS Client service is then not put back)."""
    if made is not None:
        for server in reversed(made.servers):
            try:
                server.stop()
            except Exception as failure:      # the teardown goes on whatever one server does
                print("netlab: the %s server did not stop cleanly: %s: %s" % (getattr(server, "name", "?"), type(failure).__name__, failure), file=sys.stderr, flush=True)
        made.servers = []
    kill_leftovers()
    if made is not None:
        lab.WindowsLab.teardown(made.windows.nrpt_rule, dns_client=made.windows.dns_client)
    else:
        lab.WindowsLab.teardown()
    lab.remove_loopback_adapters()
    if made is not None:
        shutil.rmtree(made.work / TRUST_FOLDER, ignore_errors=True)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the browser's log

#: ``2026-12-18 10:00:00.123456 UTC - [Parent 123: Socket Thread]: D/nsNotifyAddr text``; the level and the module are optional so that a line of another shape is still read.
LOG_LINE = re.compile(r"^(?P<year>\d{4})-(?P<month>\d\d)-(?P<day>\d\d) (?P<hour>\d\d):(?P<minute>\d\d):(?P<second>\d\d)(?:\.(?P<fraction>\d+))? UTC - \[(?P<thread>[^\]]*)\]: "
                      r"(?:(?P<level>[A-Z])/)?(?P<module>[A-Za-z0-9_]+)?\s*(?P<text>.*)$")


@dataclass(frozen=True)
class LogLine:
    """One line of the browser's log: ``epoch_ms`` (UTC, None when the line has no time), the thread, the module, the text after the module, and the whole body (everything after ``]: ``, or the raw line)."""
    epoch_ms: Optional[float]
    thread: str
    module: str
    text: str
    body: str


def parse_line(raw: str) -> LogLine:
    found = LOG_LINE.match(raw)
    if found is None:
        return LogLine(None, "", "", raw.strip(), raw.strip())
    fraction = (found.group("fraction") or "0")[:6].ljust(6, "0")
    moment = datetime(int(found.group("year")), int(found.group("month")), int(found.group("day")), int(found.group("hour")), int(found.group("minute")), int(found.group("second")), int(fraction), tzinfo=timezone.utc)
    body = raw.split("]: ", 1)[1].strip() if "]: " in raw else raw.strip()
    return LogLine(moment.timestamp() * 1000.0, found.group("thread"), found.group("module") or "", found.group("text").strip(), body)


#: What a position in the log is: for each file of the log, the offset of the end of its last whole line (``MozLog.mark``). A file that did not exist at the mark is read from its start.
Mark = Dict[str, int]


class MozLog:
    """The files ``<folder>/<stem>*`` (the browser's log: the parent's file and, with a child process, ``.child-N`` ones), read by position: ``mark()`` is where the log is now and ``lines(mark)`` the lines after it."""

    def __init__(self, folder: Path, stem: str) -> None:
        self.folder, self.stem = folder, stem

    def files(self) -> List[Path]:
        return sorted(path for path in self.folder.glob(self.stem + "*") if path.is_file() and path.suffix != ".gz")

    @staticmethod
    def _whole_lines(path: Path, offset: int) -> Tuple[bytes, int]:
        """``(the whole lines of the file after offset, the offset of their end)``; a last line with no newline yet is left for the next read."""
        try:
            with open(path, "rb") as handle:
                handle.seek(offset)
                data = handle.read()
        except OSError:
            return b"", offset
        end = data.rfind(b"\n") + 1
        return data[:end], offset + end

    def mark(self) -> Mark:
        return {path.name: self._whole_lines(path, 0)[1] for path in self.files()}

    def lines(self, since: Optional[Mark] = None, until: Optional[Mark] = None) -> List[LogLine]:
        """The parsed lines after ``since`` (the start of every file when None) and, when ``until`` is given, before it; in the order of their times (a line with no time keeps the place its file gave it)."""
        found: List[LogLine] = []
        for path in self.files():
            start = (since or {}).get(path.name, 0)
            data, _end = self._whole_lines(path, start)
            if until is not None:
                data = data[:max(0, until.get(path.name, 0) - start)]
            found += [parse_line(raw) for raw in data.decode("utf-8", errors="replace").splitlines() if raw.strip()]
        return sorted(found, key=lambda line: line.epoch_ms if line.epoch_ms is not None else 0.0)

    def first_of_module(self, module: str) -> Optional[LogLine]:
        """The first line of the module (the earliest time), None when the log has none."""
        return next((line for line in self.lines() if line.module == module), None)
