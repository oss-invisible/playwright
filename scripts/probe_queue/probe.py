"""Study only: the listen queue of the fake SOCKS5 proxy of test_proxy_socks_auth_e2e (``queue``), and the CONNECTs a browser sends to a proxy that
refuses them (``doh``: ours with auth, retail Firefox without, its DoH on), with the names the resolver log asks for.

A client socket to the proxy that stays in SYN_SENT over more than one sample on loopback is a SYN the listen queue did not answer."""
import collections
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, "tests")
import psutil

import test_proxy_socks_auth_e2e as T

# nsHostResolver only: the proxy and http modules print credentials.
LOOKUPS = re.compile(r"Resolving host \[([^\]]*)\]")
DOH = re.compile(r"TRR::SendHTTPRequest resolve (\S+) type (\S+)")


def sample(port, stop, out):
    seen = {}
    while not stop.is_set():
        now = time.monotonic()
        waiting = [c for c in psutil.net_connections(kind="tcp4") if c.raddr and c.raddr.port == port and c.status == psutil.CONN_SYN_SENT]
        for c in waiting:
            seen.setdefault(c.laddr.port, [now, now])[1] = now
        out["max"] = max(out.get("max", 0), len(waiting))
        time.sleep(0.01)
    out["waited"] = len(seen)
    out["longest"] = round(max((b - a for a, b in seen.values()), default=0), 2)


class NoAuth(T._Socks5AuthRecorder):
    """The same proxy without credentials, for retail Firefox, which cannot send any to a SOCKS5 proxy. Loopback only, everything else reply 2."""

    def _handle(self, conn):
        try:
            head = self._recv(conn, 2)
            self._recv(conn, head[1])
            conn.sendall(b"\x05\x00")
            _, cmd, _, atyp = self._recv(conn, 4)
            if atyp == 0x01:
                addr = T.socket.inet_ntoa(self._recv(conn, 4))
            elif atyp == 0x03:
                addr = self._recv(conn, self._recv(conn, 1)[0]).decode()
            else:
                addr = T.socket.inet_ntop(T.socket.AF_INET6, self._recv(conn, 16))
            port = T.struct.unpack("!H", self._recv(conn, 2))[0]
            if cmd != 0x01 or not self.guard.admits(addr, port, atyp, "tcp"):
                conn.sendall(b"\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00")
                conn.close()
                return
            up = T.socket.create_connection((addr, port), timeout=30)
            conn.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
            self._pipe(conn, up)
        except Exception:
            conn.close()


class Site:
    """The page server, which notes when the page was asked for."""

    def __init__(self):
        html, self.asked = T._LocalHTTP._HTML, []
        asked = self.asked

        class H(T.http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                asked.append(time.monotonic())
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

            def log_message(self, *a):
                pass

        self._srv = T.LocalServer(("127.0.0.1", 0), H)
        self.port = self._srv.server_address[1]
        threading.Thread(target=self._srv.serve_forever, daemon=True).start()

    def close(self):
        self._srv.shutdown()


def ours(binary, proxy, site, linger):
    from invisible_playwright import InvisiblePlaywright

    with InvisiblePlaywright(seed=42, binary_path=binary,
                             proxy={"server": f"socks5://127.0.0.1:{proxy.port}", "username": T._USER, "password": T._PASS},
                             extra_prefs={"network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": ""}) as browser:
        page = browser.new_page()
        page.goto(f"http://127.0.0.1:{site.port}/", wait_until="load", timeout=30000)
        time.sleep(linger)


def retail(binary, proxy, site, linger, mode):
    prefs = {
        "network.proxy.type": 1, "network.proxy.socks": "127.0.0.1", "network.proxy.socks_port": proxy.port, "network.proxy.socks_version": 5,
        "network.proxy.allow_hijacking_localhost": True, "network.proxy.no_proxies_on": "",
        "network.trr.mode": mode, "network.trr.uri": "https://mozilla.cloudflare-dns.com/dns-query", "network.trr.bootstrapAddr": "162.159.61.4",
        "browser.shell.checkDefaultBrowser": False, "datareporting.policy.dataSubmissionEnabled": False,
    }
    profile = pathlib.Path(tempfile.mkdtemp(prefix="retail-"))
    lines = ['user_pref("%s", %s);' % (k, '"%s"' % v if isinstance(v, str) else str(v).lower()) for k, v in prefs.items()]
    (profile / "user.js").write_text("\n".join(lines) + "\n", encoding="utf-8")
    process = subprocess.Popen([binary, "-no-remote", "-profile", str(profile), f"http://127.0.0.1:{site.port}/"])
    try:
        until = time.monotonic() + 30
        while not site.asked and time.monotonic() < until:
            time.sleep(0.05)
        time.sleep(linger)
    finally:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)


def resolver(logs):
    lookups, doh, size = collections.Counter(), collections.Counter(), 0
    for path in logs.iterdir():
        text = path.read_text(encoding="utf-8", errors="replace")
        size += len(text)
        lookups.update(LOOKUPS.findall(text))
        doh.update("%s/%s" % m for m in DOH.findall(text))
    return f"log_bytes={size} lookups={sum(lookups.values())} {lookups.most_common(10)} doh={sum(doh.values())} {doh.most_common(10)}"


def main(what, arm, binary, turns):
    reds = 0
    for turn in range(turns):
        site = Site()
        proxy = NoAuth() if arm.startswith("retail") else T._Socks5AuthRecorder()
        if what == "doh":
            logs = pathlib.Path(tempfile.mkdtemp(prefix="mozlog-"))
            os.environ.update(MOZ_LOG="timestamp,nsHostResolver:4", MOZ_LOG_FILE=str(logs / "ff"))
        stop, out, error = threading.Event(), {}, None
        sampler = threading.Thread(target=sample, args=(proxy.port, stop, out))
        sampler.start()
        born = time.monotonic()
        try:
            if arm.startswith("retail"):
                retail(binary, proxy, site, 10, int(arm[-1]))
            else:
                ours(binary, proxy, site, 10 if what == "doh" else 0)
        except Exception as exc:  # the study records every failure
            error, reds = str(exc).splitlines()[0], reds + 1
        finally:
            stop.set()
            sampler.join()
            records = list(proxy.guard.records)
            loaded = round(site.asked[0] - born, 2) if site.asked else None
            offset = proxy.guard.t0 - born
            proxy.close()
            site.close()
        seconds = collections.Counter(int(r["t"] + offset) for r in records)
        targets = collections.Counter("%s:%d" % (r["destination"], r["port"]) for r in records)
        print(f"TURN {arm} {turn} red={int(error is not None)} syn_sent_max={out['max']} waited={out['waited']} longest_s={out['longest']} "
              f"page_asked_s={loaded} refused={len(records)} per_second={sorted(seconds.items())} targets={targets.most_common(8)} error={error}", flush=True)
        if what == "doh":
            print(f"RESOLVER {arm} {turn} {resolver(logs)}", flush=True)
    print(f"DONE {arm} turns {turns} reds {reds}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]))
