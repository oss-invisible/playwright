"""Probe F261, second run: where the time goes between the client's close() and the write of Page.close. All instants are perf_counter of
the one process that holds the client and the server."""
import ctypes
import gc
import json
import os
import threading
import time

import pytest

#: name -> (instant, live threads, process CPU s, machine busy s, machine total s); the first of each name in a test.
MARKS = {}
GC = []
RESUMES = set()
HERE = threading.local()


def _machine():
    idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    total = kernel.value + user.value          # the kernel time of Windows holds the idle time
    return (total - idle.value) / 1e7, total / 1e7


def mark(name):
    if name not in MARKS:
        now = time.perf_counter()
        MARKS[name] = (now, threading.active_count(), time.process_time()) + _machine()


def _gc(phase, info):
    GC.append((phase, time.perf_counter()))


def _wrap():
    from invisible_core.juggler.connection import Connection
    from invisible_playwright._juggler import _threads, dispatcher, server, transport
    from playwright._impl._network import Route
    from playwright._impl._page import Page

    gc.callbacks.append(_gc)

    def around(owner, name, before):
        inner = getattr(owner, name)

        def outer(*args, **kwargs):
            before(*args)
            return inner(*args, **kwargs)
        setattr(owner, name, outer)

    page_close, route_continue = Page.close, Route.continue_

    async def close(self, *args, **kwargs):
        mark("client_close")
        return await page_close(self, *args, **kwargs)

    async def continue_(self, *args, **kwargs):
        mark("client_continue")
        return await route_continue(self, *args, **kwargs)

    Page.close, Route.continue_ = close, continue_

    def sent(self, message):
        if message.get("method") in ("close", "continue"):
            mark("arrive_" + message["method"])

    def taken(self, message):
        HERE.closing = message.get("method") == "close"
        if message.get("method") in ("close", "continue"):
            mark("take_" + message["method"])

    around(transport.InProcessTransport, "send", sent)
    around(dispatcher.Server, "handle", taken)
    around(server.PageDispatcher, "op_close", lambda *a: mark("opclose"))

    submit = _threads.AnswerPool.submit

    def submit_(self, job, could_not_start):
        if not getattr(HERE, "closing", False):
            return submit(self, job, could_not_start)
        HERE.closing = False
        mark("submit")
        made = self.started

        def timed():
            mark("jobstart")
            job()
        accepted = submit(self, timed, could_not_start)
        if self.started > made:
            mark("newthread")
        return accepted

    _threads.AnswerPool.submit = submit_

    write, deliver = Connection._write, Connection._deliver

    def _write(self, msg):
        if msg.get("method") == "Page.close":
            mark("write_close")
        elif msg.get("method") == "Network.resumeInterceptedRequest":
            mark("write_resume")
            RESUMES.add(msg["id"])
        return write(self, msg)

    def _deliver(self, raw):
        if RESUMES and b'"id"' in raw:
            answer = json.loads(raw.decode("utf-8")).get("id")
            if answer in RESUMES:
                RESUMES.discard(answer)
                mark("reply")
        if b"detachedFromTarget" in raw or b"Page.eventFired" in raw:
            msg = json.loads(raw.decode("utf-8"))
            name = msg.get("method", "")
            if name == "Browser.detachedFromTarget":
                mark("detach")
            elif name == "Page.eventFired" and (msg.get("params") or {}).get("name") == "load":
                mark("load")
        return deliver(self, raw)

    Connection._write, Connection._deliver = _write, _deliver


_wrap()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    MARKS.clear()
    del GC[:]
    ok = "pass"
    try:
        return (yield)
    except BaseException:
        ok = "FAIL"
        raise
    finally:
        record = {"test": item.name, "ok": ok, "marks": MARKS.copy(), "gc": list(GC)}
        with open(os.environ["F261_OUT"], "a", encoding="utf-8") as out:
            out.write(json.dumps(record) + "\n")
