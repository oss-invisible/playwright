"""A probe of the web fonts WebRender keeps, for the e2e of the fonts of closed contexts.

`run(binary, contexts)` opens `contexts` contexts, each with a page that uses ONE web font whose bytes are its own
(WebRender keeps one copy per distinct bytes), loads it, and closes the context; it asks the engine for a memory report
(about:memory's "Measure and save", through Marionette in chrome scope: no hook in the engine) with a few contexts open
and after all of them are closed, and reads `explicit/gfx/webrender/resource-cache/fonts` of every process (the
reporter is in the GPU process where there is one, in the parent otherwise).

Why Marionette and not the wire: the report is the engine's own, and no protocol command asks for it.
"""
from __future__ import annotations

import gzip
import http.server
import json
import os
import socket
import socketserver
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional
from unittest import mock

from _servers import LISTEN_QUEUE

# Run outside pytest too: every server of the standard library it makes listens with the queue of a real server.
socketserver.TCPServer.request_queue_size = LISTEN_QUEUE


#: The profiles whose port a caller asked by name. Their browser has a driver of its own (a RetailSession), so it is never "the engine below
#: this process" for a caller that names no profile: that Marionette already holds a session and closes a second connection at once.
_PROFILES_READ_BY_NAME: set = set()


def marionette_active_port(profile: Optional[Path] = None, timeout: float = 120.0) -> int:
    """The port ONE browser's Marionette got, read from the browser itself: launch it with ``"marionette.port": 0`` and ask here.

    ⛔ NEVER A FIXED PORT, AND NEVER A PORT FREED FOR THE BROWSER TO TAKE. Three e2e files used 28431 and xdist runs them on different
    workers at once: the second browser could not bind it while the first held it, its Marionette never listened, and once the first
    closed every connection was refused (ConnectionRefusedError 10061 for 120 s, e2e Windows part 2, run 43704738537: the font test on
    gw2 while the iframe-crash test held the port on gw1). A port that was free when it was asked for and released just before the
    browser binds it has the same race with a neighbour that binds first. With port 0 the browser binds first and the OS chooses; the
    engine writes `<profile>/MarionetteActivePort` once Marionette listens, and this is what reads it.

    `profile` is the profile directory of the browser; None finds it in the command line (`-profile`) of the engine process below this
    one (a test runs one browser). It waits on the condition "the file holds a port", up to `timeout`."""
    import re

    if profile is not None:
        _PROFILES_READ_BY_NAME.add(Path(profile))
    end = time.time() + timeout
    while True:
        folder = profile if profile is not None else _profile_of_the_engine()
        if folder is not None:
            try:
                found = re.search(r"\d+", (Path(folder) / "MarionetteActivePort").read_text(encoding="utf-8", errors="replace"))
            except OSError:
                found = None
            if found is not None and int(found.group()) > 0:
                return int(found.group())
        if time.time() > end:
            raise OSError("Marionette never wrote MarionetteActivePort in %.0f s (profile %s). %s"
                          % (timeout, folder if folder is not None else "not found", marionette_diagnosis(0, folder)))
        time.sleep(0.2)


#: The file the output of a browser we launch ourselves is written to (stdout and stderr together), next to its profile and not in it: the profile holds the prefs and the files of the case and nothing
#: else. It is read by `marionette_diagnosis` when Marionette never writes its port, and removed with the profile (`remove_launch_log`).
LAUNCH_LOG_SUFFIX = ".launch.log"
#: The variables of the environment a launch is given that decide whether a browser starts at all: the screen, its cookie, the home of the user, the runtime folder of the session.
LAUNCH_ENV_NAMES = ("DISPLAY", "XAUTHORITY", "HOME", "XDG_RUNTIME_DIR")
LAUNCH_LOG_LINES = 40


def launch_log_path(profile) -> Path:
    """The launch log of the browser whose profile is `profile`."""
    return Path(str(profile).rstrip("/\\") + LAUNCH_LOG_SUFFIX)


def _owner_of(path) -> str:
    """The name of the user that owns `path`; where the system has no owners (Windows) or the path is not there, what could not be read."""
    try:
        import pwd

        return pwd.getpwuid(os.stat(path).st_uid).pw_name
    except (ImportError, KeyError, OSError):
        return "unreadable"


def launch_record(executable, env) -> str:
    """One line about a launch: who runs it, who owns the folder of the binary, and the variables of `env` that decide whether the browser starts. It is the first line of the launch log, written before
    the process exists, so it is there too when the browser died at once."""
    import getpass

    try:
        user = getpass.getuser()
    except Exception:
        user = "unreadable"
    uid = os.getuid() if hasattr(os, "getuid") else "-"
    asked = " ".join("%s=%s" % (name, env.get(name, "<unset>")) for name in LAUNCH_ENV_NAMES)
    return "launch: %s; user %s (uid %s); owner of the folder of the binary: %s; %s" % (executable, user, uid, _owner_of(Path(str(executable)).parent), asked)


