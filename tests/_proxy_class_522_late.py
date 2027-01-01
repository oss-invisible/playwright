"""The double of the class ``http-522-after-three-seconds-to-connect-by-name``: an HTTP proxy that answers a CONNECT by name with the status 522 after a wait, for one fixed name, and tunnels the others.

The class (``classes/http-522-after-three-seconds-to-connect-by-name.json`` of the catalogue): a real HTTP proxy that tunnels the page itself answers some of the CONNECTs by name with 522 after about three seconds
(the resources of the page and two hosts of Firefox's own services); retail loads the page all the same, because what failed is not the page. The double reproduces that and nothing else: the SOCKS5 greeting, the
credentials, the exit, the UDP and the headers are those of ``Proxy``. It overrides ``decide_connect`` only.

WHAT THE LAB'S NAME IS. The real names that failed were asked in the background by the browser (its settings and content-signature hosts) and by the page (its resources). The lab has the equivalent of the first: the
two production names that Remote Settings needs (``_dualstack_mozilla``: the server of the collections and the host of the chain that signs them), which the browser asks through the proxy by name, once it has started, whatever
the page is. The rule takes the HOST OF THE CHAIN (``_nimbus_record.x5u_host``, the counterpart of the content-signature host of the catalogue): it is a name that the workload of the cell really asks (the browser fetches the
record Nimbus needs, ``_dualstack_mozilla``), it is not the page, and it is on the path of the product's start. The name of the page (``dual.test``) and every other name are tunnelled at once. How this fixed name stands for the "sometimes" of the real proxy is ``ClassEntry.sometimes`` of ``_proxy_classes``, the one place.

THE ANSWER. The status is ``REPLY_STATUS`` and the wait ``REPLY_AFTER_MS`` (see the two constants). The catalogue records the status and the delay of the answer, and no status line or header; the double writes the minimal
form of the proxy (``Proxy._status``: ``HTTP/1.1 522 Connection Timed Out``, ``Content-Length``, ``Connection: close`` and a short body, then the close). Nothing of this module waits or reads a clock: the wait is the one of
``ConnectDecision.delay_ms``, carried out by the proxy in the thread of the connection and ended when the proxy closes.

WHEN THE RETAIL RUN CLOSES (``retail_waits_for``). The CONNECT to ``failing_name()`` is asked by the browser in its own background (the fetch of Remote Settings), not by the page, so a retail run that has read its page may close its browser before the browser has asked it: the double would have no record of the name, the rule would not fire in the leg, and the cell would be a lab error that says nothing of ours. So the retail run does not close until the double has recorded a CONNECT to that name, whatever its outcome (``scripted_reply`` after the wait, or ``client_gone`` if the browser leaves during it): an event of the double's log, never a time and never a sleep. The wait ends at the guard that the lab already has for an event it waits for in a record (``_dualstack_cells.SETTLE_DEADLINE_S``), which only ends a hang; a record that did not come by then leaves the run closing as it was, and ``rule_fired`` and ``verify_class_rule_fired`` say the cell is a lab error, as for any rule that did not fire. The retail leg waits in every cell of the class, and ours in the cell where its leg is owed (``http-522-late-names-only``), on the same event: ours asks the chain in its own background too, and a run that closed at the page had no record of the name. No other class and no other cell waits for anything.

THE CELLS (``cells``): the dual-name page loaded through the double, in the two orders of the family of a name that has both (``V4FIRST``, ``V6FIRST``), as the cells of the plain proxy, and on the road that takes names only (``http-522-late-names-only``). The outcome is judged against retail through THE SAME double.

WHICH LEG OWES THE REQUEST (``rule_fired``, ``LEGS_NOT_OWED``). The rule acts on a CONNECT by name. Retail asks every name by name. Ours, on the two roads that take addresses, sends the address the DoH of the core resolved, and sends the name when that lookup has no answer (netwerk/protocol/http/StealthConnectTarget.cpp, ``StealthConnectFinish``, ``mNameFallback``): whether a request of its background meets the rule there is not a property of the road, so its leg is neither owed nor forbidden and only retail's leg proves the rule fired. On the road that takes names only both legs send the name, so both must have been answered 522.
"""
from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _dualstack_proxies as proxies  # noqa: E402

KLASS = "http-522-after-three-seconds-to-connect-by-name"

#: The status of the answer: classes/http-522-after-three-seconds-to-connect-by-name.json, response.refuses.reply (522, in 11 of 11 answers).
REPLY_STATUS = 522
#: The wait before the answer, in milliseconds: classes/http-522-after-three-seconds-to-connect-by-name.json, response.refuses.after_ms.median (also double.parameters.after_ms.median; min 3045, max 3057).
REPLY_AFTER_MS = 3051


@lru_cache(maxsize=1)
def failing_name() -> str:
    """The one name that is answered with ``REPLY_STATUS``: the host of the chain that signs the Remote Settings collections, from the pinned record of the lab (never typed here). Read the first time a CONNECT needs it,
    so the process of the doubles does not load the record to start."""
    import _nimbus_record as record
    name = record.x5u_host().strip().rstrip(".").lower()
    if not name:
        raise ValueError("the pinned record of the lab names no host for its chain: the double of %s has no name to answer with %d" % (KLASS, REPLY_STATUS))
    return name


