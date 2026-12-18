"""The structure that closes the dual-stack lab, read back from the system while the lab is up: the column ``names.structure`` of the matrix.

The names column cannot be red for a name a browser asked of the lab and the lab refused (that name stayed in the lab); what it cannot see by itself is that the lab is still closed: that every name a
client asks goes to the lab's DNS, and that no client has a road out of the lab. Both are set once, when the lab is built, and a rule that is not there any more, or is not what the plan says, leaves the
lab open without any name showing it. So the matrix reads them back at the end of its runs, before the teardown, in every run (a gate or a diagnostic one), and a reading that is missing or different is red.

* Windows: the rule of the name-resolution policy for the root of the name space (``"."``) to the lab's DNS, written by ``_dualstack_lab.WindowsLab._nrpt`` with the lab's comment (``NRPT_COMMENT``); the other
  rules with that comment are the exceptions, and they are exactly ``RUNNER_NAMES``, sent to the resolvers the runner already had (never to the lab's DNS).
* Windows, the DNS Client: the process of the DNS Client service (``Dnscache``) is at the class ``High``, which ``_dualstack_lab.WindowsLab._raise_dns_client`` gave it at the build. It is read only (the reading never
  sets a class); a lookup of the browser goes through that process, and at NORMAL its ready threads wait behind the threads of the browser in the startup burst.
* Linux: the ``/etc/netns/<ns>/resolv.conf`` of each namespace that has one (``_dualstack_lab.resolver_plan``: each client, and each router that forwards nothing), and the default routes of every namespace
  of the lab (``_dualstack_lab.default_route_plan``). A route out of the lab is a default route the plan does not have, or a route through a next hop that is no address of the plan: the namespaces are made
  with veth pairs between themselves and nothing else, so such a route can only lead to the machine.

``read_*`` makes the reading (and never raises: a reading that cannot be made is a reading with an ``error``); ``judge`` says what is wrong with it, each problem naming what the plan says and what was read.
"""
from __future__ import annotations

import ipaddress
import json
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import _dualstack_lab as lab

#: The prefix of every problem of this column.
COLUMN = "names.structure"
#: What sets each structure, written in the report next to what was read.
SET_BY = {
    "windows": ("tests/_dualstack_lab.py WindowsLab._nrpt: Add-DnsClientNrptRule -Namespace '.' -NameServers <the lab's DNS> -Comment '%s'; its exceptions are RUNNER_NAMES, sent to the resolvers of the runner; "
                "and WindowsLab._raise_dns_client: the process of the DNS Client service (%s) at the class %s" % (lab.NRPT_COMMENT, lab.DNS_CLIENT_SERVICE, lab.DNS_CLIENT_CLASS)),
    "linux": "tests/_dualstack_lab.py LinuxLab._resolver_files (resolver_plan) for /etc/netns/<ns>/resolv.conf, and LinuxLab._router and _client (default_route_plan) for the default routes of each namespace",
}

#: The reading of the rules of the name-resolution policy that carry the lab's comment: a JSON array of ``{Name, Namespace, NameServers, Comment}``.
WINDOWS_SCRIPT = ("ConvertTo-Json -InputObject @(Get-DnsClientNrptRule | Where-Object { $_.Comment -eq '%s' } | ForEach-Object { [pscustomobject]@{ Name = [string]$_.Name; Namespace = @($_.Namespace | ForEach-Object { [string]$_ }); "
                  "NameServers = @($_.NameServers | ForEach-Object { [string]$_ }); Comment = [string]$_.Comment } }) -Compress -Depth 4" % lab.NRPT_COMMENT)


def _failed(why: str, failure: BaseException) -> Dict[str, Any]:
    return {"error": "%s: %s: %s" % (why, type(failure).__name__, failure)}


# ---------------------------------------------------------------------------------------------------------------------------------------------- Windows

def read_dns_client() -> Dict[str, Any]:
    """The DNS Client service as the system has it now (``_dualstack_lab.dns_client_reading`` with nothing to set: a reading only): ``service``, ``pid``, ``services``, ``before``, ``class``, ``error``; ``{"error": ...}`` when it
    could not be read."""
    try:
        return lab.dns_client_reading()
    except Exception as failure:      # noqa: BLE001  a reading that fails is red in ``windows_problems``, never a stop of the matrix
        return _failed("the DNS Client service could not be read", failure)


