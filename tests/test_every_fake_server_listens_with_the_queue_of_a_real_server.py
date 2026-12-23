"""Every fake server the tests run inside the pytest process listens with the queue of a real server, 128, taken from ONE constant.

On Windows a SYN that finds the listen queue full is retried after 250 ms and then after 500 ms, and a SYN that finds it full for about two seconds
(two retries) gets a RST: the connect is REFUSED, where Linux drops the SYN and the next retry finds room. `Socks5TcpOnly` listened with 16: its accept
thread (it shares the GIL with the wrapper's server) fell behind during a burst of about 119 refused CONNECTs, and the browser got
NS_ERROR_PROXY_CONNECTION_REFUSED. The same was true of every fake server that asked for a number of its own (16, 32) or took the 5 of `socketserver`.
`_servers.LocalServer` already had 128 (`test_the_lab_server_queues_every_connection_a_page_opens.py`); this holds the rest, with no browser and no
connection:

* the backlog that each fake server passes to `socket.listen` (recorded for the port the server owns, whatever the family it listens on) is at least 128
  and is the `request_queue_size` of `LocalServer`: the SOCKS proxies, the DoH server, the HTTP proxy, the resolver trap, the witness, the HTTP/3 server's
  TCP side, the wire capture, the page servers of the locale probe, the TURN chain and the `local_https_page` fixture;
* no helper of `tests/` (`_*.py`, `conftest.py`) asks for a queue of its own: a `listen(<number>)`, a `request_queue_size = <number>`, a `socketserver`
  class that leaves the default of 5, or a direct `TCPServer`/`HTTPServer` is named with its line and the fix, so the next fake server cannot be written
  with a small queue again; the scan is proved on small synthetic sources;
* no `test_*.py` calls `listen` with anything but `LISTEN_QUEUE`, nor sets a `request_queue_size` of its own. The servers of the standard library
  that the test files still build (a queue of 5) are counted file by file in a list that only shrinks, so a new one is red.

Known-bad input: `listen(16)`, `listen(32)`, a `ThreadingTCPServer` that leaves the 5 of `socketserver`, a `ThreadingHTTPServer(...)`. The green case is
`listen(LISTEN_QUEUE)` and `LocalServer`.
"""
from __future__ import annotations

import ast
import pathlib
import socket
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

import pytest

import _h3_server
import _locale_probe
import _socks_servers
import _turn_chain
import _wire_capture
from _doh_servers import FakeDoh
from _http_proxy import HttpProxy
from _leaks import ResolverTrap
from _servers import LocalServer
from _socks_servers import Socks5TcpOnly
from _witness import Witness

pytestmark = pytest.mark.unit

THE_RULE = "every fake server of tests/ listens with _servers.LISTEN_QUEUE, the queue of a real server"
TESTS = pathlib.Path(__file__).resolve().parent


# ------------------------------------------------------------------------------------------------------------- what each server asks of the system
#: How each fake server is made: ``build(request)`` returns the port it owns and the function that closes it.
Built = Tuple[int, Callable[[], None]]


def _socks_tcp_only(request) -> Built:
    server = Socks5TcpOnly()
    return server.port, server.close


def _gateway(request) -> Built:
    server = _socks_servers.tcp_only()
    return server.port, server.close


def _doh(request) -> Built:
    server = FakeDoh()
    return server.port, server.close


def _http_proxy(request) -> Built:
    doh = FakeDoh()
    proxy = HttpProxy("proxy", doh)

    def close() -> None:
        proxy.close()
        doh.close()
    return proxy.port, close


def _resolver_trap(request) -> Built:
    trap = ResolverTrap(port=0, rewrite_resolv_conf=False)
    trap.__enter__()
    return trap.port, lambda: trap.__exit__(None, None, None)


def _witness(request) -> Built:
    witness = Witness("127.0.0.1")
    return witness.port, witness.close


def _the_tcp_server_of_the_h3_server(request) -> Built:
    server = _h3_server._TcpServer(("127.0.0.1", 0), _h3_server._TcpHandler)
    return server.server_address[1], server.server_close


def _the_server_of_the_wire_capture(request) -> Built:
    server = _wire_capture._Server(("127.0.0.1", 0), _wire_capture._Handler)
    return server.server_address[1], server.server_close


def _the_locale_probe(request) -> Built:
    server, _url = _locale_probe.serve({})

    def close() -> None:
        _locale_probe.stop(server)
    return server.server_address[1], close


def _the_page_of_the_turn_chain(request) -> Built:
    chain = _turn_chain.Chain(rtt_ms=0, relay_host="127.0.0.1")
    page = _turn_chain.Page(chain)

    def close() -> None:
        page.close()
        page.httpd.server_close()
        chain.close()
    return page.port, close


