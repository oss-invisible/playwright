"""A proxy that asks for a password: after the browser is closed, no process of ours connects straight to the telemetry host, with the proxy of the launch over HTTP and over SOCKS5.

The close of a browser leaves a ping, and a helper process sends it after the browser is gone. The name of the telemetry host points at the loopback in the hosts file of the runner, and a sink listens on port 443 there: a connection that reaches it was dialled straight by the process
the sink names, past the proxy. Retail Firefox 159 is run first, with the same upload prefs and its proxy set in its own prefs, and its helper (``pingsender``, which reads the proxy of the system) reaches the sink: a run where it does not has a probe that sees nothing.
A connection is attributed by the path of the executable of its process: ours is what runs from the folder of ``INVPW_BINARY_PATH``, retail what runs from the folder of the retail build.
"""
from __future__ import annotations

import json
import os
import socket
import threading
from pathlib import Path
from unittest import mock

import psutil
import pytest

import _dualstack_cells as cells
from _proxy_lab import Lab, _retail_driver, _start_proxy
from _retail_reference import retail_executable
from _servers import LISTEN_QUEUE
from _session_end import EndingPlaywright
from _stock_twin import BrokenControl
from test_a_proxy_that_asks_for_a_password_serves_the_page_as_with_a_saved_login_on_retail_e2e import CREDENTIALS, REALM, SAVE_LOGIN_AND_SET_PROXY_JS

pytestmark = pytest.mark.e2e

GOTO_TIMEOUT_MS = 45000
#: How long the helper processes of a closed browser are waited for.
EXIT_TIMEOUT_S = 60
PING_HOST = "incoming.telemetry.mozilla.org"
PING_PORT = 443
#: The upload of telemetry turned on, so that the close of a browser makes a ping and sends it.
UPLOAD = {"datareporting.healthreport.uploadEnabled": True, "datareporting.policy.dataSubmissionEnabled": True, "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
          "toolkit.telemetry.shutdownPingSender.enabled": True, "toolkit.telemetry.shutdownPingSender.enabledFirstSession": True, "toolkit.telemetry.firstShutdownPing.enabled": True,
          "toolkit.telemetry.server": "https://" + PING_HOST}


def _key(path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _runs_from(executable: str, folder: str) -> bool:
    return _key(executable).startswith(_key(folder) + os.sep)


def _owner(peer_port: int) -> str:
    """The executable of the process whose connection to the sink has this local port, or an empty string when no process can be named."""
    for connection in psutil.net_connections("tcp"):
        if connection.laddr and connection.raddr and connection.laddr.port == peer_port and connection.raddr.port == PING_PORT and connection.pid:
            try:
                return psutil.Process(connection.pid).exe()
            except (psutil.Error, OSError):
                return ""
    return ""


class Sink:
    """Port 443 of the loopback. Every connection is held until its process is named, then closed."""

    def __init__(self) -> None:
        self.seen: dict = {}
        self._arrived = threading.Condition()
        self._server = socket.socket()
        self._server.bind(("127.0.0.1", PING_PORT))
        self._server.listen(LISTEN_QUEUE)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                connection, peer = self._server.accept()
            except OSError:
                return
            owner = _owner(peer[1])
            connection.close()
            with self._arrived:
                self.seen[peer[1]] = owner
                self._arrived.notify_all()

    def drain(self) -> dict:
        """Every connection made so far, by local port. A connection of the test itself goes last in the queue of the socket, so the ones before it are all recorded when it is."""
        with socket.create_connection(("127.0.0.1", PING_PORT)) as marker:
            port = marker.getsockname()[1]
            with self._arrived:
                if not self._arrived.wait_for(lambda: port in self.seen, EXIT_TIMEOUT_S):
                    raise BrokenControl("BROKEN CONTROL, no finding about ours: the sink did not take the connection of the test itself")
                return {peer: owner for peer, owner in self.seen.items() if peer != port}

    def close(self) -> None:
        self._server.close()


def _wait_gone(folder: str) -> None:
    """Waits until no process runs from the folder of a browser: the helper that sends the ping outlives it."""
    running = []
    for process in psutil.process_iter():
        try:
            if _runs_from(process.exe(), folder):
                running.append(process)
        except (psutil.Error, OSError):
            continue
    _gone, alive = psutil.wait_procs(running, timeout=EXIT_TIMEOUT_S)
    if alive:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: %d processes of %s are still running %d s after the close" % (len(alive), folder, EXIT_TIMEOUT_S))


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("telemetry-direct"))
    yield made
    made.close()


