"""`-p plugin_log`: one line per test in OFFICIAL_LOG as it starts and as it ends, and no test that OFFICIAL_SKIP names.

A junit report is written only when the session ends, so a process killed in a test (pytest-timeout does it on Windows) loses every test
of the file. The log keeps what ran, and run.py starts the file again for the tests that did not run.
"""
import json
import os
import re

import pytest

#: A test that failed in its call and then in its teardown is "failed" and keeps both messages: the call's says why, and the teardown's can be
#: the only one that names what the client refused (an event listener raises, the call times out, the close raises the refusal again).
RANK = {"passed": 0, "skipped": 1, "error": 2, "failed": 3}
_seen = {}


def _write(record):
    with open(os.environ["OFFICIAL_LOG"], "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def pytest_collection_modifyitems(session, config, items):
    skip = os.environ.get("OFFICIAL_SKIP")
    if not skip or not os.path.exists(skip):
        return
    with open(skip, encoding="utf-8") as handle:
        done = set(json.load(handle))
    dropped = [item for item in items if item.nodeid in done]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = [item for item in items if item.nodeid not in done]


def pytest_collectreport(report):
    if report.failed:
        _write({"collect_error": report.nodeid, "message": str(report.longrepr)[-300:]})


def pytest_runtest_logstart(nodeid, location):
    _write({"start": nodeid})


def late_errors(messages, expected_total=301):
    """The page errors test raises error0 to error300 and reads the last ones. When every error it holds is in order, without a hole,
    and they stop before error300, only the last ones had not arrived: said from the whole list, the message of the assert is cut."""
    found = [re.fullmatch(r"error(\d+)", m) for m in messages or []]
    if len(found) < 100 or not all(found):
        return None
    numbers = [int(m[1]) for m in found]
    if numbers != list(range(numbers[0], numbers[-1] + 1)) or numbers[-1] >= expected_total - 1:
        return None
    return f"late page errors: error{numbers[0]} to error{numbers[-1]} of {expected_total}, in order, the last ones had not arrived"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    report = (yield).get_result()
    if report.when == "call" and report.failed and getattr(item, "originalname", "") == "test_page_errors_should_work":
        if "should return last errors" in str(call.excinfo.value):
            report.late_errors = late_errors(call.excinfo.traceback[-1].frame.f_locals.get("messages"))


def _message(report):
    if getattr(report, "late_errors", None):
        return report.late_errors
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is not None:
        return crash.message
    if isinstance(report.longrepr, tuple):
        return report.longrepr[2]
    return str(report.longrepr or "")


def pytest_runtest_logreport(report):
    outcome = "failed" if report.failed and report.when == "call" else "error" if report.failed else "skipped" if report.skipped else "passed"
    old = _seen.get(report.nodeid)
    message = "" if outcome == "passed" else " ".join(_message(report).split())[:300]
    if old is None or RANK[outcome] > RANK[old[0]]:
        _seen[report.nodeid] = (outcome, message)
    elif old[0] == "failed" and outcome == "error" and not old[1].startswith("late page errors:"):     # judge.py reads that one whole
        _seen[report.nodeid] = (old[0], f"{old[1]} | teardown: {message}")


def pytest_runtest_logfinish(nodeid, location):
    outcome, message = _seen.pop(nodeid, ("error", "no report"))
    _write({"end": nodeid, "outcome": outcome, "message": message})


def pytest_sessionfinish(session):
    _write({"done": True})
