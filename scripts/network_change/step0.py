"""Step 0 of the network-change measure: which stimulus makes retail Firefox 159 send exactly one ``network:link-status-changed`` = ``changed``, and from which source address does a lab server see the browser before and after each stimulus.

    python scripts/network_change/step0.py run --out DIR      # build the lab (netlab.py), open retail Firefox, make the stimuli one after the other, write step0.json and summary.md, tear the lab down
    python scripts/network_change/step0.py cleanup            # tear the lab of the machine down whatever state a failed run left (a step with ``if: always()``)

It is a measure, not a verdict: the exit code is 0 when every row was measured and 2 when it could not be (the lab or the browser could not be built, the browser never said it had read the network (``blocked``), or a row could not be
made: each with its reason in ``step0.json`` and in the summary). It is never 1.

THE ROWS (``ROWS``), each one a stimulus on the lab's network and what the browser's own log says of it (``MOZ_LOG=timestamp,sync,nsNotifyAddr:5``): ``control`` (no command: a ``changed`` there means that something else moves the network), ``a_add`` and
``a_remove`` (an address on the lab's adapter), ``b_enable`` and ``b_disable`` (a second adapter, made before the browser starts), ``c_dns_server`` and ``c_dns_suffix`` with their resets (the DNS settings of the adapter), ``d_move`` (the machine's
address replaced by another in one call). Each row records the offset of the log, the time of the command, the command, the lines of the link service after the offset, the topics the browser notified, the outcome (``changed`` and when, or
``no changed within 20 s``), the source address the lab's plain site saw for one page fetched after the stimulus, and the addresses of the adapters as the system lists them.

EVERY WAIT is a condition with a guard (``tests/_waits.py`` ``wait_until``); a guard that runs out is written in the row as ``no ... within N s`` or ``blocked``, never as a value that was measured.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

import netlab  # noqa: E402

lab = netlab.lab
wait_until = netlab.wait_until

EXIT_MEASURED, EXIT_UNMEASURED = 0, 2
ENV_VARIABLE = "INVPW_RETAIL_FIREFOX"
#: What the browser's link service logs (netwerk/system/win32/nsNotifyAddrListener.cpp), and where it is written (``MOZ_LOG_FILE`` is ``<out>/<LOG_STEM>``; the browser may add to the name, ``MozLog`` reads ``<LOG_STEM>*``).
MOZ_LOG = "timestamp,sync,nsNotifyAddr:5"
LOG_STEM = "moz-step0.log"
#: The deadline of the wait for the first ``has IPv6`` line (the event "the link service has read the network"), of the wait for ``changed`` after a stimulus, of the wait for one fetch to reach the plain site, and of one page load.
LINK_SERVICE_GUARD_S = 60.0
ROW_GUARD_S = 20.0
FETCH_GUARD_S = 20.0
#: The link service ignores a network event for 2 s after it started (nsNotifyAddrListener.cpp:715): a row made sooner than this after the first line of the service in the log is not measured.
COOL_DOWN_MS = 2000
TOPIC = "network:link-status-changed"
CHANGED = "changed"
LINK_LINE = "has IPv6"
CHECK_LINE = "check status of all network adapters"
COALESCE_LINE = "coalescing period started"
ABSORBED_LINE = "absorbed an event"
NOTIFY = re.compile(r"NotifyObservers:\s*(?P<topic>[^\s=]+)=(?P<data>\S+)")
ADAPTER_LINE = re.compile(r"Adapter\s+.+?\s+type\b")
SCRIPT_MS = re.compile(r"^SCRIPT_MS (?P<start>\d+) (?P<end>\d+)$", re.MULTILINE)
#: The second adapter of the measure (rows b): its name, its address, and the installer's file of the loopback adapter.
SECOND = "nc-second"
SECOND_ADDRESS = lab.v4(203, 0, 113, 40)
ADDED = lab.v4(203, 0, 113, 30)
MOVED = lab.v4(203, 0, 113, 22)
SUFFIX = "lab.test"


@dataclass(frozen=True)
class Spec:
    """One row: its name, the PowerShell command (None: no command), whether it needs the second adapter, and the address that must be ``Preferred`` before the wait for the topic (None: none)."""
    name: str
    command: Optional[str]
    second: bool = False
    preferred: Optional[str] = None


ROWS = (
    Spec("control", None),
    Spec("a_add", "New-NetIPAddress -InterfaceAlias %s -IPAddress %s -PrefixLength %d -SkipAsSource $true" % (netlab.ALIAS, ADDED, netlab.MACHINE_PREFIX)),
    Spec("a_remove", "Remove-NetIPAddress -IPAddress %s -Confirm:$false" % ADDED),
    Spec("b_enable", "Enable-NetAdapter -Name %s -Confirm:$false" % SECOND, second=True),
    Spec("b_disable", "Disable-NetAdapter -Name %s -Confirm:$false" % SECOND, second=True),
    Spec("c_dns_server", "Set-DnsClientServerAddress -InterfaceAlias %s -ServerAddresses %s" % (netlab.ALIAS, lab.DNS4)),
    Spec("c_dns_server_reset", "Set-DnsClientServerAddress -InterfaceAlias %s -ResetServerAddresses" % netlab.ALIAS),
    Spec("c_dns_suffix", "Set-DnsClient -InterfaceAlias %s -ConnectionSpecificSuffix %s" % (netlab.ALIAS, SUFFIX)),
    Spec("c_dns_suffix_reset", "Set-DnsClient -InterfaceAlias %s -ConnectionSpecificSuffix ''" % netlab.ALIAS),
    Spec("d_move", "Remove-NetIPAddress -IPAddress %s -Confirm:$false; New-NetIPAddress -InterfaceAlias %s -IPAddress %s -PrefixLength %d" % (netlab.MACHINE, netlab.ALIAS, MOVED, netlab.MACHINE_PREFIX),
         preferred=MOVED),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# ---------------------------------------------------------------------------------------------------------------------------------------------- the system

def safe_snapshot() -> Any:
    """``netlab.snapshot()``, or ``{"error": ...}`` when the system cannot be read: a row is still written."""
    try:
        return netlab.snapshot()
    except Exception as failure:      # a reading of the system that fails is a finding of the row, not the end of the run
        return {"error": "%s: %s" % (type(failure).__name__, str(failure)[-400:])}


def make_second_adapter() -> Optional[str]:
    """A second KM-TEST adapter, named ``nc-second``, with ``SECOND_ADDRESS`` (``SkipAsSource`` true), waited for until ``Preferred``, then disabled: the state rows b start from. None when it is made, the error's words when it is not."""
    try:
        held = [row["address"] for row in netlab.snapshot() if row.get("alias") == netlab.ALIAS and row.get("address")]      # installing a device of this hardware id may touch the first adapter: its addresses are read before and after
        lab.install_loopback_adapter(os.path.join(os.environ.get("windir", r"C:\Windows"), "inf", "netloop.inf"))
        script = ("$a = Get-NetAdapter | Where-Object { $_.InterfaceDescription -like '%s*' -and $_.Name -ne '%s' -and $_.Name -ne '%s' } | Select-Object -First 1; "
                  "if ($a) { Rename-NetAdapter -Name $a.Name -NewName '%s' }; "
                  "$b = Get-NetAdapter -Name '%s' -ErrorAction SilentlyContinue; if ($b) { [string]$b.Status }" % (netlab.DESCRIPTION, netlab.ALIAS, SECOND, SECOND, SECOND))
        seen: List[str] = []

        def up() -> bool:
            seen.append(lab.powershell(script, check=False).stdout.strip())
            return seen[-1] == "Up"

        if not wait_until(up, netlab.PREFERRED_GUARD_S, lambda: time.sleep(1.0)):
            return "the second adapter did not come up as %s in %.0f s (last: %r)" % (SECOND, netlab.PREFERRED_GUARD_S, seen[-1] if seen else "")
        lab.powershell("Set-NetIPInterface -InterfaceAlias '%s' -AddressFamily IPv4 -Dhcp Disabled -DadTransmits 0; "
                       "New-NetIPAddress -InterfaceAlias '%s' -IPAddress '%s' -PrefixLength %d -SkipAsSource $true | Out-Null" % (SECOND, SECOND, SECOND_ADDRESS, netlab.MACHINE_PREFIX))
        ready, last = netlab.wait_preferred([SECOND_ADDRESS], SECOND)
        if not ready:
            return "the address of %s was not preferred in %.0f s (last: %s)" % (SECOND, netlab.PREFERRED_GUARD_S, last)
        back, last = netlab.wait_preferred(held, netlab.ALIAS)
        if not back:
            return "the addresses of %s were not all preferred again within %.0f s of the second adapter's installation (last: %s)" % (netlab.ALIAS, netlab.PREFERRED_GUARD_S, last)
        lab.powershell("Disable-NetAdapter -Name '%s' -Confirm:$false" % SECOND)
        return None
    except Exception as failure:      # a second adapter that cannot be made is said in the rows b, and the run goes on
        return "%s: %s" % (type(failure).__name__, " ".join(str(failure).split())[-600:])


