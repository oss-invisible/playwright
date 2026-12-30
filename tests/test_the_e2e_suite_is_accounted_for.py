"""Every e2e test of the wrapper is in exactly one row of the whole-e2e suite on each system, or is a named exclusion with its reason: nothing falls between.

The candidate's gate runs the e2e of the wrapper on the engine under test as rows of ``ci/required-suites.json``: ``wrapper.e2e.suite.linux.1`` to ``.N`` on Linux,
``wrapper.e2e.suite.windows.1`` to ``.N`` on Windows (N from the plan), and ``wrapper.e2e.suite.windows.control_a`` (the keyboard shortcut, alone on its own runner). The judge takes
files and node ids only, and a skipped test is red, so the partition is a list written by ``scripts/plan_e2e_parts.py`` (a new file is added by hand
to a row until the next measure) and this test is what keeps it whole. With no browser, from the
collection of ``-m e2e``:

* every collected test is covered by exactly ONE row of each system (a file entry covers all its tests, a node entry covers the parameters of that test), unless it
  is excluded on that system, and an excluded test is covered by NO row: a file entry that would hold an excluded test is refused, its tests go by name;
* every entry of a row is a file or a ``file::test`` of ``tests/`` that has a collected test, the entries are sorted and unique, and the minimum of the row
  is the number of tests it covers (the judge's rows are exact: a test added to a file moves the count here, by hand);
* the exclusions are a named list, each with the system it holds for and the reason, and the list cannot grow without its count: the tests of the rows of
  ``wrapper.e2e.udp.exit`` and ``wrapper.e2e.udp.sandbox`` (root, user namespaces: their own rows), the file of Linux that has no Windows counterpart, and the tests
  that skip on a system (a skip is red in the verdict, so a test that is for one system is not collected on the other: its row says so);
* the Control+A row is that one file, which is also in a row of each system's partition.
* the parts are the plan of ``scripts/plan_e2e_parts.py`` on the measured seconds (``tests/gates/e2e_run_seconds.json``): the same groups of files, as many as it
  says, none above its limit (a part is over the target only when one of its files alone is), the part that also runs a step of its own
  (``EXTRA_STEPS``: the step of e2e.yml bound to that part number writes that junit, and no other junit is written by a step of those jobs) under its number, and the
  ``part`` list of the jobs `e2e-linux` and `e2e-windows` of ``.github/workflows/e2e.yml`` is the numbering of the rows.
* the jobs `e2e-dualstack-linux` and `e2e-dualstack-windows` of ``.github/workflows/e2e.yml`` run the parts that the rows `wrapper.e2e.dualstack.<system>.1..n` of
  the registry number, and write the number of parts in no step (a step counts the rows). Windows runs one part in a job (`part: [1..n]`); Linux runs as many parts in a job as it
  has lab prefixes (`DUALSTACK_PREFIXES`, each valid and none twice) in a `pair: [1..n]` list, the parts of a pair never meeting the parts of another, and the junits of the parts of
  a row make its `min_tests`.

The files of the round after the publication (``tests/_post_publication.py``) are not collected by ``-m e2e`` and are in no row.

Known-bad inputs: a new test that no row names, a test in two rows, an excluded test named by a file entry, an exclusion added without the count or without a
reason or that matches nothing, a row that names a file with no collected test, a node entry with a parameter, a folder or an option, entries that are not sorted,
a minimum that is not the count, a Control+A row that is not that file. The green case is the state of the repository.
"""
from __future__ import annotations

import collections
import functools
import json
import math
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ROOT / "ci" / "required-suites.json"
sys.path.insert(0, str(ROOT / "scripts"))
import ci_verdict  # noqa: E402  (the loader of the rows: min_tests is the list plus its fragments)
import _one_collection  # noqa: E402
import plan_e2e_parts  # noqa: E402
MARKER = "e2e"

PARTITION = {system: [r["id"] for r in plan_e2e_parts.part_rows(ci_verdict.effective_rows(REQUIRED), system)] for system in plan_e2e_parts.SYSTEMS}
CONTROL_A_ROW = "wrapper.e2e.suite.windows.control_a"
CONTROL_A_FILE = "tests/test_control_a_selects_all_in_a_field_e2e.py"

