"""Probe only: which command of the client gets no reply, or what the client waits for between two commands. It changes no time and no verdict."""
import collections
import os
import sys
import threading
import time
import traceback

from invisible_core.juggler import connection as _c

SLOW_S = 5.0
_lock = threading.Lock()
_waiting = {}                                   # (conn, id) -> [method, session, what, sent, told]
_last = {}                                      # (conn, session) -> (time, method)
rings = collections.defaultdict(lambda: collections.deque(maxlen=250))


def say(text):
    print("DL DIAG %.3f %s" % (time.monotonic(), text), flush=True)


def _what(params):
    return " ".join("%s=%s" % (k, params[k]) for k in ("type", "x", "y", "button", "clickCount") if k in params)


def _where():
    frames = traceback.extract_stack()[:-2]
    return " < ".join("%s:%d" % (f.filename.replace("\\", "/").rsplit("/", 1)[-1], f.lineno) for f in frames[::-1][:10])


def _stat(path):
    """(name, state, cpu ticks) of one /proc stat file."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    rest = text[text.rindex(")") + 2:].split()
    return text[text.index("(") + 1:text.rindex(")")], rest[0], int(rest[11]) + int(rest[12])


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return ""


def _threads():
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        command = _read("/proc/%s/cmdline" % pid)
        if "-contentproc" not in command:
            continue
        try:
            for tid in os.listdir("/proc/%s/task" % pid):
                base = "/proc/%s/task/%s/" % (pid, tid)
                name, state, ticks = _stat(base + "stat")
                out[(int(pid), int(tid))] = (command.split()[-1], name, state, ticks, _read(base + "wchan"))
        except OSError:
            continue
    return out


def sample():
    """Where the content processes are while one command waits alone: the state of every main thread and the busy threads."""
    if not sys.platform.startswith("linux"):
        return
    first = _threads()
    time.sleep(1.0)
    second = _threads()
    say("sample loadavg %s, cpus %s" % (_read("/proc/loadavg"), os.cpu_count()))
    for (pid, tid), (kind, name, state, ticks, wchan) in sorted(second.items()):
        used = ticks - first.get((pid, tid), (0, 0, 0, ticks))[3]
        if pid == tid or used > 5:
            say("sample pid=%d tid=%d %s main=%d %s state=%s ticks_in_1s=%d wchan=%s" % (pid, tid, kind, pid == tid, name, state, used, wchan))


def install():
    write, deliver, none = _c.Connection._write, _c.Connection._deliver, _c._no_response

    def _write(self, msg):
        now, key = time.monotonic(), (id(self), msg.get("id"))
        method, session, what = msg.get("method"), str(msg.get("sessionId"))[-6:], _what(msg.get("params") or {})
        with _lock:
            before = _last.get((id(self), session))
            _last[(id(self), session)] = (now, method)
            rings[id(self)].append((now, "send %s id=%s s=%s %s" % (method, key[1], session, what)))
            if msg.get("id") in self._pending:
                _waiting[key] = [method, session, what, now, False]
        if before and now - before[0] > SLOW_S:
            say("gap %.1fs conn=%x s=%s: %s after %s, at %s" % (now - before[0], id(self), session, method, before[1], _where()))
        return write(self, msg)

    def _deliver(self, raw):
        try:
            import json
            msg_id = json.loads(raw.decode("utf-8")).get("id")
        except Exception:
            msg_id = None
        if msg_id is not None:
            now = time.monotonic()
            with _lock:
                entry = _waiting.pop((id(self), msg_id), None)
                if entry:
                    rings[id(self)].append((now, "reply %s id=%s after %.3f" % (entry[0], msg_id, now - entry[3])))
            if entry and now - entry[3] > SLOW_S:
                say("late reply conn=%x id=%s method=%s after %.1fs" % (id(self), msg_id, entry[0], now - entry[3]))
        return deliver(self, raw)

    def _no_response(method, timeout):
        say("ReplyTimeout method=%s timeout=%s at %s" % (method, timeout, _where()))
        return none(method, timeout)

    def watch():
        sampled = []
        while True:
            time.sleep(0.5)
            now = time.monotonic()
            with _lock:
                slow = [(k, v) for k, v in _waiting.items() if not v[4] and now - v[3] > SLOW_S]
                for _, v in slow:
                    v[4] = True
            with _lock:
                alone = [(k, v) for k, v in _waiting.items()
                         if now - v[3] > 8.0 and v[0].startswith(("Page.", "Runtime.")) and len(_waiting) <= 3 and k not in sampled]
            if alone:
                sampled.extend(k for k, _ in alone)
                say("alone for %.1fs: %s id=%s" % (now - alone[0][1][3], alone[0][1][0], alone[0][0][1]))
                try:
                    sample()
                except Exception as exc:
                    say("sample failed: %r" % exc)
            for (conn, msg_id), (method, session, what, sent, _) in slow:
                say("no reply in %.1fs conn=%x id=%s method=%s s=%s %s sent=%.3f" % (now - sent, conn, msg_id, method, session, what, sent))

    _c.Connection._write, _c.Connection._deliver, _c._no_response = _write, _deliver, _no_response
    threading.Thread(target=watch, daemon=True).start()


def dump(since):
    for conn, ring in list(rings.items()):
        for at, line in list(ring):
            if at >= since:
                say("ring conn=%x t=%.3f %s" % (conn, at, line))
