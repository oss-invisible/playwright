"""What the lab saw, in order and in milliseconds, for the message of a red test: every question to the FakeDoh with its answer or its cancellation, and every request at a proxy with its form.

It asserts nothing and reads no clock of the browser: the times are the ``time.perf_counter()`` the lab servers already take, counted from the first line shown. A red with no times in it cannot say which of two things came first."""
from __future__ import annotations

import ipaddress
from typing import Any, Iterable, List, Tuple

#: The lines of one message; the rest is counted, not printed.
SHOWN = 120


def _form(host: str) -> str:
    try:
        ipaddress.ip_address(str(host).strip("[]"))
    except ValueError:
        return "by name"
    return "by address"


def timeline(doh: Any = None, proxies: Iterable[Any] = (), since: float = 0.0) -> str:
    """``doh``: a ``_doh_servers.FakeDoh``. ``proxies``: the gateways of the DoH lab (``connect_times``), the proxies of the proxy lab (``records``, each with ``at``) or a list of such records (``Lab.proxy_log``). ``since``: a ``time.perf_counter()``; what came before it is not shown."""
    lines: List[Tuple[float, str]] = []
    if doh is not None:
        lines += [(at, "DoH asked %s type %s" % (name, qtype)) for name, qtype, at in list(doh.arrivals)]
        lines += [(at, "DoH answered %s type %s: %s" % (name, qtype, outcome)) for name, qtype, outcome, at in list(doh.sent)]
        lines += [(at, "DoH question %s type %s cancelled by the client" % (name, qtype)) for name, qtype, at in list(doh.cancelled_at)]
    for proxy in proxies:
        times = getattr(proxy, "connect_times", None)
        if times is not None:
            lines += [(at, "%s CONNECT %s:%s (%s)" % (proxy.name, host, port, _form(host))) for at, host, port in list(times)]
            continue
        lines += [(r["at"], "proxy %s %s:%s (%s, form %s) %s" % (r.get("command"), r.get("target"), r.get("port"), _form(r.get("target")), r.get("form"), r.get("outcome")))
                  for r in list(proxy if isinstance(proxy, list) else proxy.records) if r.get("at") is not None]
    lines = sorted((line for line in lines if line[0] >= since), key=lambda line: line[0])
    if not lines:
        return "the lab timed nothing"
    start = lines[0][0]
    text = ["%8.0f ms  %s" % ((at - start) * 1000, what) for at, what in lines[:SHOWN]]
    if len(lines) > SHOWN:
        text.append("... and %d more" % (len(lines) - SHOWN))
    return "what the lab saw, in order:\n    " + "\n    ".join(text)