_BOTH = ("linux", "windows")
#: What no row of the suite runs, by file or by ``file::test`` (every parameter of the test), the systems it holds for, and why. The skip reasons are the ones the
#: junit of run 44942540063 carries.
EXCLUDED = {
    "tests/test_a_new_page_takes_the_focus_as_on_retail_e2e.py::test_retail_after_a_close":
        (("linux",), "the reference of a close is retail Firefox on Windows: the rows of Windows run it; a stock Firefox on Linux under an Xvfb with no window manager is not that reference and is red in two of its three cases (run 51428762047)"),
    "tests/test_a_screencast_shows_the_window_and_not_what_is_under_its_edge_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the frame of our screencast against that of Playwright's own Firefox, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_what_the_program_asks_arrives_as_with_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: what the program asks, on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_response_asked_before_it_arrives_ends_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_hops_of_a_redirect_are_linked_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_moving_or_resizing_a_maximized_window_reads_as_retail_e2e.py::test_moving_or_resizing_a_maximized_window_reads_as_retail":
        (("linux",), "the reference is retail Firefox on Windows: the rows of Windows run it"),
    "tests/test_the_release_of_a_click_leaves_the_popup_as_on_retail_e2e.py":
        (("linux",), "the reference of the click is retail Firefox on Windows: the rows of Windows run it; a stock Firefox on Linux under an Xvfb with no window manager gives the popup it opens no focus (run 51486927515)"),
    "tests/test_a_sheet_from_the_memory_cache_is_told_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same two pages on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_web_socket_is_told_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_new_page_tells_the_errors_and_sockets_of_its_first_lines_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same document on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_events_of_a_request_are_told_in_time_and_in_order_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_blank_frame_is_told_once_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same page on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_page_with_a_frame_of_another_site_in_its_markup_reaches_its_load_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same page on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_address_of_a_frame_of_another_site_is_told_while_the_page_is_busy_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same page on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_new_page_gives_the_client_its_first_document_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same gestures on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_goto_referer_reaches_the_server_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_mocked_answer_of_another_origin_is_read_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_install_lab_download_e2e.py":
        (_BOTH, ".github/workflows/install-lab.yml: it redirects the runner's hosts file to a server of its own and installs the wheel of the tree, so it runs alone on its runner"),
    "tests/test_install_lab_environment_e2e.py":
        (_BOTH, ".github/workflows/install-lab.yml: the same machine and server as test_install_lab_download_e2e.py, for the user's environment and the first launch"),
    "tests/test_install_lab_security_state_feed_e2e.py":
        (_BOTH, ".github/workflows/install-lab.yml: the same machine and server, in the job install-feed, never reused: it reads the real feed of the security state"),
    "tests/test_install_lab_geoip_e2e.py":
        (_BOTH, ".github/workflows/install-lab.yml: the same machine and server as test_install_lab_download_e2e.py, for the GeoIP database"),
    "tests/test_sizes_are_counted_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_length_of_a_session_e2e.py":
        (_BOTH, "wrapper.e2e.load: many browsers and long sessions, measured against Playwright's own Firefox, which only the legs of that row install, and with nothing else running on the machine; a whole-suite row would measure the other tests' browsers"),
    "tests/test_load_of_many_browsers_e2e.py":
        (_BOTH, "wrapper.e2e.load: many browsers and long sessions, measured against Playwright's own Firefox, which only the legs of that row install, and with nothing else running on the machine; a whole-suite row would measure the other tests' browsers"),
    "tests/test_no_first_click_is_lost_while_a_served_browser_serves_many_clients_e2e.py":
        (_BOTH, "wrapper.e2e.first_click: 16 minutes of load from eight clients of one served browser, with nothing else running on the machine; it has its own row and jobs"),
    "tests/test_downloads_after_the_close_answer_as_stock_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_ab_oracle_e2e.py":
        (_BOTH, "wrapper.e2e.ab_oracle: the page oracle (A/B of the published engine against the one under test) has its own row and job"),
    "tests/test_ab_network_e2e.py":
        (_BOTH, "wrapper.e2e.ab_network: the network oracle has its own row and job (e2e-network-* in e2e.yml)"),
    "tests/test_ab_host_e2e.py":
        (_BOTH, "wrapper.e2e.ab_host: the host oracle has its own row and job (e2e-host-* in e2e.yml)"),
    "tests/test_ab_host_crash_linux_e2e.py":
        (_BOTH, "wrapper.e2e.ab_host_crash: the host oracle's recorder on a launch that dies on purpose has its own row (Linux only) and runs in the host oracle's job"),
    "tests/test_a_drag_from_the_top_into_a_frame_of_another_site_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd: the same steps on a reference (Playwright's own Firefox, or retail Firefox 162 for the chrome popups) and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_select_dropdown_opens_at_its_element_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.select: the same steps on a reference (Playwright's own Firefox, or retail Firefox 162 for the chrome popups) and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_retail_connects_over_ice_after_ours_has_run_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.ice: the retail Firefox it asks is installed only for that row's legs, the whole-suite rows have none"),
    "tests/test_a_new_tab_and_a_popup_send_their_first_request_as_soon_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.first_request: the times of the first request of an opened page on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference, and their other browsers would be in the times"),
    "tests/test_a_window_opens_only_after_a_gesture_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.popup_blocker: the same page on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_goto_over_a_navigation_in_flight_ends_the_page_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.popup_blocker (second file): the same page on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_notification_bar_reaches_the_page_in_the_steps_of_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.popup_blocker (third file): the same page on retail Firefox and on ours while the bar of the popup blocker arrives and leaves, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_change_of_bar_wakes_a_page_as_often_as_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.popup_blocker (fourth file): the same steps on retail Firefox and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_bar_takes_its_room_from_the_page_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.popup_blocker (fifth file): the page of a declared window beside a bar and out of fullscreen on retail Firefox and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_low_screen_frames_its_window_as_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.low_screen: retail Firefox 162 on the runner's own screen set to a low resolution and ours declaring it; it changes the display of the runner, so it has its own Windows row"),
    "tests/test_what_was_withdrawn_reads_as_a_real_firefox_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.withdrawn: the same steps on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_tooltip_opens_at_the_pointer_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.tooltip: the same steps on a reference (Playwright's own Firefox, or retail Firefox 162 for the chrome popups) and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_position_lands_inside_the_border_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (third file): the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_strict_query_selector_is_refused_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (fourth file): the same calls on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_press_outside_an_open_datalist_list_ends_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (second file): the same steps on a reference (Playwright's own Firefox, or retail Firefox 162 for the chrome popups) and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_an_h264_stream_that_declares_a_reorder_depth_over_sixteen_ends_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (third file): the same stream on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_fetch_of_another_site_that_the_engine_sniffs_settles_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb: the same fetches on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_request_ends_once_and_gives_its_body_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb (second file): the same requests on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_enter_on_the_page_before_a_new_page_clicks_and_opens_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (eighth file): the same key on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_goto_answers_on_the_committed_document_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (seventh file): the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_modifiers_and_the_delay_of_a_click_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (the last file): the same clicks and hovers on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_content_reads_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (fourth file): the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_storage_state_lists_the_localstorage_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb (third file): the same steps on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_an_exposed_function_answers_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb (fifth file): the same document on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_point_that_is_covered_is_reached_by_another_scroll_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd: the same actions on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_intersection_and_lazy_loading_in_a_frame_of_another_site_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.intersection: the same steps on a reference (Playwright's own Firefox, or retail Firefox 162 for the chrome popups) and on ours, which only the legs of that row install; the whole-suite rows have neither"),
    "tests/test_a_wheel_on_a_frame_before_it_painted_a_script_scroll_goes_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.tooltip (third file): the same wheel on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_webgl_canvas_drawn_in_a_worker_is_not_read_upside_down_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.worker_canvas: the same readings on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_page_cannot_tell_tracking_is_on_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.tracking: the same page on Playwright's own Firefox and on ours with the tracking off and on, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_diary_of_a_session_is_sent_after_it_closes_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.tracking (second file): the diary of a session, sent to a server of the test; it runs in the row of the tracking, next to what a page reads of it"),
    "tests/test_a_popup_of_a_download_reads_no_url_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.tooltip (another file): the url of popups on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_response_bodies_the_client_holds_are_not_read_by_a_page_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.bodies: the same steps on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_frame_of_another_site_starts_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.frame_start: the same frame of another site on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_start_of_a_video_e2e.py":
        (_BOTH, "wrapper.e2e.video_start.<n>: the times of the start of a video on retail Firefox 162 and on ours, one machine a row, which only the legs of those rows install; the whole-suite rows have no reference"),
    "tests/test_a_press_done_again_gives_the_page_the_events_of_a_retail_hand_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.press_again: the same button drawn again while it is pressed, on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_long_page_reads_the_same_with_translations_off_as_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.translations: the same page on retail Firefox 162 and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_times_of_a_long_page_e2e.py":
        (_BOTH, "two-looks.yml: the times of a long page on the published package, ours and retail Firefox 162, on machines that only that workflow starts; the whole-suite rows have no reference and no published package"),
    "tests/test_a_new_name_costs_dns_time_behind_a_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same visits on retail Firefox 162 connected directly (the control) and on ours behind each lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_one_connection_per_site_behind_a_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same visit on retail Firefox 162 connected directly (the control) and on ours behind each lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_connections_are_split_by_top_level_site_behind_a_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same rounds on retail Firefox 162 connected directly (the control) and on ours behind each lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_font_names_are_those_of_retail_e2e.py":
        (("windows",), "wrapper.e2e.stock_twin.fonts: on Windows it runs on the windows-11-arm leg, whose font files are those of the retail record; on Linux it is in the whole suite, against that record"),
    "tests/test_the_synthetic_bold_is_that_of_retail_e2e.py":
        (("windows",), "wrapper.e2e.stock_twin.fonts: on Windows it runs on the windows-11-arm leg, whose font files are those of the retail record; on Linux it is in the whole suite, against that record"),
    "tests/test_css_generics_are_the_windows_font_prefs_e2e.py":
        (("windows",), "wrapper.e2e.stock_twin.fonts: on Windows it runs on the windows-11-arm leg, whose font files are those of the reference set the record was read on; on Linux it is in the whole suite"),
    "tests/test_the_text_metrics_are_those_of_retail_e2e.py":
        (("windows",), "wrapper.e2e.stock_twin.fonts: on Windows it runs on the windows-11-arm leg, whose font files are those of the retail record; on Linux it is in the whole suite, against that record"),
    "tests/test_the_widths_of_spaces_and_text_inputs_are_those_of_retail_e2e.py":
        (("windows",), "wrapper.e2e.stock_twin.fonts: on Windows it runs on the windows-11-arm leg, whose font files are those of the retail record; on Linux it is in the whole suite, against that record"),
    "tests/test_the_links_of_a_page_are_resolved_as_on_retail_behind_a_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same rounds on retail Firefox 162 connected directly (the control) and on ours behind each lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_page_loads_behind_a_proxy_that_takes_the_name_when_the_lookup_of_the_name_gets_no_answer_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same page on retail Firefox 162 connected through a lab proxy that carries names only (the control) and on ours behind the same class of proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_new_context_behind_a_proxy_finds_its_doh_connection_open_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same page on retail Firefox 162 behind a lab proxy of the same kind (the reference the model claims) and on ours, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_closing_a_context_ends_the_doh_lookups_it_holds_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the cell reads what a closed context leaves alive at the DoH and at the gateway of the lab, on the engine under test, and has no reference build; the row of the DoH and the dual-stack jobs run it there, and a whole-suite row would run it a third time among four browsers"),
    "tests/test_a_refused_first_doh_connect_is_retried_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 connected directly must load the page first (the control), and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_channel_asks_the_https_record_of_its_origin_as_retail_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 connected directly (the control) and ours as the network oracle launches it, on the oracle's lab, and only the legs of that row and the network jobs install retail; the whole-suite rows have no reference"),
    "tests/test_a_proxied_connection_uses_no_ech_and_a_direct_one_keeps_it_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 connected directly (the reference for the GREASE ECH of a ClientHello with no configuration) and ours behind the SOCKS5 and the HTTP lab proxy next to a direct context of the same browser, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_proxied_request_is_upgraded_by_the_https_record_as_retail_in_trr_mode_3_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same navigation on retail Firefox 162 connected directly in TRR mode 3 (the control, with and without the HTTPS record) and on ours behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_an_http_page_in_a_connect_to_the_origin_reads_as_retail_in_the_absolute_form_when_the_origin_has_an_https_record_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same navigation on retail Firefox 162 connected directly in TRR mode 3 (the control, with and without the HTTPS record), on retail Firefox 162 behind the HTTP lab proxy in the absolute form (native resolver and TRR 3) and on ours behind the same proxy in a CONNECT, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 4) install retail; the whole-suite rows have no reference"),
    "tests/test_a_slow_doh_ends_a_lookup_at_the_trr_only_timeout_as_retail_in_trr_mode_3_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same fetch on retail Firefox 162 connected directly in TRR mode 3 (the controls, with and without the timeouts), on the stock Firefox 162 behind a SOCKS5 lab proxy of the same kind as ours (the reference for the outcome) and on ours behind the SOCKS5 lab proxy (and, in the cell against the user at home, behind the HTTP and the HTTPS lab proxy), and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_channel_of_a_proxied_request_waits_for_the_https_record_as_retail_in_trr_mode_3_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same fetch on retail Firefox 162 connected directly in TRR mode 3 (the reference and the control, with Happy Eyeballs on and off) and on ours behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_first_visit_of_a_proxied_request_to_an_h3_site_is_h3_as_retail_in_trr_mode_3_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same first visit to an h3 site on retail Firefox 162 connected directly in TRR mode 3 (the reference and the controls, with Happy Eyeballs off and on and with no HTTPS record) and on ours behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_zone_follows_the_exit_against_retail_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same surfaces read on retail Firefox 162 behind the same SOCKS5 lab gateway before and after its exit changes (the control: it goes on and reads the same) and on ours, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_road_follows_the_exit_against_retail_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same pages loaded on retail Firefox 162 behind the same SOCKS5 lab gateway before and after its exit changes, with the same families, with a gained IPv6 and with a second UDP ASSOCIATE that the gateway refuses, holds or drops (the control: it goes on), and on ours, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_an_exit_change_and_a_persona_file_change_in_one_session_are_read_by_every_surface_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the surfaces of the zone test read on ours behind the same SOCKS5 lab gateway while the exit moves and the persona file is saved, in both orders; it takes its surfaces and its double from the zone test of the same row, whose retail run is its stock-test, so it runs in that row once and not in a whole-suite row"),
    "tests/test_a_change_of_the_persona_file_reaches_a_service_worker_and_a_dedicated_worker_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the GPU a dedicated worker reads across a change of the persona file, on retail Firefox 162 (the control: it reads one value in the same window) and on ours (two values, the old and the new), and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_request_waits_for_the_lookup_of_its_name_only_when_it_opens_a_connection_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 connected directly to the same FakeDoh is the control, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 6) install retail; the whole-suite rows have no reference"),
    "tests/test_a_page_opens_behind_a_proxy_when_the_doh_does_not_answer_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 behind the same proxy and the same DoH provider is the control of every case, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 7) install retail; the whole-suite rows have no reference"),
    "tests/test_connects_to_a_proxy_that_asks_for_credentials_are_as_retail_sends_them_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same visit on retail Firefox 162 behind a lab proxy that asks for credentials (HTTP and HTTPS, the control) and on ours behind the same double, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 1) install retail; the whole-suite rows have no reference"),
    "tests/test_the_proxy_sees_one_request_without_credentials_for_the_captive_portal_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same start (the captive portal check on, a lab proxy that asks for credentials, HTTP and HTTPS) on retail Firefox 162 (the control: at most one request without credentials for the portal) and on ours, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_the_doh_questions_of_a_visit_behind_a_proxy_are_the_ones_retail_asks_direct_per_host_and_type_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same visit on retail Firefox 162 connected directly to the DoH of the lab (the reference), on ours behind the HTTP and the SOCKS5 lab proxy, and on retail behind the same proxy with its default prefs, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 2) install retail; the whole-suite rows have no reference"),
    "tests/test_a_refused_h3_address_leaves_nothing_of_the_attempt_behind_the_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same fetch on retail Firefox 162 (the reference: what a page reads on a road with no IPv6) and on ours behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_refused_preconnect_to_a_local_address_keeps_its_attempt_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same preconnect to a local address on retail Firefox 162 and on ours, directly and behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_refused_preconnect_leaves_no_attempt_alive_behind_the_proxy_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same preconnect to a refused HTTP/3 address on retail Firefox 162 and on ours behind the SOCKS5 lab proxy, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux_e2e.py":
        # stock-test: tests/test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux_e2e.py::test_speak_of_a_declared_voice_ends_as_retail_on_windows_and_as_error_on_linux
        (_BOTH, "wrapper.e2e.doh: the same utterance of speak() on retail Firefox 162 (the reference: the sequence of events retail Windows gives, and on Linux the declared difference) and on ours, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 4) install retail; the whole-suite rows have no reference"),
    "tests/test_a_proxy_that_opens_only_an_allow_list_serves_a_written_zone_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same page on retail Firefox 162 behind the same allow-list lab proxy (the control: it loads it) and on ours, and only the legs of that row install retail; the whole-suite rows have no reference"),
    "tests/test_a_proxy_that_asks_for_a_password_serves_the_page_as_with_a_saved_login_on_retail_e2e.py":
        (_BOTH, "wrapper.e2e.doh: the same visit behind an HTTP proxy that asks for a password, on retail Firefox 162 with the password saved (the reference) and on ours headed with a profile, and only the legs of that row and the network cells jobs (e2e-network-cells-* in e2e.yml, part 1) install retail; the whole-suite rows have no reference"),
    "tests/test_a_locator_reaches_a_closed_root_and_counts_what_stock_counts_outside_it_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd: the same locator queries on Playwright's own Firefox (the control) and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_stock_and_ours_read_the_desktop_of_a_home_windows_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb (fourth file): a page of Playwright's own Firefox and a page of ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_response_body_is_the_same_whenever_it_is_asked_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.orb (seventh file): the same bodies on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_a_broken_gzip_body_ends_as_on_stock_e2e.py":
        (_BOTH, "wrapper.e2e.stock_twin.dnd (fourth file): the same damaged gzip responses on Playwright's own Firefox and on ours, which only the legs of that row install; the whole-suite rows have no reference"),
    "tests/test_the_fake_web_behind_a_proxy_double_ends_as_stock_behind_the_same_double_e2e.py":
        (_BOTH, "wrapper.e2e.fakeweb: the same fake web behind each double of a proxy on Playwright's own Firefox (the control) and on ours, and only the legs of that row install Playwright's Firefox; the whole-suite rows have no reference"),
    "tests/test_a_new_name_costs_dns_time_with_no_proxy_linux_e2e.py":
        (_BOTH, "wrapper.e2e.doh_native: ours with no proxy against retail Firefox 162 connected directly, both resolving with a resolver trap that holds each answer (Linux only, as root: it rewrites /etc/resolv.conf), and only the leg of that row installs retail; the whole-suite rows have no reference"),
    "tests/test_f94_tunnel_cost_e2e.py":
        (_BOTH, "e2e.yml job e2e-f94-linux: network namespaces and netem as root, with retail Firefox 162; its own step counts the three tests. The whole-suite rows have neither the lab nor the retail build"),
    "tests/test_dualstack_matrix_e2e.py":
        (_BOTH, "wrapper.e2e.dualstack.linux.1 to .7 and wrapper.e2e.dualstack.windows.1 to .7: the same cells in the dual-stack lab on retail Firefox 162 and on ours, split by DUALSTACK_PART, run as root on Linux (network namespaces) and as an administrator on Windows (a loopback adapter), in jobs of their own in e2e.yml; the whole-suite rows have neither the lab nor the retail build"),
    "tests/test_a_proxy_that_cannot_carry_udp_leaks_nothing_direct_e2e.py":
        (_BOTH, "wrapper.e2e.udp.exit: the lab's exit is an address held on lo as root (Linux only), run in the root step"),
    "tests/test_a_proxy_reached_over_ipv6_behind_an_exit_without_ipv6_e2e.py":
        (_BOTH, "wrapper.e2e.udp.exit: as root (Linux only), in the root step: the proxy of the lab listens on an IPv6 address held on lo that is not ::1"),
    "tests/test_the_whole_udp_chain_by_name_e2e.py::test_a_turn_srflx_by_name_arrives_through_the_relay_before_the_tick":
        (_BOTH, "wrapper.e2e.udp.exit: as root, with the exit of the lab on lo"),
    "tests/test_the_private_resolver_hides_the_trap_from_the_machine_linux_e2e.py":
        (_BOTH, "wrapper.e2e.udp.exit: as root (Linux only), in the root step: it runs the private resolver of the CI steps (a mount namespace with a copy of /etc/resolv.conf) and reads the file of the machine around it"),
    "tests/test_the_socket_process_is_sandboxed_e2e.py":
        (_BOTH, "wrapper.e2e.udp.sandbox: needs unprivileged user namespaces, which the runner refuses a normal user until its own step turns them on"),
    "tests/test_webrtc_realness.py::test_the_gather_is_real_without_a_proxy":
        (_BOTH, "wrapper.e2e.udp.sandbox: runs with the sandbox of the socket process, in its own row"),
    "tests/test_webrtc_realness.py::test_a_gateway_with_coherent_udp_gives_the_page_a_srflx_born_through_its_relay":
        (_BOTH, "wrapper.e2e.udp.sandbox: runs with the sandbox of the socket process, in its own row"),
    "tests/test_ice_names_by_the_context_proxy_e2e.py::test_a_gateway_without_udp_resolves_the_ice_name_then_ends_in_701":
        (_BOTH, "wrapper.e2e.udp.sandbox: runs with the sandbox of the socket process, in its own row"),
    "tests/test_juggler_injected.py::test_OUR_CLIENT_DOES_NOT_CROSS_into_the_page_realm":
        (_BOTH, "skips on every system: the trap page lives in the workbench, not in this checkout"),
    "tests/test_the_engine_is_born_in_the_job_e2e.py::test_when_the_client_is_killed_no_engine_process_is_left":
        (("linux",), "skips on Linux: the job object is Windows; Linux has no equivalent here"),
    "tests/test_the_engine_is_born_in_the_job_e2e.py::test_a_closed_launch_leaves_no_job_handle":
        (("linux",), "skips on Linux: the job object is Windows; Linux has no equivalent here"),
    "tests/test_hidden_desktop.py::test_hidden_desktop_takes_the_window_off_screen_but_keeps_rendering":
        (("linux",), "skips on Linux: the hidden desktop is the Windows path; Linux hides via Xvfb"),
    "tests/test_first_launch_from_a_new_path.py::test_the_first_launch_from_a_new_path_works":
        (("linux",), "skips on Linux: the launcher process exists only on Windows"),
    "tests/test_a_page_hears_nothing_of_the_x_pointer_on_the_core_display_linux_e2e.py":
        (("windows",), "skips on Windows: the guard is the GTK widget's, and Windows has no X pointer to move"),
    "tests/test_a_popup_is_mapped_at_its_size_on_a_display_with_a_window_manager_linux_e2e.py":
        (("windows",), "skips on Windows: the deferred maximize is the GTK widget's, under a window manager of an X display"),
    "tests/test_a_pointer_lock_moves_the_x_pointer_only_in_front_linux_e2e.py":
        (("windows",), "skips on Windows: the pointer and the focus are those of an X display, moved with XTEST; the Windows leg is test_a_pointer_lock_confines_the_cursor_only_in_front_e2e.py"),
    "tests/test_the_declared_frame_of_a_window_follows_the_core_owned_display_linux_e2e.py":
        (("windows",), "skips on Windows: the decision is the GTK widget's (the core-owned display, the window manager properties of an X root); Windows has its own frame, held by test_popup_geometry_is_the_declared_frame_e2e.py"),
    "tests/test_the_host_gl_probe_runs_only_on_an_undeclared_engine_linux_e2e.py":
        (("windows",), "the GLX probe (gfxtest glx) is a child process of Firefox on GTK; Windows reads the adapter in the parent and has no such process"),
    "tests/test_the_browser_starts_with_a_home_it_cannot_write_linux_e2e.py":
        (("windows",), "a home that cannot be written and the XDG folders: the condition of #635 exists on Linux only"),
    "tests/test_the_parent_reads_the_bundle_from_fontconfig_s_cache_linux_e2e.py":
        (("windows",), "wrapper.e2e.fontconfig is linux_only: fontconfig exists only on Linux (DirectWrite opens a font from its path)"),
    "tests/test_no_fontconfig_file_of_the_host_is_opened_and_the_screenshot_draws_the_bundle_linux_e2e.py":
        (("windows",), "wrapper.e2e.fontconfig is linux_only: fontconfig exists only on Linux (DirectWrite opens a font from its path)"),
    "tests/test_the_host_fontconfig_rules_do_not_reach_the_text_pixels_linux_e2e.py":
        (("windows",), "wrapper.e2e.fontconfig is linux_only: fontconfig exists only on Linux (DirectWrite draws the text with no rule of a user)"),
    "tests/test_webgl_draws_on_the_engine_s_own_gl_e2e.py::test_webgl_draws_on_the_engine_s_own_gl":
        (("windows",), "skips on Windows: the engine's own GL is Linux's"),
    "tests/test_webgl_draws_on_the_engine_s_own_gl_e2e.py::test_every_declared_extension_answers_as_on_windows":
        (("windows",), "skips on Windows: the engine's own GL is Linux's"),
    "tests/test_hidden_display_linux.py::test_hidden_display_stays_with_its_session":
        (("windows",), "skips on Windows: Xvfb is the Linux path; Windows hides on a desktop"),
    "tests/test_juggler_posix_pipe.py::test_the_posix_pipe_carries_messages_both_ways":
        (("windows",), "skips on Windows: the POSIX leg does not execute there, the pipe travels as inheritable HANDLEs"),
    "tests/test_screenshot_of_text_returns_linux_e2e.py::test_a_screenshot_of_a_page_with_text_returns":
        (("windows",), "skips on Windows: the Linux text path"),
    "tests/test_the_os_acting_on_the_window_does_not_break_the_session_windows_e2e.py":
        (("linux",), "Windows only: it minimizes the window and moves the real pointer with user32 (ShowWindow, SetCursorPos); Linux has no such calls and its windows are on an owned display no user acts on"),
    "tests/test_the_windows_version_is_the_declared_one_e2e.py":
        (("linux",), "skips on Linux: the engine declares the version of Windows only on Windows (the process environment block is a Windows structure), and its refusal of a missing declaration is a Windows start"),
    "tests/test_a_windows_host_below_the_declared_builds_opens_a_page_e2e.py":
        (_BOTH, "wrapper.e2e.host_floor: needs a Windows host below build 26100 (windows-2022), so it has its own row; Linux has no Windows build"),
    "tests/test_popups_opened_together_sit_where_retail_puts_them_e2e.py":
        (("linux",), "not run on Linux: retail Firefox leaves the position of a popup to the window manager there, so only Windows has a reference (the row wrapper.e2e.suite.windows.6)"),
    "tests/test_no_process_of_ours_connects_straight_to_the_telemetry_host_behind_a_proxy_with_a_password_e2e.py":
        (_BOTH, "wrapper.e2e.doh: retail Firefox 162 behind an authenticating lab proxy must reach the sink of the telemetry host (the calibration) and ours must not, with the host in the hosts file of the runner, so only the network cells jobs (e2e-network-cells-* in e2e.yml, part 6) run it; the whole-suite rows have no reference"),
    "tests/test_the_engine_starts_on_linux_distributions_e2e.py":
        (_BOTH, "wrapper.e2e.distributions.linux.1 to .6: the cells of ci/linux-images with the package of the checkout and the engine under test, split in six parts, one test function each, in jobs of their own; the whole-suite rows have no images"),
    "tests/test_a_windows_host_without_native_https_records_connects_as_retail_e2e.py":
        (_BOTH, "wrapper.e2e.host_floor: needs a Windows host below build 22000 (windows-2022), so it has its own row; Linux has no Windows resolver"),
    "tests/test_a_mouse_has_no_pressure_as_a_real_mouse_e2e.py::test_a_move_of_the_system_mouse_does_not_turn_a_press_of_the_driver_into_a_drag":
        (("linux",), "skips on Linux: the mouse of the system is moved with SendInput, which is Windows'"),
    "tests/test_a_pointer_lock_confines_the_cursor_only_in_front_e2e.py":
        (("linux",), "skips on Linux: the cursor clip and the foreground window of a desktop are Windows'"),
    "tests/test_a_pointer_lock_hears_the_real_mouse_only_in_front_e2e.py":
        (("linux",), "skips on Linux: raw input and the foreground window of a desktop are Windows'"),
    "tests/test_a_popup_is_in_front_whatever_else_is_on_the_screen_e2e.py":
        (("linux",), "skips on Linux: the foreground window of a desktop is Windows'"),
    "tests/test_the_focus_proof_passes_after_another_application_took_the_front_e2e.py":
        (("linux",), "skips on Linux: the foreground window of a desktop is Windows'"),
    "tests/test_the_parental_controls_of_the_host_do_not_reach_a_page_e2e.py":
        (("linux",), "skips on Linux: the parental controls the engine declares off are read from the registry of Windows"),
    "tests/test_every_road_reads_one_value_seeds_1_e2e.py":
        (_BOTH, "wrapper.e2e.coherence.1: one block of the seeds that hold every value of every family, its own row, so that the whole-suite rows keep their time"),
    "tests/test_every_road_reads_one_value_seeds_2_e2e.py":
        (_BOTH, "wrapper.e2e.coherence.2: one block of the seeds that hold every value of every family, its own row, so that the whole-suite rows keep their time"),
    "tests/test_every_road_reads_one_value_seeds_3_e2e.py":
        (_BOTH, "wrapper.e2e.coherence.3: one block of the seeds that hold every value of every family, its own row, so that the whole-suite rows keep their time"),
    "tests/test_every_road_reads_one_value_seeds_4_e2e.py":
        (_BOTH, "wrapper.e2e.coherence.4: one block of the seeds that hold every value of every family, its own row, so that the whole-suite rows keep their time"),
    "tests/test_the_first_layout_of_a_new_content_process_finds_its_font_faces_e2e.py":
        (("linux",), "skips on Linux: the faces a spare process creates ahead are the DirectWrite faces of the Windows path; the engine creates none ahead on Linux"),
    "tests/test_a_waiting_passkey_request_takes_the_focus_of_its_page_as_on_retail_e2e.py::test_retail_takes_the_focus_of_the_page_of_a_waiting_request_the_same_way":
        (("linux",), "the reference is retail Firefox on Windows, where the dialog of Windows Hello takes the focus: the rows of Windows run it"),
    "tests/test_a_window_out_of_fullscreen_is_the_declared_one_e2e.py":
        (("linux",), "skips on Linux: the window the system has, its rectangle and its maximized state, is read with user32"),
}
#: Changed by hand, together with the list above: an exclusion is a test the candidate does not run, and it may not be added in silence.
EXCLUDED_COUNT = 157


