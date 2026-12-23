"""The double of the class ``socks-reply-4-after-three-seconds-to-connect-by-name``: a SOCKS5 proxy that answers the CONNECT of SOME names with reply 4 (host unreachable) about three seconds after it got it, while it
tunnels the page itself and every other name at once. The module has a second rule, for the class ``socks-reply-4-to-every-name-but-the-document`` (the section THE SECOND RULE below): the
same answer for EVERY name but the document.

What the class is (``classes/socks-reply-4-after-three-seconds-to-connect-by-name.json`` of the catalogue): the entry tunnels the page, and answers 4 after 3024-3050 ms for the resources of the page and for hosts of
Firefox's own. Retail loads the page (200) although those CONNECTs fail; the cells below judge ours against retail through THE SAME double (``Cell.ref_outcome``), and say nothing of seconds.

Which names. The rule is fixed, by name, never random (how it stands for the "sometimes" of the real proxy is ``ClassEntry.sometimes`` of ``_proxy_classes``, the one place): the names that get reply 4 are the ones a browser of the lab really asks through the proxy, so the rule touches the path of the product:

* the two hosts of Mozilla that the lab answers (``_dualstack_mozilla.hosts()``: the server of Remote Settings and the host of the chain that signs its collections): the real class lists the host of that chain among
  the names that fail. They are Firefox's own hosts, the browser asks them in every run, and the page does not need them;
* the first name of each family that the core asks by name at its start to learn the exit (``invisible_core._geo._NAME_ECHOES``, the questions ``v4`` and ``v6``, the first name of each, read from the installed core as
  the lab reads it, ``_dualstack_services.echo_hosts``, and never typed here): on a road that takes names only the core has no literal to ask, so its first question fails late and it goes on to the next name of the list.

The name of the page (``dual.test``) is never among them: a proxy that failed it would fail retail too, and the cell would prove nothing (``judge_outcome``: a problem of the reference). Nothing here sleeps: the wait is
the ``delay_ms`` of the decision, carried out by the proxy in the thread of the connection and ended when the proxy closes.

THE SECOND RULE (``Reply4EveryNameButTheDocument``, the class ``KLASS_EVERY_NAME``, the cell ``CELL_EVERY_NAME``). It is not a class seen on a real proxy: it is the variant of ``KLASS`` that the declared list of the requests beyond
retail asks for (``tests/gates/proxy_requests_beyond_stock.json``, the entry ``engine-doh-tunnel``, which the cell proves). THE SOURCE is the rule of that list: for every entry of it, the DoH tunnel included, there is a cell in which
the proxy refuses the request, and where retail loads the page, ours loads it; the DoH through the proxy does not decide whether the page loads. The class seen that it is near (the census) is ``KLASS``: its real entries answered reply 4 after
about three seconds to the CONNECT by name of several names (the resources of the page, the hosts of Firefox's own, the name of the DoH server) and tunnelled the document, and retail loaded the page there. The first rule fails the names
that a browser of the lab asks and never the name of the DoH; this one fails EVERY CONNECT by name, the name of the DoH server and the hosts of Mozilla included, with the same answer (reply ``REPLY_CODE`` after ``REPLY_AFTER_MS``, no
number of its own), for the whole of the cell (no window of time). Two kinds of names are served, and only two:

* the name of the document of the cell (``lab.NAMES[DOCUMENT_DESTINATION]``, the destination of its workload): the proxy tunnels it;
* the names the core asks at its start to learn its exit (``_core_start_names``, the same as the first rule). They have entries of their own in the declared list (``exit-probe-ipv4-by-name`` and ``exit-probe-ipv6-by-address-and-by-name``), each
  with the cells that prove it, so they are not this cell's to refuse; and a double that failed them would stop the launch before the page, and the cell would read a launch that does not reach the DoH.

Firefox 159, which the retail leg runs: reply 4 becomes ``PR_BAD_ADDRESS_ERROR`` (netwerk/socket/nsSOCKSIOLayer.cpp:934-936) and then ``NS_ERROR_UNKNOWN_HOST`` (netwerk/base/nsSocketTransport2.cpp:236); ``RecoverFromError`` tries
only the next address of the name of the PROXY (netwerk/base/nsSocketTransport2.cpp:1811 and :1858-1862), so the name of the destination is not tried again by another road.
"""
from __future__ import annotations

