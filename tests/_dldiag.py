"""Probe only: which command of the client gets no reply, or what the client waits for between two commands. It changes no time and no verdict."""
import collections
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
        while True:
            time.sleep(0.5)
            now = time.monotonic()
            with _lock:
                slow = [(k, v) for k, v in _waiting.items() if not v[4] and now - v[3] > SLOW_S]
                for _, v in slow:
                    v[4] = True
            for (conn, msg_id), (method, session, what, sent, _) in slow:
                say("no reply in %.1fs conn=%x id=%s method=%s s=%s %s sent=%.3f" % (now - sent, conn, msg_id, method, session, what, sent))

    _c.Connection._write, _c.Connection._deliver, _c._no_response = _write, _deliver, _no_response
    threading.Thread(target=watch, daemon=True).start()


def dump(since):
    for conn, ring in list(rings.items()):
        for at, line in list(ring):
            if at >= since:
                say("ring conn=%x t=%.3f %s" % (conn, at, line))