@functools.lru_cache(maxsize=None)
def _collected():
    """Every node id the marker collects, parameters included (the files of the round after the publication are left out by the conftest)."""
    return frozenset(_one_collection.collected(MARKER))


def _rows():
    by_id = {r["id"]: r for r in ci_verdict.effective_rows(REQUIRED)}
    ids = [i for ids in PARTITION.values() for i in ids] + [CONTROL_A_ROW]
    missing = [i for i in ids if i not in by_id]
    assert not missing, "rows missing from ci/required-suites.json: %s" % missing
    return {i: by_id[i] for i in ids}


def _file(node):
    return node.split("::", 1)[0]


def _base(node):
    """``file::test`` of a node id, without the parameters."""
    return node.split("[", 1)[0]


def _covers(entry, node):
    return _file(node) == entry if "::" not in entry else _base(node) == entry


def _excluded(node, system, excluded):
    return any(system in systems and _covers(entry, node) for entry, (systems, _why) in excluded.items())


def accounting_problems(collected, rows, partition, control_a_row, control_a_file, excluded, excluded_count):
    """-> why the partition is not whole (empty if it is). ``rows`` is {id: row of the list}."""
    out = []
    for rid, row in rows.items():
        entries = row["tests"]
        for entry in entries:
            if not (entry.startswith("tests/") and entry.split("::", 1)[0].endswith(".py")) or entry.count("::") > 1 or "[" in entry:
                out.append("%s: %r is not a file of tests/ or a `file::test` with no parameter" % (rid, entry))
            elif not any(_covers(entry, n) for n in collected):
                out.append("%s: %s has no test collected by %r (it is not there, or nothing in it runs)" % (rid, entry, MARKER))
        if list(entries) != sorted(entries) or len(set(entries)) != len(entries):
            out.append("%s: the entries are not sorted and unique" % rid)
    if len(excluded) != excluded_count:
        out.append("the exclusions are %d and the count says %d: change the count together with the list, and say why in the list" % (len(excluded), excluded_count))
    for entry, (systems, why) in sorted(excluded.items()):
        if not why.strip():
            out.append("%s is excluded with no reason" % entry)
        if not systems or not set(systems) <= set(partition):
            out.append("%s is excluded for %r, which are not systems of the partition" % (entry, systems))
        if not any(_covers(entry, n) for n in collected):
            out.append("%s is excluded and nothing collected by %r matches it: take it out of the list" % (entry, MARKER))
    for system, ids in partition.items():
        for node in sorted(collected):
            named = [rid for rid in ids if any(_covers(e, node) for e in rows[rid]["tests"])]
            if _excluded(node, system, excluded):
                if named:
                    out.append("%s is excluded on %s and %s names it: a file entry holds it, so its tests go by name" % (node, system, ", ".join(named)))
            elif not named:
                out.append("%s has a test no row of %s names (%s): add it to a row, or to the exclusions with its reason" % (_file(node), system, _base(node)))
            elif len(named) > 1:
                out.append("%s is in more than one row of %s: %s" % (node, system, ", ".join(named)))
        for rid in ids:
            held = sum(1 for n in collected if not _excluded(n, system, excluded) and any(_covers(e, n) for e in rows[rid]["tests"]))
            if rows[rid]["min_tests"] != held:
                out.append("%s: min_tests is %s and the row covers %d collected test(s)" % (rid, rows[rid]["min_tests"], held))
    row = rows[control_a_row]
    if row["tests"] != [control_a_file]:
        out.append("%s must be exactly %s, not %s" % (control_a_row, control_a_file, row["tests"]))
    else:
        held = sum(1 for n in collected if _file(n) == control_a_file)
        if row["min_tests"] != held:
            out.append("%s: min_tests is %s and the file has %d collected test(s)" % (control_a_row, row["min_tests"], held))
        for system, ids in partition.items():
            if not any(control_a_file in rows[rid]["tests"] for rid in ids):
                out.append("%s is in no whole-suite row of %s: the Control+A row is its twin, not its place" % (control_a_file, system))
    return out


