"""E2E: the hosts file of the machine (drivers\\etc\\hosts, /etc/hosts) counts where no proxy resolves the name, as in a retail Firefox,
and never for a name a proxy resolves.

WHY. Firefox reads that file at start-up (`network.trr.exclude-etc-hosts`, default true in Mozilla's build) and keeps the names it holds
out of the DoH and out of the platform's HTTPS query. Without a proxy the engine does the same as the retail: the address comes from the
file and no HTTPS question is asked for the name (a page reads the difference in the time of the load and, on a network that answers the
HTTPS question, in what it loads). With a proxy the machine's file must count for nothing: the name is the proxy's to resolve, so it
leaves by the proxy and the machine's resolver is never asked for it. Whether the file counts is decided per lookup, by the mode of that
lookup, so a context with no proxy and a context with one, open together, each get their own answer for the same name.

The file name says "never read": the rows of ci/required-suites.json hold it, and it stays.

HOW IT IS SEEN. The test writes a name into the hosts file of the runner (root or an administrator is needed, and a runner that cannot is
a failure, never a skip) and puts the file back as it was. The browser is launched with MOZ_LOG=sync,nsHostResolver:5: it writes "Reading
hosts file at <path>" when it reads the file, "NativeLookup host:<name> af:<n>" for every question to the machine's resolver, and, on the
thread that asks the platform for an HTTPS record, "... Calling getaddrinfo for host [<name>]" followed by "byType on DNS thread". The
control that the HTTPS question can be seen at all is a name that is not in the file, in the session with no proxy.

Red on an engine whose default is `network.trr.exclude-etc-hosts` false: the file is not read, and without a proxy the platform is asked
for the HTTPS record of the name.
"""
from __future__ import annotations

import contextlib
import glob
import os
import re
import subprocess
import sys

import pytest
from invisible_playwright._pw._impl._errors import Error as PlaywrightError

import _doh_servers as ds
from _doh_servers import QTYPE_A
from test_doh_through_the_proxy_e2e import (  # noqa: F401  (the hermetic session is autouse and imported by name; the
    # other fixtures of the DoH e2e are in conftest.py)
    _hermetic_session, _launch, _page_in, _text, _why)

pytestmark = pytest.mark.e2e

#: The name the test writes into the hosts file, with the loopback where the page server is.
NAME = "hosts-file-name.test"
#: A name that is in no hosts file and that no resolver knows: the control of the HTTPS question.
OTHER = "not-in-the-hosts-file.test"
_HOSTS = (os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers", "etc", "hosts")
          if sys.platform == "win32" else "/etc/hosts")
_LINE = re.compile(r"\[(?P<thread>[^\]]+: [^\]]+)\]: \w/nsHostResolver (?P<text>.*)$")
_GETADDRINFO = re.compile(r"Calling getaddrinfo for host \[(?P<host>[^\]]+)\]")


def _write_the_hosts_file(data):
    if sys.platform == "win32":
        with open(_HOSTS, "wb") as f:
            f.write(data)
    else:
        subprocess.run(["sudo", "-n", "tee", _HOSTS], input=data, stdout=subprocess.DEVNULL, check=True)


@pytest.fixture
def name_in_the_hosts_file():
    """``NAME`` at 127.0.0.1 in the hosts file of this machine for the length of the test; the file is then exactly what it was."""
    with open(_HOSTS, "rb") as f:
        before = f.read()
    try:
        _write_the_hosts_file(before + ("%s127.0.0.1 %s%s" % (os.linesep, NAME, os.linesep)).encode())
        yield NAME
    finally:
        _write_the_hosts_file(before)


@pytest.fixture
def moz_log(tmp_path, monkeypatch):
    directory = tmp_path / "moz"
    directory.mkdir()
    monkeypatch.setenv("MOZ_LOG", "sync,nsHostResolver:5")
    monkeypatch.setenv("MOZ_LOG_FILE", str(directory / "moz-%PID.log"))
    return directory


def _lines(directory):
    """Every line of every log, file by file (one file per process)."""
    for path in sorted(glob.glob(os.path.join(str(directory), "moz-*.log*"))):
        with open(path, "rb") as f:
            for line in f:
                yield path, line.decode("utf-8", "replace").rstrip()


def _is_about(host, name):
    """``host`` is ``name``, or the port-prefixed name of its HTTPS record."""
    return host == name or host.endswith("._https." + name)


def _file_was_read(directory):
    return any("Reading hosts file at" in line for _, line in _lines(directory))


def _native(directory, name):
    """The questions to the machine's resolver for the name, of any type."""
    return [line for _, line in _lines(directory)
            if "NativeLookup host:" in line and _is_about(line.split("NativeLookup host:", 1)[1].split()[0], name)]


