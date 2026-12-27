"""The leg of ours of the fake web behind a double trusts the FakeDoh of the lab, and a leg that did not reach the site says what the double saw.

Run 50520439567: the cell ``test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e.py`` failed with "OURS DID NOT GO THROUGH THE DOUBLE" and nothing served on the site's
port. Behind a proxy the engine resolves every name by DoH only, the DoH provider of ours is the FakeDoh of the lab, and its certificate is a leaf of the CA of the lab, which ours does not trust: no
name resolved, and the cell could not tell the product from the lab. Two things are held here, with no browser (``launch_server``, the stock client, the lab and the double are fakes):

* the launch of ours gives the server ``context_options={"ignoreHTTPSErrors": True}`` (the server applies it to every context the stock client creates without saying; the engine implements it per user
  context, as ``test_doh_through_the_proxy_e2e.py`` relies on), with the proxy and the DoH provider of the test as prefs (``_doh_prefs()``: the formula of ``_doh_servers.DOH_PROVIDER_PREFS`` and
  ``network.trr.allow-rfc1918``, on ``doh.gateway.test:443``, not the random port of the FakeDoh of ``lab.provider_prefs()``), and the one other pref is
  ``network.trr.confirmationNS`` ``skip`` (``_ours_prefs()``): the DoH of the road of the launch is confirmed in user context 0, which cannot believe the certificate of the FakeDoh;
* the control is a persistent context of the stock client (``firefox.launch_persistent_context``) with the same prefs and ``network.trr.mode`` 3, ``ignore_https_errors=True`` (stock does not carry the user context into the
  TRR channel, so its DoH runs in the user context 0 and that context must trust the FakeDoh) and its drive is given ``context.browser``; the context is closed and the profile folder deleted also when the drive fails;
* every double (one for each leg) ends a CONNECT to port 443 of the DoH host and of its bootstrap at the FakeDoh of the lab, before the leg starts its browser
  (``_route_doh``, called by ``_legs``);
* ``_checked``, for a leg that served nothing on the site's port, writes in the failure the number of records, every record of the site's port, every record whose (target, port) is a DoH target
  (``_doh_servers.DOH_TARGETS``), the TLS handshakes the FakeDoh could not complete during the leg, and what the drive returned (cut); and a leg that did reach the site still passes, so no assertion is loosened.

Known-bad inputs: the old launch (no ``context_options``, the prefs of ``lab.provider_prefs()``), a control launched with ``firefox.launch`` (no trust in the FakeDoh for its user context 0), a control without ``network.trr.mode`` 3, a double that is not routed to the FakeDoh, a failure that prints only the first 12 records or the records of the port
of the FakeDoh instead of the DoH targets, a leg that served the site but is reported as failed.
"""
from __future__ import annotations

import contextlib
import pathlib
from typing import Any, Dict, List

import pytest

import test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e as cell
import _doh_servers
import _reference_profile
from _doh_servers import DOH_BOOTSTRAP, DOH_HOST, DOH_PORT as DOH_TARGET_PORT, DOH_PROVIDER_PREFS

pytestmark = pytest.mark.unit

SITE_PORT = 41234
DOH_PORT = 45678


class _Server:
    ws_endpoint = "ws://127.0.0.1:1/x"

    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _Browser:
    def close(self) -> None:
        pass


class _Client:
    """A stock client of the fake sort: ``with sync_playwright() as p: p.firefox.connect(endpoint)``."""

    def __init__(self) -> None:
        self.connected: List[str] = []
        self.firefox = self

    def connect(self, endpoint: str) -> _Browser:
        self.connected.append(endpoint)
        return _Browser()


def _sync_playwright(client: _Client):
    @contextlib.contextmanager
    def made():
        yield client

    return made


class _Doh:
    port = DOH_PORT
    tls_failures: List[Any] = []