def _the_fixture_local_https_page(request) -> Built:
    url = request.getfixturevalue("local_https_page")     # the fixture closes its server itself, at the end of this test
    return int(url.rstrip("/").rsplit(":", 1)[1]), lambda: None


CASES = {
    "Socks5TcpOnly": _socks_tcp_only,
    "Gateway (tcp_only)": _gateway,
    "FakeDoh": _doh,
    "HttpProxy": _http_proxy,
    "ResolverTrap (TCP)": _resolver_trap,
    "Witness (TCP)": _witness,
    "h3 server (TCP side)": _the_tcp_server_of_the_h3_server,
    "wire capture server": _the_server_of_the_wire_capture,
    "locale probe page server": _the_locale_probe,
    "turn chain page server": _the_page_of_the_turn_chain,
    "local_https_page fixture": _the_fixture_local_https_page,
}


@pytest.mark.parametrize("name", list(CASES))
def test_every_fake_server_listens_with_the_queue_of_a_real_server(name, request, monkeypatch, tmp_path):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    calls: List[Tuple[Optional[int], Optional[int]]] = []
    original = socket.socket.listen

    def recording_listen(self, *args, **kwargs):
        backlog = args[0] if args else kwargs.get("backlog")
        try:
            port = self.getsockname()[1]
        except OSError:
            port = None
        calls.append((port, backlog))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "listen", recording_listen)
    port, close = CASES[name](request)
    try:
        backlogs = [backlog for owner, backlog in calls if owner == port]
        assert backlogs, "%s listened on no port it owns (port %s; every call seen: %s)" % (name, port, calls)
        for backlog in backlogs:
            assert backlog is not None and backlog >= 128 and backlog == LocalServer.request_queue_size, (
                "%s listens with a backlog of %s (every backlog it passed: %s), not %d: listen with _servers.LISTEN_QUEUE"
                % (name, backlog, backlogs, LocalServer.request_queue_size))
    finally:
        close()


# ------------------------------------------------------------------------------------------------------------------------- the scan of the helpers
_SERVER_CLASSES = ("TCPServer", "ThreadingTCPServer", "HTTPServer", "ThreadingHTTPServer")


class Finding(NamedTuple):
    line: int
    what: str
    text: str
    fix: str


def _is_the_queue(node: Optional[ast.AST]) -> bool:
    return (isinstance(node, ast.Name) and node.id == "LISTEN_QUEUE") or (isinstance(node, ast.Attribute) and node.attr == "LISTEN_QUEUE")


def _name_of(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return ""


def _sets_the_queue(cls: ast.ClassDef) -> bool:
    for statement in cls.body:
        if isinstance(statement, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "request_queue_size" for t in statement.targets):
            return _is_the_queue(statement.value)
        if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.target.id == "request_queue_size":
            return _is_the_queue(statement.value)
    return False


def scan(source: str) -> List[Finding]:
    """Every place of ``source`` where a fake server asks for a queue of its own, in the order of the lines."""
    findings: List[Finding] = []
    lines = source.splitlines()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute) and node.func.attr == "listen" and len(node.args) + len(node.keywords) <= 1 \
                    and all(k.arg == "backlog" for k in node.keywords):
                argument = node.args[0] if node.args else (node.keywords[0].value if node.keywords else None)
                if not _is_the_queue(argument):
                    findings.append(Finding(node.lineno, "a listen with a number of its own" if argument is not None else "a listen with the default queue",
                                            ast.get_source_segment(source, node) or "", "listen(LISTEN_QUEUE), from _servers"))
            if _name_of(node.func) in _SERVER_CLASSES:
                findings.append(Finding(node.lineno, "a server of the standard library made directly (its listen queue is 5)",
                                        ast.get_source_segment(source, node) or "", "make a _servers.LocalServer, which listens with LISTEN_QUEUE"))
        elif isinstance(node, ast.ClassDef):
            has_a_number = False
            for statement in node.body:
                targets = []
                if isinstance(statement, ast.Assign):
                    targets, value = statement.targets, statement.value
                elif isinstance(statement, ast.AnnAssign):
                    targets, value = [statement.target], statement.value
                if any(isinstance(t, ast.Name) and t.id == "request_queue_size" for t in targets) and not _is_the_queue(value):
                    has_a_number = True
                    findings.append(Finding(statement.lineno, "a request_queue_size of its own", lines[statement.lineno - 1].strip(),
                                            "request_queue_size = LISTEN_QUEUE, from _servers"))
            if any(_name_of(base).endswith(("TCPServer", "HTTPServer")) for base in node.bases) and not has_a_number and not _sets_the_queue(node):
                findings.append(Finding(node.lineno, "a socketserver class that keeps the default queue of 5", lines[node.lineno - 1].strip(),
                                        "request_queue_size = LISTEN_QUEUE in the class body, from _servers"))
    return sorted(findings, key=lambda f: (f.line, f.what))