def _state(**over):
    state = dict(collected=_collected(), rows=_rows(), partition=PARTITION, control_a_row=CONTROL_A_ROW, control_a_file=CONTROL_A_FILE,
                 excluded=EXCLUDED, excluded_count=EXCLUDED_COUNT)
    state.update(over)
    return state


def test_every_e2e_test_is_in_one_row_of_each_system_or_is_a_named_exclusion():
    assert accounting_problems(**_state()) == []


def test_the_rows_of_the_suite_are_exact_e2e_rows_on_their_own_system():
    for system, ids in PARTITION.items():
        for rid in ids:
            row = _rows()[rid]
            assert row["os"] == [system] and row["marker"] == MARKER and row["exact"] is True and row["giro"] == "G2", rid
    row = _rows()[CONTROL_A_ROW]
    assert row["os"] == ["windows"] and row["marker"] == MARKER and row["exact"] is True


# --- known-bad inputs ------------------------------------------------------------------------------------------------------------------------
_A, _B, _C, _D = "tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "tests/test_ctl.py"
_NODES = {_A + "::test_one", _A + "::test_two[x]", _A + "::test_two[y]", _B + "::test_one", _B + "::test_skip", _C + "::test_one", _D + "::test_one",
          _D + "::test_two"}
_EXCLUDED = {_B + "::test_skip": (("linux",), "skips on Linux"), _C: (("windows",), "a file of Linux")}
_PARTITION = {"linux": ["l.1", "l.2"], "windows": ["w.1", "w.2"]}


