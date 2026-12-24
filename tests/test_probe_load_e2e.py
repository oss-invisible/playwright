"""Probe, not for any line: (a) the client's private bytes over 60 launches; (b) the second half of contexts and pages by process and thread name."""
from __future__ import annotations

import ctypes
import gc
import os
import threading
import tracemalloc
from collections import Counter
from ctypes import wintypes

import psutil
import pytest
from invisible_core import process as core_process

import _load
import test_length_of_a_session_e2e as length

pytestmark = pytest.mark.e2e
N, FROM = int(os.environ.get("PROBE_N", "60")), 20
TRACE = os.environ.get("PROBE_TRACE") == "1"


def _client_bytes():
    me = psutil.Process()
    own = me.memory_info().private
    rest = 0
    for child in me.children(recursive=True):
        try:
            if "firefox" not in child.name().lower():
                rest += child.memory_info().private
        except psutil.Error:
            pass
    return own, rest


def _slope(values):
    n = len(values)
    mx = (n - 1) / 2
    my = sum(values) / n
    return sum((i - mx) * (v - my) for i, v in enumerate(values)) / sum((i - mx) ** 2 for i in range(n))


@pytest.mark.parametrize("side", ["ours"])
def test_probe_launches(firefox_binary, monkeypatch, side):
    monkeypatch.setattr(core_process, "CLOSED_KEPT", length.KEPT)
    with _load.Site() as base:
        def use(launch):
            rows, first = [], None
            for i in range(1, N + 1):
                with launch() as browser:
                    _load.context_cycle(browser, base)
                _load._wait_for_the_reapers()
                gc.collect()
                own, rest = _client_bytes()
                tm = tracemalloc.get_tracemalloc_memory() if tracemalloc.is_tracing() else 0
                traced = tracemalloc.get_traced_memory()[0] if tracemalloc.is_tracing() else 0
                rows.append((own - tm, rest))
                print("PROBE %s launch %d own %d rest %d tracemalloc_own %d traced %d objects %d handles %d threads %d" % (
                    side, i, own, rest, tm, traced, len(gc.get_objects()), psutil.Process().num_handles(), psutil.Process().num_threads()), flush=True)
                if i == FROM and TRACE:
                    tracemalloc.start(12)
                    first = tracemalloc.take_snapshot()
            for label, col in (("own", 0), ("rest", 1)):
                v = [r[col] for r in rows]
                print("PROBE %s slope %s: last40 %.0f B/launch, launches 1-20 %.0f, 21-40 %.0f, 41-60 %.0f" % (
                    side, label, _slope(v[FROM:]), _slope(v[:20]), _slope(v[20:40]), _slope(v[40:])), flush=True)
            if first is not None:
                last = tracemalloc.take_snapshot()
                diff = last.compare_to(first, "traceback")
                print("PROBE %s traced growth %d B over 40 launches" % (side, sum(d.size_diff for d in diff)))
                for d in diff[:20]:
                    print("PROBE alloc %+d B %+d blocks: %s" % (d.size_diff, d.count_diff, " <- ".join("%s:%d" % (f.filename.split("site-packages")[-1], f.lineno) for f in list(reversed(list(d.traceback)))[:8])), flush=True)
                tracemalloc.stop()
            return None

        _load.on_side(side, firefox_binary, use)


_K = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
if _K is not None:
    _K.OpenThread.restype = _K.OpenProcess.restype = wintypes.HANDLE
    _K.GetThreadDescription.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    _K.LocalFree.argtypes = [ctypes.c_void_p]
    _K.CloseHandle.argtypes = [wintypes.HANDLE]
    _NT = ctypes.WinDLL("ntdll")
    _NT.NtQueryInformationThread.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p]
    _PSAPI = ctypes.WinDLL("psapi")
    _PSAPI.GetMappedFileNameW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.LPWSTR, wintypes.DWORD]


def _thread_name(process, tid):
    handle = _K.OpenThread(0x0040, False, tid)
    if not handle:
        return "(closed)"
    try:
        text = ctypes.c_void_p()
        name = ""
        if _K.GetThreadDescription(handle, ctypes.byref(text)) >= 0 and text.value:
            name = ctypes.wstring_at(text.value)
            _K.LocalFree(text)
        if not name:
            start = ctypes.c_void_p()
            _NT.NtQueryInformationThread(handle, 9, ctypes.byref(start), ctypes.sizeof(start), None)
            buf = ctypes.create_unicode_buffer(520)
            _PSAPI.GetMappedFileNameW(process, start, buf, 520)
            name = "(unnamed, starts in %s)" % buf.value.split("\\")[-1]
        return name
    finally:
        _K.CloseHandle(handle)


def _threads():
    me = psutil.Process()
    out = {}
    for p in [me] + me.children(recursive=True):
        try:
            _, kind = _load._type_of(p, p.name().lower())
            handle = _K.OpenProcess(0x0400 | 0x0010, False, p.pid)
            names = Counter(_thread_name(handle, t.id) for t in p.threads())
            _K.CloseHandle(handle)
            out[(p.pid, kind)] = (names, _load._of(p))
        except psutil.Error:
            pass
    python = Counter(_load._kind(t.name) for t in threading.enumerate())
    return out, python


@pytest.mark.parametrize("side", ["ours", "stock"])
@pytest.mark.parametrize("what", ["contexts", "pages"])
def test_probe_threads(firefox_binary, monkeypatch, what, side):
    seen = []
    real = _load.floor

    def floor(page):
        result = real(page)
        seen.append(_threads())
        return result

    monkeypatch.setattr(_load, "floor", floor)
    with _load.Site() as base:
        session = {"contexts": length._many_contexts, "pages": length._many_pages}[what]
        grown = _load.on_side(side, firefox_binary, session(base))
    half = len(seen) // 2
    tag = "PROBE %s %s" % (what, side)
    print("%s second half growth per action %s" % (tag, {k: round(grown[k], 3) for k in grown if k.startswith("all_")}))
    print("%s late totals %s" % (tag, grown["late"]))
    (a, pa), (b, pb) = seen[half], seen[-1]
    for key in sorted(set(a) | set(b), key=str):
        names_a, held_a = a.get(key, (Counter(), {}))
        names_b, held_b = b.get(key, (Counter(), {}))
        delta = {k: held_b.get(k, 0) - held_a.get(k, 0) for k in ("memory", "handles", "threads")}
        plus = {n: names_b[n] - names_a[n] for n in set(names_a) | set(names_b) if names_b[n] != names_a[n]}
        print("%s process %s pid %d %s delta %s threads by name %s" % (tag, key[1], key[0], "" if key in a and key in b else ("BORN" if key in b else "DIED"), delta, plus), flush=True)
    print("%s python threads %s" % (tag, {n: pb[n] - pa[n] for n in set(pa) | set(pb) if pa[n] != pb[n]}))
    for index, (one, _) in enumerate(seen):
        print("%s floor %d threads %d handles %d" % (tag, index, sum(v[1]["threads"] for v in one.values()), sum(v[1]["handles"] for v in one.values())))