def open_launch_log(profile, executable, env):
    """The open file a browser launched with this `profile` takes as its stdout and stderr, with `launch_record` already written; the caller closes it once the process is started."""
    log = open(launch_log_path(profile), "wb")
    log.write((launch_record(executable, env) + "\n").encode("utf-8", errors="replace"))
    log.flush()
    return log


def remove_launch_log(profile) -> None:
    try:
        launch_log_path(profile).unlink()
    except OSError:
        pass


def launch_log_report(profile) -> str:
    """The launch record and the last `LAUNCH_LOG_LINES` lines the browser wrote to its stdout and stderr, or what is missing."""
    path = launch_log_path(profile)
    try:
        rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return "no launch log (%s): %r" % (path.name, exc)
    head = rows[0] if rows and rows[0].startswith("launch: ") else None
    body = rows[1:] if head is not None else rows
    return "%s; the last %d of %d lines the browser wrote:%s" % (head or "no launch record", min(len(body), LAUNCH_LOG_LINES), len(body),
                                                                  "".join("\n    " + line for line in body[-LAUNCH_LOG_LINES:]) or " nothing")


def _profile_of_the_engine() -> Optional[Path]:
    """The `-profile` of the parent process of the engine below this process, or None while it is not there. A profile read by name is
    another browser's (the retail reference of a test that runs beside ours: it starts first and was taken for ours, gate 51558327726)."""
    import psutil

    try:
        below = psutil.Process().children(recursive=True)
    except psutil.Error:
        return None
    for proc in below:
        try:
            cmd = proc.cmdline()
            if _runs_firefox(proc) and "-contentproc" not in cmd and "-profile" in cmd:
                found = Path(cmd[cmd.index("-profile") + 1])
                if found not in _PROFILES_READ_BY_NAME:
                    return found
        except (psutil.Error, OSError, ValueError, IndexError):
            continue
    return None

FONTS_REPORTER = "explicit/gfx/webrender/resource-cache/fonts"


def a_font_file(binary: str) -> Path:
    """A TrueType file to derive the page fonts from: the engine's own bundle when it has one, else the system's."""
    engine = Path(binary).resolve().parent
    candidates: List[Path] = []
    for folder in (engine / "fonts", engine):
        candidates += sorted(folder.glob("*.ttf"))
    if sys.platform == "win32":
        windir = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        candidates += [windir / "cour.ttf", windir / "arial.ttf", windir / "segoeui.ttf"]
    else:
        candidates += sorted(Path("/usr/share/fonts").rglob("*.ttf"))
    for path in candidates:
        if path.is_file() and path.stat().st_size > 50_000:
            return path
    raise FileNotFoundError("no TrueType font file found to derive web fonts from")


def unique_font(base: bytes, n: int) -> bytes:
    """`base` with the `modified` timestamp of its `head` table set to n: a valid font with bytes of its own.

    The sfnt table directory is read, not assumed: the 12-byte header, then 16 bytes per table (tag, checksum, offset,
    length). The checksum of `head` is not recomputed: it is the one table whose checksum a font file is allowed to get
    wrong (checkSumAdjustment makes the whole file's sum), and the font sanitizer does not reject on it.
    """
    num_tables = struct.unpack(">H", base[4:6])[0]
    for i in range(num_tables):
        tag, _checksum, offset, length = struct.unpack(">4sIII", base[12 + 16 * i: 28 + 16 * i])
        if tag == b"head":
            out = bytearray(base)
            out[offset + 28: offset + 36] = struct.pack(">q", n)  # modified: LONGDATETIME
            return bytes(out)
    raise ValueError("no head table: not a TrueType font")


def _runs_firefox(proc) -> bool:
    try:
        exe = proc.exe()
    except Exception:
        exe = ""
    return (exe or proc.name()).replace("\\", "/").rsplit("/", 1)[-1].lower().startswith("firefox")