def read_windows() -> Dict[str, Any]:
    """``{"rules": [...], "dns_client": {...}}``: the rules the system lists with the lab's comment (``powershell`` of ``_dualstack_lab``) and the DNS Client service (``read_dns_client``); ``{"error": ...}`` when the rules could
    not be read."""
    try:
        done = lab.powershell(WINDOWS_SCRIPT, check=True)
        rules = parse_rules(done.stdout)
    except Exception as failure:      # noqa: BLE001  a reading that fails is red in ``judge``, never a stop of the matrix
        return _failed("Get-DnsClientNrptRule could not be read", failure)
    return {"rules": rules, "dns_client": read_dns_client()}


def _texts(value: Any) -> List[str]:
    """The strings of a field that the system gives as one string, a list, or a string with commas."""
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    return [part.strip() for item in items for part in re.split(r"[,\s]+", str(item)) if part.strip()]


def parse_rules(text: str) -> List[Dict[str, Any]]:
    """The rules of the JSON ``WINDOWS_SCRIPT`` printed: ``name``, ``namespace`` (list), ``nameservers`` (list), ``comment``. An empty text is no rule; text that is not JSON raises ``ValueError``."""
    text = text.strip()
    if not text:
        return []
    parsed = json.loads(text)
    rows = parsed if isinstance(parsed, list) else [parsed]
    return [{"name": str(row.get("Name", "")), "namespace": _texts(row.get("Namespace")), "nameservers": _texts(row.get("NameServers")), "comment": str(row.get("Comment", ""))} for row in rows]


def _same(left: Sequence[str], right: Sequence[str]) -> bool:
    return sorted(x.lower() for x in left) == sorted(x.lower() for x in right)


def windows_problems(reading: Dict[str, Any], runner_names: Optional[Sequence[str]] = None, rule_name: Optional[str] = None) -> List[str]:
    """What is wrong with ``reading`` (``read_windows``) against the plan: one rule for ``"."`` to the lab's DNS and no other address; the other rules with the lab's comment are the exceptions, one rule whose names
    are exactly ``runner_names`` (``RUNNER_NAMES``) when there are some, none when there are not, and they go to the resolvers of the runner, never to the lab's DNS. ``rule_name`` is the name the lab recorded for
    the rule of ``"."`` (``WindowsLab.nrpt_rule``)."""
    names = list(lab.RUNNER_NAMES if runner_names is None else runner_names)
    if "error" in reading:
        return ["%s windows: the rule of the name-resolution policy was not read back: %s" % (COLUMN, reading["error"])]
    rules = reading.get("rules") or []
    problems: List[str] = []
    wanted_root = "one rule for \".\" to %s" % lab.DNS4
    root = [r for r in rules if _same(r["namespace"], ["."])]
    if len(root) != 1:
        problems.append("%s windows: expected %s with the comment %r, read %d: %s" % (COLUMN, wanted_root, lab.NRPT_COMMENT, len(root), _show(rules)))
    else:
        if not _same(root[0]["nameservers"], [lab.DNS4]):
            problems.append("%s windows: expected the rule for \".\" to send to %s only, read %s" % (COLUMN, lab.DNS4, _show(root)))
        if rule_name and root[0]["name"] != rule_name:
            problems.append("%s windows: expected the rule for \".\" the lab made (%s), read %s" % (COLUMN, rule_name, root[0]["name"]))
    others = [r for r in rules if r not in root]
    if names:
        listed = [r for r in others if _same(r["namespace"], names)]
        if len(listed) != 1:
            problems.append("%s windows: expected one rule for exactly the %d names of RUNNER_NAMES (%s), read %s" % (COLUMN, len(names), ", ".join(names), _show(others)))
            others = []      # they are in the message above
        else:
            if not listed[0]["nameservers"] or lab.DNS4 in listed[0]["nameservers"]:
                problems.append("%s windows: expected the names of RUNNER_NAMES to go to the resolvers of the runner and not to %s, read %s" % (COLUMN, lab.DNS4, _show(listed)))
            others = [r for r in others if r not in listed]
    if others:
        problems.append("%s windows: expected no other rule with the comment %r%s, read %s" % (COLUMN, lab.NRPT_COMMENT, " than the two above" if names else "", _show(others)))
    problems += dns_client_problems(reading.get("dns_client"))
    return problems