def _row(entries, n, system):
    return {"os": [system], "marker": "e2e", "exact": True, "giro": "G2", "min_tests": n, "tests": entries}


def _rows_fake(**over):
    rows = {"l.1": _row([_A, _B + "::test_one", _D], 6, "linux"), "l.2": _row([_C], 1, "linux"),
            "w.1": _row([_A, _D], 5, "windows"), "w.2": _row([_B], 2, "windows"), "ctl": _row([_D], 2, "windows")}
    rows.update(over)
    return rows


def _fake(**over):
    state = dict(collected=_NODES, rows=_rows_fake(), partition=_PARTITION, control_a_row="ctl", control_a_file=_D, excluded=_EXCLUDED, excluded_count=2)
    state.update(over)
    return state


def test_the_fake_state_is_green():
    assert accounting_problems(**_fake()) == []


def test_a_new_test_that_no_row_names_is_red():
    found = accounting_problems(**_fake(collected=_NODES | {"tests/test_new.py::test_x"}))
    assert len(found) == 2 and all("tests/test_new.py has a test no row of" in f for f in found), found


def test_a_new_test_in_a_file_a_row_names_by_node_is_red():
    found = accounting_problems(**_fake(collected=_NODES | {_B + "::test_added"}))
    assert any("tests/test_b.py has a test no row of linux names (tests/test_b.py::test_added)" in f for f in found), found


def test_a_test_in_two_rows_of_one_system_is_red():
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.2": _row([_C, _A], 4, "linux")})))
    assert any("is in more than one row of linux: l.1, l.2" in f for f in found), found


def test_an_excluded_test_that_a_file_entry_holds_is_red():
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.1": _row([_A, _B, _D], 6, "linux")})))
    assert any("tests/test_b.py::test_skip is excluded on linux and l.1 names it" in f for f in found), found


def test_a_file_excluded_for_one_system_only_is_still_run_by_the_other_and_refused_where_it_is_excluded():
    assert accounting_problems(**_fake()) == [] and _C in _EXCLUDED and _C in _rows_fake()["l.2"]["tests"]
    found = accounting_problems(**_fake(rows=_rows_fake(**{"w.1": _row([_A, _C, _D], 6, "windows")})))
    assert any("tests/test_c.py::test_one is excluded on windows and w.1 names it" in f for f in found), found


def test_an_exclusion_added_without_the_count_or_without_a_reason_or_matching_nothing_is_red():
    more = dict(_EXCLUDED, **{_A + "::test_one": (("linux", "windows"), "because")})
    found = accounting_problems(**_fake(excluded=more))
    assert any("the count says 2" in f for f in found), found
    assert accounting_problems(**_fake(excluded=dict(_EXCLUDED, **{_C: (("windows",), " ")}))) != []
    found = accounting_problems(**_fake(excluded=dict(_EXCLUDED, **{"tests/test_gone.py": (("linux",), "gone")}), excluded_count=3))
    assert any("tests/test_gone.py is excluded and nothing collected" in f for f in found), found
    found = accounting_problems(**_fake(excluded=dict(_EXCLUDED, **{_C: (("macos",), "x")})))
    assert any("not systems of the partition" in f for f in found), found


def test_a_row_that_names_a_file_with_no_collected_test_is_red():
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.2": _row([_C, "tests/test_gone.py"], 1, "linux")})))
    assert any("tests/test_gone.py has no test collected" in f for f in found), found
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.2": _row([_C, _A + "::test_nothing"], 1, "linux")})))
    assert any("test_nothing has no test collected" in f for f in found), found


def test_a_parameter_a_folder_or_an_option_is_red():
    for entry in ("tests", "tests/test_a.py::test_two[x]", "--deselect=tests/test_a.py::test_one", "-k", "tests/test_a.py::T::test_one::deeper"):
        found = accounting_problems(**_fake(rows=_rows_fake(**{"l.2": _row([_C, entry], 1, "linux")})))
        assert any("is not a file of tests/" in f for f in found), (entry, found)


def test_entries_that_are_not_sorted_or_are_repeated_are_red():
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.1": _row([_D, _A, _B + "::test_one"], 6, "linux")})))
    assert found == ["l.1: the entries are not sorted and unique"], found
    found = accounting_problems(**_fake(rows=_rows_fake(**{"l.1": _row([_A, _A, _B + "::test_one", _D], 6, "linux")})))
    assert any("not sorted and unique" in f for f in found), found


def test_a_minimum_that_is_not_the_count_is_red():
    found = accounting_problems(**_fake(rows=_rows_fake(**{"w.2": _row([_B], 3, "windows")})))
    assert found == ["w.2: min_tests is 3 and the row covers 2 collected test(s)"], found
    found = accounting_problems(**_fake(rows=_rows_fake(**{"w.1": _row([_A, _D], 4, "windows")})))
    assert found == ["w.1: min_tests is 4 and the row covers 5 collected test(s)"], found


def test_a_control_a_row_that_is_not_that_file_or_a_file_in_no_partition_row_is_red():
    found = accounting_problems(**_fake(rows=_rows_fake(ctl=_row([_A], 3, "windows"))))
    assert any("ctl must be exactly tests/test_ctl.py" in f for f in found), found
    found = accounting_problems(**_fake(rows=_rows_fake(ctl=_row([_D], 3, "windows"))))
    assert found == ["ctl: min_tests is 3 and the file has 2 collected test(s)"], found
    # the Control+A file in another row of Windows is as good as in the first: what is refused is a Windows partition that does not hold it
    rows = _rows_fake(**{"w.1": _row([_A], 3, "windows"), "w.2": _row([_B, _D], 4, "windows")})
    assert accounting_problems(**_fake(rows=rows)) == []
    rows = _rows_fake(**{"w.1": _row([_A], 3, "windows")})
    found = accounting_problems(**_fake(rows=rows))
    assert any("has a test no row of windows names" in f for f in found), found


# --- the parts of the suite: the rows are the plan, and the jobs run all of them -----------------------------------------------------------------
SUITE_JOBS = {"linux": "e2e-linux", "windows": "e2e-windows"}


def plan_problems(rows, seconds, system, limit=plan_e2e_parts.LIMIT_S, extra=None):
    """``rows`` are the part rows of ``system``, ``seconds`` the measured files, ``extra`` the seconds of the steps bound to a part -> why they are not the plan."""
    extra = extra or {}
    out = []
    ids = [r["id"] for r in rows]
    if ids != [plan_e2e_parts.ROW_PREFIX + "%s.%d" % (system, n) for n in range(1, len(rows) + 1)]:
        out.append("the rows of %s are not numbered 1..%d: %s" % (system, len(rows), ids))
    groups = [{e.split("::")[0] for e in r["tests"]} for r in rows]
    for n, (rid, members) in enumerate(zip(ids, groups), 1):
        found = plan_e2e_parts.predicted(members, seconds, extra=extra.get(n, 0.0))
        if found > limit:
            out.append("%s is predicted at %.0f s, over %d" % (rid, found, limit))
    wanted = [sorted(p) for p in plan_e2e_parts.plan(set().union(*groups), seconds, extra=extra)]
    measured = [sorted(u for u in members if u in seconds) for members in groups]

    def free(parts):
        return sorted(p for n, p in enumerate(parts, 1) if n not in extra)

    if len(measured) != len(wanted) or free(measured) != free(wanted) or any(measured[n - 1] != wanted[n - 1] for n in extra):
        out.append("the rows of %s are not the plan of the measured seconds (%d rows, %d parts): run `python scripts/plan_e2e_parts.py write`" % (system, len(measured), len(wanted)))
    return out