class _Lab:
    """The fake lab: the prefs it would give (``provider_prefs``, with the random port of the FakeDoh) are NOT what the legs are given any more."""
    PREFS = {"network.trr.uri": "https://doh.example.test:1/dns-query", "network.trr.bootstrapAddr": "127.0.0.1"}
    doh = _Doh()

    def provider_prefs(self) -> Dict[str, Any]:
        return dict(self.PREFS)


class _Double:
    port = 7777

    def __init__(self) -> None:
        self.marks: List[str] = []
        self.routes: List[Any] = []
        self.events: List[str] = []
        self.records: List[Dict[str, Any]] = []

    def mark(self, name: str) -> None:
        self.marks.append(name)

    def serve_hosts(self, hosts: Any, at: Any, port: int) -> None:
        self.routes.append((list(hosts), at, port))
        self.events.append("routed")

    def number_records(self) -> None:
        self.events.append("numbered")

    def stop(self) -> None:
        self.events.append("stopped")


def test_the_launch_of_ours_gives_the_server_the_trust_of_the_lab_and_nothing_else_changes(monkeypatch, tmp_path):
    from invisible_playwright._juggler import remote

    launches: List[Dict[str, Any]] = []
    server = _Server()

    def fake_launch_server(*args: Any, **kwargs: Any) -> _Server:
        launches.append({"args": args, **kwargs})
        return server

    monkeypatch.setattr(remote, "launch_server", fake_launch_server)
    client, double, lab = _Client(), _Double(), _Lab()
    echoes = cell.Echoes(frozenset(), frozenset(), tmp_path / "bundle.pem")
    outcome = cell._ours(_sync_playwright(client), lab, double, "socks5", "/the/binary", lambda browser: "driven", echoes)
    assert outcome == "driven" and server.closed and double.marks == ["birth"] and client.connected == [server.ws_endpoint]
    assert len(launches) == 1
    launch = launches[0]
    assert launch["args"] == ()
    assert launch["context_options"] == {"ignoreHTTPSErrors": True}, ("the launch of ours must give the server ignoreHTTPSErrors, or ours does not trust the FakeDoh of the lab and no name resolves: %r" % launch)
    assert launch["proxy"] == {"server": "socks5://127.0.0.1:%d" % double.port}
    assert launch["extra_prefs"] == dict(DOH_PROVIDER_PREFS, **{"network.trr.allow-rfc1918": True, "network.trr.confirmationNS": "skip"}), ("the launch of ours must give the DoH provider of the test (doh.gateway.test:443), allow-rfc1918 and no confirmation (user context 0 cannot believe the lab's certificate): %r" % launch)
    assert launch["extra_prefs"] == cell._ours_prefs() and launch["extra_prefs"] != _Lab.PREFS and "network.trr.mode" not in launch["extra_prefs"]
    assert launch["headless"] is True and launch["binary_path"] == "/the/binary"
    assert set(launch) == {"args", "headless", "binary_path", "proxy", "extra_prefs", "context_options"}, "the launch of ours changed more than the trust of the lab: %s" % sorted(launch)


def _record(command: str, kind: str, target: str, port: int, outcome: str) -> Dict[str, Any]:
    return {"command": command, "target_kind": kind, "target": target, "port": port, "outcome": outcome}


def _failure_of(records: List[Dict[str, Any]], leg: str = "ours", **evidence: Any) -> str:
    with pytest.raises(pytest.fail.Exception) as raised:
        cell._checked(leg, "socks5-names-only", SITE_PORT, evidence.pop("outcome", "NOT-DRIVEN"), records, **evidence)
    return str(raised.value)


