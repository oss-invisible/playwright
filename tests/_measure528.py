"""MEASUREMENT, never merged (branch r78/t10-528-misura): where the ping of the close goes behind a proxy with a password, in ours, retail Firefox and Playwright's Firefox.

The telemetry name points at 127.0.0.1 in the hosts file of the runner and a sink listens on 443 there: a connection that reaches it was dialled straight by the process that the sink names. Nothing leaves the runner.
"""
from __future__ import annotations

import importlib
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest import mock

import psutil
import pytest

import _dualstack_cells as cells
from _proxy_lab import Lab, _retail_driver, _start_proxy
from _session_end import EndingPlaywright
from test_a_proxy_that_asks_for_a_password_serves_the_page_as_with_a_saved_login_on_retail_e2e import CREDENTIALS, PING_HOST, REALM, SAVE_LOGIN_AND_SET_PROXY_JS

SINK = []
SIDE = ["none"]
UPLOAD = {"datareporting.healthreport.uploadEnabled": True, "datareporting.policy.dataSubmissionEnabled": True, "datareporting.policy.dataSubmissionPolicyBypassNotification": True,
          "toolkit.telemetry.shutdownPingSender.enabled": True, "toolkit.telemetry.shutdownPingSender.enabledFirstSession": True, "toolkit.telemetry.firstShutdownPing.enabled": True,
          "toolkit.telemetry.server": "https://incoming.telemetry.mozilla.org"}


def _who(peer_port):
    for c in psutil.net_connections("tcp"):
        if c.laddr and c.raddr and c.laddr.port == peer_port and c.raddr.port == 443 and c.pid:
            try:
                p = psutil.Process(c.pid)
                return {"pid": c.pid, "name": p.name(), "cmdline": " ".join(p.cmdline())[:400]}
            except psutil.Error as error:
                return {"pid": c.pid, "error": type(error).__name__}
    return {"pid": None}


def _sink(server):
    while True:
        try:
            conn, peer = server.accept()
        except OSError:
            return
        SINK.append(dict(_who(peer[1]), side=SIDE[0]))       # the connection is held open until its owner is named
        conn.close()


def _senders():
    found = []
    for p in psutil.process_iter(["name", "cmdline"]):
        line = " ".join(p.info["cmdline"] or [])
        if "pingsender" in (p.info["name"] or "") or "--backgroundtask" in line or "-backgroundtask" in line:
            found.append({"pid": p.pid, "name": p.info["name"], "cmdline": line[:400]})
    return found


class Watch(threading.Thread):
    """Every remote address of a browser process or of its sender, sampled while the side runs."""

    def __init__(self):
        super().__init__(daemon=True)
        self.seen, self.senders, self.stopped = set(), {}, threading.Event()

    def run(self):
        while not self.stopped.wait(0.02):
            for s in _senders():
                self.senders[s["pid"]] = s
            for c in psutil.net_connections("inet"):
                if c.raddr and c.pid:
                    try:
                        name = psutil.Process(c.pid).name()
                    except psutil.Error:
                        continue
                    if "firefox" in name or "pingsender" in name:
                        self.seen.add((c.pid, name, c.raddr.ip, c.raddr.port))


def _wait_senders():
    deadline = time.monotonic() + 60
    while _senders() and time.monotonic() < deadline:
        time.sleep(0.1)
    return _senders()


def _disk(profile):
    out = {}
    for name in ("saved-telemetry-pings", "datareporting"):
        root = Path(profile) / name
        out[name] = sorted(str(f.relative_to(root)) for f in root.rglob("*") if f.is_file()) if root.is_dir() else None
    return out


def _ours(lab, kind, prefs, proxy, url, home):
    options = dict(proxy={"server": "%s://127.0.0.1:%d" % (kind, proxy.port), "username": CREDENTIALS[0], "password": CREDENTIALS[1]}, headless=False, timezone="America/New_York", locale="en-US",
                   extra_prefs=lab.provider_prefs(prefs), binary_path=os.environ.get("INVPW_BINARY_PATH") or None, profile_dir=cells.copy_trust_model(lab.trust_model(), home / "profile"))
    with mock.patch.dict(os.environ, {cells.CA_BUNDLE_VARIABLE: str(lab.echo_trust())}):
        with EndingPlaywright(42, **options) as launched:
            page = launched.browser.new_page(ignore_https_errors=True)
            page.goto(url, wait_until="load", timeout=60000)
    return {"disk": _disk(home / "profile")}