def run_command(command: str) -> Dict[str, Any]:
    """The command in one PowerShell call, with the time the script itself began and ended (``SCRIPT_MS``: the call is a process of its own, and its start-up is not the command): ``exit``, ``stderr``, ``script_start_ms``, ``script_end_ms``."""
    script = "$t0 = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); %s | Out-Null; $t1 = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds(); Write-Output ('SCRIPT_MS {0} {1}' -f $t0, $t1)" % command
    try:
        done = lab.powershell(script, check=False)
    except lab.LabError as failure:
        return {"exit": None, "stderr": str(failure)[-400:], "script_start_ms": None, "script_end_ms": None}
    stamped = SCRIPT_MS.search(done.stdout)
    return {"exit": done.returncode, "stderr": (done.stderr.strip() or (done.stdout.strip() if done.returncode else ""))[-400:],
            "script_start_ms": int(stamped.group("start")) if stamped else None, "script_end_ms": int(stamped.group("end")) if stamped else None}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the browser's log

def is_changed(line: netlab.LogLine) -> bool:
    found = NOTIFY.search(line.body)
    return found is not None and found.group("topic") == TOPIC and found.group("data") == CHANGED


def read_log(lines: Sequence[netlab.LogLine], t_cmd_ms: float) -> Dict[str, Any]:
    """What the link service said in ``lines`` (the lines after a row's offset): how many times it checked the adapters, started a coalescing period, absorbed an event; every ``NotifyObservers`` line (topic, data, ms after the command); the
    ``Adapter ... type`` lines of the last check; and how many ``changed`` there were."""
    low = [line.body.lower() for line in lines]
    notified = []
    for line in lines:
        found = NOTIFY.search(line.body)
        if found is not None:
            notified.append({"topic": found.group("topic"), "data": found.group("data"), "ms_after_cmd": round(line.epoch_ms - t_cmd_ms, 1) if line.epoch_ms is not None else None})
    last_check = max((i for i, text in enumerate(low) if CHECK_LINE in text), default=None)
    return {"checks": sum(CHECK_LINE in text for text in low), "coalescing_started": sum(COALESCE_LINE in text for text in low), "absorbed": sum(ABSORBED_LINE in text for text in low),
            "notified": notified, "adapters_of_last_check": [line.body for line in lines[last_check:] if ADAPTER_LINE.search(line.body)] if last_check is not None else [],
            "changed_count": sum(1 for line in lines if is_changed(line))}