def test_a_failed_leg_says_the_records_of_the_site_the_doh_host_the_tls_failures_and_the_outcome():
    records = [_record("CONNECT", "name", "noise%d.test" % n, 443, "ok") for n in range(14)]
    records += [_record("CONNECT", "name", "t1.test", SITE_PORT, "refused"),
                _record("CONNECT", "name", DOH_HOST, 443, "ok"),
                _record("CONNECT", "lit4", DOH_BOOTSTRAP, 443, "literal_refused")]
    text = _failure_of(records, tls_failures=[("direct", "SSLError: CERTIFICATE_UNKNOWN")], outcome={"cells": ["step 3 timed out"]})
    assert text.startswith("OURS DID NOT GO THROUGH THE DOUBLE")
    assert "17 record(s) in all" in text
    assert "('CONNECT', 'name', 't1.test', %d, 'refused')" % SITE_PORT in text
    assert "('CONNECT', 'name', '%s', 443, 'ok')" % DOH_HOST in text
    assert "('CONNECT', 'lit4', '%s', 443, 'literal_refused')" % DOH_BOOTSTRAP in text
    assert "SSLError: CERTIFICATE_UNKNOWN" in text
    assert "step 3 timed out" in text
    assert text.count("noise") <= 12, "the first 12 records stay as they were, and the other records are not listed"


def test_the_outcome_of_a_failed_leg_is_cut_and_a_control_that_failed_says_it_too():
    text = _failure_of([], leg="control", outcome="x" * 5000)
    assert text.startswith("BROKEN CONTROL") and "0 record(s) in all" in text
    assert "x" * 1400 in text and "x" * 1500 not in text      # the repr of the outcome is cut at 1500 characters, its quote included


def test_a_leg_that_served_the_site_passes_and_nothing_is_said():
    records = [_record("CONNECT", "name", "t1.test", SITE_PORT, "ok")]
    assert cell._checked("ours", "socks5", SITE_PORT, "the outcome", records) == ("the outcome", records)
    assert cell._checked("control", "socks5", SITE_PORT, "the outcome", records, tls_failures=[("direct", "x")]) == ("the outcome", records)


def test_the_cell_still_judges_a_leg_by_the_site_port_alone():
    assert pathlib.Path(cell.__file__).read_text(encoding="utf-8").count("if not _served_the_site(records, port):") == 1


def test_the_doh_records_of_a_failed_leg_are_the_doh_targets_and_not_the_port_of_the_fakedoh():
    records = [_record("CONNECT", "lit4", "127.0.0.1", DOH_PORT, "ok"), _record("CONNECT", "name", DOH_HOST, DOH_TARGET_PORT, "ok"), _record("CONNECT", "name", DOH_HOST, 8443, "ok")]
    text = _failure_of(records)
    doh = text.split("Records of the DoH (targets", 1)[1].split("TLS handshakes", 1)[0]
    assert "('CONNECT', 'name', '%s', %d, 'ok')" % (DOH_HOST, DOH_TARGET_PORT) in doh
    assert "127.0.0.1" not in doh and "8443" not in doh, "a record whose (target, port) is not in DOH_TARGETS is no record of the DoH: %s" % doh


def test_the_prefs_of_the_legs_are_the_formula_of_the_doh_servers_and_the_double_ends_the_doh_at_the_fakedoh():
    assert cell._doh_prefs() == dict(DOH_PROVIDER_PREFS, **{"network.trr.allow-rfc1918": True})
    assert cell._doh_prefs() is not cell._doh_prefs(), "the prefs are made anew: a leg that changes them must not change the other leg's"
    assert cell._doh_prefs()["network.trr.uri"] == "https://%s/dns-query" % DOH_HOST, "the provider is the name on the default port 443, not on the random port of the FakeDoh"
    double = _Double()
    cell._route_doh(_Lab(), double)
    assert double.routes == [([DOH_HOST, DOH_BOOTSTRAP], ("127.0.0.1", DOH_PORT), _doh_servers.DOH_PORT)]