def _retail(lab: Lab, url: str) -> None:
    proxy = _start_proxy(lab, "http", "stock-ping", credentials=CREDENTIALS)
    try:
        road = dict(cells.retail_road_prefs({"kind": "http", "host": "127.0.0.1", "port": proxy.port}), **UPLOAD)
        with _retail_driver(lab, native=True, prefs=dict({"signon.autologin.proxy": True}, **UPLOAD)) as (driver, _pause):
            saved = json.loads(driver.session.call("chrome", "WebDriver:ExecuteAsyncScript", {
                "script": SAVE_LOGIN_AND_SET_PROXY_JS, "args": ["moz-proxy://127.0.0.1:%d" % proxy.port, REALM, *CREDENTIALS, road]})["value"])
            if saved != {"saved": 1}:
                raise BrokenControl("BROKEN CONTROL, no finding about ours: the login of the proxy was not saved in retail: %r" % (saved,))
            driver.goto(url)
            driver.session.quit()
    finally:
        proxy.stop()


def _ours(lab: Lab, kind: str, binary: str, url: str, profile: Path) -> None:
    proxy = _start_proxy(lab, kind, "ours-ping-" + kind, credentials=CREDENTIALS)
    try:
        options = dict(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port), "username": CREDENTIALS[0], "password": CREDENTIALS[1]}, headless=False, timezone="America/New_York", locale="en-US",
                       extra_prefs=lab.provider_prefs(UPLOAD), binary_path=binary, profile_dir=cells.copy_trust_model(lab.trust_model(), profile))
        with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
            with EndingPlaywright(42, **options) as launched:
                page = launched.browser.new_page(ignore_https_errors=True)
                page.goto(url, wait_until="load", timeout=GOTO_TIMEOUT_MS)
        _wait_gone(os.path.dirname(binary))
        pings = profile / "saved-telemetry-pings"
        asked = any(record.get("command") == "CONNECT" and record.get("target") == PING_HOST for record in list(proxy.records))
        if not asked and not (pings.is_dir() and any(pings.iterdir())):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: the close left no ping on disk and the %s proxy saw none, so there was nothing to send" % kind)
    finally:
        proxy.stop()


def test_no_process_of_ours_connects_straight_to_the_telemetry_host_behind_a_proxy_with_a_password(lab, tmp_path):
    if socket.gethostbyname(PING_HOST) != "127.0.0.1":
        raise BrokenControl("BROKEN CONTROL, no finding about ours: the hosts file does not point %s at the loopback, and nothing may leave the runner" % PING_HOST)
    binary = os.environ.get("INVPW_BINARY_PATH")
    if not binary:
        raise BrokenControl("BROKEN CONTROL, no finding about ours: INVPW_BINARY_PATH is not set, so a connection cannot be attributed to our browser")
    ours_folder, retail_folder = os.path.dirname(binary), os.path.dirname(retail_executable())
    lab.doh.names[PING_HOST] = "127.0.0.1"
    lab.trust_model()    # made by a retail run of its own, finished before the sink listens
    _wait_gone(retail_folder)
    url = lab.new_url(lab.h2_site.port)
    sink = Sink()
    try:
        _retail(lab, url)
        _wait_gone(retail_folder)
        calibration = sorted(sink.drain().values())
        if not any(owner and _runs_from(owner, retail_folder) for owner in calibration):
            raise BrokenControl("BROKEN CONTROL, no finding about ours: no connection of retail Firefox 159 reached the sink, so the probe sees nothing: %r" % (calibration,))
        for kind in ("http", "socks5"):
            _ours(lab, kind, binary, url, tmp_path / kind)
        seen = sink.drain()
        unnamed = [port for port, owner in seen.items() if not owner]
        if unnamed:
            raise BrokenControl("BROKEN CONTROL, no finding about ours: %d connections to the sink have no process that can be named" % len(unnamed))
        direct = sorted(owner for owner in seen.values() if _runs_from(owner, ours_folder))
        assert not direct, ("behind a proxy with a password, %d connections of our browser reached %s straight, past the proxy, from %s. How to fix: the helper that sends the ping of the close takes the proxy of the session."
                            % (len(direct), PING_HOST, sorted(set(direct))))
    finally:
        sink.close()