# ---------------------------------------------------------------------------------------------------------------------------------------------- one fetch

def fetch(driver: Any, made: netlab.Lab, tag: str) -> Dict[str, Any]:
    """One page of the plain site (``?s=<tag>``), and the source address the services record for it: the ``source`` of the ``request`` record with that query, and the sources of every connection the plain sites accepted meanwhile
    (the browser may open one ahead of the request). ``source`` says ``no request within N s`` when the request did not arrive in the guard."""
    before = len(made.read_services_log())
    url = made.plain_url(tag)
    note: Optional[str] = None
    try:
        driver.goto(url)
    except (RuntimeError, OSError) as failure:      # an error page, a refused or timed-out load: the request may still have reached the site, and the record says
        note = str(failure)[:300]

    def requests() -> List[Dict[str, Any]]:
        return [r for r in made.read_services_log() if r.get("service") in netlab.PLAIN_SERVICES and r.get("event") == "request" and r.get("query") == "?s=" + tag]

    arrived = wait_until(lambda: bool(requests()), FETCH_GUARD_S, lambda: time.sleep(0.2))
    since = made.read_services_log()[before:]
    accepts = [r for r in since if r.get("service") in netlab.PLAIN_SERVICES and r.get("event") == "accept"]
    found = requests()
    return {"url": url, "load_note": note, "request_seen": arrived, "source": str(found[0].get("source")) if arrived else "no request within %.0f s" % FETCH_GUARD_S,
            "conn": found[0].get("conn") if arrived else None, "accepted_sources": sorted({str(r.get("source")) for r in accepts}), "accepted": len(accepts)}