def test_every_leg_has_its_double_routed_to_the_fakedoh_before_its_browser_starts(monkeypatch, tmp_path):
    doubles: List[_Double] = []
    events: List[str] = []

    def start_proxy(lab: Any, kind: str, name: str, udp: Any, names_only: bool = False) -> _Double:
        double = _Double()
        double.events = events
        doubles.append(double)
        return double

    @contextlib.contextmanager
    def echoes(lab: Any):
        yield cell.Echoes(frozenset(), frozenset(), tmp_path / "bundle.pem")

    def control(sync_playwright: Any, proxy: Any, kind: str, drive: Any) -> str:
        events.append("control browser")
        return "control outcome"

    def ours(sync_playwright: Any, lab: Any, proxy: Any, kind: str, binary: str, drive: Any, echo: Any) -> str:
        events.append("ours browser")
        return "ours outcome"

    def checked(leg: str, double: str, port: int, outcome: Any, records: Any, **kwargs: Any) -> Any:
        return outcome, records

    monkeypatch.setattr(cell, "_stock_client", lambda: object())
    monkeypatch.setattr(cell, "_echoes", echoes)
    monkeypatch.setattr(cell, "_control", control)
    monkeypatch.setattr(cell, "_ours", ours)
    monkeypatch.setattr(cell, "_checked", checked)
    monkeypatch.setattr(cell.lab_of, "_start_proxy", start_proxy)
    cell._legs(_Lab(), "socks5", False, "/the/binary", lambda leg: None, "socks5", "http://t1.test:%d" % SITE_PORT)
    assert len(doubles) == 2, "one double for each leg"
    for double in doubles:
        assert ([DOH_HOST, DOH_BOOTSTRAP], ("127.0.0.1", DOH_PORT), _doh_servers.DOH_PORT) in double.routes, "a double of a leg is not routed to the FakeDoh: %r" % double.routes
    routed = [i for i, e in enumerate(events) if e == "routed"]
    browsers = [i for i, e in enumerate(events) if e.endswith("browser")]
    assert len(browsers) == 2 and len([e for e in events if e == "routed"]) == 4        # the echoes' route (an empty host list) and the DoH's, for each of the two doubles
    assert events.index("control browser") > routed[1] and events.index("ours browser") > routed[3], "a double is routed after its browser started: %r" % events


class _Context:
    """The persistent context of the fake sort: ``browser`` is the one its drive is given, ``close()`` closes the browser with it."""

    def __init__(self) -> None:
        self.browser = _Browser()
        self.closed = False

    def close(self) -> None:
        self.closed = True


