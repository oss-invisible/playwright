import os
import socket
import subprocess
import time

import pytest

import test_proxy_socks_auth_e2e as T
from test_proxy_socks_auth_e2e import local_http  # noqa: F401  (fixture)

_T0 = time.monotonic()


def _say(*a):
    print("SOCKSLOG %.3f" % (time.monotonic() - _T0), *a, flush=True)


class _Conn:
    def __init__(self, conn, name):
        self._c, self._n = conn, name

    def recv(self, n, *a):
        try:
            got = self._c.recv(n, *a)
        except OSError as e:
            _say(self._n, "recv error", repr(e))
            raise
        _say(self._n, "recv", got[:24].hex() if len(got) <= 24 else "%d bytes" % len(got))
        return got

    def sendall(self, data, *a):
        _say(self._n, "send", data[:12].hex() if len(data) <= 24 else "%d bytes" % len(data))
        return self._c.sendall(data, *a)

    def close(self):
        _say(self._n, "close")
        return self._c.close()

    def __getattr__(self, name):
        return getattr(self._c, name)


class _Recorder(T._Socks5AuthRecorder):
    count = 0

    def _handle(self, conn):
        self.count += 1
        name = "c%d<%d>" % (self.count, conn.getpeername()[1])
        _say(name, "accepted")
        super()._handle(_Conn(conn, name))


@pytest.mark.e2e
@pytest.mark.parametrize("i", range(250))
def test_hunt(i, firefox_binary, local_http, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv("MOZ_LOG", "timestamp,sync,nsSocketTransport:5,SOCKS:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(tmp_path / "moz"))
    real = socket.create_connection

    def connect(address, *a, **kw):
        try:
            return real(address, *a, **kw)
        except OSError as e:
            _say("upstream", address, "failed", repr(e))
            raise

    monkeypatch.setattr(socket, "create_connection", connect)
    recorder = _Recorder()
    _say("recorder", recorder.port, "page server", local_http.port)
    try:
        T.test_socks5_auth_creds_sent_and_routed(firefox_binary, recorder, local_http)
    except BaseException:
        ports = (str(recorder.port), str(local_http.port))
        for path in tmp_path.glob("moz*"):
            lines = path.read_text(errors="replace").splitlines()
            hits = [n for n, line in enumerate(lines) if "PROXY_CONNECTION_REFUSED" in line or "804b0048" in line.lower()
                    or any(":" + p in line for p in ports)]
            for n in hits[-60:]:
                print("MOZLOG", path.name, lines[n][-220:], flush=True)
        for line in subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout.splitlines():
            if any(":" + p + " " in line for p in ports):
                print("NETSTAT", line, flush=True)
        raise
    finally:
        recorder.close()