# ---------------------------------------------------------------------------------------------------------------------------------------------- the rows

@dataclass
class Context:
    """What the rows share: the browser's driver, the lab, the log, the position where the last row's reading ended, the time of the service's first line, and what is wrong with the second adapter (None: nothing)."""
    driver: Any
    made: netlab.Lab
    log: netlab.MozLog
    last_end: netlab.Mark
    first_line_ms: Optional[float]
    second_error: Optional[str]
    snapshots: Dict[str, Any]


def measure_row(spec: Spec, ctx: Context) -> Dict[str, Any]:
    offset = ctx.log.mark()
    unattributed = sum(1 for line in ctx.log.lines(ctx.last_end, offset) if is_changed(line))      # a `changed` that came between the last row's reading and this row's offset: no row's
    t_cmd = time.time()
    t_cmd_ms = t_cmd * 1000.0
    since_start = round(t_cmd_ms - ctx.first_line_ms) if ctx.first_line_ms is not None else None
    row: Dict[str, Any] = {"row": spec.name, "command": spec.command, "command_exit": None, "t_cmd_ms": int(t_cmd_ms), "since_start_ms": since_start, "guard_s": ROW_GUARD_S, "changed_before_the_offset": unattributed,
                           "measured": False, "outcome": None}
    problem: Optional[str] = None
    if spec.second and ctx.second_error:
        problem = "not measured: %s" % ctx.second_error
    elif spec.command is not None:
        ran = run_command(spec.command)
        row.update({"command_exit": ran["exit"], "script_start_ms": ran["script_start_ms"], "script_end_ms": ran["script_end_ms"]})
        if ran["exit"] != 0:
            problem = "not measured: the command exited %s: %s" % (ran["exit"], ran["stderr"])
        elif spec.preferred is not None:
            ready, _last = netlab.wait_preferred([spec.preferred], netlab.ALIAS, ROW_GUARD_S)
            row["preferred_after_command"] = ready
            if not ready:
                problem = "not measured: %s was not preferred within %.0f s of the command" % (spec.preferred, ROW_GUARD_S)
    if problem is None:
        arrived = wait_until(lambda: any(is_changed(line) for line in ctx.log.lines(offset)), ROW_GUARD_S, lambda: time.sleep(0.2))
        seen = next((line for line in ctx.log.lines(offset) if is_changed(line)), None)
        observed = ("changed" if arrived and seen is not None else "no changed within %.0f s" % ROW_GUARD_S)
        if arrived and seen is not None and seen.epoch_ms is not None:
            row["outcome_ms"] = round(seen.epoch_ms - t_cmd_ms, 1)
            if row.get("script_start_ms") is not None:
                row["outcome_ms_from_script_start"] = round(seen.epoch_ms - row["script_start_ms"], 1)
        if since_start is not None and since_start < COOL_DOWN_MS:
            row["outcome"] = "not measured: cool-down (%d ms since the first line of the link service, under %d ms; nsNotifyAddrListener.cpp:715); the log said: %s" % (since_start, COOL_DOWN_MS, observed)
        else:
            row["outcome"], row["measured"] = observed, True
    else:
        row["outcome"] = problem
    row["fetch"] = fetch(ctx.driver, ctx.made, spec.name)
    row["source_after"] = row["fetch"]["source"]
    row["snapshot"] = safe_snapshot()
    ctx.snapshots[spec.name] = row["snapshot"]
    row.update(read_log(ctx.log.lines(offset), t_cmd_ms))
    ctx.last_end = ctx.log.mark()
    return row