def marionette_diagnosis(port: int, profile: Optional[Path] = None) -> str:
    """What the engine says about its Marionette when a connection to it fails: the evidence a refused connection lacks.

    For every engine process below this one: its type, whether it is alive, the TCP ports it listens on. For the parent, its profile:
    `MarionetteActivePort` (Firefox writes it once Marionette listens, with the port it got) and the `marionette.*` lines of `user.js`
    (what the launch asked for). And who else listens on `port`. A refused connection then tells a Marionette that never started from
    one on another port, and an engine that died from one that is still starting.

    `profile`, when the caller has it (a browser launched with a launch log, `open_launch_log`), adds what the process said and how it was launched: the record of the launch (user, owner of the folder of the
    binary, DISPLAY, XAUTHORITY, HOME, XDG_RUNTIME_DIR) and the last lines of its stdout and stderr, and whether an Xvfb is alive below this process. That is the evidence a browser that died before
    Marionette leaves, and it is read from the same files whether the process is alive or not."""
    import psutil

    out = []
    try:
        below = psutil.Process().children(recursive=True)
    except psutil.Error as exc:
        return "no process tree: %r%s" % (exc, "\n" + launch_log_report(profile) if profile is not None else "")
    engines = [p for p in below if _runs_firefox(p)]
    if not engines:
        out.append("no engine process below this one")
    if profile is not None:
        servers = []
        for proc in below:
            try:
                if proc.name().lower().startswith("xvfb"):
                    servers.append("pid %d (%s)" % (proc.pid, proc.status()))
            except psutil.Error:
                pass
        out.append("Xvfb below this process: %s" % (", ".join(servers) or "none"))
    for proc in engines:
        try:
            cmd = proc.cmdline()
            kind = cmd[-1] if "-contentproc" in cmd else "parent"
            conns = getattr(proc, "net_connections", None) or proc.connections
            listening = sorted(c.laddr.port for c in conns(kind="tcp") if c.status == psutil.CONN_LISTEN)
            line = "engine pid %d (%s, %s) listens on %s" % (proc.pid, kind, proc.status(), listening or "nothing")
            if kind == "parent" and "-profile" in cmd:
                profile = Path(cmd[cmd.index("-profile") + 1])
                active = profile / "MarionetteActivePort"
                line += "; MarionetteActivePort: %s" % (active.read_text().strip() if active.exists() else "absent")
                user_js = profile / "user.js"
                if user_js.exists():
                    asked = [l.strip() for l in user_js.read_text(encoding="utf-8", errors="replace").splitlines() if "marionette" in l]
                    line += "; user.js: %s" % (asked or "no marionette line")
            out.append(line)
        except (psutil.Error, OSError, ValueError, IndexError) as exc:
            out.append("engine pid %d unreadable: %r" % (proc.pid, exc))
    try:
        listeners = [c for c in psutil.net_connections(kind="tcp")
                     if c.laddr and c.laddr.port == port and c.status == psutil.CONN_LISTEN]
        # Only these can answer the address dialled, 127.0.0.1: a listener on the same number at another address cannot.
        answering = ("127.0.0.1", "0.0.0.0", "::", "::ffff:127.0.0.1")
        holders = sorted({c.pid for c in listeners if c.laddr.ip in answering}, key=lambda pid: -1 if pid is None else pid)
        out.append("listening on %d: %s" % (port, holders or "nobody"))
        others = sorted({"%s (pid %s)" % (c.laddr.ip, c.pid) for c in listeners if c.laddr.ip not in answering})
        if others:
            out.append("on other addresses: %s" % ", ".join(others))
    except (psutil.Error, OSError) as exc:
        out.append("the listeners of %d are unreadable: %r" % (port, exc))
    return "; ".join(out) + ("\n" + launch_log_report(profile) if profile is not None else "")


class _Marionette:
    def __init__(self, port: int, timeout: float = 120.0):
        end = time.time() + timeout
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=30)
                self.sock.settimeout(300)
                self._read()
                break
            except (OSError, ValueError) as failure:
                if time.time() > end:
                    raise OSError("Marionette did not answer on port %d in %.0f s (%r). %s"
                                  % (port, timeout, failure, marionette_diagnosis(port))) from failure
                time.sleep(1)
        self.n = 0

    def _read(self):
        head = b""
        while not head.endswith(b":"):
            c = self.sock.recv(1)
            if not c:
                raise OSError("closed")
            head += c
        size = int(head[:-1])
        data = b""
        while len(data) < size:
            data += self.sock.recv(size - len(data))
        return json.loads(data)

    def call(self, name: str, params: Optional[dict] = None):
        self.n += 1
        body = json.dumps([0, self.n, name, params or {}]).encode()
        self.sock.sendall(str(len(body)).encode() + b":" + body)
        while True:
            msg = self._read()
            if msg[0] == 1 and msg[1] == self.n:
                if msg[2]:
                    raise RuntimeError("%s: %s" % (msg[2].get("error"), str(msg[2].get("message"))[:200]))
                return msg[3]

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


_DUMP = ("let cb = arguments[arguments.length - 1];"
         "let d = Cc['@mozilla.org/memory-info-dumper;1'].getService(Ci.nsIMemoryInfoDumper);"
         "d.dumpMemoryReportsToNamedFile(arguments[0], {callback() { cb('ok'); }}, null, false, false);")
