"""Probe plugin: keeps what Juggler says of the frames, with the time, and prints it with a red."""
import time

import pytest

from invisible_playwright._juggler import server

LOG = []
_route = server.PageDispatcher._route_juggler_event


def _logged(self, method, params, session):
    if session == self.session and (method.startswith("Page.frame") or "avigation" in method
                                    or (method == "Page.uncaughtError" and "JPROBE" in params.get("message", ""))):
        LOG.append("%.3f %s %s" % (time.time(), method, params.get("message") or params))
    return _route(self, method, params, session)


server.PageDispatcher._route_juggler_event = _logged


def pytest_runtest_setup(item):
    del LOG[:]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if report.when == "call":
        if report.failed:
            report.sections.append(("juggler", "\n".join(LOG[-160:])))
        else:
            report.sections.append(("juggler-count", str(sum("JPROBE" in e for e in LOG))))


def pytest_runtest_logreport(report):
    if report.when == "call":
        for name, text in report.sections:
            if name.startswith("juggler"):
                print("\n=== %s %s %s\n%s" % (name, report.nodeid, report.outcome, text), flush=True)