def measure(out: Path, made: netlab.Lab, executable: str, document: Dict[str, Any]) -> None:
    """Opens retail Firefox on the lab, waits for the link service's first line, fetches the baseline page and makes the rows one after the other; fills ``document`` as it goes, so a failure keeps what was measured."""
    import _dualstack_cells as cells
    from _retail_reference import RetailDriver

    log = netlab.MozLog(out, LOG_STEM)
    os.environ["MOZ_LOG"] = MOZ_LOG
    os.environ["MOZ_LOG_FILE"] = str(out / LOG_STEM)
    try:
        with cells.CellRetailSession(executable, {}, {"acceptInsecureCerts": True}, trust_model=made.trust_model) as session:
            driver = RetailDriver(session)
            session.call("content", "WebDriver:SetTimeouts", {"pageLoad": int(FETCH_GUARD_S * 1000)})
            seen = wait_until(lambda: any(LINK_LINE in line.body for line in log.lines()), LINK_SERVICE_GUARD_S, lambda: time.sleep(0.2))
            document["link_service_line_seen"] = seen
            if not seen:
                document["blocked"] = "the link service of the browser never said it had read the network (no '%s' line) within the guard of %.0f s" % (LINK_LINE, LINK_SERVICE_GUARD_S)
                return
            first = log.first_of_module("nsNotifyAddr")
            document["first_line_ms"] = first.epoch_ms if first is not None else None
            ctx = Context(driver, made, log, log.mark(), document["first_line_ms"], document["second_adapter"]["error"], {})
            document["snapshots"] = ctx.snapshots
            document["baseline"] = fetch(driver, made, "baseline")
            document["baseline"]["snapshot"] = ctx.snapshots["baseline"] = safe_snapshot()
            ctx.last_end = log.mark()
            for spec in ROWS:
                document["rows"].append(measure_row(spec, ctx))
    finally:
        os.environ.pop("MOZ_LOG", None)
        os.environ.pop("MOZ_LOG_FILE", None)


# ---------------------------------------------------------------------------------------------------------------------------------------------- the record

def find_build_json(executable: str) -> Dict[str, Any]:
    """The ``build.json`` of ``firefox_build.py fetch`` (in the folder the binary was extracted under, or above it): the whole record, or ``{"error": ...}``."""
    for folder in [Path(executable).parent] + list(Path(executable).parents)[:6]:
        path = folder / "build.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as failure:
                return {"error": "%s: %s" % (type(failure).__name__, failure)}
    return {"error": "no build.json above %s" % Path(executable).name}


def windows_build() -> str:
    try:
        return netlab.windows_build()
    except Exception as failure:      # not Windows, or no PowerShell: said in the record
        return "unknown: %s" % failure


def collect(out: Path, made: Optional[netlab.Lab], log: netlab.MozLog) -> List[str]:
    """After the teardown: the servers' records and their stderr copied into ``out``, and the browser's log gzipped (the original removed). The names of what was written; a file that cannot be read is said and does not stop the rest."""
    written: List[str] = []
    if made is not None:
        for source, name in ((made.dns_log, "dns-log.jsonl"), (made.services_log, "services.jsonl"), (made.work / "dns.stderr.txt", "dns.stderr.txt"), (made.work / "services.stderr.txt", "services.stderr.txt")):
            try:
                if source.is_file():
                    shutil.copyfile(source, out / name)
                    written.append(name)
            except OSError as failure:
                written.append("%s: not copied (%s)" % (name, failure))
    for path in log.files():
        try:
            target = path.with_name(path.name + ".gz")
            with open(path, "rb") as source_handle, gzip.open(target, "wb") as target_handle:
                shutil.copyfileobj(source_handle, target_handle)
            path.unlink()
            written.append(target.name)
        except OSError as failure:
            written.append("%s: not gzipped (%s)" % (path.name, failure))
    return written


def cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ") if value is not None else "-"


def outcome_text(row: Dict[str, Any]) -> str:
    if row.get("measured") and row.get("outcome_ms") is not None:
        return "%s, %s ms after the command" % (row["outcome"], row["outcome_ms"])
    return str(row.get("outcome"))


