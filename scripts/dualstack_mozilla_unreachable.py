#!/usr/bin/env python3
"""Makes Mozilla unreachable from the runner, for the proof (a) of the closed dual-stack lab, and puts it back.

    python scripts/dualstack_mozilla_unreachable.py block --report FILE      # resolve, block, write FILE, prove the block (red when a connection still goes through)
    python scripts/dualstack_mozilla_unreachable.py unblock                  # remove every rule ``block`` added (nothing to remove is not an error)

THE PROOF. The lab is closed when its result does not depend on the internet. Two dispatches of ``e2e.yml`` with ``-f only=dualstack`` give the proof: one with Mozilla reachable from the runner
(``-f mozilla_unreachable=false``, the default) and one with it unreachable (``-f mozilla_unreachable=true``, this script, run BEFORE the lab by the step of the same name of both dual-stack jobs). The two
runs must read the same outcome in every cell of the matrix: ``python scripts/compare_dualstack_reports.py <folder of the first run's reports> <folder of the second run's reports>`` prints nothing and exits 0
(the reports are ``dualstack-matrix-<system>-<part>.json`` in the artifacts ``dualstack-linux-*`` and ``dualstack-windows-*``; the field ``mozilla_unreachable`` of each says which run it is, and the comparator
names it when the two differ). What one run reads from Mozilla that the other does not would be a difference of the cells, or a name that left the lab.

WHAT ``block`` DOES, on the runner only (never on another machine: both commands refuse to run when ``GITHUB_ACTIONS`` is not ``true``):

1. resolves each name of ``NAMES`` with the resolver of the runner, A and AAAA, twice (a name behind a CDN answers with several addresses);
2. blocks the outgoing connections to every address found: on Windows one outbound rule of the firewall of the group ``GROUP`` (``New-NetFirewallRule``), on Linux a chain ``CHAIN`` of ``iptables`` and ``ip6tables``
   that the OUTPUT chain jumps to. Not FORWARD: the namespaces of the Linux lab are joined to one another by veth pairs and have no link to the root namespace (``tests/_dualstack_lab.py``), so nothing of the lab
   is forwarded by the host. The lab's own addresses are not Mozilla's and are never in the list;
3. writes the names and what each resolved to, the blocked addresses and the proof to ``--report``;
4. proves the block: a TCP connection to port 443 of each blocked address of ``PROOF_NAME`` fails and so does an HTTPS request to it. If either goes through the exit status is 1.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: The production names of Mozilla a Firefox uses: Remote Settings and the chain that signs it (the two the lab answers itself, ``tests/_dualstack_mozilla.py``), the attachments, telemetry, location, Merino, ads, the
#: update server, push, the captive-portal and connectivity checks, Normandy, Shavar and tracking protection, add-ons, the classifier and Contile.
NAMES: Tuple[str, ...] = (
    "firefox.settings.services.mozilla.com",
    "content-signature-2.cdn.mozilla.net",
    "remote-settings.content-signature.mozilla.org",
    "firefox-settings-attachments.cdn.mozilla.net",
    "location.services.mozilla.com",
    "incoming.telemetry.mozilla.org",
    "merino.services.mozilla.com",
    "ads.mozilla.org",
    "aus5.mozilla.org",
    "push.services.mozilla.com",
    "detectportal.firefox.com",
    "normandy.cdn.mozilla.net",
    "shavar.services.mozilla.com",
    "tracking-protection.cdn.mozilla.net",
    "services.addons.mozilla.org",
    "versioncheck-bg.addons.mozilla.org",
    "classify-client.services.mozilla.com",
    "contile.services.mozilla.com",
)
#: The name the block is proved with: the server of Remote Settings, the one a browser that has run before asks first.
PROOF_NAME = "firefox.settings.services.mozilla.com"
#: What the rules are called on each system.
GROUP = "dualstack-mozilla-unreachable"
CHAIN = "DUALSTACK-MOZILLA"
#: How many times each name is resolved, and the seconds between two.
ROUNDS = 2
PAUSE = 1.0
#: Seconds a proof connection or request may wait before it counts as failed (a firewall that drops does not answer).
PROOF_TIMEOUT = 8.0
#: Addresses in one Windows rule (``-RemoteAddress`` takes a list; a long one is split).
CHUNK = 100


def resolve(names: Sequence[str] = NAMES, rounds: int = ROUNDS, pause: float = PAUSE) -> Dict[str, Dict[str, Any]]:
    """``{name: {"ipv4": [...], "ipv6": [...], "errors": [...]}}``: every address the resolver of the runner gave in ``rounds`` lookups of each family. A name that does not resolve is listed with its error, never red."""
    found: Dict[str, Dict[str, Any]] = {name: {"ipv4": set(), "ipv6": set(), "errors": []} for name in names}
    for round_number in range(rounds):
        if round_number:
            time.sleep(pause)
        for name in names:
            for key, family in (("ipv4", socket.AF_INET), ("ipv6", socket.AF_INET6)):
                try:
                    found[name][key].update(info[4][0] for info in socket.getaddrinfo(name, 443, family, socket.SOCK_STREAM))
                except OSError as failure:
                    text = "%s: %s" % (key, failure)
                    if text not in found[name]["errors"]:
                        found[name]["errors"].append(text)
    return {name: {"ipv4": sorted(item["ipv4"]), "ipv6": sorted(item["ipv6"]), "errors": item["errors"]} for name, item in found.items()}


def addresses(resolved: Dict[str, Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """``(the IPv4 addresses, the IPv6 addresses)`` of every name, each sorted and without repeats."""
    return (sorted({a for item in resolved.values() for a in item["ipv4"]}), sorted({a for item in resolved.values() for a in item["ipv6"]}))


def linux_commands(v4: Sequence[str], v6: Sequence[str]) -> List[List[str]]:
    """The commands that make the chain ``CHAIN`` of each family drop the addresses and make OUTPUT jump to it (the chain is emptied first, a second ``block`` does not stack rules)."""
    commands: List[List[str]] = []
    for tool, items in (("iptables", v4), ("ip6tables", v6)):
        commands += [[tool, "-w", "-N", CHAIN], [tool, "-w", "-F", CHAIN]]
        commands += [[tool, "-w", "-A", CHAIN, "-d", address, "-j", "DROP"] for address in items]
        commands += [[tool, "-w", "-I", "OUTPUT", "1", "-j", CHAIN]]
    return commands


def _run(command: Sequence[str], check: bool = True) -> "subprocess.CompletedProcess[str]":
    done = subprocess.run(list(command), capture_output=True, text=True, encoding="utf-8", check=False)
    if check and done.returncode:
        raise RuntimeError("%s: exit %d: %s" % (" ".join(command), done.returncode, (done.stderr or done.stdout).strip()))
    return done


def _powershell(script: str, check: bool = True) -> "subprocess.CompletedProcess[str]":
    return _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); " + script], check)


def apply(v4: Sequence[str], v6: Sequence[str], work: Path) -> None:
    """The block, on the system this runs on."""
    if sys.platform == "win32":
        listing = work / "mozilla-unreachable-addresses.txt"
        listing.write_text("\n".join(list(v4) + list(v6)) + "\n", encoding="utf-8")
        _powershell("$ErrorActionPreference = 'Stop'; $all = @(Get-Content -LiteralPath '%s' | Where-Object { $_ }); $i = 0; "
                    "while ($i -lt $all.Count) { $part = @($all[$i..([Math]::Min($i + %d, $all.Count) - 1)]); "
                    "New-NetFirewallRule -DisplayName '%s' -Group '%s' -Direction Outbound -Action Block -RemoteAddress $part -Profile Any | Out-Null; $i += %d }"
                    % (listing, CHUNK, GROUP, GROUP, CHUNK))
        return
    for command in linux_commands(v4, v6):
        # the chain exists already when a second block is made: that one command may fail, no other
        _run(command, check=command[2] != "-N")


def remove() -> None:
    """Every rule ``apply`` added, on the system this runs on; nothing to remove is fine."""
    if sys.platform == "win32":
        _powershell("Remove-NetFirewallRule -Group '%s' -ErrorAction SilentlyContinue; exit 0" % GROUP, check=False)
        return
    for tool in ("iptables", "ip6tables"):
        if not shutil.which(tool):
            continue
        while _run([tool, "-w", "-D", "OUTPUT", "-j", CHAIN], check=False).returncode == 0:
            pass
        _run([tool, "-w", "-F", CHAIN], check=False)
        _run([tool, "-w", "-X", CHAIN], check=False)


def prove(resolved: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """What the runner can still reach of ``PROOF_NAME``: a TCP connection to port 443 of each of its addresses, and an HTTPS request to the name. ``reached`` is the list of what went through."""
    own = resolved.get(PROOF_NAME, {"ipv4": [], "ipv6": []})
    proof: Dict[str, Any] = {"name": PROOF_NAME, "connections": {}, "request": "", "reached": []}
    for address in list(own["ipv4"]) + list(own["ipv6"]):
        try:
            socket.create_connection((address, 443), timeout=PROOF_TIMEOUT).close()
            proof["connections"][address] = "connected"
            proof["reached"].append(address)
        except OSError as failure:
            proof["connections"][address] = "%s: %s" % (type(failure).__name__, failure)
    try:
        urllib.request.urlopen("https://%s/" % PROOF_NAME, timeout=PROOF_TIMEOUT).close()
        proof["request"] = "answered"
        proof["reached"].append("https://%s/" % PROOF_NAME)
    except urllib.error.HTTPError as failure:      # the server answered: it was reached
        proof["request"] = "answered: HTTP %d" % failure.code
        proof["reached"].append("https://%s/" % PROOF_NAME)
    except (OSError, ValueError) as failure:
        proof["request"] = "%s: %s" % (type(failure).__name__, failure)
    return proof


def on_a_runner() -> bool:
    """Whether this is a runner of GitHub Actions. The script changes the firewall of the machine it runs on and does nothing anywhere else."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return True
    print("dualstack_mozilla_unreachable: this changes the firewall of the machine it runs on and runs on a runner of GitHub Actions only", file=sys.stderr)
    return False


