"""What a red walk over ``go_back`` leaves, and a green one does not: the session history logs of the parent process for the last navigations, the
navigation events of Juggler, the ``ChildSHistory`` lines of the content processes and the wire of ``Page.goBack``. Diagnosis only: nothing here judges, and a part that cannot be read is said in the output
and hides no red.

``go_back`` can be answered and still start no navigation (``no new navigation on frame ...``): the answer of Juggler alone does not say where the request
stopped, the parent's ``SessionHistory`` and ``nsSHistory`` lines do."""
from __future__ import annotations

import contextlib
import json

from _evidence_on_failure import FailureEvidence

MOZ_LOG = "timestamp,sync,SessionHistory:5,nsSHistory:5,SHIPBFCache:5"
#: The last lines of each part that are printed: a walk ends at its red navigation.
PARENT_LINES = 150
TRACE_LINES = 60
WIRE_LINES = 40


def _lines(paths) -> list:
    out = []
    for path in sorted(paths):
        with open(path, encoding="utf-8", errors="replace") as file:
            out += [line.rstrip() for line in file if line.strip()]
    return out


def _parent_history(work) -> list:
    """``MOZ_LOG_FILE`` carries ``%PID``: the parent's files are the ``-main.<pid>`` ones."""
    return _lines((work / "moz-log").glob("*-main.*"))[-PARENT_LINES:]


def _content_history(work) -> list:
    """The content process of the page is who asks the parent to traverse: without its line here the request stopped before the parent."""
    return [line for line in _lines((work / "moz-log").glob("*-child.*")) if "ChildSHistory::" in line][-TRACE_LINES:]


def _trace(work) -> list:
    return [line for line in _lines((work / "juggler-engine-trace").glob("*.jsonl")) if '"where":"navigations"' in line][-TRACE_LINES:]


def _wire(work) -> list:
    """``Page.goBack`` with its answer, and the navigation events."""
    kept, asked = [], set()
    path = work / "juggler-wire.jsonl"
    for line in _lines([path] if path.exists() else []):
        record = json.loads(line)
        text = record.get("msg", "")
        try:
            message = json.loads(text)
        except ValueError:
            message = {}
        if not isinstance(message, dict):
            message = {}
        method = message.get("method", "")
        if method == "Page.goBack":
            asked.add((message.get("id"), message.get("sessionId")))
        if method == "Page.goBack" or method.startswith("Page.navigation") or (
                record.get("dir") == "in" and "id" in message and (message["id"], message.get("sessionId")) in asked):
            kept.append("%s %s %s" % (record.get("m"), record.get("dir"), text))
    return kept[-WIRE_LINES:]


def told(work) -> str:
    out = []
    for title, read in (("SessionHistory and nsSHistory lines of the parent", _parent_history),
                        ("ChildSHistory lines of the content processes", _content_history), ("navigation trace of Juggler", _trace), ("Page.goBack and navigation events on the wire", _wire)):
        try:
            lines = read(work)
            out += ["--- %s, last %d:" % (title, len(lines))] + lines
        except Exception as error:      # noqa: BLE001  the red of the test is the news, not this one
            out.append("--- %s could not be read: %r" % (title, error))
    return "\n".join(out)


@contextlib.contextmanager
def goback_evidence(name: str):
    """Around the launch and the assertions of one walk, before the browser starts. On red it prints :func:`told` and the files go to the evidence."""
    with FailureEvidence(name) as evidence:
        evidence.arm(moz_log=MOZ_LOG)
        try:
            yield evidence
        except BaseException:
            print(told(evidence.work))
            raise
