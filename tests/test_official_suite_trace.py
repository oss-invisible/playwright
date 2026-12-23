"""The trace of a failed test of the upstream suite (official_suite/plugin_trace.py): no credential reaches the file, and a test that
passes writes none. The file is an artifact of the run, which anyone can download."""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "official_suite"))
import plugin_trace  # noqa: E402

pytestmark = pytest.mark.unit

SECRETS = ("alice-u5er", "s3cret-pa55", "YWxpY2U6czNjcmV0")
MESSAGES = [
    (">", {"id": 1, "method": "Browser.setBrowserProxy", "params": {"username": SECRETS[0], "password": SECRETS[1], "port": 8080}}),
    (">", {"id": 2, "method": "Browser.setHTTPCredentials", "params": {"credentials": {"username": SECRETS[0], "password": SECRETS[1]}}}),
    ("<", {"method": "Network.requestWillBeSent", "params": {"url": "http://%s:%s@localhost/kept-path" % SECRETS[:2],
                                                              "postData": SECRETS[2],
                                                              "headers": [{"name": "Authorization", "value": "Basic " + SECRETS[2]},
                                                                          {"name": "Proxy-Authorization", "value": SECRETS[2]},
                                                                          {"name": "Accept", "value": "kept-accept"}]}}),
    ("<", {"method": "Runtime.console", "params": {"args": [{"value": "Authorization: Basic " + SECRETS[2]},
                                                           {"value": "http://h/?password=" + SECRETS[1]},
                                                           {"o": [{"k": "password", "v": {"value": SECRETS[1]}}]}]}}),
    ("<", {"method": "Page.bindingCalled", "params": {"payload": json.dumps({"password": SECRETS[1], "kept": "kept-payload"}),
                                                      "text": 'sent {"username": "%s"}' % SECRETS[0],
                                                      "headers": [{"name": "Set-Cookie", "value": "id=" + SECRETS[2]}]}}),
    (">", {"id": 3, "method": "Network.fulfillInterceptedRequest", "params": {"base64body": SECRETS[2]}}),
]


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setenv("OFFICIAL_LOG", str(tmp_path / "tests__async__test_x.jsonl"))
    plugin_trace.pytest_runtest_logstart("tests/async/test_x.py::test_a[b:c]", None)
    for way, message in MESSAGES:
        plugin_trace.keep(way, json.dumps(message).encode() if way == "<" else message)
    plugin_trace.keep("<", b'{"password": "' + SECRETS[1].encode() + b'"' + b" " * plugin_trace.LARGEST + b"}")
    plugin_trace.keep("<", b"not json " + SECRETS[1].encode())
    return tmp_path


def report(failed):
    return SimpleNamespace(failed=failed, nodeid="tests/async/test_x.py::test_a[b:c]")


def test_a_failed_test_writes_its_messages_without_the_credentials(log):
    plugin_trace.pytest_runtest_logreport(report(True))
    (trace,) = log.glob("*.trace")
    assert not set('<>:"|*?') & set(trace.name)
    text = trace.read_text(encoding="utf-8")
    assert [secret for secret in SECRETS if secret in text] == []
    for kept in ("Browser.setBrowserProxy", "8080", "kept-path", "kept-accept", "Runtime.console", "kept-payload"):
        assert kept in text
    assert len(text.splitlines()) == len(MESSAGES) + 2


def test_a_failure_that_is_listed_writes_nothing(log, monkeypatch):
    monkeypatch.setattr(plugin_trace, "listed", lambda: frozenset({"tests.async.test_x::test_a[b:c]"}))
    plugin_trace.pytest_runtest_logreport(report(True))
    assert list(log.glob("*.trace")) == []


def test_the_listed_tests_are_those_of_this_system():
    system = "windows" if sys.platform == "win32" else "linux"
    differences = plugin_trace.judge.read_differences((plugin_trace.judge.HERE / "differences.tsv").read_text(encoding="utf-8"))
    assert plugin_trace.listed() == {test for name, test in differences if name == system} != frozenset()


def test_a_test_that_passes_writes_nothing(log):
    plugin_trace.pytest_runtest_logreport(report(False))
    assert list(log.glob("*.trace")) == []


def test_a_test_starts_with_an_empty_ring(log):
    plugin_trace.pytest_runtest_logstart("tests/async/test_x.py::test_next", None)
    plugin_trace.pytest_runtest_logreport(report(True))
    (trace,) = log.glob("*.trace")
    assert trace.read_text(encoding="utf-8") == ""