def matrix_problems(text, job, count):
    import re

    found = re.findall(r"^\s+part: \[([0-9, ]+)\]", _job_text(text, job), re.MULTILINE)
    wanted = ", ".join(str(n) for n in range(1, count + 1))
    return [] if found == [wanted] else ["%s runs the parts %r, and the rows are [%s]" % (job, found, wanted)]


def _measured(system):
    """-> ``(seconds of the files, seconds of the steps bound to a part)`` of the seconds file."""
    return plan_e2e_parts.times(json.loads(plan_e2e_parts.SECONDS.read_text(encoding="utf-8")), system)


@pytest.mark.parametrize("system", sorted(SUITE_JOBS))
def test_the_rows_of_a_system_are_the_plan_of_the_measured_seconds_and_the_job_runs_them_all(system):
    rows = plan_e2e_parts.part_rows(ci_verdict.effective_rows(REQUIRED), system)
    seconds, extra = _measured(system)
    assert plan_problems(rows, seconds, system, extra=extra) == []
    assert matrix_problems(E2E_YML.read_text(encoding="utf-8"), SUITE_JOBS[system], len(rows)) == []


def test_the_plan_of_the_parts_is_the_same_whatever_sum_does_with_floats(monkeypatch):
    """Python 3.12 compensates the float ``sum``, 3.11 adds the values one by one, and the test files of this repository run on both. A tie that the last bit
    breaks moved a file to another part: the rows written under one interpreter were not the plan under the other."""
    ways = {"one by one": lambda values, start=0: functools.reduce(lambda total, value: total + value, values, start),
            "compensated": lambda values, start=0: start + math.fsum(values)}
    for system in SUITE_JOBS:
        rows = plan_e2e_parts.part_rows(ci_verdict.effective_rows(REQUIRED), system)
        files = {entry.split("::")[0] for row in rows for entry in row["tests"]}
        seconds, extra = _measured(system)
        plans = {}
        for name, way in ways.items():
            monkeypatch.setattr(plan_e2e_parts, "sum", way, raising=False)
            plans[name] = plan_e2e_parts.plan(files, seconds, extra=extra)
        assert plans["one by one"] == plans["compensated"], system


def test_a_part_that_is_not_the_plan_is_over_the_limit_or_is_not_run_is_red():
    seconds = {"tests/test_%s.py" % n: [500.0, 0.0, 1] for n in "abcdefgh"}
    files = sorted(seconds)
    rows = [{"id": "wrapper.e2e.suite.linux.%d" % (i + 1), "tests": part} for i, part in enumerate(plan_e2e_parts.plan(files, seconds))]
    assert plan_problems(rows, seconds, "linux") == []
    moved = [dict(r, tests=list(r["tests"])) for r in rows]
    moved[0]["tests"].append(moved[1]["tests"].pop())
    assert any("not the plan" in f for f in plan_problems(moved, seconds, "linux"))
    assert any("over" in f for f in plan_problems(rows, seconds, "linux", limit=100))
    assert any("not numbered" in f for f in plan_problems(rows[1:], seconds, "linux"))
    newer = [dict(r, tests=list(r["tests"])) for r in rows]
    newer[0]["tests"].append("tests/test_new.py")
    assert plan_problems(newer, seconds, "linux") == []
    text = "\n  e2e-linux:\n    strategy:\n      matrix:\n        part: [1, 2]\n  next:\n"
    assert matrix_problems(text, "e2e-linux", 2) == []
    assert matrix_problems(text, "e2e-linux", 3)


def _planned(seconds, extra=None):
    parts = plan_e2e_parts.plan(seconds, seconds, extra=extra)
    return [{"id": "wrapper.e2e.suite.linux.%d" % (i + 1), "tests": part} for i, part in enumerate(parts)]


def test_a_file_longer_than_the_target_is_alone_over_it_and_the_others_fill_its_part_beside_it():
    big = "tests/test_big.py"
    seconds = {"tests/test_%s.py" % n: [300.0, 0.0, 1] for n in "abcdefgh"}
    seconds[big] = [800.0, 0.0, 1]
    rows = _planned(seconds)
    assert plan_problems(rows, seconds, "linux") == []
    alone = plan_e2e_parts.predicted([big], seconds)
    took = {r["id"]: plan_e2e_parts.predicted(r["tests"], seconds) for r in rows}
    over = [r for r in rows if took[r["id"]] > plan_e2e_parts.TARGET_S]
    assert [big in r["tests"] for r in over] == [True] and took[over[0]["id"]] == alone
    assert len(over[0]["tests"]) > 1, "the idle browsers of the part of the long file take other files"
    with pytest.raises(SystemExit, match="split the file"):
        plan_e2e_parts.plan(dict(seconds, **{big: [float(plan_e2e_parts.LIMIT_S), 0.0, 1]}), dict(seconds, **{big: [float(plan_e2e_parts.LIMIT_S), 0.0, 1]}))


def test_a_part_with_a_step_of_its_own_keeps_its_number():
    seconds = {"tests/test_%02d.py" % n: [200.0, 0.0, 1] for n in range(12)}
    extra = {2: 200.0}
    rows = _planned(seconds, extra)
    assert len(rows) == 2 and len(rows[0]["tests"]) > len(rows[1]["tests"]) and plan_problems(rows, seconds, "linux", extra=extra) == []
    swapped = [dict(rows[0], tests=rows[1]["tests"]), dict(rows[1], tests=rows[0]["tests"])]
    assert any("not the plan" in f for f in plan_problems(swapped, seconds, "linux", extra=extra))
    assert any("over" in f for f in plan_problems(rows, seconds, "linux", limit=400, extra=extra))


def test_the_measure_sums_the_seconds_of_each_file_and_of_the_steps_by_their_junit(tmp_path):
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_long.py").write_text("def test_a():\n    pass\n\n\ndef test_b():\n    pass\n", encoding="utf-8")
    (tests / "test_class.py").write_text("class TestX:\n    def test_c(self):\n        pass\n", encoding="utf-8")
    part = tmp_path / "linux.1"
    part.mkdir()
    for name, cases in (("e2e-junit-parallel.xml", [("tests.test_long", "test_a", 400), ("tests.test_long", "test_b[x]", 300), ("tests.test_class.TestX", "test_c", 700)]),
                        ("root-e2e.xml", [("tests.test_long", "test_a", 30), ("tests.test_long", "test_a", 5)])):
        body = "".join('<testcase classname="%s" name="%s" time="%d"/>' % case for case in cases)
        (part / name).write_text("<testsuites><testsuite>%s</testsuite></testsuites>" % body, encoding="utf-8")
    data = plan_e2e_parts.measure([part], tests=tests)
    assert data["seconds"]["linux"] == {"tests/test_class.py": [700.0, 0.0, 1], "tests/test_long.py": [700.0, 0.0, 2]}
    assert data["extra"] == {"linux": {"root-e2e.xml": 35.0}}
    seconds, extra = plan_e2e_parts.times(data, "linux")
    assert sorted(seconds) == ["tests/test_class.py", "tests/test_long.py"]
    assert extra == {plan_e2e_parts.EXTRA_STEPS["root-e2e.xml"]: 35.0}
    with pytest.raises(SystemExit, match="EXTRA_STEPS"):
        plan_e2e_parts.times(dict(data, extra={"linux": {"other-e2e.xml": 1.0}}), "linux")


def test_write_deals_the_files_and_a_new_file_by_the_mean(monkeypatch):
    monkeypatch.setitem(plan_e2e_parts.EXTRA_STEPS, "root-e2e.xml", 1)
    a, b, new = "tests/test_a.py", "tests/test_b.py", "tests/test_new.py"
    row = {"min_tests": 4, "marker": "e2e", "tests": [a, b, new]}
    rows = [dict(row, id="wrapper.e2e.suite.%s.1" % s) for s in ("linux", "windows")]
    # wall_clock seconds run one after the other, so the two measured files do not fit in one part
    data = {"seconds": {s: {a: [0.0, 400.0, 1], b: [0.0, 400.0, 2]} for s in ("linux", "windows")}, "extra": {"linux": {"root-e2e.xml": 35.0}}}
    collected = [a + "::test_a", b + "::test_b[1]", b + "::test_b[2]", new + "::test_c"]
    out = plan_e2e_parts.write(rows, data, collected, collections.Counter(), installs=lambda files, system: (system == "windows", False))
    found = {r["id"]: (r["tests"], r["min_tests"], r.get("needs_retail"), r.get("stock_firefox")) for r in out}
    # on Linux the part with the step is number 1: it takes the lighter load, and the new file (the mean of the files) goes to the other one
    assert found == {"wrapper.e2e.suite.linux.1": ([b], 2, None, None), "wrapper.e2e.suite.linux.2": ([a, new], 2, None, None),
                     "wrapper.e2e.suite.windows.1": ([a, new], 2, ["windows"], None), "wrapper.e2e.suite.windows.2": ([b], 2, ["windows"], None)}
    assert [r["id"] for r in out] == sorted(found)


def extra_step_problems(text, job="e2e-linux"):
    """The junits a step of ``job`` writes by name and the parts those steps are bound to -> why they are not ``EXTRA_STEPS``."""
    import re

    written = {}
    for step in re.split(r"(?m)^      - ", _job_text(text, job)):
        for name in re.findall(r'JUNIT="\$\{RUNNER_TEMP\}/([a-z0-9-]+\.xml)"', step):
            written.setdefault(name, []).append(re.findall(r"(?m)^        if: .*?matrix\.part == (\d+)", step))
    wanted = {name: [[str(part)]] for name, part in plan_e2e_parts.EXTRA_STEPS.items()}
    return ["%s: the step that writes %s is bound to the parts %s, and EXTRA_STEPS says %s" % (job, name, written.get(name), wanted.get(name))
            for name in sorted(set(written) | set(wanted)) if written.get(name) != wanted.get(name)]