_MINIMIZE = ("let cb = arguments[arguments.length - 1];"
             "Services.obs.notifyObservers(null, 'memory-pressure', 'heap-minimize');"
             "Services.tm.mainThread.dispatch(() => { Cu.forceGC(); Cu.forceCC(); cb('ok'); }, 0);")


def _fonts_report_mb(marionette: _Marionette, path: str) -> float:
    marionette.call("WebDriver:ExecuteAsyncScript", {"script": _DUMP, "args": [path]})
    reports = json.load(gzip.open(path))["reports"]
    return sum(r["amount"] for r in reports if r["path"] == FONTS_REPORTER) / 2 ** 20


def fonts_mb(marionette: _Marionette, folder: str, name: str, settle: float = 30.0) -> float:
    """The web fonts WebRender holds, in MB, summed over the processes of a memory report taken once the amount has settled.

    The minimize is answered when the main thread has run it; what the render threads release after it is asynchronous and the engine reports no end of it.
    So the report is taken again, a second apart, until three in a row agree (to 0.05 MB), or `settle` seconds have passed: what is returned is the amount
    the engine holds still, not the one a fixed pause happened to catch."""
    marionette.call("Marionette:SetContext", {"value": "chrome"})
    marionette.call("WebDriver:ExecuteAsyncScript", {"script": _MINIMIZE, "args": []})
    end = time.monotonic() + settle
    readings = [_fonts_report_mb(marionette, os.path.normpath(os.path.join(folder, "%s-0.json.gz" % name)))]
    while time.monotonic() < end:
        time.sleep(1)
        path = os.path.normpath(os.path.join(folder, "%s-%d.json.gz" % (name, len(readings))))
        readings.append(_fonts_report_mb(marionette, path))
        if len(readings) >= 3 and max(readings[-3:]) - min(readings[-3:]) < 0.05:
            break
    return readings[-1]


def run(binary: str, contexts: int = 20, open_at_once: int = 3) -> Dict[str, float]:
    """The numbers of the probe: fonts held before, with `open_at_once` contexts open, and after all are closed."""
    from invisible_playwright import InvisiblePlaywright

    base = a_font_file(binary).read_bytes()
    fonts: Dict[int, bytes] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body: bytes, ctype: str):
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path.startswith("/font/"):
                n = int(path[6:].split(".")[0])
                fonts.setdefault(n, unique_font(base, n))
                self._send(fonts[n], "font/ttf")
            elif path.startswith("/page/"):
                n = int(path[6:].split(".")[0])
                html = ("<!doctype html><style>@font-face{font-family:F%d;src:url(/font/%d.ttf)}p{font:24px F%d,serif}</style>"
                        "<p>The quick brown fox %d</p><script>document.fonts.load('24px F%d').then(f=>{window.__font=f.length})</script>"
                        % (n, n, n, n, n))
                self._send(html.encode(), "text/html")
            else:
                self._send(b"<!doctype html><title>x</title>x", "text/html")

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    root = "http://127.0.0.1:%d" % server.server_address[1]
    folder = tempfile.mkdtemp(prefix="webfont_probe_")
    result: Dict[str, float] = {"contexts": contexts}
    marionette = None
    try:
        # the engine reads the variable from the environment it inherits (the launcher takes none): set for this launch only, undone after it
        with mock.patch.dict(os.environ, {"MOZ_REMOTE_ALLOW_SYSTEM_ACCESS": "1"}), InvisiblePlaywright(
                binary_path=binary, headless=True, humanize=False, extra_args=["-marionette"],
                extra_prefs={"marionette.port": 0}) as browser:
            keep = browser.new_context()
            keep_page = keep.new_page()
            keep_page.goto(root + "/blank.html")
            marionette = _Marionette(marionette_active_port())
            marionette.call("WebDriver:NewSession", {"capabilities": {"alwaysMatch": {}}})
            marionette.call("WebDriver:SetTimeouts", {"script": 240000})
            result["before_mb"] = fonts_mb(marionette, folder, "before")
            loaded = 0
            open_now = []
            for n in range(1, contexts + 1):
                context = browser.new_context()
                page = context.new_page()
                page.goto("%s/page/%d.html" % (root, n))
                page.wait_for_function("window.__font !== undefined", timeout=30000)
                loaded += 1 if page.evaluate("window.__font") == 1 else 0
                open_now.append(context)
                if n == open_at_once:
                    result["open_mb"] = fonts_mb(marionette, folder, "open")
                if len(open_now) >= open_at_once:
                    open_now.pop(0).close()
            for context in open_now:
                context.close()
            result["loaded"] = loaded
            result["served"] = len(fonts)
            result["after_mb"] = fonts_mb(marionette, folder, "after")
    finally:
        if marionette is not None:
            marionette.close()
        server.shutdown()
    return result


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20)))