def _https_queries(directory, name):
    """The HTTPS records the platform was asked for: a getaddrinfo of the name followed, on the same thread, by the by-type branch."""
    asked, found = {}, []
    for path, line in _lines(directory):
        match = _LINE.search(line)
        if match is None:
            continue
        thread, text = (path, match.group("thread")), match.group("text")
        start = _GETADDRINFO.search(text)
        if start is not None:
            asked[thread] = start.group("host")
            continue
        host = asked.pop(thread, None)
        if "byType on DNS thread" in text and host is not None and _is_about(host, name):
            found.append(host)
    return found


def _resolver_report(directory, name):
    rows = [line for _, line in _lines(directory) if name in line or "hosts file" in line]
    return "\n  " + "\n  ".join(rows[:60] or ["(no line of the log names it)"])


@contextlib.contextmanager
def _session(binary, proxy, directory):
    """A browser whose hosts file read has happened (or, on an engine that does not read it, would have by now)."""
    with _launch(binary, proxy) as browser:
        ds.wait_until(lambda: _file_was_read(directory), 10)
        yield browser


def _load(page, url):
    page.goto(url, wait_until="load", timeout=30000)
    return _text(page)


def test_without_a_proxy_the_name_is_answered_from_the_hosts_file(firefox_binary, doh, pages, name_in_the_hosts_file, moz_log):
    with _session(firefox_binary, None, moz_log) as browser:
        context, page = _page_in(browser)
        text = _load(page, pages.url(NAME))
        with pytest.raises(PlaywrightError):
            _load(page, pages.url(OTHER))
        control = ds.wait_until(lambda: _https_queries(moz_log, OTHER), 30)
        context.close()

    report = _resolver_report(moz_log, NAME)
    assert _file_was_read(moz_log), "the browser did not read the hosts file, which a retail Firefox does" + report
    assert "HOST=%s:%d" % (NAME, pages.port) in text, "the page was not reached at the address of the hosts file: %r" % text + report
    assert control, "the control failed: no HTTPS question to the platform was seen for a name that is not in the file" + _resolver_report(moz_log, OTHER)
    assert _native(moz_log, NAME), "the name was never asked to the machine's resolver" + report
    assert _https_queries(moz_log, NAME) == [], "an HTTPS question was asked for a name of the hosts file, which a retail Firefox does not do" + report
    assert doh.queries_for(NAME) == [], "a session with no proxy asked the DoH" + _why(doh)


def test_behind_a_proxy_the_name_of_the_hosts_file_goes_to_the_proxy(firefox_binary, doh, pages, gateway,
                                                                     name_in_the_hosts_file, moz_log):
    doh.names[NAME] = "127.0.0.1"
    gw = gateway("gw")
    with _session(firefox_binary, gw.proxy, moz_log) as browser:
        context, page = _page_in(browser)
        text = _load(page, pages.url(NAME))
        context.close()

    report = _resolver_report(moz_log, NAME) + _why(doh, gw)
    assert _file_was_read(moz_log), "the browser did not read the hosts file, so this test proves nothing about a name in it" + report
    assert "HOST=%s:%d" % (NAME, pages.port) in text, "the page did not load through the proxy: %r" % text + report
    assert _native(moz_log, NAME) == [], "the machine's resolver was asked for a name the proxy resolves" + report
    assert doh.vias_of(NAME, QTYPE_A) == {"gw"}, "the name did not reach the proxy" + report
    assert ds.page_target(gw, doh, NAME, pages.port) in gw.connects, "the page was not reached through the proxy" + report


def test_a_context_with_a_proxy_beside_a_direct_one_each_resolves_the_same_name_its_own_way(
        firefox_binary, doh, pages, gateway, name_in_the_hosts_file, moz_log):
    doh.names[NAME] = "127.0.0.1"
    gw = gateway("gw")
    with _session(firefox_binary, None, moz_log) as browser:
        direct_context, direct = _page_in(browser)
        proxied_context, proxied = _page_in(browser, proxy=gw.proxy)
        direct_text = _load(direct, pages.url(NAME))
        direct_native = _native(moz_log, NAME)
        direct_asked_the_doh = list(doh.queries_for(NAME))
        proxied_text = _load(proxied, pages.url(NAME))
        both_native = _native(moz_log, NAME)
        direct_context.close()
        proxied_context.close()

    report = _resolver_report(moz_log, NAME) + _why(doh, gw)
    assert _file_was_read(moz_log), "the browser did not read the hosts file" + report
    assert "HOST=%s:%d" % (NAME, pages.port) in direct_text and "HOST=%s:%d" % (NAME, pages.port) in proxied_text, (direct_text, proxied_text)
    assert direct_native and direct_asked_the_doh == [], "the context with no proxy did not resolve the name on the machine" + report
    assert _https_queries(moz_log, NAME) == [], "an HTTPS question was asked to the platform for a name of the hosts file" + report
    assert both_native == direct_native, "the context with a proxy asked the machine's resolver for the name" + report
    assert doh.vias_of(NAME, QTYPE_A) == {"gw"}, "the name of the context with a proxy did not reach its proxy" + report
    assert ds.page_target(gw, doh, NAME, pages.port) in gw.connects, "the context with a proxy did not reach the page through it" + report