def _helper_files() -> List[pathlib.Path]:
    return sorted(TESTS.glob("_*.py")) + [TESTS / "conftest.py"]


def _positives(source: str) -> int:
    return sum(1 for n in ast.walk(ast.parse(source))
               if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "listen" and len(n.args) == 1 and _is_the_queue(n.args[0]))


#: Debt, by file: the exact source text of each finding the scan makes TODAY in files that are not changed here. The dual-stack lab and the lab proxy
#: take LISTEN_QUEUE in their own change; this list only shrinks (a text that is no longer found is red).
DEBT_REASON = "debt: the dual-stack lab and the lab proxy take LISTEN_QUEUE in their own change; this list only shrinks"
DEBT: Dict[str, List[str]] = {
    "_dualstack_dns.py": ["tcp.listen(16)"],
    "_dualstack_echo.py": ["class EchoServer(HTTPServer):"],
    "_dualstack_proxies.py": ["listener.listen(128)"],
    "_dualstack_services.py": ["sock.listen(64)"],
    "_proxy_lab.py": ["self._listener.listen(128)"],
}


def test_no_fake_server_of_the_helpers_listens_with_a_number_of_its_own():
    files = _helper_files()
    assert len(files) > 20 and TESTS / "_servers.py" in files and TESTS / "conftest.py" in files, files
    problems: List[str] = []
    positives = 0
    for path in files:
        source = path.read_text(encoding="utf-8")
        positives += _positives(source)
        owed = list(DEBT.get(path.name, []))
        for finding in scan(source):
            if finding.text in owed:
                owed.remove(finding.text)
                continue
            problems.append("%s:%d: %s (%s): %s" % (path.name, finding.line, finding.what, finding.text, finding.fix))
        for text in owed:
            problems.append("%s: the exception `%s` is no longer found (%s): remove it from the list" % (path.name, text, DEBT_REASON))
    for name in DEBT:
        if not (TESTS / name).exists():
            problems.append("%s: the exception names a file that does not exist: remove it from the list" % name)
    assert not problems, "\n".join(problems) + "\n" + THE_RULE
    assert positives >= 1, "the scan found no listen(LISTEN_QUEUE) in the helpers: it reads nothing it should read (%s)" % THE_RULE


#: Debt of the test files: how many servers of the standard library (a queue of 5) each one builds TODAY. A count that grows, or that shrinks
#: without this list shrinking with it, is red. A `listen` or a `request_queue_size` of its own is never owed.
TEST_FILE_SERVERS_DEBT: Dict[str, int] = {
    "test_a_click_that_closes_its_page_e2e.py": 1,
    "test_a_click_waits_for_the_navigation_it_plans_e2e.py": 1,
    "test_a_context_route_leaves_the_cache_on_e2e.py": 1,
    "test_a_goto_to_a_response_with_no_document_ends_e2e.py": 1,
    "test_a_launch_without_a_session_gets_one_e2e.py": 1,
    "test_a_navigation_that_moved_is_told_by_the_engine_e2e.py": 1,
    "test_a_page_cannot_probe_the_juggler_e2e.py": 1,
    "test_a_page_over_ipv6_gathers_on_a_machine_declared_without_it_e2e.py": 1,
    "test_a_page_that_moves_on_e2e.py": 1,
    "test_a_port_number_is_held_until_it_is_used.py": 1,
    "test_a_request_says_what_it_is_e2e.py": 1,
    "test_a_tiny_download_on_a_served_browser_is_saved_e2e.py": 1,
    "test_ab_network.py": 1,
    "test_an_isolated_page_and_the_next_e2e.py": 1,
    "test_bypass_csp_e2e.py": 1,
    "test_canvas_reads_as_drawn.py": 1,
    "test_ci_host_gate_ab.py": 1,
    "test_context_locale_e2e.py": 1,
    "test_cross_origin_iframe.py": 2,
    "test_download_is_intercepted_e2e.py": 2,
    "test_expose_binding_e2e.py": 1,
    "test_fission_iframe_crash_e2e.py": 1,
    "test_frames_outlive_the_back_forward_cache_e2e.py": 1,
    "test_geolocation_reads_nothing_of_the_host_windows_e2e.py": 1,
    "test_goto_and_every_way_it_is_stopped_e2e.py": 1,
    "test_goto_networkidle_after_spa_e2e.py": 1,
    "test_goto_script_redirect_e2e.py": 1,
    "test_long_session_e2e.py": 1,
    "test_mouse_events_keep_their_values_e2e.py": 1,
    "test_navigation_response.py": 1,
    "test_nested_frame_actions.py": 1,
    "test_networkidle_reaches_the_client_e2e.py": 1,
    "test_nothing_of_a_context_leaves_the_windows_and_the_ocsp_e2e.py": 1,
    "test_oop_frame_element.py": 1,
    "test_oop_frame_geometry.py": 1,
    "test_page_number_follows_the_call.py": 1,
    "test_popup_destinations_e2e.py": 1,
    "test_popup_pages.py": 1,
    "test_popups_reach_the_client_e2e.py": 1,
    "test_requestless_navigation.py": 1,
    "test_route_abort_code.py": 1,
    "test_route_e2e.py": 1,
    "test_route_post_data_e2e.py": 1,
    "test_route_sends_a_navigation_elsewhere_e2e.py": 1,
    "test_route_superseded_e2e.py": 1,
    "test_same_document_goto_e2e.py": 1,
    "test_same_document_navigation.py": 1,
    "test_scroll_only_if_needed_e2e.py": 1,
    "test_service_workers_blocked.py": 1,
    "test_set_offline_e2e.py": 1,
    "test_software_compositing_is_declared_e2e.py": 1,
    "test_the_callers_code_runs_once_e2e.py": 1,
    "test_the_device_enumeration_takes_the_declared_time_e2e.py": 2,
    "test_the_favicon_stays_out_of_sight_e2e.py": 1,
    "test_the_host_fontconfig_rules_do_not_reach_the_text_pixels_linux_e2e.py": 1,
    "test_the_http_proxy_helper_asks_for_credentials.py": 1,
    "test_the_shutdown_ping_leaves_by_the_background_task_e2e.py": 1,
    "test_turn_over_tcp_is_tried_for_real_e2e.py": 1,
    "test_ua_widget_not_selectable.py": 1,
}