import functools
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

import _dualstack_proxies as proxies

KLASS = "socks-reply-4-after-three-seconds-to-connect-by-name"

#: The SOCKS5 reply of the class: 4, host unreachable.      # classes/<id>.json, double.parameters.reply (response.refuses.reply)
REPLY_CODE = 4
#: How long the proxy waits before it answers 4.            # classes/<id>.json, response.refuses.after_ms.median (3029.5; also double.parameters.after_ms.median): a whole number of milliseconds, and a median that ends in .5 is
#: rounded UP (the same rule in every module), so 3030.
REPLY_AFTER_MS = 3030

#: The questions of the core by name whose first name fails: the families of its exit (``invisible_core._geo._NAME_ECHOES`` has the keys ``v4`` and ``v6``).
CORE_START_QUESTIONS = ("v4", "v6")

#: The class of the second rule (the variant of ``KLASS`` that fails every name but the document), the cell that judges it, and the workload of the cell with the destination of it that is the document. The class is no class of the catalogue
#: of the classes seen: it is one of ``_proxy_classes.CLASSES_OF_THE_DECLARED_LIST``, for the entry ``engine-doh-tunnel`` of the declared list.
KLASS_EVERY_NAME = "socks-reply-4-to-every-name-but-the-document"
CELL_EVERY_NAME = "socks5-reply4-every-name-but-the-document-names-only"
WORKLOAD = "dual-only"
DOCUMENT_DESTINATION = "dual"


@functools.lru_cache(maxsize=1)
def _mozilla_hosts() -> Tuple[str, ...]:
    """The names of the Mozilla of the lab, read where the lab keeps them (the module is loaded the first time a CONNECT is decided, not when the double is imported)."""
    import _dualstack_mozilla as mozilla
    return tuple(name.lower() for name in mozilla.hosts())


@functools.lru_cache(maxsize=1)
def _core_start_names() -> Tuple[str, ...]:
    """The first name the core asks by name for each of ``CORE_START_QUESTIONS``, read from the table of the installed core (``_NAME_ECHOES``, the one ``_dualstack_services.echo_hosts`` reads through its
    ``_core_module``) the first time a CONNECT is decided. It reads the core as the lab does and takes no more of the lab (``_dualstack_services`` is a heavy import for the process of the doubles). A core with no
    such table, or a question with no name, is an error that says so: the double never falls back to a name typed here."""
    import invisible_core._geo as geo
    echoes = getattr(geo, "_NAME_ECHOES", None)
    if not isinstance(echoes, dict):
        raise ValueError("the installed core has no _NAME_ECHOES (invisible_core._geo): the double of %s cannot tell which name the core asks first" % KLASS)
    names = []
    for question in CORE_START_QUESTIONS:
        if not echoes.get(question):
            raise ValueError("_NAME_ECHOES of the installed core has no name for the question %r: the double of %s has no first name to fail" % (question, KLASS))
        names.append((urlsplit(echoes[question][0]).hostname or "").lower())
    return tuple(names)


def fails_by_name(host: str) -> bool:
    """Whether ``host`` is one of the names the double answers with reply 4: the hosts of Mozilla of the lab and the first echo names of the core. The page's own name is not."""
    name = host.strip().lower().rstrip(".")
    return name in _mozilla_hosts() or name in _core_start_names()


def _clean(host: str) -> str:
    """A name as the rules compare it: lower case, no trailing dot."""
    return host.strip().lower().rstrip(".")


def document_name() -> str:
    """The name of the document of ``CELL_EVERY_NAME``: the name of the destination of its workload in the lab (``dual.test``)."""
    return _clean(proxies.lab.NAMES[DOCUMENT_DESTINATION])