def dns_client_problems(record: Optional[Dict[str, Any]]) -> List[str]:
    """What is wrong with the reading of the DNS Client service (``read_dns_client``): the reading is missing, could not be made, or its process is not at the class the lab gives it (``DNS_CLIENT_CLASS``)."""
    wanted = "expected the process of the DNS Client service (%s) at the class %s, which tests/_dualstack_lab.py WindowsLab._raise_dns_client gives it at the build" % (lab.DNS_CLIENT_SERVICE, lab.DNS_CLIENT_CLASS)
    if record is None:
        return ["%s windows: %s, read no reading of it" % (COLUMN, wanted)]
    if "error" in record and "class" not in record:
        return ["%s windows: %s, and it was not read: %s" % (COLUMN, wanted, record["error"])]
    if record.get("class") != lab.DNS_CLIENT_CLASS:
        return ["%s windows: %s, read pid %s, services in that process %s, class %s%s"
                % (COLUMN, wanted, record.get("pid"), ", ".join(record.get("services") or []) or "none", record.get("class"), "" if not record.get("error") else " (error: %s)" % record["error"])]
    return []


def _show(rules: Sequence[Dict[str, Any]]) -> str:
    return "[%s]" % "; ".join("%s namespace=%s nameservers=%s" % (r.get("name", "?"), ",".join(r.get("namespace", [])), ",".join(r.get("nameservers", []))) for r in rules) if rules else "no rule"


# ---------------------------------------------------------------------------------------------------------------------------------------------- Linux

DefaultRoute = Tuple[int, str, str]      # (family, gateway, device)


def default_route_plan() -> Dict[str, List[DefaultRoute]]:
    """The default routes of each namespace of the lab, from the plan: the server has none; a router leaves by ``wan0`` through the server's end of each family it has; a client by ``eth0`` through its gateway
    (its router's LAN address, or the server's end when it has no router). A namespace that has any other default route has a road the plan does not give it."""
    plan: Dict[str, List[DefaultRoute]] = {lab.server_ns(): []}
    for r in lab.ROUTERS:
        plan[r.ns] = [(4 if ":" not in leg.gateway else 6, _normal(leg.gateway), "wan0") for leg in (r.wan4, r.wan6) if leg is not None]
    for c in lab.CLIENTS:
        plan[c.ns] = [(4 if ":" not in leg.gateway else 6, _normal(leg.gateway), "eth0") for leg in (c.v4, c.v6) if leg is not None]
    return plan


def plan_addresses() -> Set[str]:
    """Every address the plan gives anything in the lab (the legs of the routers and the clients, their gateways, the uplinks, the sites, the DNS, the LAN of the proxies): the only next hops a
    route of the lab may have."""
    found: Set[str] = {lab.SITE4, lab.SITE6, lab.DNS4, lab.DNS6, lab.PROXY_LAN4, lab.PROXY_LAN6}
    for r in lab.ROUTERS:
        for leg in (r.wan4, r.wan6, r.up4, r.up6):
            if leg is not None:
                found |= {leg.client, leg.gateway}
    for c in lab.CLIENTS:
        for leg in (c.v4, c.v6):
            if leg is not None:
                found |= {leg.client, leg.gateway}
    return {_normal(a) for a in found}


def _normal(address: str) -> str:
    return str(ipaddress.ip_address(address))


def read_linux() -> Dict[str, Any]:
    """``{"namespaces": {ns: {"resolv.conf": text or None, "route4": text, "route6": text}}}`` for each namespace of the lab as the system has it now (``ip -n <ns> route show``, ``/etc/netns/<ns>/resolv.conf``);
    ``{"error": ...}`` when it could not be read."""
    try:
        out: Dict[str, Any] = {}
        for ns in lab.LinuxLab().namespaces():
            resolv = lab.LinuxLab.ETC / ns / "resolv.conf"
            out[ns] = {"resolv.conf": resolv.read_text(encoding="utf-8") if resolv.is_file() else None,
                       "route4": lab.run(["ip", "-n", ns, "route", "show"]).stdout, "route6": lab.run(["ip", "-n", ns, "-6", "route", "show"]).stdout}
        return {"namespaces": out}
    except Exception as failure:      # noqa: BLE001
        return _failed("the namespaces could not be read", failure)


_ROUTE = re.compile(r"^(?P<dest>\S+)(?:\s+via\s+(?P<via>\S+))?(?:\s+dev\s+(?P<dev>\S+))?")