def render(document: Dict[str, Any], code: int) -> str:
    text = ["## Network change: step 0, retail Firefox 159 and the stimuli", "",
            "Verdict: **%s** (exit %d; a measure, never a verdict)" % ("every row measured" if code == EXIT_MEASURED else "not everything was measured", code), ""]
    for key in ("error", "blocked"):
        if document.get(key):
            text.append("- %s: %s" % (key.upper(), document[key]))
    second = (document.get("second_adapter") or {}).get("error")
    if second:
        text.append("- the second adapter: %s" % second)
    baseline = document.get("baseline") or {}
    text += ["", "Baseline source seen by the plain site: `%s` (the machine's address of the lab is `%s`)." % (baseline.get("source", "not made"), netlab.MACHINE), "",
             "| row | command | exit | ms since the service's first line | checks | coalescing | absorbed | changed | outcome | source after |", "|---|---|---|---|---|---|---|---|---|---|"]
    for row in document.get("rows", []):
        text.append("| %s | `%s` | %s | %s | %s | %s | %s | %s | %s | %s |" % (row["row"], cell(row.get("command") or "no command"), cell(row.get("command_exit")), cell(row.get("since_start_ms")), cell(row.get("checks")),
                                                                              cell(row.get("coalescing_started")), cell(row.get("absorbed")), cell(row.get("changed_count")), cell(outcome_text(row)),
                                                                              cell(row.get("source_after"))))
    text.append("")
    return "\n".join(text)


def run(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    executable = os.environ.get(ENV_VARIABLE, "")
    document: Dict[str, Any] = {"meta": {"run_id": os.environ.get("GITHUB_RUN_ID"), "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"), "sha": os.environ.get("GITHUB_SHA"), "started": utc_now(),
                                         "windows_build": windows_build(), "retail_build": find_build_json(executable) if executable else None, "command_line": list(sys.argv)},
                                "blocked": None, "error": None, "second_adapter": {"error": None}, "baseline": None, "rows": [], "rows_planned": [spec.name for spec in ROWS]}
    log = netlab.MozLog(out, LOG_STEM)
    made: Optional[netlab.Lab] = None
    try:
        if not executable or not Path(executable).is_file():
            raise RuntimeError("the retail Firefox 159 is missing: %s names %r" % (ENV_VARIABLE, executable))
        made = netlab.build(Path(tempfile.mkdtemp(prefix="netlab-")), executable)
        document["lab"] = {"windows": made.windows.state(), "exit_address": made.exit_address, "machine_address": netlab.MACHINE, "ports": made.ports, "snapshot_after_build": safe_snapshot()}
        document["second_adapter"] = {"error": make_second_adapter(), "snapshot": safe_snapshot()}
        measure(out, made, executable, document)
    except Exception as failure:      # the lab or the browser could not be built (or died): the reason is the record's, and the run is a measure that did not complete
        document["error"] = "%s: %s\n%s" % (type(failure).__name__, " ".join(str(failure).split())[-1500:], traceback.format_exc()[-1500:])
    finally:
        try:
            netlab.teardown(made)
        except Exception as failure:      # a teardown that fails is said, and the files are still written
            document["teardown_error"] = "%s: %s" % (type(failure).__name__, str(failure)[-400:])
        document["files"] = collect(out, made, log)
        if made is not None:
            shutil.rmtree(made.work, ignore_errors=True)
    unmeasured = [row["row"] for row in document["rows"] if not row["measured"]] + [name for name in document["rows_planned"] if name not in {row["row"] for row in document["rows"]}]
    document["not_measured"] = unmeasured
    code = EXIT_MEASURED if not (document["error"] or document["blocked"] or unmeasured) else EXIT_UNMEASURED
    document["exit"] = code
    snapshots = document.pop("snapshots", None)
    lab.write_json(out / "step0.json", document)
    if snapshots is not None:
        lab.write_json(out / "snapshots.json", snapshots)
    summary = render(document, code)
    (out / "summary.md").write_text(summary, encoding="utf-8")
    print(summary)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(summary + "\n")
    return code


def cleanup() -> int:
    """The lab torn down whatever state a failed run left: the servers and the retail browser by their command lines, the policy rules, and every KM-TEST adapter (the second one too)."""
    netlab.teardown(None)
    print("the lab of the network-change measure is torn down")
    return EXIT_MEASURED


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    runner = sub.add_parser("run")
    runner.add_argument("--out", type=Path, required=True)
    sub.add_parser("cleanup")
    args = parser.parse_args(argv)
    if args.command == "cleanup":
        return cleanup()
    return run(args.out)


if __name__ == "__main__":
    raise SystemExit(main())
