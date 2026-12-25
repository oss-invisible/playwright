"""`-p plugin_trace`: the last messages of the engine's pipe, written only for a test that fails and that differences.tsv does not list.

The messages are kept in a ring in memory, as they are: a test that passes pays one append per message and writes nothing. When a
test fails, the ring is written next to OFFICIAL_LOG, one line per message, with the credentials taken out before the first byte
reaches the disk (`scrub`). What a test types into a field stays: the protocol does not say that a field is a password, and the suite
and its servers are public, with invented credentials. The file goes into the artifact of the part, which anyone can download.
"""
import collections
import functools
import importlib.util
import json
import os
import pathlib
import re
import sys
import time

from run import test_name


def _judge():
    """official_suite/judge.py under a name of its own: the web tests hold a judge.py too, and one process imports both."""
    spec = importlib.util.spec_from_file_location("official_suite_judge", pathlib.Path(__file__).resolve().with_name("judge.py"))
    module = sys.modules[spec.name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


judge = sys.modules.get("official_suite_judge") or _judge()

KEPT = 400
LARGEST = 20000     # a longer message from the engine (a screenshot) is kept as its size only
SECRET_NAMES = {"username", "password", "authorization", "proxy-authorization", "cookie", "set-cookie"}
DROPPED = SECRET_NAMES | {"postdata", "base64body"}      # a body is base64: nothing in it can be looked at, so none of it is written
REMOVED = "<removed>"
IN_TEXT = (
    (re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)[^/\s\"'?#]*@"), r"\1" + REMOVED + "@"),
    (re.compile(r"(?i)(authorization[\"']?\s*[:=]\s*)[^\r\n]+"), r"\1" + REMOVED),
    (re.compile(r"(?i)\b(basic|bearer)\s+[A-Za-z0-9+/._~=-]{6,}"), r"\1 " + REMOVED),
    (re.compile(r"(?i)\b((?:user(?:name)?|passw(?:or)?d)=)[^&\s\"']+"), r"\1" + REMOVED),
    (re.compile(r"(?i)([\"'](?:username|password)[\"']\s*:\s*[\"'])[^\"']*"), r"\1" + REMOVED),
)

_ring = collections.deque(maxlen=KEPT)
_written = [0]


def scrub(value):
    """A copy of a protocol message without credentials, wherever they sit: a field, a header pair, a URL, a line of text."""
    if isinstance(value, str):
        if value.lstrip().startswith(("{", "[")):      # JSON carried as a string: a worker's message, a binding's payload
            try:
                return json.dumps(scrub(json.loads(value)))
            except ValueError:
                pass
        for pattern, replacement in IN_TEXT:
            value = pattern.sub(replacement, value)
        return value
    if isinstance(value, (list, tuple)):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        # a header is {"name", "value"}; a property of a serialized object is {"k", "v"}
        pair = str(value.get("name", value.get("k", ""))).lower() in SECRET_NAMES
        return {key: REMOVED if str(key).lower() in DROPPED or (pair and key in ("value", "v")) else scrub(item)
                for key, item in value.items()}
    return value


def keep(way, message):
    """`message` is the bytes the engine sent or the dict the client writes: neither is read until a test fails."""
    if isinstance(message, bytes) and len(message) > LARGEST:
        message = len(message)
    _ring.append((time.monotonic(), way, message))


def _line(at, way, message):
    if isinstance(message, int):
        text = "<a message of %d bytes>" % message
    else:
        try:
            if isinstance(message, bytes):
                message = json.loads(message.decode("utf-8"))
            text = json.dumps(scrub(message))[:2000]
        except Exception:
            text = "<a message that is not JSON>"      # what cannot be read cannot be scrubbed: none of it is written
    return "%.4f %s %s\n" % (at, way, text)


def pytest_configure(config):
    from invisible_core.juggler import connection

    deliver, write = connection.Connection._deliver, connection.Connection._write

    def delivered(self, raw):
        keep("<", raw)
        return deliver(self, raw)

    def wrote(self, msg):
        keep(">", msg)
        return write(self, msg)

    connection.Connection._deliver, connection.Connection._write = delivered, wrote


def pytest_runtest_logstart(nodeid, location):
    _ring.clear()


@functools.lru_cache(maxsize=None)
def listed() -> frozenset:
    """The tests that differences.tsv says fail on this system: their failure is expected and leaves no file."""
    system = "windows" if sys.platform == "win32" else "linux"
    differences = judge.read_differences((judge.HERE / "differences.tsv").read_text(encoding="utf-8"))
    return frozenset(test for name, test in differences if name == system)


def pytest_runtest_logreport(report):
    if not report.failed or test_name(report.nodeid) in listed():
        return
    log = pathlib.Path(os.environ["OFFICIAL_LOG"])
    _written[0] += 1
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", report.nodeid.split("::", 1)[-1])[:80]
    with open(log.with_name("%s__%s.%d.trace" % (log.stem, name, _written[0])), "w", encoding="utf-8") as handle:
        handle.writelines(_line(*entry) for entry in _ring.copy())
