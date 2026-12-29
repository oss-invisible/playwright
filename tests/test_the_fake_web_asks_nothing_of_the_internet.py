"""The fake web is offline: its servers listen on the loopback, and no page, script or declaration of tests/fakeweb names a host of the internet.

A fake web that fetched one font, one script or one image from a real host would make the verdict "the same outcome as stock" depend on a third party
(the host is down, slow or blocked: red for no fault of the product) and would send a request out of the runner. What this holds, reading the files as text:

* every ``http(s)://`` written in tests/fakeweb (pages, scripts, the declaration of what stock does) is the loopback, ``localhost``, or the XML namespace of SVG
  (an identifier, never fetched);
* the servers of the two sites listen on ``127.0.0.1`` unless the caller says otherwise (a container is the caller that does);
* the e2e tests of the fake web are in a row of ci/required-suites.json that runs on both systems, so the candidate cannot leave them out. The same row
  carries the sizes of a request against stock, which needs Playwright's Firefox as the others; every file of the row stays on the loopback (or on a
  `.test` name, which no resolver of the internet answers).

Known-bad inputs: a page that loads a script from a real host, a script that fetches a real URL, a server that listens on all interfaces by default.
"""
from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]
FAKEWEB = ROOT / "tests" / "fakeweb"

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "www.w3.org"}      # www.w3.org: the namespace of SVG, an identifier


def foreign_hosts(text):
    return sorted({m.group(1) for m in re.finditer(r"https?://([A-Za-z0-9._-]+)", text) if m.group(1).lower() not in ALLOWED_HOSTS})


def listens_on_all_interfaces_by_default(start):
    default = inspect.signature(start).parameters["bind"].default
    return default not in ("127.0.0.1", "localhost")


def test_a_page_that_names_a_real_host_is_caught():
    assert foreign_hosts('<script src="https://cdn.example.com/a.js"></script>') == ["cdn.example.com"]
    assert foreign_hosts("fetch('http://example.org/x')") == ["example.org"]
    assert foreign_hosts('<svg xmlns="http://www.w3.org/2000/svg"></svg> fetch("http://127.0.0.1:8311/x")') == []


def test_a_server_that_listens_on_all_interfaces_by_default_is_caught():
    def start(ports=(0, 0), bind="0.0.0.0"):
        return None

    assert listens_on_all_interfaces_by_default(start)


def test_no_file_of_the_fake_web_names_a_host_of_the_internet():
    problems = {}
    for path in sorted(FAKEWEB.iterdir()):
        if path.suffix in (".py", ".json", ".md"):
            hosts = foreign_hosts(path.read_text(encoding="utf-8"))
            if hosts:
                problems[path.name] = hosts
    assert not problems, "files of tests/fakeweb that name a host outside the loopback: %s" % problems


def test_the_servers_of_the_fake_web_listen_on_the_loopback_by_default():
    from fakeweb import journey_site, sites

    assert not listens_on_all_interfaces_by_default(sites.start)
    assert not listens_on_all_interfaces_by_default(journey_site.start)


def files_of_the_fake_web_row():
    """The files `wrapper.e2e.fakeweb` runs, written here once: the test of its job reads them too."""
    wanted = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("test_fakeweb_*_e2e.py"))
    cell = "tests/test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e.py"      # the fake web behind a double of a proxy: the same row, it needs Playwright's Firefox as the others
    sizes = "tests/test_sizes_are_counted_as_on_stock_e2e.py"      # its own server, not a page of the fake web: here for Playwright's Firefox
    frame = "tests/test_a_screencast_shows_the_window_and_not_what_is_under_its_edge_e2e.py"      # its own server too: here for Playwright's Firefox
    asked = "tests/test_what_the_program_asks_arrives_as_with_stock_e2e.py"      # its own server too: here for Playwright's Firefox
    hops = "tests/test_the_hops_of_a_redirect_are_linked_e2e.py"      # its own server too, compares with Playwright's Firefox
    late = "tests/test_a_response_asked_before_it_arrives_ends_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    sheet = "tests/test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    downloads = "tests/test_downloads_after_the_close_answer_as_stock_e2e.py"      # the same: its own server, Playwright's Firefox as the reference
    socket = "tests/test_a_web_socket_is_told_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    referer = "tests/test_a_goto_referer_reaches_the_server_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    mocked = "tests/test_a_mocked_answer_of_another_origin_is_read_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    first = "tests/test_a_new_page_tells_the_errors_and_sockets_of_its_first_lines_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    told = "tests/test_the_events_of_a_request_are_told_in_time_and_in_order_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    blank = "tests/test_a_blank_frame_is_told_once_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    markup = "tests/test_a_page_with_a_frame_of_another_site_in_its_markup_reaches_its_load_e2e.py"      # the same: its own server, Playwright's Firefox
    busy = "tests/test_the_address_of_a_frame_of_another_site_is_told_while_the_page_is_busy_e2e.py"      # the same: its own server, Playwright's Firefox
    popups = "tests/test_a_new_page_gives_the_client_its_first_document_as_on_stock_e2e.py"      # the same: its own server, Playwright's Firefox
    assert len(wanted) == 2
    return sorted(wanted + [cell, sizes, asked, frame, hops, late, sheet, downloads, socket, referer, mocked, first, told, blank, markup, busy, popups])


def test_the_e2e_tests_of_the_fake_web_are_in_a_row_of_the_required_suites_on_both_systems():
    rows = json.loads((ROOT / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    row = next((r for r in rows if r["id"] == "wrapper.e2e.fakeweb"), None)
    assert row is not None, "the suite wrapper.e2e.fakeweb is not in ci/required-suites.json"
    assert sorted(row["os"]) == ["linux", "windows"] and row["marker"] == "e2e" and row["exact"] is True
    assert sorted(row["tests"]) == files_of_the_fake_web_row()


def test_no_e2e_file_of_the_row_names_a_host_of_the_internet_or_listens_on_all_interfaces():
    rows = json.loads((ROOT / "ci" / "required-suites.json").read_text(encoding="utf-8"))
    row = next(r for r in rows if r["id"] == "wrapper.e2e.fakeweb")
    problems = {}
    for name in row["tests"]:
        text = (ROOT / name).read_text(encoding="utf-8")
        found = [h for h in foreign_hosts(text) if not h.endswith(".test")] + re.findall(r"""["']0\.0\.0\.0["']|["']::["']""", text)
        if found:
            problems[name] = found
    assert not problems, "files of the row that leave the loopback: %s" % problems