def parse_routes(text: str) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """``(destination, next hop, device)`` of each line of ``ip route show``; the destination of the default route is ``default``, the next hop is normalized (None: a link route with no next hop)."""
    rows: List[Tuple[str, Optional[str], Optional[str]]] = []
    for line in text.splitlines():
        match = _ROUTE.match(line.strip())
        if not match:
            continue
        via = match.group("via")
        rows.append((match.group("dest"), _normal(via) if via and _is_address(via) else via, match.group("dev")))
    return rows


def _is_address(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _nameservers(text: Optional[str]) -> Optional[List[str]]:
    if text is None:
        return None
    return [_normal(parts[1]) if _is_address(parts[1]) else parts[1] for parts in (line.split() for line in text.splitlines()) if len(parts) >= 2 and parts[0] == "nameserver"]


def linux_problems(reading: Dict[str, Any], resolvers: Optional[Dict[str, Sequence[str]]] = None, routes: Optional[Dict[str, List[DefaultRoute]]] = None, addresses: Optional[Set[str]] = None) -> List[str]:
    """What is wrong with ``reading`` (``read_linux``) against the plan: the ``resolv.conf`` of each namespace names exactly what ``resolvers`` says (``_dualstack_lab.resolver_plan``: the lab's DNS, or the trap for
    the client of the proxies) and no namespace has a default route the plan does not give it, nor a route through a next hop that is no address of the plan."""
    if "error" in reading:
        return ["%s linux: the namespaces were not read back: %s" % (COLUMN, reading["error"])]
    wanted_resolvers = lab.resolver_plan() if resolvers is None else resolvers
    wanted_routes = default_route_plan() if routes is None else routes
    known = plan_addresses() if addresses is None else addresses
    seen = reading.get("namespaces") or {}
    problems: List[str] = []
    for ns in sorted(set(wanted_routes) | set(wanted_resolvers)):
        item = seen.get(ns)
        if item is None:
            problems.append("%s linux: expected the namespace %s of the plan, read none" % (COLUMN, ns))
            continue
        if ns in wanted_resolvers:
            read = _nameservers(item.get("resolv.conf"))
            expected = [_normal(a) for a in wanted_resolvers[ns]]
            if read != expected:
                problems.append("%s linux: expected /etc/netns/%s/resolv.conf to name exactly %s, read %s" % (COLUMN, ns, ", ".join(expected), "no file" if read is None else (", ".join(read) or "no nameserver")))
        defaults: Set[DefaultRoute] = set()
        for family, key in ((4, "route4"), (6, "route6")):
            for dest, via, dev in parse_routes(item.get(key) or ""):
                if dest == "default":
                    defaults.add((family, via or "", dev or ""))
                if via and _is_address(via) and via not in known:
                    problems.append("%s linux: expected every route of %s to go through an address of the plan, read %s %s via %s dev %s" % (COLUMN, ns, "IPv%d" % family, dest, via, dev))
        planned = set(wanted_routes.get(ns, []))
        if defaults != planned:
            problems.append("%s linux: expected the default routes of %s to be %s, read %s" % (COLUMN, ns, _routes(planned), _routes(defaults)))
    return problems


def _routes(routes: Set[DefaultRoute]) -> str:
    return ", ".join("IPv%d via %s dev %s" % item for item in sorted(routes)) or "none"


# ---------------------------------------------------------------------------------------------------------------------------------------------- both

def read_back(platform: str) -> Dict[str, Any]:
    """The reading of this system's structure, with the platform: what the matrix keeps in its world at the end of its runs."""
    return {"platform": platform, **(read_windows() if platform == "windows" else read_linux())}


def judge(reading: Optional[Dict[str, Any]], rule_name: Optional[str] = None) -> List[str]:
    """The problems of the structure of the lab (``names.structure ...``): a reading that was not made is red, the same as one that is different."""
    if reading is None:
        return ["%s: the structure of the lab was not read back before the teardown: the lab is not known to be closed" % COLUMN]
    if reading.get("platform") == "windows":
        return windows_problems(reading, rule_name=rule_name)
    return linux_problems(reading)


def report(reading: Optional[Dict[str, Any]], problems: Sequence[str]) -> Dict[str, Any]:
    """What the report says of the column: the reading, what sets the structure, and the problems."""
    platform = (reading or {}).get("platform")
    return {"set_by": SET_BY.get(str(platform), "unknown platform"), "read": reading, "problems": list(problems)}