def test_the_steps_bound_to_a_part_are_the_ones_the_planner_counts():
    text = E2E_YML.read_text(encoding="utf-8")
    assert extra_step_problems(text) == []
    # Windows has no step of this kind: its parts hold only the tests of the suite
    assert "JUNIT=" not in _job_text(text, "e2e-windows")
    moved = text.replace("if: matrix.part == 4 && (success() || failure())", "if: matrix.part == 5 && (success() || failure())", 1)
    assert moved != text and any("root-trap-context-e2e.xml is bound to the parts [['5']]" in f for f in extra_step_problems(moved))
    renamed = text.replace('JUNIT="${RUNNER_TEMP}/sandbox-e2e.xml"', 'JUNIT="${RUNNER_TEMP}/other-e2e.xml"', 1)
    found = extra_step_problems(renamed)
    assert renamed != text and any("writes other-e2e.xml" in f for f in found) and any("writes sandbox-e2e.xml is bound to the parts None" in f for f in found), found


def _expanded(pattern):
    """The globs a brace pattern of actions/download-artifact stands for, the innermost braces first (fnmatch knows none)."""
    import re

    found = re.search(r"(?<!\$)\{([^{}]*,[^{}]*)\}", pattern)
    if not found:
        return [pattern]
    return [g for choice in found.group(1).split(",") for g in _expanded(pattern[:found.start()] + choice + pattern[found.end():])]


def evidence_problems(text, partition):
    """The parts of the plan whose evidence the pattern of the job ``coherence`` does not download -> their artifact names."""
    import fnmatch
    import re

    expression = r"\$\{\{ [a-z._]+ \}\}"
    pattern = re.search(r"(?m)^ +pattern: (invpw-evidence-\{linux,windows\}-.*)$", _job_text(text, "coherence")).group(1).strip()
    globs = _expanded(re.sub(expression, "1", pattern.replace("${{ inputs.copy }}", "")))  # no copy, as in a round of the gate
    names = ["invpw-evidence-%s-%s-1-1" % (system, i.rsplit(".", 1)[1]) for system, ids in partition.items() for i in ids]
    return [name for name in names if not any(fnmatch.fnmatchcase(name, g) for g in globs)]


def test_the_coherence_job_downloads_the_evidence_of_every_part():
    text = E2E_YML.read_text(encoding="utf-8")
    assert evidence_problems(text, PARTITION) == []
    # one digit for the part leaves out the parts from 10 on
    one_digit = text.replace("-{[0-9],[0-9][0-9]}-${{ github.run_id }}", "-[0-9]-${{ github.run_id }}", 1)
    assert one_digit != text
    assert evidence_problems(one_digit, {"windows": ["wrapper.e2e.windows.9", "wrapper.e2e.windows.11"]}) == ["invpw-evidence-windows-11-1-1"]


# --- the parts of the dual-stack matrix: the `part` list of each job is the numbering of the rows of its system -----------------------------------
E2E_YML = ROOT / ".github" / "workflows" / "e2e.yml"
DUALSTACK_JOBS = {"linux": "e2e-dualstack-linux", "windows": "e2e-dualstack-windows"}
#: The list each job runs its rows through: Windows one part to a job, Linux a pair of parts (one for each prefix of ``DUALSTACK_PREFIXES``).
DUALSTACK_LIST = {"linux": "pair", "windows": "part"}


def _job_text(text, name):
    """The text of one job of e2e.yml, from its header to the next job."""
    import re

    start = text.index("\n  %s:\n" % name)
    following = re.search(r"\n  [A-Za-z0-9_-]+:[ ]*\n", text[start + 1:])
    return text[start:start + 1 + following.start()] if following else text[start:]


def _row_numbers(ids, system):
    prefix = "wrapper.e2e.dualstack.%s." % system
    return sorted(int(i[len(prefix):]) for i in ids if i.startswith(prefix))


#: How a Linux job numbers the parts of its pair from its prefixes: ``set -- $DUALSTACK_PREFIXES``, ``PER_JOB=$#``, and for each prefix ``SLOT`` 1, 2, ... this expression.
LINUX_PART_OF_THE_PAIR = "PART=$(( (PAIR - 1) * PER_JOB + SLOT ))"
LINUX_COUNT_OF_PARTS = 'print("DUALSTACK_PARTS=%d" % (len(rows) * len(os.environ["DUALSTACK_PREFIXES"].split())))'


def parts_of_the_pair(pair, per_job):
    """The parts the job of ``pair`` runs, by the expression of the workflow (read from it, and evaluated here with the numbers of the job)."""
    import re

    expression = re.fullmatch(r"PART=\$\(\( (.*) \)\)", LINUX_PART_OF_THE_PAIR).group(1)
    assert re.fullmatch(r"[A-Z_ ()+*\-0-9]+", expression), expression
    return [eval(expression, {"__builtins__": {}}, {"PAIR": pair, "PER_JOB": per_job, "SLOT": slot}) for slot in range(1, per_job + 1)]  # noqa: S307  (the expression above, checked to be arithmetic)


def dualstack_part_problems(text, ids):
    import re

    out = []
    for system, job in DUALSTACK_JOBS.items():
        body = _job_text(text, job)
        name = DUALSTACK_LIST[system]
        listed = re.findall(r"^\s+%s: \[([0-9, ]*)\]\s*$" % name, body, re.M)
        if len(listed) != 1:
            out.append("%s: expected one `%s: [...]` list, found %d" % (job, name, len(listed)))
            continue
        numbers = [int(x) for x in listed[0].split(",") if x.strip()]
        rows = _row_numbers(ids, system)
        if not rows or rows != list(range(1, len(rows) + 1)):
            out.append("%s: the rows wrapper.e2e.dualstack.%s.* are numbered %r, not 1..n" % (job, system, rows))
        if numbers != rows:
            out.append("%s: %s is %r and the rows of %s are numbered %r" % (job, name, numbers, system, rows))
        if "DUALSTACK_PARTS=" not in body or "ci/required-suites.json" not in body:
            out.append("%s: no step counts the rows of the registry" % job)
        for m in re.finditer(r"DUALSTACK_PART=\"[^\"]*\"", body):
            if system == "windows" and not re.fullmatch(r'DUALSTACK_PART="\$\{\{ matrix\.part \}\}/\$DUALSTACK_PARTS"', m.group(0)):
                out.append("%s: %s writes the number of parts by hand" % (job, m.group(0)))
            if system == "linux" and m.group(0) != 'DUALSTACK_PART="$PART/$DUALSTACK_PARTS"':
                out.append("%s: %s writes the number of parts by hand" % (job, m.group(0)))
        if system == "linux":
            out += linux_pair_problems(body, rows)
    return out


def dualstack_prefixes(body):
    """The prefixes the job names in ``DUALSTACK_PREFIXES``, in order (None when it names none)."""
    import re

    found = re.findall(r'^\s+DUALSTACK_PREFIXES: "([^"]*)"\s*$', body, re.M)
    return found[0].split() if len(found) == 1 else None


def linux_pair_problems(body, rows):
    """What the Linux job owes the labs it runs side by side: valid prefixes, none twice, one lab and one cleanup for each of them, a count of parts that is the rows times the prefixes, and the
    parts of the pairs that are the parts 1..N once each."""
    import re
    import _dualstack_lab as lab

    out = []
    prefixes = dualstack_prefixes(body)
    if prefixes is None:
        return ["e2e-dualstack-linux: expected one DUALSTACK_PREFIXES: \"...\" in the env of the job"]
    for prefix in prefixes:
        if not lab.PREFIX_PATTERN.fullmatch(prefix):
            out.append("e2e-dualstack-linux: the prefix %r is not one of [a-z0-9]{1,4}" % prefix)
    if len(set(prefixes)) != len(prefixes) or len(prefixes) < 1:
        out.append("e2e-dualstack-linux: the prefixes %r are not distinct" % prefixes)
    for needle, why in ((LINUX_COUNT_OF_PARTS, "the count of parts is the rows times the prefixes"), ("set -- $DUALSTACK_PREFIXES", "the parts of a job are one for each prefix"),
                        ("PER_JOB=$#", "the parts of a job are one for each prefix"), (LINUX_PART_OF_THE_PAIR, "the part of a slot of a pair"),
                        ('DUALSTACK_NS_PREFIX="$PREFIX"', "each part has the prefix of its slot"), ('cleanup --prefix "$PREFIX"', "each lab is torn down by its prefix"),
                        ("--basetemp=", "each part has a folder of work of its own"), ("GEOIP_USED_OUT=", "each part has a GeoIP record of its own"),
                        ('dualstack-report/part-$PART', "each part has a report folder of its own"), ('dualstack-e2e-$PART.xml', "each part has a junit of its own")):
        if needle not in body:
            out.append("e2e-dualstack-linux: %r is not in the job (%s)" % (needle, why))
    for line in re.findall(r"^.*(?:DUALSTACK_NS_PREFIX=|--prefix )(?!\"\$PREFIX\").*$", body, re.M):
        out.append("e2e-dualstack-linux: a prefix written by hand: %s" % line.strip())
    if rows == list(range(1, len(rows) + 1)) and prefixes:
        every = sorted(part for pair in rows for part in parts_of_the_pair(pair, len(prefixes)))
        if every != list(range(1, len(rows) * len(prefixes) + 1)):
            out.append("e2e-dualstack-linux: the parts of the pairs %r are not 1..%d once each" % (every, len(rows) * len(prefixes)))
    return out


def _ids():
    import json

    return [r["id"] for r in json.loads(REQUIRED.read_text(encoding="utf-8"))]