def _retail(lab, kind, prefs, proxy, url, home):
    road = dict(cells.retail_road_prefs({"kind": kind, "host": "127.0.0.1", "port": proxy.port}), **prefs)
    with _retail_driver(lab, native=True, prefs=dict({"signon.autologin.proxy": True}, **prefs)) as (driver, _pause):
        saved = driver.session.call("chrome", "WebDriver:ExecuteAsyncScript", {"script": SAVE_LOGIN_AND_SET_PROXY_JS, "args": ["moz-proxy://127.0.0.1:%d" % proxy.port, REALM, *CREDENTIALS, road]})["value"]
        driver.goto(url)
        profile = driver.session._profile
        driver.session.quit()
        left = _wait_senders()
        return {"login": saved, "disk": _disk(profile), "senders_left": left}


def _stock(lab, kind, prefs, proxy, url, home):
    result, failure = {}, []

    def run():
        try:
            sync_api = importlib.import_module("playwright.sync_api")
            server = {"server": "%s://127.0.0.1:%d" % (kind, proxy.port)}
            if kind == "http":
                server.update(username=CREDENTIALS[0], password=CREDENTIALS[1])
            with sync_api.sync_playwright() as playwright:
                context = playwright.firefox.launch_persistent_context(str(home / "profile"), headless=False, proxy=server, firefox_user_prefs=prefs, ignore_https_errors=True)
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(url, wait_until="load", timeout=60000)
                context.close()
                _wait_senders()
            result["disk"] = _disk(home / "profile")
        except Exception as error:  # noqa: BLE001 - the error is the result of the measurement
            failure.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join(240)
    if failure:
        raise failure[0]
    return result


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    made = Lab(tmp_path_factory.mktemp("measure528"))
    yield made
    made.close()


def test_measure(lab):
    server = socket.socket()
    server.bind(("127.0.0.1", 443))
    server.listen(64)
    threading.Thread(target=_sink, args=(server,), daemon=True).start()
    assert socket.gethostbyname(PING_HOST) == "127.0.0.1", "the hosts file does not point the telemetry name at the loopback: nothing is measured, nothing may leave"
    url = lab.new_url(lab.h2_site.port)
    out = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "measure528"
    out.mkdir(parents=True, exist_ok=True)
    for variant, prefs in (("upload", UPLOAD), ("natural", {"toolkit.telemetry.server": UPLOAD["toolkit.telemetry.server"]})):
        for kind in ("http", "socks5"):
            for side, run in (("ours", _ours), ("retail", _retail), ("stock", _stock)):
                SIDE[0] = label = "%s-%s-%s" % (variant, kind, side)
                home = out / label
                home.mkdir()
                # SOCKS5 with a password: ours only, retail and Playwright's Firefox have no way to give a password to a SOCKS proxy, so their SOCKS5 proxy asks for none
                creds = CREDENTIALS if kind == "http" or side == "ours" else None
                proxy = _start_proxy(lab, kind, label, credentials=creds)
                os.environ["MOZ_LOG"], os.environ["MOZ_LOG_FILE"] = "nsHostResolver:4", str(home / "dns")
                watch = Watch()
                watch.start()
                record = {"side": label}
                asked = len(lab.doh.queries)
                try:
                    record.update(run(lab, kind, prefs, proxy, url, home))
                except Exception as error:  # noqa: BLE001
                    record["error"] = ("%s: %s" % (type(error).__name__, error))[:600]
                finally:
                    record["senders_left_after"] = _wait_senders()
                    watch.stopped.set()
                    watch.join(10)
                    proxy.stop()
                record["senders_seen"] = list(watch.senders.values())
                record["connections"] = sorted({(n, ip, port) for _pid, n, ip, port in watch.seen})
                record["proxy_telemetry"] = [{"command": r.get("command"), "outcome": r.get("outcome"), "port": r.get("port")} for r in list(proxy.records) if r.get("target") == PING_HOST]
                record["sink"] = [s for s in SINK if s["side"] == label]
                found = [line[:240] for f in sorted(home.glob("dns*")) for line in f.read_text(errors="replace").splitlines() if PING_HOST in line]
                record["dns_lines"], record["dns_sample"] = len(found), found[:4]
                record["doh_questions_for_the_ping_host"] = [repr(q)[:200] for q in list(lab.doh.queries)[asked:] if PING_HOST in repr(q)]
                text = json.dumps(record, default=str)
                print("\nMEASURE " + text, flush=True)
                with open(out / "measure.jsonl", "a", encoding="utf-8") as handle:
                    handle.write(text + "\n")
    server.close()
