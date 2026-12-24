"""Probe F261: the instants of the two commands of the test and of what the engine answers, per test."""
import json
import os
import time

import pytest

LOG = []
RESUMES = set()


def _wrap():
    from invisible_core.juggler.connection import Connection

    write, deliver = Connection._write, Connection._deliver

    def _write(self, msg):
        if msg.get("method") in ("Network.resumeInterceptedRequest", "Page.close"):
            LOG.append((msg["method"].split(".")[1], time.perf_counter()))
            if msg["method"].startswith("Network."):
                RESUMES.add(msg["id"])
        return write(self, msg)

    def _deliver(self, raw):
        if RESUMES and b'"id"' in raw:
            answer = json.loads(raw.decode("utf-8")).get("id")
            if answer in RESUMES:
                RESUMES.discard(answer)
                LOG.append(("reply", time.perf_counter()))
        if b"detachedFromTarget" in raw or b"Page.eventFired" in raw:
            msg = json.loads(raw.decode("utf-8"))
            name = msg.get("method", "")
            if name == "Browser.detachedFromTarget":
                LOG.append(("detach", time.perf_counter()))
            elif name == "Page.eventFired" and (msg.get("params") or {}).get("name") == "load":
                LOG.append(("load", time.perf_counter()))
        return deliver(self, raw)

    Connection._write, Connection._deliver = _write, _deliver


if os.environ.get("F261_SIDE") == "ours":
    _wrap()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    del LOG[:]
    ok = "pass"
    try:
        return (yield)
    except BaseException:
        ok = "FAIL"
        raise
    finally:
        at = next((t for n, t in LOG if n == "resumeInterceptedRequest"), None)
        marks = " ".join("%s=%.3f" % (n, (t - at) * 1000) for n, t in LOG) if at is not None else ""
        with open(os.environ["F261_OUT"], "a", encoding="utf-8") as out:
            out.write("%s %s %s\n" % (item.name, ok, marks))