@functools.lru_cache(maxsize=1)
def doh_name() -> str:
    """The name of the DoH server of the lab, from ``_doh_servers`` (never typed here), read the first time a CONNECT is decided so the process of the doubles does not load the DoH to start. It is the name the cell takes from
    its prefs (``_dualstack_matrix._ours_proxy_prefs``: ``network.trr.uri`` of ``provider_prefs_confirmed_under_any_load``)."""
    import _doh_servers as doh
    return _clean(doh.DOH_HOST)


def fails_every_name_but_the_document(host: str) -> bool:
    """Whether ``host`` is a name the second rule answers with reply 4: every name but the document of the cell and the names the core asks at its start (``_core_start_names``). The name of the DoH and the hosts of Mozilla are among them."""
    name = _clean(host)
    return name != document_name() and name not in _core_start_names()


#: The rule of each class of the module: which names get reply 4. A class that is not here has the first rule.
RULES = {KLASS: fails_by_name, KLASS_EVERY_NAME: fails_every_name_but_the_document}


class Reply4Late(proxies.Proxy):
    """A SOCKS5 proxy that answers a CONNECT by name to the names of the rule of its class (``RULES``, read from ``self.config.klass``: ``fails_by_name``, or ``fails_every_name_but_the_document``) with reply 4 after ``REPLY_AFTER_MS``,
    and serves every other CONNECT at once. The same answer for both rules: the one place of the wait is ``REPLY_AFTER_MS``."""

    def decide_connect(self, host: str, port: int, family, order: int) -> "proxies.ConnectDecision":
        if self.config.kind == proxies.SOCKS5 and family is None and RULES.get(self.config.klass, fails_by_name)(host):
            return proxies.reply_after(REPLY_CODE, REPLY_AFTER_MS)
        return super().decide_connect(host, port, family, order)


PROXY = Reply4Late

#: The legs that never send the request the rule acts on (a CONNECT BY NAME to a name of ``fails_by_name``): ``{cell id: {leg: why}}``. None. It was believed that ours, behind a SOCKS5 proxy that takes addresses, was given the
#: address by the DoH of the core and sent no name to the double; the records of run 50514651613 say otherwise (job 155866680603, part 7, ``proxies-px-log``, road ``socks5-none-v4-socks-reply-4-after-three-seconds-to-connect-by-name``,
#: the leg of ours of the cell ``socks5-reply4-late-by-name``): the core measures its exit with literals AND names through the proxy, and of its names the double answered the first of the v4 question (``api.ipify.org``) with
#: reply 4 after 3030 ms (``scripted_reply``, port 443 and 80) and the first of the v6 question (``api6.ipify.org``) was left by the core during the wait (``client_gone``, port 443 and 80). The rule fires in ours on both
#: cells, and a leg that a declaration said had no request did fire it: the declaration was false and the leg is due.
LEGS_WITHOUT_THE_REQUEST: dict = {}


#: The most names a leg that is not measured lists of what it asked by name.
MAX_ASKED_LISTED = 12


def _by_name(record: dict) -> bool:
    return record.get("command") == "CONNECT" and record.get("target_kind") == proxies.KIND_NAME and isinstance(record.get("target"), str)


def _refused_by_the_rule(record: dict) -> bool:
    """A CONNECT by name that the rule answered with reply ``REPLY_CODE`` after ``REPLY_AFTER_MS`` (``scripted_reply``). A client that left during the wait (``client_gone``) is not a refusal of the proxy: it is counted apart (``readings``)."""
    return _by_name(record) and record.get("outcome") == proxies.SCRIPTED_REPLY and record.get("code") == REPLY_CODE and record.get("delay_ms") == REPLY_AFTER_MS


def _asked_by_name(connects: List[dict]) -> str:
    """What a leg asked the double by name, for the text of a leg that is not measured: ``name (outcome)``, sorted, each once, at most ``MAX_ASKED_LISTED`` of them (``none`` where the leg asked no name)."""
    asked = sorted({"%s (%s)" % (_clean(r["target"]), r.get("outcome")) for r in connects if _by_name(r)})
    if not asked:
        return "none"
    return ", ".join(asked[:MAX_ASKED_LISTED]) + (" and %d more" % (len(asked) - MAX_ASKED_LISTED) if len(asked) > MAX_ASKED_LISTED else "")