def test_the_parts_of_each_dualstack_job_are_the_rows_of_its_system():
    assert dualstack_part_problems(E2E_YML.read_text(encoding="utf-8"), _ids()) == []


_FAKE_LINUX_JOB = """
  e2e-dualstack-linux:
    env:
      DUALSTACK_PREFIXES: "{prefixes}"
    strategy:
      matrix:
        pair: {pairs}
    steps:
      - run: python -c "open('ci/required-suites.json')" >> "$GITHUB_ENV"  # DUALSTACK_PARTS=
      - run: print("DUALSTACK_PARTS=%d" % (len(rows) * len(os.environ["DUALSTACK_PREFIXES"].split())))
      - run: |
          set -- $DUALSTACK_PREFIXES
          PER_JOB=$#
          PART=$(( (PAIR - 1) * PER_JOB + SLOT ))
          mkdir dualstack-report/part-$PART
          sudo env DUALSTACK_NS_PREFIX="$PREFIX" DUALSTACK_PART="$PART/{den}" GEOIP_USED_OUT=x pytest --basetemp=/tmp/work-$PREFIX --junitxml=dualstack-e2e-$PART.xml
      - run: dualstack_probe.py cleanup --prefix "$PREFIX"
"""
_FAKE_WINDOWS_JOB = """
  e2e-dualstack-windows:
    strategy:
      matrix:
        part: {parts}
    steps:
      - run: python -c "open('ci/required-suites.json')" >> "$GITHUB_ENV"  # DUALSTACK_PARTS=
      - run: DUALSTACK_PART="${{{{ matrix.part }}}}/{den}" pytest
"""
_FAKE_IDS = ["wrapper.e2e.dualstack.linux.%d" % i for i in (1, 2, 3)] + ["wrapper.e2e.dualstack.windows.%d" % i for i in (1, 2)]


def _fake_text(lin="[1, 2, 3]", win="[1, 2]", den="$DUALSTACK_PARTS", prefixes="d1 d2", linux_job=_FAKE_LINUX_JOB):
    return (linux_job.format(pairs=lin, den=den, prefixes=prefixes) + _FAKE_WINDOWS_JOB.format(parts=win, den=den) + "\n  next-job:\n    steps: []\n")


def test_the_fake_workflow_is_green():
    assert dualstack_part_problems(_fake_text(), _FAKE_IDS) == []


def test_a_part_list_that_differs_from_the_rows_is_red():
    found = dualstack_part_problems(_fake_text(lin="[1, 2]"), _FAKE_IDS)
    assert found == ["e2e-dualstack-linux: pair is [1, 2] and the rows of linux are numbered [1, 2, 3]"], found
    found = dualstack_part_problems(_fake_text(win="[1, 2, 3]"), _FAKE_IDS)
    assert found == ["e2e-dualstack-windows: part is [1, 2, 3] and the rows of windows are numbered [1, 2]"], found
    found = dualstack_part_problems(_fake_text(), _FAKE_IDS + ["wrapper.e2e.dualstack.linux.4"])
    assert found == ["e2e-dualstack-linux: pair is [1, 2, 3] and the rows of linux are numbered [1, 2, 3, 4]"], found


def test_rows_that_are_not_numbered_from_one_without_a_gap_are_red():
    ids = [i for i in _FAKE_IDS if not i.endswith("linux.2")]
    found = dualstack_part_problems(_fake_text(lin="[1, 3]"), ids)
    assert found == ["e2e-dualstack-linux: the rows wrapper.e2e.dualstack.linux.* are numbered [1, 3], not 1..n"], found


def test_a_number_of_parts_written_by_hand_is_red():
    found = dualstack_part_problems(_fake_text(den="8"), _FAKE_IDS)
    assert len(found) == 2 and all("writes the number of parts by hand" in f for f in found), found


def test_the_prefixes_of_the_labs_of_a_job_are_valid_and_distinct():
    found = dualstack_part_problems(_fake_text(prefixes="d1 D2"), _FAKE_IDS)
    assert found == ["e2e-dualstack-linux: the prefix 'D2' is not one of [a-z0-9]{1,4}"], found
    found = dualstack_part_problems(_fake_text(prefixes="d1 d12345"), _FAKE_IDS)
    assert found == ["e2e-dualstack-linux: the prefix 'd12345' is not one of [a-z0-9]{1,4}"], found
    found = dualstack_part_problems(_fake_text(prefixes="d1 d1"), _FAKE_IDS)
    assert found == ["e2e-dualstack-linux: the prefixes ['d1', 'd1'] are not distinct"], found
    found = dualstack_part_problems(_fake_text(prefixes="d-1"), _FAKE_IDS)
    assert found == ["e2e-dualstack-linux: the prefix 'd-1' is not one of [a-z0-9]{1,4}"], found


def test_a_prefix_written_by_hand_or_a_lab_without_its_own_folders_is_red():
    by_hand = _FAKE_LINUX_JOB.replace('DUALSTACK_NS_PREFIX="$PREFIX"', 'DUALSTACK_NS_PREFIX="d1"')
    found = dualstack_part_problems(_fake_text(linux_job=by_hand), _FAKE_IDS)
    assert any("a prefix written by hand" in f for f in found) and any("each part has the prefix of its slot" in f for f in found), found
    for needle, why in (("--basetemp=/tmp/work-$PREFIX", "a folder of work of its own"), ("GEOIP_USED_OUT=x", "a GeoIP record of its own"),
                        ("dualstack-e2e-$PART.xml", "a junit of its own"), ('cleanup --prefix "$PREFIX"', "torn down by its prefix")):
        found = dualstack_part_problems(_fake_text(linux_job=_FAKE_LINUX_JOB.replace(needle, "nothing")), _FAKE_IDS)
        assert any(why in f for f in found), (needle, found)


def test_a_count_of_parts_that_is_not_the_rows_times_the_prefixes_is_red():
    wrong = _FAKE_LINUX_JOB.replace('len(rows) * len(os.environ["DUALSTACK_PREFIXES"].split())', "len(rows)")
    found = dualstack_part_problems(_fake_text(linux_job=wrong), _FAKE_IDS)
    assert any("the count of parts is the rows times the prefixes" in f for f in found), found


def test_the_pairs_of_a_job_run_the_parts_one_to_n_once_each():
    """The expression of the workflow, evaluated: the pairs 1..rows with the prefixes of the job make the parts 1..rows*prefixes, every part in one pair only (two labs never run the same part)."""
    for rows, per_job in ((1, 1), (3, 2), (4, 2), (4, 3)):
        parts = [part for pair in range(1, rows + 1) for part in parts_of_the_pair(pair, per_job)]
        assert sorted(parts) == list(range(1, rows * per_job + 1)), (rows, per_job, parts)
    assert parts_of_the_pair(3, 2) == [5, 6]


def test_a_workflow_whose_pair_runs_a_part_twice_is_red():
    wrong = _FAKE_LINUX_JOB.replace("PART=$(( (PAIR - 1) * PER_JOB + SLOT ))", "PART=$(( PAIR + SLOT ))")
    found = dualstack_part_problems(_fake_text(linux_job=wrong), _FAKE_IDS)
    assert any("the part of a slot of a pair" in f for f in found), found


def test_a_linux_row_counts_the_tests_of_all_the_parts_of_its_job():
    """The row of Linux holds the tests of the junits of the parts its job runs (the same three of each part as a row of Windows): the min_tests of a Linux row is the one of a Windows row
    times the prefixes of the job, and every Linux row is exact, so the in-job check (the junits of the parts make the row's count) and the row say the same."""
    import json
    import re

    rows = {r["id"]: r for r in json.loads(REQUIRED.read_text(encoding="utf-8")) if r["id"].startswith("wrapper.e2e.dualstack.")}
    prefixes = dualstack_prefixes(_job_text(E2E_YML.read_text(encoding="utf-8"), DUALSTACK_JOBS["linux"]))
    assert prefixes
    per_part = {r["min_tests"] for i, r in rows.items() if ".windows." in i}
    assert len(per_part) == 1, per_part
    for i, row in rows.items():
        if ".linux." in i:
            assert row["min_tests"] == next(iter(per_part)) * len(prefixes) and row["exact"] is True, (i, row["min_tests"], len(prefixes))
            n = int(i.rsplit(".", 1)[1])
            assert re.search(r"Parts %d and %d of %d" % (2 * n - 1, 2 * n, len(prefixes) * sum(".linux." in k for k in rows)), row["note"]), i


def stock_launches_with_no_stock(rows, read):
    """-> ``(row, file, lines)`` of the e2e files that launch Playwright's Firefox in a row that does not install it."""
    out = []
    for rid, row in sorted(rows.items()):
        if row.get("marker") != MARKER or row.get("stock_firefox"):
            continue
        for name in sorted({_file(entry) for entry in row["tests"]}):
            lines = plan_e2e_parts.launches_a_firefox_it_does_not_name(read(name))
            if lines:
                out.append((rid, name, lines))
    return out


def _read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_a_test_that_launches_the_stock_firefox_is_in_a_row_that_installs_it():
    rows = {r["id"]: r for r in ci_verdict.effective_rows(REQUIRED)}
    assert stock_launches_with_no_stock(rows, _read) == []


def test_a_stock_launch_in_a_row_with_no_stock_firefox_is_seen():
    rows = {"leg": {"marker": MARKER, "tests": ["tests/x.py"]}, "twin": {"marker": MARKER, "stock_firefox": True, "tests": ["tests/x.py"]}}
    bad = "def on_stock(p):\n    return p.firefox.launch()\n"
    assert stock_launches_with_no_stock(rows, lambda name: bad) == [("leg", "tests/x.py", [2])]
    ours = "def ours(p, binary):\n    return p.firefox.launch(executable_path=binary)\n"
    assert stock_launches_with_no_stock(rows, lambda name: ours) == []