def test_no_test_file_listens_with_a_number_of_its_own():
    files = sorted(TESTS.glob("test_*.py"))
    assert len(files) > 100 and pathlib.Path(__file__).resolve() in files, len(files)
    problems: List[str] = []
    positives = 0
    for path in files:
        source = path.read_text(encoding="utf-8")
        positives += _positives(source)
        servers = []
        for finding in scan(source):
            if finding.what.startswith(("a listen", "a request_queue_size")):
                problems.append("%s:%d: %s (%s): %s" % (path.name, finding.line, finding.what, finding.text, finding.fix))
            else:
                servers.append(finding)
        owed = TEST_FILE_SERVERS_DEBT.get(path.name, 0)
        if len(servers) != owed:
            problems.append("%s: %d servers that keep the queue of 5, the list says %d (lines %s): make a _servers.LocalServer, or shrink the list"
                            % (path.name, len(servers), owed, [f.line for f in servers]))
    for name in TEST_FILE_SERVERS_DEBT:
        if not (TESTS / name).exists():
            problems.append("%s: the exception names a file that does not exist: remove it from the list" % name)
    assert not problems, "\n".join(problems) + "\n" + THE_RULE
    assert positives >= 1, "the scan found no listen(LISTEN_QUEUE) in the test files: it reads nothing it should read (%s)" % THE_RULE


# -------------------------------------------------------------------------------------------------------------- the scan, on small sources of its own
#: Known-bad sources and the line the scan must name; known-good sources it must leave alone.
BAD = [
    ("import socket\ns = socket.socket()\ns.listen(16)\n", 3),
    ("s = make()\ns.listen()\n", 2),
    ("s.listen(backlog=5)\n", 1),
    ("class S(socketserver.ThreadingTCPServer):\n    request_queue_size = 5\n", 2),
    ("import socketserver\n\nclass S(socketserver.ThreadingTCPServer): pass\n", 3),
    ("class S(HTTPServer):\n    allow_reuse_address = True\n", 1),
    ("server = ThreadingHTTPServer((\"127.0.0.1\", 0), H)\n", 1),
    ("server = http.server.HTTPServer((\"127.0.0.1\", 0), H)\n", 1),
]
GOOD = [
    "s.listen(LISTEN_QUEUE)\n",
    "s.listen(_servers.LISTEN_QUEUE)\n",
    "class S(socketserver.ThreadingTCPServer):\n    request_queue_size = LISTEN_QUEUE\n",
    "server = LocalServer((\"127.0.0.1\", 0), H)\n",
    "class S(LocalServer):\n    pass\n",
    "watch.listen(page, \"x\")\n",     # two arguments: not a socket
]


def test_the_scan_names_every_form_of_a_queue_of_its_own():
    for source, line in BAD:
        found = scan(source)
        assert [f.line for f in found] == [line], "the scan should name line %d, and only it, in:\n%s\nit named: %s" % (line, source, found)
    for source in GOOD:
        assert scan(source) == [], "the scan named a server that listens with the queue of a real server, in:\n%s" % source