def _every_name_fired(cell: "object", leg: str, connects: List[dict]) -> Optional[str]:
    """``rule_fired`` of ``CELL_EVERY_NAME``. Ours: the PRECONDITION of the cell is that the double refused a CONNECT by name to the name of the DoH (``doh_name``), because that is the refusal the cell is about: without it the cell has
    measured nothing and says so (``not measured``). Retail never asks the DoH: its leg is due when the double received a CONNECT by name to a name the rule fails and decided to refuse it, whether the client was still there at the
    end of the wait (``scripted_reply``) or had left during it (``client_gone``): the decision is taken when the request arrives, and a browser that leaves during the wait of ``REPLY_AFTER_MS`` is a race between its closing and
    the wait, not a property of the cell. The document, the names the core asks at its start, addresses and requests that were served do not count. A leg that is not measured says what retail asked by name and how each request ended."""
    refused = [r for r in connects if _refused_by_the_rule(r) and fails_every_name_but_the_document(r["target"])]
    if leg == "ours":
        if any(_clean(r["target"]) == doh_name() for r in refused):
            return None
        return ("not measured: the ours leg of the cell %s sent %d CONNECTs to the double of %s and none by name to the DoH %s was refused by the rule (reply %d after %d ms); names refused: %s"
                % (cell.id, len(connects), KLASS_EVERY_NAME, doh_name(), REPLY_CODE, REPLY_AFTER_MS, sorted({_clean(r["target"]) for r in refused}) or "none"))
    if refused or any(_by_name(r) and r.get("outcome") == proxies.CLIENT_GONE and fails_every_name_but_the_document(r["target"]) for r in connects):
        return None
    return ("not measured: the retail leg of the cell %s sent %d CONNECTs to the double of %s and none by name to a name the rule fails (every name but %s) was refused (reply %d after %d ms) or left by the client during that wait; asked by name: %s"
            % (cell.id, len(connects), KLASS_EVERY_NAME, document_name(), REPLY_CODE, REPLY_AFTER_MS, _asked_by_name(connects)))


def readings(cell: "object", leg: str, records: List[dict]) -> Dict[str, str]:
    """The readings of ``CELL_EVERY_NAME`` for a leg, from the records of its double (``verify_class_rule_fired`` puts them in the readings of the leg; they are shown and never compared). The load, with the name of the error, is the column
    ``tcp.dual`` that every cell has. The columns start with ``_dualstack_matrix.CLASS_READINGS_COLUMN``, the prefix the matrix keeps with the readings of a green cell, and not with ``connect.``, whose columns are the time of the page and are judged. The proxy has no mark of the end of the load, so the counts are those of the records of the leg when the run closed, in the order the events happened, never in seconds:

    * ``double.names.refused``: how many CONNECTs by name the double answered with reply ``REPLY_CODE`` (``scripted_reply``) for a name the rule fails, and ``.doh`` how many of them were to the name of the DoH;
    * ``double.names.left``: how many CONNECTs by name to a name the rule fails the client left during the wait (``client_gone``; such a request counts for the retail leg of the cell as a refusal, since the double decided to refuse it when it arrived, see ``_every_name_fired``);
    * ``double.document``: whether the CONNECT to the document reached the double and was served, and whether it came before or after the first refusal, by ``seq`` (the number of the request at its arrival, ``Proxy._arrived``)."""
    if cell.id != CELL_EVERY_NAME:
        return {}
    failing = [r for r in records if _by_name(r) and fails_every_name_but_the_document(r["target"])]
    refused = [r for r in failing if _refused_by_the_rule(r)]
    left = [r for r in failing if r.get("outcome") == proxies.CLIENT_GONE]
    document = [r for r in records if _by_name(r) and _clean(r["target"]) == document_name()]
    if not document:
        said = "not reached"
    else:
        served = any(r.get("outcome") == proxies.OK for r in document)
        first_refusal = [r["seq"] for r in refused + left if isinstance(r.get("seq"), int)]
        document_seq = [r["seq"] for r in document if isinstance(r.get("seq"), int)]
        if not (refused or left):
            when = "no refusal"
        elif not first_refusal or not document_seq:
            when = "order unknown"
        else:
            when = "before the first refusal" if min(document_seq) < min(first_refusal) else "after the first refusal"
        said = "%s %s" % ("served" if served else "not served (%s)" % sorted({str(r.get("outcome")) for r in document})[0], when)
    import _dualstack_matrix as m
    column = m.CLASS_READINGS_COLUMN
    return {column + "names.refused": str(len(refused)), column + "names.refused.doh": str(sum(1 for r in refused if _clean(r["target"]) == doh_name())),
            column + "names.left": str(len(left)), column + "document": said}


