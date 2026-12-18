"""What the three e2e files that compare ours behind a SOCKS5 proxy with retail Firefox 159 in TRR mode 3 have in common (no pytest test in here, no fixture).

The files are ``test_a_proxied_request_is_upgraded_by_the_https_record_as_retail_in_trr_mode_3_e2e.py``, ``test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e.py`` and
``test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_e2e.py``. Each opens the lab of ``_proxy_lab`` (one FakeDoh, one CA, the plain page, the TLS site and the h2 site, the lab proxies),
starts retail Firefox 159 directly connected with DoH to the FakeDoh (``network.trr.mode`` 3) and ours behind the SOCKS5 lab proxy as the product launches it, and reads the same thing in each.

What is here is only what the three would copy: the exit ours declares (so that no lookup of the egress goes to the internet), the prefs of a retail user's Firefox that the lab's retail browser needs besides
``_proxy_lab.RETAIL_PREFS``, and the name of a new host of the zone with the questions the browser asks about it.
"""
from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any, Dict, Optional

import _dualstack_cells as cells
import _lab_egress
from _proxy_lab import ZONE
from invisible_core import SessionGeo, decide_session_locale
from invisible_playwright import InvisiblePlaywright

#: The exit ours declares in the three files: the lookup of the egress and the drift check would reach the internet through the proxy, and this test is about how the browser resolves, so the exit is given.
GEO = SessionGeo("America/New_York", _lab_egress.an_exit(), latitude=40.7128, longitude=-74.0060, locale=decide_session_locale("en-US"))

#: The prefs of a retail user's Firefox that ``_proxy_lab.RETAIL_PREFS`` turns off for the lab and that the three tests are about: the connectivity check and the captive portal check decide whether a channel
#: asks the HTTPS record of its origin (``canUseHTTPSRRonNetwork``, netwerk/protocol/http/nsHttpHandler.cpp), so retail is given the value of a retail user's Firefox, as ours keeps its own defaults
#: (``_dualstack_cells.RETAIL_RESTORED_PREFS``: Marionette turns both off on the default branch, and a pref of the user branch shadows it).
RETAIL_USER_PREFS: Dict[str, Any] = dict(cells.RETAIL_RESTORED_PREFS)


def make_hermetic(monkeypatch: Any) -> None:
    """No egress lookup on the internet and no egress drift check through the proxy: the exit is declared (``GEO``)."""
    monkeypatch.setattr("invisible_playwright.launcher.prepare_session_geo", lambda tz, proxy, locale, **_kw: GEO)
    monkeypatch.setattr(InvisiblePlaywright, "_assert_uscita_invariata", lambda self: None)
    monkeypatch.setattr("invisible_core._geo._http_get", _lab_egress.echoes_of(GEO.exit.v4))


def new_name(lab: Any) -> str:
    """A name nobody resolved, in the zone of the lab, with its A record (the loopback). The browser's questions about its origin are the test's to answer."""
    name = "n%s.%s" % (secrets.token_hex(6), ZONE)
    lab.doh.names[name] = "127.0.0.1"
    return name


def certificate_covers(certificate: Any, name: str) -> bool:
    """True when the certificate in the PEM file ``certificate`` names ``name`` among its DNS names, a ``*.`` name covering exactly one label (RFC 6125, 6.4.3)."""
    from cryptography import x509

    names = x509.load_pem_x509_certificate(Path(certificate).read_bytes()).extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    label, _, rest = name.partition(".")
    return any(n == name or (n.startswith("*.") and n[2:] == rest and bool(label)) for n in names)


def order_of(connected_at: Optional[float], answered_at: Optional[float]) -> str:
    """``"before"`` when the first connection to the site was accepted before the FakeDoh sent the answer of the HTTPS record (or sent none at all), ``"after"`` when it was accepted after (both times are ``time.perf_counter()`` of the one lab);
    ``"no connection"`` when the site accepted none."""
    if connected_at is None:
        return "no connection"
    return "before" if answered_at is None or connected_at < answered_at else "after"


def https_question(port: int, name: str) -> str:
    """The name of the HTTPS record (type 65) of the origin ``<name>:<port>``: ``_<port>._https.<name>`` (RFC 9460, section 9.1)."""
    return "_%d._https.%s" % (port, name)


def name_without_https_record(lab: Any, port: int, name: str) -> None:
    """The HTTPS-record name of the origin exists and has no HTTPS record: NOERROR with no answer, as a zone that has the name and not the type (the FakeDoh answers a name of ``names`` that way for every type but A and AAAA)."""
    lab.doh.names[https_question(port, name)] = "127.0.0.1"


__all__ = ["GEO", "RETAIL_USER_PREFS", "certificate_covers", "make_hermetic", "new_name", "order_of", "https_question", "name_without_https_record"]
