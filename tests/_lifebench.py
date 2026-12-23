"""The bench of the kill-and-cancel matrix: a cell ends a real browser at one point of its life, and then everything it
started has to be gone.

The invariant has no threshold and no margin: after a cell there is no process of the launch (nor any other new child of
the test's process, dead and not collected ones included), no thread, nothing in the temporary folder, no X server lock of
ours and no virtual desktop of ours, and a next launch works. Every wait below is a safety net on an event (the end of a
reaper, of a process tree, of a thread), never a measure.

The cell is a coroutine function; :meth:`Bench.cell` runs it in a loop of its own and counts afterwards, outside the loop,
so that the threads of the loop's executor are not counted as the product's.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import tempfile
import threading
from pathlib import Path

import psutil

#: The safety net of every wait of the bench. A healthy run never comes near it.
NET_S = 30

_warm = False


def _identity(proc):
    return (proc.pid, proc.create_time())


def _children():
    found = {}
    for proc in psutil.Process().children(recursive=True):
        try:
            found[_identity(proc)] = proc
        except psutil.NoSuchProcess:
            continue
    return found


def _describe(proc):
    try:
        status = proc.status()
        if status == psutil.STATUS_ZOMBIE:
            return "pid %d %s (dead, never collected)" % (proc.pid, proc.name())
        return "pid %d %s %s" % (proc.pid, proc.name(), " ".join(proc.cmdline()[1:4]))
    except psutil.NoSuchProcess:
        return None


def content_of(session):
    """The processes of the web pages of a session: the content processes of kind "tab" among those of its launch."""
    from invisible_core.process import find_processes

    found = []
    for proc in find_processes(session._session_token):
        try:
            line = proc.cmdline()
        except psutil.Error:
            continue
        if "-contentproc" in line and line[-1] == "tab":
            found.append(proc)
    assert found, "no content process of a page among the processes of the launch"
    return found


class Site:
    """A server of the cell's own loop. `/` answers a page with a link to a download, `/hang` never answers, `/file` sends
    the headers and a first piece of a download and never ends. `asked(path)` returns when the path has been requested."""

    PAGE = (b'<!doctype html><title>site</title><a id=get href="/file">get</a>'
            b'<a id=popup href="/hang" target=_blank>popup</a><input id=text><div id=hidden style="display:none">x</div>')

    def __init__(self) -> None:
        self.url = ""
        self._asked = {}
        self._writers = set()
        self._serving = set()

    async def asked(self, path: str) -> None:
        await asyncio.wait_for(self._event(path).wait(), NET_S)

    def _event(self, path: str) -> asyncio.Event:
        return self._asked.setdefault(path, asyncio.Event())

    async def _serve(self, reader, writer) -> None:
        self._serving.add(asyncio.current_task())
        self._writers.add(writer)
        try:
            while True:
                head = await reader.readuntil(b"\r\n\r\n")
                path = head.split(b" ", 2)[1].decode("ascii").partition("?")[0]
                self._event(path).set()
                if path == "/":
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s"
                                 % (len(self.PAGE), self.PAGE))
                elif path == "/file":
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/octet-stream\r\n"
                                 b'Content-Disposition: attachment; filename="part.bin"\r\n'
                                 b"Content-Length: 1048576\r\n\r\n" + b"x" * 65536)
                elif path != "/hang":
                    writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()


@contextlib.asynccontextmanager
async def serving():
    site = Site()
    server = await asyncio.start_server(site._serve, "127.0.0.1", 0)
    site.url = "http://127.0.0.1:%d" % server.sockets[0].getsockname()[1]
    try:
        yield site
    finally:
        server.close()
        for writer in list(site._writers):
            writer.close()
        for task in list(site._serving):
            task.cancel()
        await asyncio.gather(*site._serving, return_exceptions=True)
        await server.wait_closed()


def engine_of(session):
    """The process of the engine of a session, found by the token of its launch: not a content process of it."""
    from invisible_core.process import find_processes

    members = find_processes(session._session_token)
    pids = {p.pid for p in members}
    parents = []
    for proc in members:
        try:
            if "-contentproc" not in proc.cmdline() and proc.ppid() not in pids:
                parents.append(proc)
        except psutil.Error:
            continue
    assert parents, "no engine among the processes of the launch: %r" % sorted(pids)
    return min(parents, key=lambda p: p.create_time())


class Bench:
    def __init__(self, binary, monkeypatch, tmp_path: Path) -> None:
        self.binary = binary
        self._tokens = []
        self._x_servers = []  # (display number, pid of the X server that took it)
        self._desktops = []
        #: A cell may set these: called in the thread that starts the display, and in the one that started the engine.
        self.on_display = None
        self.on_spawn = None
        self._watch_displays(monkeypatch)
        self._watch_spawns(monkeypatch)
        self._warm_up()
        self.temp = tmp_path / "temp"
        self.temp.mkdir()
        for name in ("TMPDIR", "TEMP", "TMP"):
            monkeypatch.setenv(name, str(self.temp))
        monkeypatch.setattr(tempfile, "tempdir", str(self.temp))

    # -- what a cell uses ---------------------------------------------------------------------------------------------

    def launch(self, **kwargs):
        """A session of the async API, its launch counted by the bench."""
        from invisible_playwright.async_api import InvisiblePlaywright

        kwargs.setdefault("seed", 7801)
        session = InvisiblePlaywright(binary_path=self.binary, headless=True, **kwargs)
        bench = self

        class _Counted:
            async def __aenter__(self):
                browser = await session.__aenter__()
                bench._tokens.append(session._session_token)
                return browser

            async def __aexit__(self, *exc):
                return await session.__aexit__(*exc)

            def __getattr__(self, name):
                return getattr(session, name)

        return _Counted()

    def cell(self, body) -> None:
        processes = set(_children())
        threads = set(threading.enumerate())

        async def run():
            await body()
            others = asyncio.all_tasks() - {asyncio.current_task()}
            if others:
                _, pending = await asyncio.wait(others, timeout=NET_S)
                assert not pending, "tasks still running after the cell: %r" % (pending,)

        asyncio.run(run())
        self._nothing_left(processes, threads, "after the cell")

        async def again():
            async with self.launch() as browser:
                page = await browser.new_page()
                assert await page.evaluate("() => 1 + 1") == 2

        asyncio.run(again())
        self._nothing_left(processes, threads, "after the launch that followed the cell")

    # -- the count ----------------------------------------------------------------------------------------------------

    def _nothing_left(self, processes, threads, when: str) -> None:
        from invisible_core.process import find_processes, wait_until_gone
        from invisible_playwright._juggler._reaped import wait_reaped

        left = []
        for token in self._tokens:
            if not wait_reaped(token, timeout=NET_S):
                left.append("a reaper that did not finish")
            if not wait_until_gone(token, timeout=NET_S):
                left += ["process of the launch: %s" % _describe(p) for p in find_processes(token)]
        for identity, proc in _children().items():
            if identity not in processes:
                said = _describe(proc)
                if said:
                    left.append("child process: %s" % said)
        for thread in set(threading.enumerate()) - threads:
            thread.join(NET_S)
            if thread.is_alive():
                left.append("thread: %s" % thread.name)
        # One folder is the process's and not a session's: the empty directories the engine's configuration variables
        # name, which the core keeps until the process that composed the environment ends
        # (`invisible_core._engine_env.away_from_the_host`). What it names for configuration has to stay empty.
        from invisible_core._engine_env import AWAY_PREFIX

        kept = self.temp / ("%s%d" % (AWAY_PREFIX, os.getpid()))
        left += ["temporary: %s" % p.relative_to(self.temp) for p in sorted(self.temp.iterdir()) if p != kept]
        # Files only: the engine makes its own empty folder under XDG_CONFIG_HOME, inside this folder of the process's life.
        left += ["temporary: %s" % p.relative_to(self.temp)
                 for name in ("config-home", "config-dirs") for p in sorted((kept / name).rglob("*")) if not p.is_dir()]
        left += ["lock of our X server: /tmp/.X%d-lock" % number for number, pid in self._x_servers
                 if _lock_holder(number) == pid]
        left += ["virtual desktop still open: %s" % name for name in self._desktops if _desktop_exists(name)]
        assert not left, "left %s:\n  %s" % (when, "\n  ".join(left))

    # -- the displays ---------------------------------------------------------------------------------------------------

    def _watch_displays(self, monkeypatch) -> None:
        """Writes down which display or desktop each launch takes; the product's own start runs unchanged."""
        from invisible_core import _headless

        bench = self
        if sys.platform == "win32":
            cls = _headless._WindowsVirtualDesktop
            start = cls.start

            def watched(display, *args, **kwargs):
                result = start(display, *args, **kwargs)
                bench._desktops.append(display._name)
                if bench.on_display:
                    bench.on_display()
                return result
        else:
            cls = _headless._LinuxVirtualDisplay
            start = cls.start

            def watched(display, *args, **kwargs):
                result = start(display, *args, **kwargs)
                bench._x_servers.append((int(str(display._display).lstrip(":")), display._proc.pid))
                if bench.on_display:
                    bench.on_display()
                return result
        monkeypatch.setattr(cls, "start", watched)

    def _watch_spawns(self, monkeypatch) -> None:
        """The engine process has been created and nothing has been said to it yet: the product's own spawn runs unchanged."""
        from invisible_core.juggler import connection

        bench = self
        name = "_spawn_windows" if sys.platform == "win32" else "_spawn_posix"
        spawn = getattr(connection, name)

        def watched(*args, **kwargs):
            to_browser, from_browser, process = spawn(*args, **kwargs)
            if bench.on_spawn:
                bench.on_spawn(process)
            return to_browser, from_browser, process

        monkeypatch.setattr(connection, name, watched)

    def _warm_up(self) -> None:
        """One launch per test process before any count: what the product keeps for the life of the process (its thread
        starter) is there before the first cell and is not taken for a leftover."""
        global _warm
        if _warm:
            return

        async def once():
            async with self.launch() as browser:
                await browser.new_page()

        asyncio.run(once())
        _warm = True


def _lock_holder(number: int):
    try:
        with open("/tmp/.X%d-lock" % number) as lock:
            return int(lock.read().strip())
    except (OSError, ValueError):
        return None


def _desktop_exists(name: str) -> bool:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.OpenDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenDesktopW.restype = wintypes.HANDLE
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    handle = user32.OpenDesktopW(name.rsplit("\\", 1)[-1], 0, False, 0x0001)
    if not handle:
        return False
    user32.CloseDesktop(handle)
    return True