class Proxy522Late(proxies.Proxy):
    """A proxy that answers 522 after ``REPLY_AFTER_MS`` to a CONNECT by the name ``failing_name()`` and serves every other CONNECT as the plain proxy does."""

    def decide_connect(self, host: str, port: int, family: Optional[int], order: int) -> proxies.ConnectDecision:
        if family is None and host.strip().rstrip(".").lower() == failing_name():
            return proxies.reply_after(REPLY_STATUS, REPLY_AFTER_MS)
        return super().decide_connect(host, port, family, order)


PROXY = Proxy522Late


def retail_waits_for() -> Dict[str, str]:
    """The record of the double the retail run waits for before it closes (optional name of the contract in ``_proxy_classes``), and ours where its leg is owed: a CONNECT by name to ``failing_name()``, with any outcome. The matrix adds the name of the road."""
    return {"command": "CONNECT", "target_kind": proxies.KIND_NAME, "target": failing_name()}

#: The legs that the cell does not hold to the request the rule acts on (a CONNECT BY NAME to ``failing_name()``): ``{cell id: {leg: why}}``. Behind an HTTP proxy that takes addresses ours sends the address of a name its
#: DoH resolved, and the name when the lookup has no answer, so the record of the name may be there or not (``Proxy522Late.decide_connect`` answers ``family is None`` only); ``http-522-late-names-only`` is the road
#: where ours always sends the name (the proxy refuses an address), so both its legs are due.
_WHY_OURS_DOES_NOT_OWE_THE_NAME = ("ours, behind an HTTP proxy that takes addresses, sends the address the DoH of the core resolved (_dualstack_matrix.py, resolver_log: Juggler sets ALWAYS_TUNNEL_VIA_PROXY) and the name only when "
                                   "that lookup has no answer (netwerk/protocol/http/StealthConnectTarget.cpp, StealthConnectFinish, mNameFallback), while the rule of this double answers a name only (_proxy_class_522_late.py, "
                                   "family is None): the record of the name is neither owed nor forbidden")
LEGS_NOT_OWED = {"http-522-late-" + policy: {"ours": _WHY_OURS_DOES_NOT_OWE_THE_NAME} for policy in (proxies.V4FIRST, proxies.V6FIRST)}


def rule_fired(cell: "Cell", leg: str, records: List[dict]) -> Optional[str]:    # noqa: F821
    """``None`` when the rule of the class fired in this leg of the cell (``leg`` ``ours`` or ``retail``; ``records`` are the records of the double of the road of the cell in that leg, as ``Proxy._record`` wrote them):
    a CONNECT was answered ``REPLY_STATUS`` after ``REPLY_AFTER_MS`` (``scripted_reply`` with that ``code`` and ``delay_ms``), or the client went away during the wait of the name that fails (``client_gone`` for
    ``failing_name()``). Otherwise the text of what is missing. It says what the records of the leg hold, also on a leg of ``LEGS_NOT_OWED`` (the matrix does not read the answer there)."""
    connects = [r for r in records if r.get("command") == "CONNECT"]
    for r in connects:
        if r.get("outcome") == proxies.SCRIPTED_REPLY and r.get("code") == REPLY_STATUS and r.get("delay_ms") == REPLY_AFTER_MS:
            return None
        if r.get("outcome") == proxies.CLIENT_GONE and r.get("target_kind") == proxies.KIND_NAME and str(r.get("target") or "").strip().rstrip(".").lower() == failing_name():
            return None
    return ("the %s leg of the cell %s sent %d CONNECTs to the double of %s and none was answered %d after %d ms (scripted_reply) or left by the client during that wait (client_gone, to the name of the chain)"
            % (leg, cell.id, len(connects), KLASS, REPLY_STATUS, REPLY_AFTER_MS))


def cells() -> List["Cell"]:    # noqa: F821
    """The cells of the class: the HTTP road of the class with each order of the family (the proxy of the class tunnels the page as the plain one does), the workload ``dual-only`` and the outcome judged against retail through the same double.

    The class answers 522 to a CONNECT by NAME. Ours, on a road that takes addresses, sends the address the core's DoH resolved (``_dualstack_matrix.resolver_log``: behind an HTTP proxy the CONNECT names the address), so the
    rule meets retail's CONNECTs by name and need not meet those of ours (``LEGS_NOT_OWED`` says so, and the verification of the matrix reads it). The cell ``http-522-late-names-only`` is the road where ours does send the name: the
    proxy takes names only (it refuses a CONNECT to an address), so the browser of ours asks the chain host by name and the double answers it 522 as it does to retail. The cells judge the outcome of ours against retail through
    the same double, which is what the class asks."""
    import _dualstack_matrix as m
    from _proxy_classes import class_cell
    return ([class_cell("http-522-late-" + policy, m.road(proxies.HTTP, policy, klass=KLASS), "dual-only") for policy in (proxies.V4FIRST, proxies.V6FIRST)]
            + [class_cell("http-522-late-names-only", m.road(proxies.HTTP, proxies.V4, names_only=True, klass=KLASS), "dual-only")])