def block(report: Path) -> int:
    resolved = resolve()
    v4, v6 = addresses(resolved)
    problems: List[str] = []
    if not (resolved[PROOF_NAME]["ipv4"] or resolved[PROOF_NAME]["ipv6"]):
        problems.append("%s did not resolve (%s): the block cannot be proved" % (PROOF_NAME, "; ".join(resolved[PROOF_NAME]["errors"]) or "no address"))
    report.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {"mozilla_unreachable": True, "system": sys.platform, "names": resolved, "blocked_ipv4": v4, "blocked_ipv6": v6, "proof": None, "problems": problems}
    if not problems:
        apply(v4, v6, report.parent)
        data["proof"] = prove(resolved)
        if data["proof"]["reached"]:
            problems.append("Mozilla is still reachable after the block: %s" % ", ".join(data["proof"]["reached"]))
    report.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("%d names, %d IPv4 and %d IPv6 addresses blocked; report: %s" % (len(resolved), len(v4), len(v6), report))
    for line in problems:
        print("RED " + line)
    return 1 if problems else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("block").add_argument("--report", type=Path, required=True, help="where the names, the addresses and the proof are written (JSON)")
    sub.add_parser("unblock")
    args = parser.parse_args(argv)
    if not on_a_runner():
        return 2
    if args.command == "unblock":
        remove()
        print("the rules of Mozilla's addresses are removed")
        return 0
    return block(args.report)


if __name__ == "__main__":
    raise SystemExit(main())
