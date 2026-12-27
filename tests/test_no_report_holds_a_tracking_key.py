"""The tests of the tracking hold a laboratory key, and the log and the junit file of a run of a public repository are public.

The root conftest rewrites each report (``invisible_core.testing.hidden_keys``) and the fake server never keeps the header that
carries the key, so no red test of this suite can show one.
"""
from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import os
import subprocess
import sys
from urllib.parse import urlsplit

import pytest

from _tracking_server import TrackingServer

pytestmark = pytest.mark.unit

#: Of the shape of a key, and opening nothing.
FAKE = "tk1." + "A" * 60 + "." + "b" * 86

#: Three failures that show a key: a dataclass that holds the header (and a print), a value computed from the key inside the
#: assert, and two keys compared.
_RED = '''
import dataclasses
import hashlib

KEY = "tk1." + "A" * 60 + "." + "b" * 86


@dataclasses.dataclass
class Diary:
    headers: dict


def test_the_repr_of_what_holds_the_header_and_a_print():
    print("sent with " + KEY)
    assert not Diary({"authorization": "Bearer " + KEY})


def test_a_value_computed_from_the_key_inside_the_assert():
    assert hashlib.sha256(KEY.encode("ascii")).hexdigest() == ""


def test_two_keys_compared():
    assert KEY == KEY[:-1] + "c"
'''


def test_the_suite_hides_the_keys_of_its_reports(request):
    from invisible_core.testing import hidden_keys

    hooks = request.config.pluginmanager.hook.pytest_runtest_makereport.get_hookimpls()
    assert hidden_keys.pytest_no_key_in_a_report in [hook.function for hook in hooks]


@pytest.mark.parametrize("verbosity", ["-v", "-q"])
def test_no_report_and_no_junit_file_of_a_red_run_holds_a_key(tmp_path, verbosity):
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    # The hook enters as in tests/conftest.py, by its name in a conftest.
    (tmp_path / "conftest.py").write_text(
        "from invisible_core.testing.hidden_keys import pytest_no_key_in_a_report  # noqa: F401\n", encoding="utf-8")
    (tmp_path / "test_red.py").write_text(_RED, encoding="utf-8")
    env = {name: value for name, value in os.environ.items() if name not in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS")}
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "no:randomly", verbosity, "--tb=short", "-rfEs",
         "--junitxml=report.xml", "test_red.py"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=120)
    assert ran.returncode == 1 and "3 failed" in ran.stdout, ran.stdout[-2000:] + ran.stderr[-2000:]
    junit = (tmp_path / "report.xml").read_text(encoding="utf-8")
    for written, said in ((ran.stdout + ran.stderr, "<hidden>"), (junit, "&lt;hidden&gt;")):
        assert "A" * 40 not in written, "no key"
        assert "b" * 40 not in written, "no signature, with its tk1. or without"
        assert "tk1." + said in written


def test_the_fake_server_never_keeps_the_text_of_a_key():
    body = gzip.compress((json.dumps({"session": "one", "key_sha256": hashlib.sha256(FAKE.encode("ascii")).hexdigest()})
                          + "\n").encode("utf-8"))
    with TrackingServer() as server:
        connection = http.client.HTTPConnection("127.0.0.1", urlsplit(server.url).port, timeout=30)
        try:
            connection.request("POST", "/v1/diary", body, {
                "Authorization": "Bearer " + FAKE, "Content-Type": "application/gzip",
                "X-Body-SHA256": hashlib.sha256(body).hexdigest(), "X-Prev-SHA256": "0" * 64})
            status = connection.getresponse().status
        finally:
            connection.close()
    assert status == 200 and server.refused == [] and len(server.diaries) == 1, (status, server.refused)
    assert server.diaries[0].headers["authorization"] == "Bearer tk1.<held back>"
    assert "A" * 40 not in repr(server.diaries), "the text of a key is in what a test reads"