class _ControlClient:
    """The stock client of the fake sort for the control: ``sync_playwright().start()``, ``firefox.launch_persistent_context(folder, **options)``, ``stop()``. ``firefox.launch`` is the old launch of the control and it fails the test."""

    def __init__(self) -> None:
        self.launches: List[Dict[str, Any]] = []
        self.context = _Context()
        self.stopped = False
        self.folder_existed = False
        self.firefox = self

    def start(self) -> "_ControlClient":
        return self

    def stop(self) -> None:
        self.stopped = True

    def launch(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the control is launched with firefox.launch(): its DoH runs in the user context 0 and no option of a launch gives it the trust in the FakeDoh, so the control needs launch_persistent_context")

    def launch_persistent_context(self, folder: str, **kwargs: Any) -> _Context:
        self.folder_existed = pathlib.Path(folder).is_dir()
        self.launches.append({"folder": folder, **kwargs})
        return self.context


def test_the_control_is_a_persistent_context_with_the_prefs_of_ours_and_the_trust_of_the_default_context():
    client, double, seen = _ControlClient(), _Double(), []
    outcome = cell._control(lambda: client, double, "http", lambda browser: seen.append(browser) or "driven")
    assert outcome == "driven" and seen == [client.context.browser], "the drive is given the browser of the persistent context"
    assert len(client.launches) == 1
    launch = client.launches[0]
    assert launch["ignore_https_errors"] is True, "the DoH of the control runs in the user context 0: that context must trust the FakeDoh"
    expected = dict(DOH_PROVIDER_PREFS, **{"network.trr.allow-rfc1918": True, "network.trr.mode": 3})
    assert cell._control_prefs() == expected == dict(cell._doh_prefs(), **{"network.trr.mode": 3})
    # The control is a reference, born with Mozilla's notices seen (5ae2cbd91, tests/_reference_profile.py): without them the privacy notice bar takes 41 px of the window (run 52155464251).
    assert launch["firefox_user_prefs"] == _reference_profile.prefs(expected), launch
    assert launch["proxy"] == {"server": "http://127.0.0.1:%d" % double.port}
    assert launch["headless"] is True
    assert set(launch) == {"folder", "headless", "proxy", "firefox_user_prefs", "ignore_https_errors"}, "the launch of the control changed more than the prefs and the trust: %s" % sorted(launch)


def test_the_control_closes_the_context_stops_the_client_and_deletes_its_profile_also_when_the_drive_fails():
    client, double = _ControlClient(), _Double()

    def failing(browser: Any) -> None:
        raise RuntimeError("the drive failed")

    with pytest.raises(RuntimeError, match="the drive failed"):
        cell._control(lambda: client, double, "socks5", failing)
    folder = pathlib.Path(client.launches[0]["folder"])
    assert client.folder_existed, "the folder of the profile exists when the browser starts"
    assert client.context.closed and client.stopped
    assert not folder.exists(), "the profile of the control is deleted when the leg ends"
    ok_client = _ControlClient()
    cell._control(lambda: ok_client, double, "socks5", lambda browser: None)
    assert ok_client.context.closed and ok_client.stopped and not pathlib.Path(ok_client.launches[0]["folder"]).exists()


def test_the_cell_says_what_its_control_is_what_the_comparison_proves_and_what_it_no_longer_proves():
    doc = " ".join(cell.__doc__.split())
    assert "Playwright's own Firefox with the resolver settings of ours" in doc and "``network.trr.mode`` 3" in doc
    assert "the comparison proves the same outcome of the fake web" in doc and "with the same resolver settings" in doc
    assert "It does NOT prove the outcome against a stock Firefox with its own default prefs behind the same double" in doc
    assert "departs, with that text, from the rule of the cells behind a proxy" in doc and "tests/_dualstack_matrix.py``, lines 240-241 and 261" in doc
    assert ".claude" not in doc and "C:\\" not in doc, "no local path in a public text"
    rule = " ".join(cell.RULE.split())
    assert "ends as the control ends behind the same proxy double (Playwright's Firefox with the resolver settings of ours" in rule and "does not prove the outcome against a stock Firefox with its default prefs" in rule
    text = pathlib.Path(cell.__file__).read_text(encoding="utf-8")
    assert "does not end as the control (Playwright's Firefox with the resolver settings of ours) behind the same double" in text
    assert "requests of ours that the control (Playwright's Firefox with the resolver settings of ours), behind the same double, did not send" in text
    assert "BROKEN CONTROL: the control (Playwright's Firefox with the resolver settings of ours) did not reach the fake web" in text
    assert "does not end as Playwright's Firefox behind the same double" not in text
    assert "stock=%r" not in text and "control=%r ours=%r" in text, "the line of a difference of a step says the control, not stock"
    assert "(stock does not carry" not in text and "Stock Playwright does not carry" not in text


def test_a_failure_of_the_cell_carries_the_rule_that_names_the_control():
    text = _failure_of([_record("CONNECT", "name", "t1.test", SITE_PORT, "refused")])
    assert cell.RULE in text and "resolver settings of ours" in text and "does not prove the outcome against a stock Firefox with its default prefs" in text


def test_the_broken_control_lines_of_the_verdict_name_the_control_and_stay_recognisable():
    text = pathlib.Path(cell.__file__).read_text(encoding="utf-8")
    assert "BROKEN CONTROL, Playwright's Firefox" not in text, "a line of the verdict that says Playwright's Firefox with no qualifier is the control of the old text"
    assert text.count("BROKEN CONTROL, the control (Playwright's Firefox with the resolver settings of ours)") == 2
    assert "runs both browsers (Playwright's Firefox with its factory prefs, and ours) with no proxy" in text
    assert "where the control (Playwright's Firefox with the resolver settings of ours) does" in text
