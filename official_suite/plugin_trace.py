"""`-p plugin_trace`: every message of the engine's pipe, both ways, one line each, in TRACE_FILE. Probe branch only."""
import json
import os
import threading
import time

from invisible_core.juggler import connection

_lock = threading.Lock()


def _line(way, text):
    with _lock, open(os.environ["TRACE_FILE"], "a", encoding="utf-8") as handle:
        handle.write("%.4f %s %s\n" % (time.monotonic(), way, text[:600]))


_deliver, _write = connection.Connection._deliver, connection.Connection._write


def deliver(self, raw):
    _line("<", raw.decode("utf-8", "replace"))
    return _deliver(self, raw)


def write(self, msg):
    _line(">", json.dumps(msg))
    return _write(self, msg)


connection.Connection._deliver, connection.Connection._write = deliver, write