def rule_fired(cell: "object", leg: str, records: List[dict]) -> Optional[str]:
    """``None`` when the rule of the class fired in this leg of the cell (``leg`` ``ours`` or ``retail``; ``records`` are the records of the double of the road of the cell in that leg, as ``Proxy._record`` wrote them):
    a CONNECT was answered ``REPLY_CODE`` after ``REPLY_AFTER_MS`` (``scripted_reply`` with that ``code`` and ``delay_ms``), or the client went away during the wait of a name that fails (``client_gone`` for a name of
    ``fails_by_name``: the core's questions have a timeout of about three seconds). Otherwise the text of what is missing. It says what the records of the leg hold."""
    connects = [r for r in records if r.get("command") == "CONNECT"]
    if cell.id == CELL_EVERY_NAME:
        return _every_name_fired(cell, leg, connects)
    for r in connects:
        if r.get("outcome") == proxies.SCRIPTED_REPLY and r.get("code") == REPLY_CODE and r.get("delay_ms") == REPLY_AFTER_MS:
            return None
        if r.get("outcome") == proxies.CLIENT_GONE and r.get("target_kind") == proxies.KIND_NAME and fails_by_name(str(r.get("target") or "")):
            return None
    return ("the %s leg of the cell %s sent %d CONNECTs to the double of %s and none was answered %d after %d ms (scripted_reply) or left by the client during that wait (client_gone, to a name of the double)"
            % (leg, cell.id, len(connects), KLASS, REPLY_CODE, REPLY_AFTER_MS))


def cells() -> List["object"]:
    """Three cells. The first two have one workload (the dual name of the page, ``dual-only``), two roads of the class:

    * ``socks5-reply4-late-by-name``: a SOCKS5 proxy that takes names and addresses. The page and its addresses are tunnelled; the Mozilla hosts of the lab fail late, and so do the first names the core asks to learn its exit
      (the core asks literals and names on this road too, run 50514651613). Ours must load the page where retail loads it.
    * ``socks5-reply4-late-by-name-names-only``: the same proxy that takes names only, so the core asks the exit by name at its start and its first name fails late. Ours must load the page, and its question of the exit must
      be answered through the proxy (``exit-asked``), as retail loads the page through the same proxy.

    The third is of the second rule, ``CELL_EVERY_NAME``: the proxy that takes names only and answers reply 4 after the wait to EVERY name but the document and the names of the core's start, the name of the DoH among them. It has
    a ``ref_outcome`` (retail through the same double), declares no expectation and no difference, and its red, if ours does not load where retail loads, is the finding. Only the road of names: on the road of addresses the DoH
    is reached by its address and the rule would not fire. Its readings are ``readings``."""
    import _dualstack_matrix as m
    from _proxy_classes import class_cell
    plain = m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, klass=KLASS)
    names_only = m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, names_only=True, klass=KLASS)
    every_name = m.road(proxies.SOCKS5, proxies.V4, proxies.UDP_NONE, names_only=True, klass=KLASS_EVERY_NAME)
    return [class_cell("socks5-reply4-late-by-name", plain, "dual-only"),
            class_cell("socks5-reply4-late-by-name-names-only", names_only, "dual-only"),
            class_cell(CELL_EVERY_NAME, every_name, WORKLOAD)]
